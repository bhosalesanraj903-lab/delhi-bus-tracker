"""The four mandatory cleaning rules from CLAUDE.md.

Pure logic, no I/O. Both consumers run this independently with their own
CleaningState; results are deterministic so both reach identical verdicts.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .models import CleanedPing, QualityFlags, VehiclePing

MAX_SPEED_KMH = 100.0
STALE_THRESHOLD_SEC = 120


@dataclass(slots=True)
class _VehicleState:
    last_entity_ts: int
    last_lat: float
    last_lon: float
    saw_duplicate: bool = False
    saw_glitch: bool = False


@dataclass(slots=True)
class CleaningState:
    last_feed_ts: int | None = None
    vehicles: dict[str, _VehicleState] = field(default_factory=dict)


@dataclass(slots=True)
class RejectCounts:
    duplicate_feed: int = 0
    duplicate_entity: int = 0
    gps_glitch: int = 0
    accepted: int = 0
    stale_flagged: int = 0
    no_trip: int = 0


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def is_duplicate_feed(state: CleaningState, feed_ts: int) -> bool:
    """Rule 1: skip the entire batch if the feed header timestamp is unchanged."""
    if state.last_feed_ts is not None and feed_ts <= state.last_feed_ts:
        return True
    state.last_feed_ts = feed_ts
    return False


def clean_entity(
    state: CleaningState, ping: VehiclePing, counts: RejectCounts
) -> CleanedPing | None:
    """Rules 2-4 for a single vehicle entity. Returns None if rejected."""
    vs = state.vehicles.get(ping.vehicle_id)

    # Rule 2: accept only if entity timestamp advanced past the last accepted one.
    if vs is not None and ping.entity_ts <= vs.last_entity_ts:
        vs.saw_duplicate = True
        counts.duplicate_entity += 1
        return None

    # Rule 3: reject positions implying > 100 km/h since the last accepted point.
    if vs is not None:
        dt = ping.entity_ts - vs.last_entity_ts
        if dt > 0:
            dist_m = haversine_m(vs.last_lat, vs.last_lon, ping.lat, ping.lon)
            speed_kmh = (dist_m / dt) * 3.6
            if speed_kmh > MAX_SPEED_KMH:
                vs.saw_glitch = True
                counts.gps_glitch += 1
                return None

    # Rule 4: staleness. Negative skew (entity ahead of feed) clamps to 0.
    staleness = max(0, ping.feed_ts - ping.entity_ts)

    flags = QualityFlags.NONE
    if vs is not None and vs.saw_duplicate:
        flags |= QualityFlags.HAD_DUPLICATE
    if vs is not None and vs.saw_glitch:
        flags |= QualityFlags.GLITCH_REJECTED_PRIOR
    if staleness > STALE_THRESHOLD_SEC:
        flags |= QualityFlags.STALE
        counts.stale_flagged += 1
    if ping.trip_id is None:
        flags |= QualityFlags.NO_TRIP
        counts.no_trip += 1

    state.vehicles[ping.vehicle_id] = _VehicleState(
        last_entity_ts=ping.entity_ts, last_lat=ping.lat, last_lon=ping.lon
    )
    counts.accepted += 1
    return CleanedPing(ping=ping, staleness_sec=staleness, quality_flags=int(flags))
