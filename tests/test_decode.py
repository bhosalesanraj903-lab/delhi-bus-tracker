from services.poller.decode import decode_feed

from .fixtures import BASE_TS, make_feed, make_ping


def test_decode_roundtrip() -> None:
    pings = [make_ping(vehicle_id=f"V{i}", entity_ts=BASE_TS + i) for i in range(5)]
    feed_ts, out = decode_feed(make_feed(BASE_TS, pings))
    assert feed_ts == BASE_TS
    assert len(out) == 5
    assert out[0].vehicle_id == "V0"
    assert abs(out[0].lat - pings[0].lat) < 1e-4


def test_decode_null_trip_and_speed() -> None:
    p = make_ping(trip_id=None, route_id=None, speed_mps=None, bearing=None)
    _, out = decode_feed(make_feed(BASE_TS, [p]))
    assert out[0].trip_id is None
    assert out[0].route_id is None
    assert out[0].speed_mps is None
    assert out[0].bearing is None


def test_decode_skips_entity_without_position() -> None:
    from google.transit import gtfs_realtime_pb2

    msg = gtfs_realtime_pb2.FeedMessage()
    msg.header.gtfs_realtime_version = "2.0"
    msg.header.timestamp = BASE_TS
    ent = msg.entity.add()
    ent.id = "0"
    ent.vehicle.vehicle.id = "V0"  # has vehicle id but no position
    _, out = decode_feed(msg.SerializeToString())
    assert out == []
