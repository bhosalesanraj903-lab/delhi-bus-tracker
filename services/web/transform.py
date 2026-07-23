"""Pure transforms: Redis hash contents → /api/vehicles response."""
from __future__ import annotations

import json
from typing import Any

from services.web.bunching import find_bunching

FEED_DELAYED_AFTER_SEC = 60


def build_response(
    raw_vehicles: dict[str, str], feed_ts: int | None, now: int
) -> dict[str, Any]:
    vehicles: list[dict[str, Any]] = []
    for vid, blob in raw_vehicles.items():
        try:
            doc = json.loads(blob)
        except json.JSONDecodeError:
            continue
        vehicles.append(
            {
                "id": vid,
                "lat": doc["lat"],
                "lon": doc["lon"],
                "route_id": doc.get("route_id"),
                "age_sec": max(0, now - int(doc["entity_ts"])),
                "flags": doc.get("quality_flags", 0),
            }
        )

    feed_age_sec = max(0, now - feed_ts) if feed_ts else None
    return {
        "feed_ts": feed_ts,
        "feed_age_sec": feed_age_sec,
        "delayed": feed_age_sec is None or feed_age_sec > FEED_DELAYED_AFTER_SEC,
        "count": len(vehicles),
        "vehicles": vehicles,
        "bunching": find_bunching(vehicles),
    }
