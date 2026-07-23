"""CloudWatch metrics via Embedded Metric Format (EMF).

EMF is a JSON line printed to stdout; the awslogs driver ships it to
CloudWatch Logs, and CloudWatch extracts real metrics from it. Zero extra
API calls, zero extra cost beyond the log line itself.
"""
from __future__ import annotations

import json
import time


NAMESPACE = "DelhiBusTracker"


def emit(service: str, counters: dict[str, int | float]) -> None:
    if not counters:
        return
    doc = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": NAMESPACE,
                    "Dimensions": [["Service"]],
                    "Metrics": [{"Name": k, "Unit": "Count"} for k in counters],
                }
            ],
        },
        "Service": service,
        **counters,
    }
    print(json.dumps(doc), flush=True)
