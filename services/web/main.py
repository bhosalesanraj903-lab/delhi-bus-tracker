"""Web map service: reads ONLY Redis (live store), never Kinesis or Postgres.

Run: uvicorn services.web.main:app --host 0.0.0.0 --port 8080
"""
from __future__ import annotations

import time
from pathlib import Path

import redis as redis_lib
from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse

from services.common.config import Config
from services.web.transform import build_response

STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(title="Delhi Bus Tracker")
app.add_middleware(GZipMiddleware, minimum_size=1024)

_cfg = Config.live_consumer()  # same needs: redis + stream name unused
_redis = redis_lib.Redis(
    host=_cfg.redis_host, port=_cfg.redis_port, decode_responses=True,
    socket_timeout=5, socket_connect_timeout=5,
)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/vehicles")
def vehicles() -> JSONResponse:
    try:
        raw = _redis.hgetall("live:vehicles")
        feed_ts_raw = _redis.get("live:feed_ts")
    except redis_lib.RedisError:
        return JSONResponse(
            {"feed_ts": None, "feed_age_sec": None, "delayed": True,
             "count": 0, "vehicles": [], "error": "live store unavailable"},
            status_code=503,
        )
    feed_ts = int(feed_ts_raw) if feed_ts_raw else None
    return JSONResponse(build_response(raw, feed_ts, now=int(time.time())))


@app.get("/api/routes")
def routes() -> JSONResponse:
    try:
        names = _redis.hgetall("gtfs:route_names")
        version = _redis.get("gtfs:version")
    except redis_lib.RedisError:
        return JSONResponse({"version": None, "routes": {}}, status_code=503)
    return JSONResponse({"version": version, "routes": names})


@app.get("/healthz")
def healthz() -> dict[str, bool]:
    return {"ok": True}
