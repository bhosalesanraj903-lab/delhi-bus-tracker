"""Core data types shared by the poller and both consumers."""
from __future__ import annotations

from dataclasses import dataclass, asdict
from enum import IntFlag
from typing import Any


class QualityFlags(IntFlag):
    NONE = 0
    HAD_DUPLICATE = 1
    GLITCH_REJECTED_PRIOR = 2
    STALE = 4
    NO_TRIP = 8


@dataclass(slots=True)
class VehiclePing:
    vehicle_id: str
    trip_id: str | None
    route_id: str | None
    lat: float
    lon: float
    speed_mps: float | None
    bearing: float | None
    entity_ts: int
    feed_ts: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "VehiclePing":
        return cls(
            vehicle_id=d["vehicle_id"],
            trip_id=d.get("trip_id"),
            route_id=d.get("route_id"),
            lat=d["lat"],
            lon=d["lon"],
            speed_mps=d.get("speed_mps"),
            bearing=d.get("bearing"),
            entity_ts=d["entity_ts"],
            feed_ts=d["feed_ts"],
        )


@dataclass(slots=True)
class CleanedPing:
    """A ping that passed cleaning, ready for a sink."""
    ping: VehiclePing
    staleness_sec: int
    quality_flags: int
