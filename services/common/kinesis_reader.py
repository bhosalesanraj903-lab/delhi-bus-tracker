"""Minimal single-shard Kinesis reader with pluggable checkpointing.

The stream is provisioned with exactly 1 shard (cost posture), so a full
KCL/DynamoDB lease setup is unnecessary. Each consumer persists the last
processed sequence number in its own sink and resumes from there.

Note on feed-level dedup: one poll produces several chunk records sharing
the same feed_ts, so consumers must NOT apply the duplicate-feed rule per
record — that is the poller's job. Entity-level dedup still protects
against any replayed records.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Iterator

log = logging.getLogger("kinesis_reader")

IDLE_SLEEP_SEC = 1.0


def _shard_id(kinesis, stream_name: str) -> str:
    shards = kinesis.list_shards(StreamName=stream_name)["Shards"]
    open_shards = [s for s in shards if "EndingSequenceNumber" not in s["SequenceNumberRange"]]
    if len(open_shards) != 1:
        raise RuntimeError(f"expected exactly 1 open shard, found {len(open_shards)}")
    return open_shards[0]["ShardId"]


def _get_iterator(kinesis, stream_name: str, checkpoint: str | None, fallback: str) -> str:
    shard_id = _shard_id(kinesis, stream_name)
    if checkpoint:
        return kinesis.get_shard_iterator(
            StreamName=stream_name,
            ShardId=shard_id,
            ShardIteratorType="AFTER_SEQUENCE_NUMBER",
            StartingSequenceNumber=checkpoint,
        )["ShardIterator"]
    return kinesis.get_shard_iterator(
        StreamName=stream_name, ShardId=shard_id, ShardIteratorType=fallback
    )["ShardIterator"]


def read_batches(
    kinesis, stream_name: str, checkpoint: str | None, fallback: str
) -> Iterator[tuple[list[bytes], str]]:
    """Yield (record_payloads, last_sequence_number) batches forever.

    fallback: iterator type when no checkpoint exists — "LATEST" for the
    live consumer (only current positions matter), "TRIM_HORIZON" for the
    history consumer (never lose data).
    """
    iterator = _get_iterator(kinesis, stream_name, checkpoint, fallback)
    while True:
        try:
            resp = kinesis.get_records(ShardIterator=iterator, Limit=100)
        except kinesis.exceptions.ExpiredIteratorException:
            log.info("shard iterator expired, re-acquiring from checkpoint")
            iterator = _get_iterator(kinesis, stream_name, checkpoint, fallback)
            continue
        iterator = resp["NextShardIterator"]
        records = resp["Records"]
        if not records:
            time.sleep(IDLE_SLEEP_SEC)
            continue
        checkpoint = records[-1]["SequenceNumber"]
        yield [r["Data"] for r in records], checkpoint
