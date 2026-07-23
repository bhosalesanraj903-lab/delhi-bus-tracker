"""ECS cluster + three Fargate Spot ARM services sharing one image.

Each service is one always-on task (0.25 vCPU / 0.5 GB). Secrets are
injected via ECS `secrets` (Secrets Manager -> env var at container start);
values never appear in task definitions, code, or logs.
"""
from pathlib import Path

from aws_cdk import Stack
from aws_cdk import aws_ecs as ecs
from aws_cdk import aws_iam as iam
from aws_cdk import aws_logs as logs
from aws_cdk.aws_ecr_assets import DockerImageAsset, Platform
from constructs import Construct

from .data import DataStack
from .network import NetworkStack

REPO_ROOT = str(Path(__file__).resolve().parents[2])


class ComputeStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        network: NetworkStack,
        data: DataStack,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.cluster = ecs.Cluster(
            self, "Cluster", vpc=network.vpc, enable_fargate_capacity_providers=True
        )

        image_asset = DockerImageAsset(
            self,
            "ServiceImage",
            directory=REPO_ROOT,
            file="docker/Dockerfile",
            platform=Platform.LINUX_ARM64,
        )
        image = ecs.ContainerImage.from_docker_image_asset(image_asset)

        common_env = {
            "KINESIS_STREAM_NAME": data.stream.stream_name,
            "AWS_DEFAULT_REGION": self.region,
        }

        self.services: dict[str, ecs.FargateService] = {}

        def make_service(
            name: str,
            command: list[str],
            env: dict[str, str],
            secrets: dict[str, ecs.Secret] | None = None,
            port: int | None = None,
            extra_sgs: list | None = None,
        ) -> ecs.FargateService:
            task_def = ecs.FargateTaskDefinition(
                self,
                f"{name}TaskDef",
                cpu=256,
                memory_limit_mib=512,
                runtime_platform=ecs.RuntimePlatform(
                    cpu_architecture=ecs.CpuArchitecture.ARM64,
                    operating_system_family=ecs.OperatingSystemFamily.LINUX,
                ),
            )
            container = task_def.add_container(
                name,
                image=image,
                command=command,
                environment={**common_env, **env},
                secrets=secrets or {},
                logging=ecs.LogDrivers.aws_logs(
                    stream_prefix=name,
                    log_retention=logs.RetentionDays.THREE_DAYS,
                ),
            )
            if port is not None:
                container.add_port_mappings(ecs.PortMapping(container_port=port))
            service = ecs.FargateService(
                self,
                f"{name}Service",
                cluster=self.cluster,
                task_definition=task_def,
                desired_count=1,
                assign_public_ip=True,
                security_groups=[network.sg_services, *(extra_sgs or [])],
                capacity_provider_strategies=[
                    ecs.CapacityProviderStrategy(capacity_provider="FARGATE_SPOT", weight=1)
                ],
                min_healthy_percent=0,
                max_healthy_percent=100,
                circuit_breaker=ecs.DeploymentCircuitBreaker(rollback=True),
            )
            self.services[name] = service
            return service

        poller = make_service(
            "poller",
            ["python", "-m", "services.poller.main"],
            {
                "OTD_FEED_URL": "https://otd.delhi.gov.in/api/realtime/VehiclePositions.pb",
                "POLL_INTERVAL_SEC": "10",
            },
            secrets={"OTD_API_KEY": ecs.Secret.from_secrets_manager(data.otd_secret)},
        )
        data.stream.grant_write(poller.task_definition.task_role)

        live = make_service(
            "live-consumer",
            ["python", "-m", "services.live_consumer.main"],
            {
                "REDIS_HOST": data.redis.attr_redis_endpoint_address,
                "REDIS_PORT": data.redis.attr_redis_endpoint_port,
            },
        )
        data.stream.grant_read(live.task_definition.task_role)

        db_secret = data.db.secret
        assert db_secret is not None
        history = make_service(
            "history-consumer",
            ["python", "-m", "services.history_consumer.main"],
            {
                "PG_HOST": data.db.db_instance_endpoint_address,
                "PG_PORT": data.db.db_instance_endpoint_port,
                "PG_DB": "bustracker",
            },
            secrets={
                "PG_USER": ecs.Secret.from_secrets_manager(db_secret, "username"),
                "PG_PASSWORD": ecs.Secret.from_secrets_manager(db_secret, "password"),
            },
        )
        data.stream.grant_read(history.task_definition.task_role)

        # GTFS loader: task definition only, run on demand with `aws ecs run-task`.
        loader_def = ecs.FargateTaskDefinition(
            self,
            "gtfsloaderTaskDef",
            cpu=256,
            memory_limit_mib=512,
            runtime_platform=ecs.RuntimePlatform(
                cpu_architecture=ecs.CpuArchitecture.ARM64,
                operating_system_family=ecs.OperatingSystemFamily.LINUX,
            ),
        )
        db_secret_l = data.db.secret
        assert db_secret_l is not None
        loader_def.add_container(
            "gtfs-loader",
            image=image,
            command=["python", "-m", "services.gtfs_loader.main"],
            environment={
                **common_env,
                "GTFS_BUCKET": data.gtfs_bucket.bucket_name,
                "REDIS_HOST": data.redis.attr_redis_endpoint_address,
                "REDIS_PORT": data.redis.attr_redis_endpoint_port,
                "PG_HOST": data.db.db_instance_endpoint_address,
                "PG_PORT": data.db.db_instance_endpoint_port,
                "PG_DB": "bustracker",
            },
            secrets={
                "PG_USER": ecs.Secret.from_secrets_manager(db_secret_l, "username"),
                "PG_PASSWORD": ecs.Secret.from_secrets_manager(db_secret_l, "password"),
            },
            logging=ecs.LogDrivers.aws_logs(
                stream_prefix="gtfs-loader",
                log_retention=logs.RetentionDays.THREE_DAYS,
            ),
        )
        data.gtfs_bucket.grant_read(loader_def.task_role)
        self.loader_task_def = loader_def

        make_service(
            "web",
            ["uvicorn", "services.web.main:app", "--host", "0.0.0.0", "--port", "8080"],
            {
                "REDIS_HOST": data.redis.attr_redis_endpoint_address,
                "REDIS_PORT": data.redis.attr_redis_endpoint_port,
            },
            port=8080,
            extra_sgs=[network.sg_web],
        )

        # ECS Exec on the consumers for verification (redis-cli/psql checks).
        ssm_statement = iam.PolicyStatement(
            actions=[
                "ssmmessages:CreateControlChannel",
                "ssmmessages:CreateDataChannel",
                "ssmmessages:OpenControlChannel",
                "ssmmessages:OpenDataChannel",
            ],
            resources=["*"],
        )
        for svc in (live, history):
            svc.node.default_child.add_property_override("EnableExecuteCommand", True)
            svc.task_definition.task_role.add_to_principal_policy(ssm_statement)
