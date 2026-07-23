"""Decode a GTFS-Realtime VehiclePositions protobuf into VehiclePings."""
from __future__ import annotations

from google.transit import gtfs_realtime_pb2

from services.common.models import VehiclePing


def decode_feed(raw: bytes) -> tuple[int, list[VehiclePing]]:
    msg = gtfs_realtime_pb2.FeedMessage()
    msg.ParseFromString(raw)
    feed_ts = int(msg.header.timestamp)

    pings: list[VehiclePing] = []
    for ent in msg.entity:
        if not ent.HasField("vehicle"):
            continue
        v = ent.vehicle
        if not v.HasField("position") or not v.vehicle.id:
            continue
        pings.append(
            VehiclePing(
                vehicle_id=v.vehicle.id,
                trip_id=v.trip.trip_id or None,
                route_id=v.trip.route_id or None,
                lat=v.position.latitude,
                lon=v.position.longitude,
                speed_mps=v.position.speed if v.position.HasField("speed") else None,
                bearing=v.position.bearing if v.position.HasField("bearing") else None,
                entity_ts=int(v.timestamp) if v.HasField("timestamp") else feed_ts,
                feed_ts=feed_ts,
            )
        )
    return feed_ts, pings
