"""History consumer: Kinesis → cleaning → Postgres append-only ping table.

Exactly-once sink semantics: the batch INSERT and the checkpoint update
commit in the SAME transaction, so a crash between them is impossible —
we either fully processed a batch or we re-read it from the checkpoint.

No checkpoint on startup means TRIM_HORIZON: history must not lose data,
so we read from the oldest retained record (24h retention).
"""
from __future__ import annotations

import logging
import time

import boto3
import psycopg

from services.common import metrics
from services.common.cleaning import CleaningState, RejectCounts, clean_entity
from services.common.codec import unpack
from services.common.config import Config
from services.common.kinesis_reader import read_batches

log = logging.getLogger("history_consumer")

METRICS_EVERY_SEC = 60

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ping (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vehicle_id    TEXT NOT NULL,
    trip_id       TEXT,
    route_id      TEXT,
    lat           DOUBLE PRECISION NOT NULL,
    lon           DOUBLE PRECISION NOT NULL,
    speed_mps     DOUBLE PRECISION,
    bearing       DOUBLE PRECISION,
    event_ts      BIGINT NOT NULL,
    ingest_ts     BIGINT NOT NULL,
    staleness_sec INTEGER NOT NULL,
    quality_flags INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ping_vehicle_event ON ping (vehicle_id, event_ts);
CREATE TABLE IF NOT EXISTS consumer_checkpoint (
    consumer TEXT PRIMARY KEY,
    sequence_number TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""

INSERT_SQL = """
INSERT INTO ping (vehicle_id, trip_id, route_id, lat, lon, speed_mps, bearing,
                  event_ts, ingest_ts, staleness_sec, quality_flags)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""

CHECKPOINT_SQL = """
INSERT INTO consumer_checkpoint (consumer, sequence_number, updated_at)
VALUES ('history', %s, now())
ON CONFLICT (consumer) DO UPDATE
SET sequence_number = EXCLUDED.sequence_number, updated_at = now()
"""


def connect(cfg: Config) -> psycopg.Connection:
    conn = psycopg.connect(
        host=cfg.pg_host, port=cfg.pg_port, dbname=cfg.pg_db,
        user=cfg.pg_user, password=cfg.pg_password,
    )
    # NOTE: `with conn:` would CLOSE the connection on block exit (psycopg3),
    # so run the schema DDL with a plain cursor + explicit commit.
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
    conn.commit()
    return conn


def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = Config.history_consumer()
    conn = connect(cfg)
    kinesis = boto3.client("kinesis")

    with conn.cursor() as cur:
        cur.execute(
            "SELECT sequence_number FROM consumer_checkpoint WHERE consumer = 'history'"
        )
        row = cur.fetchone()
    checkpoint = row[0] if row else None
    conn.commit()

    state = CleaningState()
    counts = RejectCounts()
    last_emit = time.monotonic()
    log.info("starting from checkpoint=%s", checkpoint or "TRIM_HORIZON")

    for payloads, seq in read_batches(kinesis, cfg.stream_name, checkpoint, "TRIM_HORIZON"):
        rows = []
        ingest_ts = int(time.time())
        for payload in payloads:
            _, pings = unpack(payload)
            for ping in pings:
                cleaned = clean_entity(state, ping, counts)
                if cleaned is None:
                    continue
                p = cleaned.ping
                rows.append((
                    p.vehicle_id, p.trip_id, p.route_id, p.lat, p.lon,
                    p.speed_mps, p.bearing, p.entity_ts, ingest_ts,
                    cleaned.staleness_sec, cleaned.quality_flags,
                ))
        with conn.cursor() as cur:
            if rows:
                cur.executemany(INSERT_SQL, rows)
            cur.execute(CHECKPOINT_SQL, (seq,))
        conn.commit()

        if time.monotonic() - last_emit >= METRICS_EVERY_SEC:
            metrics.emit(
                "history_consumer",
                {
                    "accepted": counts.accepted,
                    "duplicate_entity": counts.duplicate_entity,
                    "gps_glitch": counts.gps_glitch,
                    "stale_flagged": counts.stale_flagged,
                    "no_trip": counts.no_trip,
                },
            )
            counts = RejectCounts()
            last_emit = time.monotonic()


def main() -> None:
    while True:
        try:
            run()
        except Exception:
            log.exception("consumer loop failed, restarting in 5s")
            time.sleep(5)


if __name__ == "__main__":
    main()
