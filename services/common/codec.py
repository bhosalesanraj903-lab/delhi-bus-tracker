"""Record aggregation codec for Kinesis.

Kinesis charges per 25KB payload unit PER RECORD, so 3,500 tiny puts per
poll would cost ~35x more than a handful of aggregated ones. We pack the
whole batch into gzipped JSON chunks, each staying under CHUNK_POSITIONS
positions (~well below the 1MB record limit).
"""
from __future__ import annotations

import gzip
import json

from .models import VehiclePing

CHUNK_POSITIONS = 1000
CODEC_VERSION = 1


def pack(feed_ts: int, pings: list[VehiclePing]) -> list[bytes]:
    records: list[bytes] = []
    for i in range(0, len(pings), CHUNK_POSITIONS):
        chunk = pings[i : i + CHUNK_POSITIONS]
        payload = {
            "v": CODEC_VERSION,
            "feed_ts": feed_ts,
            "positions": [p.to_dict() for p in chunk],
        }
        records.append(gzip.compress(json.dumps(payload).encode("utf-8")))
    return records


def unpack(record: bytes) -> tuple[int, list[VehiclePing]]:
    payload = json.loads(gzip.decompress(record).decode("utf-8"))
    if payload.get("v") != CODEC_VERSION:
        raise ValueError(f"unsupported codec version: {payload.get('v')}")
    pings = [VehiclePing.from_dict(d) for d in payload["positions"]]
    return payload["feed_ts"], pings
