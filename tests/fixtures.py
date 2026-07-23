"""Builders for crafted test data: VehiclePing objects and real protobuf
FeedMessages (the latter exercise the poller's decode path)."""
from __future__ import annotations

from google.transit import gtfs_realtime_pb2

from services.common.models import VehiclePing

# Connaught Place, Delhi — a plausible anchor point.
BASE_LAT, BASE_LON = 28.6315, 77.2167
BASE_TS = 1_753_200_000


def make_ping(
    vehicle_id: str = "DL1PC1234",
    entity_ts: int = BASE_TS,
    feed_ts: int | None = None,
    lat: float = BASE_LAT,
    lon: float = BASE_LON,
    trip_id: str | None = "trip_1",
    route_id: str | None = "route_1",
    speed_mps: float | None = 8.0,
    bearing: float | None = 90.0,
) -> VehiclePing:
    return VehiclePing(
        vehicle_id=vehicle_id,
        trip_id=trip_id,
        route_id=route_id,
        lat=lat,
        lon=lon,
        speed_mps=speed_mps,
        bearing=bearing,
        entity_ts=entity_ts,
        feed_ts=feed_ts if feed_ts is not None else entity_ts,
    )


def make_feed(feed_ts: int, pings: list[VehiclePing]) -> bytes:
    """Serialize pings into a real GTFS-RT FeedMessage protobuf."""
    msg = gtfs_realtime_pb2.FeedMessage()
    msg.header.gtfs_realtime_version = "2.0"
    msg.header.timestamp = feed_ts
    for i, p in enumerate(pings):
        ent = msg.entity.add()
        ent.id = str(i)
        v = ent.vehicle
        v.vehicle.id = p.vehicle_id
        if p.trip_id is not None:
            v.trip.trip_id = p.trip_id
        if p.route_id is not None:
            v.trip.route_id = p.route_id
        v.position.latitude = p.lat
        v.position.longitude = p.lon
        if p.speed_mps is not None:
            v.position.speed = p.speed_mps
        if p.bearing is not None:
            v.position.bearing = p.bearing
        v.timestamp = p.entity_ts
    return msg.SerializeToString()
