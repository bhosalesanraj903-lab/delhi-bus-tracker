"""VPC with public subnets only — no NAT gateway (saves ~$32/mo).

Tasks get public IPs for outbound internet (OTD feed, AWS APIs); nothing
listens inbound. Redis and Postgres are reachable only from the services
security group via SG-to-SG rules.
"""
from aws_cdk import Stack
from aws_cdk import aws_ec2 as ec2
from constructs import Construct


class NetworkStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.vpc = ec2.Vpc(
            self,
            "Vpc",
            max_azs=2,
            nat_gateways=0,
            subnet_configuration=[
                ec2.SubnetConfiguration(
                    name="public", subnet_type=ec2.SubnetType.PUBLIC, cidr_mask=24
                )
            ],
        )

        self.sg_services = ec2.SecurityGroup(
            self, "ServicesSg", vpc=self.vpc, description="ECS pipeline services",
            allow_all_outbound=True,
        )
        self.sg_redis = ec2.SecurityGroup(
            self, "RedisSg", vpc=self.vpc, description="ElastiCache Redis",
            allow_all_outbound=False,
        )
        self.sg_postgres = ec2.SecurityGroup(
            self, "PostgresSg", vpc=self.vpc, description="RDS Postgres",
            allow_all_outbound=False,
        )
        self.sg_web = ec2.SecurityGroup(
            self, "WebSg", vpc=self.vpc, description="Public web map",
            allow_all_outbound=True,
        )
        self.sg_web.add_ingress_rule(
            ec2.Peer.any_ipv4(), ec2.Port.tcp(8080), "Web map (read-only public data)"
        )
        self.sg_redis.add_ingress_rule(
            self.sg_services, ec2.Port.tcp(6379), "Redis from pipeline services"
        )
        self.sg_postgres.add_ingress_rule(
            self.sg_services, ec2.Port.tcp(5432), "Postgres from pipeline services"
        )
