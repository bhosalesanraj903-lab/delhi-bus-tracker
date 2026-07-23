"""Bus-bunching detection: same route, both fresh, < 500m apart. Pure logic."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from services.common.cleaning import haversine_m

MAX_DIST_M = 500.0
MAX_AGE_SEC = 120


def find_bunching(
    vehicles: list[dict[str, Any]],
    max_dist_m: float = MAX_DIST_M,
    max_age_sec: int = MAX_AGE_SEC,
) -> list[dict[str, Any]]:
    """vehicles: entries from build_response (id, lat, lon, route_id, age_sec).

    Returns pairs sorted by distance. Stale positions are excluded — an old
    coordinate sitting near a live bus would fabricate bunching.
    """
    by_route: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for v in vehicles:
        if v.get("route_id") and v.get("age_sec", 0) <= max_age_sec:
            by_route[v["route_id"]].append(v)

    pairs: list[dict[str, Any]] = []
    for route_id, buses in by_route.items():
        for i in range(len(buses)):
            for j in range(i + 1, len(buses)):
                a, b = buses[i], buses[j]
                dist = haversine_m(a["lat"], a["lon"], b["lat"], b["lon"])
                if dist < max_dist_m:
                    pairs.append(
                        {
                            "route_id": route_id,
                            "a": a["id"],
                            "b": b["id"],
                            "dist_m": round(dist),
                        }
                    )
    pairs.sort(key=lambda p: p["dist_m"])
    return pairs
