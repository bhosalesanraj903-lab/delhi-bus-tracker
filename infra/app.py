#!/usr/bin/env python3
"""CDK app: Delhi bus tracker streaming pipeline (lean cost posture)."""
import os

import aws_cdk as cdk

from stacks.network import NetworkStack
from stacks.data import DataStack
from stacks.compute import ComputeStack
from stacks.ops import OpsStack

app = cdk.App()
env = cdk.Environment(
    account=os.environ["CDK_DEFAULT_ACCOUNT"], region=os.environ["CDK_DEFAULT_REGION"]
)

network = NetworkStack(app, "BusTrackerNetwork", env=env)
data = DataStack(app, "BusTrackerData", network=network, env=env)
compute = ComputeStack(app, "BusTrackerCompute", network=network, data=data, env=env)
OpsStack(app, "BusTrackerOps", compute=compute, env=env)

app.synth()
