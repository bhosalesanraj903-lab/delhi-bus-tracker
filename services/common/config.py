"""Environment-driven configuration shared by all services.

Locally, python-dotenv loads .env; on ECS the same variables arrive from
the task definition (plain env) and Secrets Manager (via ECS `secrets`).
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _req(name: str) -> str:
    val = os.environ.get(name)
    if not val:
        raise RuntimeError(f"missing required env var: {name}")
    return val


@dataclass(frozen=True, slots=True)
class Config:
    feed_url: str
    api_key: str
    poll_interval_sec: int
    stream_name: str
    redis_host: str
    redis_port: int
    pg_host: str
    pg_port: int
    pg_db: str
    pg_user: str
    pg_password: str

    @classmethod
    def poller(cls) -> "Config":
        return cls._build(need_feed=True)

    @classmethod
    def live_consumer(cls) -> "Config":
        return cls._build(need_redis=True)

    @classmethod
    def history_consumer(cls) -> "Config":
        return cls._build(need_pg=True)

    @classmethod
    def gtfs_loader(cls) -> "Config":
        return cls._build(need_pg=True, need_redis=True)

    @classmethod
    def _build(
        cls, need_feed: bool = False, need_redis: bool = False, need_pg: bool = False
    ) -> "Config":
        return cls(
            feed_url=_req("OTD_FEED_URL") if need_feed else os.environ.get("OTD_FEED_URL", ""),
            api_key=_req("OTD_API_KEY") if need_feed else os.environ.get("OTD_API_KEY", ""),
            poll_interval_sec=int(os.environ.get("POLL_INTERVAL_SEC", "10")),
            stream_name=_req("KINESIS_STREAM_NAME"),
            redis_host=_req("REDIS_HOST") if need_redis else os.environ.get("REDIS_HOST", ""),
            redis_port=int(os.environ.get("REDIS_PORT", "6379")),
            pg_host=_req("PG_HOST") if need_pg else os.environ.get("PG_HOST", ""),
            pg_port=int(os.environ.get("PG_PORT", "5432")),
            pg_db=os.environ.get("PG_DB", "bustracker"),
            pg_user=os.environ.get("PG_USER", "bustracker"),
            pg_password=_req("PG_PASSWORD") if need_pg else os.environ.get("PG_PASSWORD", ""),
        )
