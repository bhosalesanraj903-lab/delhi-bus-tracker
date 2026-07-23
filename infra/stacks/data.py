"""Stateful resources: Kinesis stream, ElastiCache Redis, RDS Postgres, secrets.

Lean-cost decisions (documented tradeoffs, revisit if this ever became prod):
- Secrets use the AWS-managed encryption key, not a dedicated CMK ($1/mo/key),
  and no automatic rotation (rotation Lambdas would need VPC endpoints).
- RDS is single-AZ db.t4g.micro (free-tier eligible), 1-day backups,
  removal policy SNAPSHOT so history survives a cdk destroy.
"""
from aws_cdk import Duration, RemovalPolicy, Stack
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_elasticache as elasticache
from aws_cdk import aws_kinesis as kinesis
from aws_cdk import aws_rds as rds
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_secretsmanager as secretsmanager
from constructs import Construct

from .network import NetworkStack

STREAM_NAME = "delhi-bus-positions"
DB_NAME = "bustracker"


class DataStack(Stack):
    def __init__(
        self, scope: Construct, construct_id: str, *, network: NetworkStack, **kwargs
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.stream = kinesis.Stream(
            self,
            "Positions",
            stream_name=STREAM_NAME,
            stream_mode=kinesis.StreamMode.PROVISIONED,
            shard_count=1,
            retention_period=Duration.hours(24),
        )

        # Placeholder value; Sanraj overwrites it with the real OTD key via
        # `aws secretsmanager put-secret-value` — the value never enters code.
        self.otd_secret = secretsmanager.Secret(
            self,
            "OtdApiKey",
            secret_name="bustracker/otd-api-key",
            description="Open Transit Data Delhi API key (set manually, never in code)",
        )

        self.gtfs_bucket = s3.Bucket(
            self,
            "GtfsStatic",
            versioned=True,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
        )

        redis_subnets = elasticache.CfnSubnetGroup(
            self,
            "RedisSubnets",
            description="Public subnets for lean single-node Redis",
            subnet_ids=[s.subnet_id for s in network.vpc.public_subnets],
        )
        self.redis = elasticache.CfnCacheCluster(
            self,
            "Redis",
            engine="redis",
            cache_node_type="cache.t4g.micro",
            num_cache_nodes=1,
            cache_subnet_group_name=redis_subnets.ref,
            vpc_security_group_ids=[network.sg_redis.security_group_id],
        )
        self.redis.add_dependency(redis_subnets)

        self.db = rds.DatabaseInstance(
            self,
            "History",
            engine=rds.DatabaseInstanceEngine.postgres(
                version=rds.PostgresEngineVersion.VER_16
            ),
            instance_type=ec2.InstanceType("t4g.micro"),
            vpc=network.vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PUBLIC),
            security_groups=[network.sg_postgres],
            credentials=rds.Credentials.from_generated_secret("bustracker"),
            database_name=DB_NAME,
            allocated_storage=20,
            storage_type=rds.StorageType.GP3,
            multi_az=False,
            publicly_accessible=False,
            backup_retention=Duration.days(1),
            deletion_protection=False,
            removal_policy=RemovalPolicy.SNAPSHOT,
        )
