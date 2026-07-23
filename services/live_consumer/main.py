"""Live consumer: Kinesis → cleaning → Redis hash of latest positions.

Redis layout:
  live:vehicles      HSET {vehicle_id: json(position + staleness + flags)}
  live:checkpoint    last processed Kinesis sequence number
  live:feed_ts       header timestamp of the newest processed batch

No checkpoint on startup means LATEST: for a live map only current
positions matter, so we skip whatever accumulated while we were down.
"""
from __future__ import annotations

import json
import logging
import time

import boto3
import redis as redis_lib

from services.common import metrics
from services.common.cleaning import CleaningState, RejectCounts, clean_entity
from services.common.codec import unpack
from services.common.config import Config
from services.common.kinesis_reader import read_batches

log = logging.getLogger("live_consumer")

VEHICLES_KEY = "live:vehicles"
CHECKPOINT_KEY = "live:checkpoint"
FEED_TS_KEY = "live:feed_ts"
METRICS_EVERY_SEC = 60


def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = Config.live_consumer()
    r = redis_lib.Redis(host=cfg.redis_host, port=cfg.redis_port, decode_responses=True)
    kinesis = boto3.client("kinesis")

    checkpoint = r.get(CHECKPOINT_KEY)
    state = CleaningState()
    counts = RejectCounts()
    last_emit = time.monotonic()
    log.info("starting from checkpoint=%s", checkpoint or "LATEST")

    for payloads, seq in read_batches(kinesis, cfg.stream_name, checkpoint, "LATEST"):
        pipe = r.pipeline(transaction=False)
        newest_feed_ts = 0
        for payload in payloads:
            feed_ts, pings = unpack(payload)
            newest_feed_ts = max(newest_feed_ts, feed_ts)
            for ping in pings:
                cleaned = clean_entity(state, ping, counts)
                if cleaned is None:
                    continue
                doc = cleaned.ping.to_dict()
                doc["staleness_sec"] = cleaned.staleness_sec
                doc["quality_flags"] = cleaned.quality_flags
                pipe.hset(VEHICLES_KEY, ping.vehicle_id, json.dumps(doc))
        pipe.set(FEED_TS_KEY, newest_feed_ts)
        pipe.set(CHECKPOINT_KEY, seq)
        pipe.execute()

        if time.monotonic() - last_emit >= METRICS_EVERY_SEC:
            metrics.emit(
                "live_consumer",
                {
                    "accepted": counts.accepted,
                    "duplicate_entity": counts.duplicate_entity,
                    "gps_glitch": counts.gps_glitch,
                    "stale_flagged": counts.stale_flagged,
                    "no_trip": counts.no_trip,
                    "live_vehicles": r.hlen(VEHICLES_KEY),
                },
            )
            counts = RejectCounts()
            last_emit = time.monotonic()


def main() -> None:
    # Never crash the loop: log, brief pause, resume from the sink checkpoint.
    while True:
        try:
            run()
        except Exception:
            log.exception("consumer loop failed, restarting in 5s")
            time.sleep(5)


if __name__ == "__main__":
    main()
