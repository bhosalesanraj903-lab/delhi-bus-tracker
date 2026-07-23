"""One-off ECS task: load static GTFS from S3 into Postgres dims + Redis names.

Idempotent per feed_version (ON CONFLICT DO NOTHING); old versions are kept
(versioned reference data, never overwritten in place).

Env: GTFS_BUCKET, GTFS_KEY (default gtfs/latest.zip) + PG_*/REDIS_* from ECS.
"""
from __future__ import annotations

import datetime
import logging
import os
import sys

import boto3
import psycopg
import redis as redis_lib

from services.common.config import Config
from services.gtfs_loader.parse import apply_overrides, parse_gtfs, route_display_names

log = logging.getLogger("gtfs_loader")

DDL = """
CREATE TABLE IF NOT EXISTS dim_route (
    feed_version TEXT NOT NULL, route_id TEXT NOT NULL,
    route_short_name TEXT, route_long_name TEXT,
    PRIMARY KEY (feed_version, route_id)
);
CREATE TABLE IF NOT EXISTS dim_trip (
    feed_version TEXT NOT NULL, trip_id TEXT NOT NULL,
    route_id TEXT, service_id TEXT,
    PRIMARY KEY (feed_version, trip_id)
);
CREATE TABLE IF NOT EXISTS dim_stop (
    feed_version TEXT NOT NULL, stop_id TEXT NOT NULL,
    stop_name TEXT, lat DOUBLE PRECISION, lon DOUBLE PRECISION,
    PRIMARY KEY (feed_version, stop_id)
);
"""


def run() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = Config.gtfs_loader()
    bucket = os.environ["GTFS_BUCKET"]
    key = os.environ.get("GTFS_KEY", "gtfs/latest.zip")

    log.info("downloading s3://%s/%s", bucket, key)
    obj = boto3.client("s3").get_object(Bucket=bucket, Key=key)
    data = parse_gtfs(
        obj["Body"].read(),
        fallback_version=datetime.date.today().isoformat(),
    )
    log.info(
        "parsed feed_version=%s: %d routes, %d trips, %d stops",
        data.feed_version, len(data.routes), len(data.trips), len(data.stops),
    )

    conn = psycopg.connect(
        host=cfg.pg_host, port=cfg.pg_port, dbname=cfg.pg_db,
        user=cfg.pg_user, password=cfg.pg_password,
    )
    with conn.cursor() as cur:
        cur.execute(DDL)
        cur.executemany(
            "INSERT INTO dim_route VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
            [(data.feed_version, *r) for r in data.routes],
        )
        cur.executemany(
            "INSERT INTO dim_trip VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
            [(data.feed_version, *t) for t in data.trips],
        )
        cur.executemany(
            "INSERT INTO dim_stop VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            [(data.feed_version, *s) for s in data.stops],
        )
    conn.commit()
    log.info("postgres dims loaded")

    r = redis_lib.Redis(host=cfg.redis_host, port=cfg.redis_port, decode_responses=True)
    names = route_display_names(data)

    s3 = boto3.client("s3")
    overrides_key = os.environ.get("GTFS_OVERRIDES_KEY", "gtfs/overrides.csv")
    try:
        csv_text = s3.get_object(Bucket=bucket, Key=overrides_key)["Body"].read().decode("utf-8-sig")
        names, applied = apply_overrides(names, csv_text)
        log.info("manual overrides applied: %d from s3://%s/%s", applied, bucket, overrides_key)
    except s3.exceptions.NoSuchKey:
        log.info("no overrides file at s3://%s/%s", bucket, overrides_key)
    if names:
        pipe = r.pipeline(transaction=False)
        pipe.delete("gtfs:route_names")
        pipe.hset("gtfs:route_names", mapping=names)
        pipe.set("gtfs:version", data.feed_version)
        pipe.execute()
    log.info("redis route names loaded: %d routes, version=%s", len(names), data.feed_version)
    return 0


if __name__ == "__main__":
    sys.exit(run())
