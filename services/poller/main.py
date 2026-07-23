"""Poller: fetch VehiclePositions.pb every 10s, aggregate, publish to Kinesis.

The poller stays dumb on purpose: its only cleaning duty is feed-level dedup
(don't publish a batch whose header timestamp hasn't advanced). Entity-level
cleaning happens in the consumers.

Dry-run mode (POLLER_DRY_RUN=1 + FIXTURE_PATH): decodes a saved .pb file and
prints what it would publish. No network, no AWS.
"""
from __future__ import annotations

import logging
import os
import sys
import time

import boto3
import requests

from services.common import metrics
from services.common.cleaning import CleaningState, is_duplicate_feed
from services.common.codec import pack
from services.common.config import Config
from services.poller.decode import decode_feed

log = logging.getLogger("poller")

BACKOFF_STEPS = [5, 10, 20, 40]


def fetch_feed(cfg: Config) -> bytes:
    resp = requests.get(
        cfg.feed_url, params={"key": cfg.api_key}, timeout=15
    )
    if resp.status_code in (401, 403):
        raise PermissionError(
            f"feed returned {resp.status_code} — check OTD_API_KEY (expired or invalid?)"
        )
    resp.raise_for_status()
    return resp.content


def publish(kinesis, stream_name: str, feed_ts: int, records: list[bytes]) -> None:
    entries = [
        {"Data": r, "PartitionKey": f"{feed_ts}-{i}"} for i, r in enumerate(records)
    ]
    resp = kinesis.put_records(StreamName=stream_name, Records=entries)
    failed = resp.get("FailedRecordCount", 0)
    if failed:
        # Retry only the failed subset once; drop after that (next poll refreshes).
        retry = [
            e for e, r in zip(entries, resp["Records"]) if "ErrorCode" in r
        ]
        log.warning("retrying %d failed kinesis records", len(retry))
        kinesis.put_records(StreamName=stream_name, Records=retry)


def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    dry_run = os.environ.get("POLLER_DRY_RUN") == "1"
    cfg = Config._build(need_feed=not dry_run) if dry_run else Config.poller()

    kinesis = None if dry_run else boto3.client("kinesis")
    state = CleaningState()
    backoff_idx = 0

    while True:
        started = time.monotonic()
        counters: dict[str, int | float] = {}
        try:
            if dry_run:
                with open(os.environ["FIXTURE_PATH"], "rb") as f:
                    raw = f.read()
            else:
                raw = fetch_feed(cfg)

            feed_ts, pings = decode_feed(raw)
            counters["fetches"] = 1
            counters["entities_decoded"] = len(pings)

            if is_duplicate_feed(state, feed_ts):
                counters["duplicate_feed_skips"] = 1
                log.info("duplicate feed ts=%d, skipping batch", feed_ts)
            else:
                records = pack(feed_ts, pings)
                counters["records_published"] = len(records)
                counters["bytes_published"] = sum(len(r) for r in records)
                if dry_run:
                    log.info(
                        "DRY RUN: would publish %d records (%d bytes) for %d positions, feed_ts=%d",
                        len(records), counters["bytes_published"], len(pings), feed_ts,
                    )
                else:
                    publish(kinesis, cfg.stream_name, feed_ts, records)
            backoff_idx = 0
        except Exception:
            counters["errors"] = 1
            delay = BACKOFF_STEPS[min(backoff_idx, len(BACKOFF_STEPS) - 1)]
            backoff_idx += 1
            log.exception("poll failed, backing off %ds", delay)
            metrics.emit("poller", counters)
            time.sleep(delay)
            continue

        metrics.emit("poller", counters)
        if dry_run:
            return
        elapsed = time.monotonic() - started
        time.sleep(max(0.0, cfg.poll_interval_sec - elapsed))


if __name__ == "__main__":
    sys.exit(run())
