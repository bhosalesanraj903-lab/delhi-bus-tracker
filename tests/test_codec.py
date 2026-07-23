from services.common.codec import CHUNK_POSITIONS, pack, unpack

from .fixtures import BASE_TS, make_ping


def test_roundtrip() -> None:
    pings = [make_ping(vehicle_id=f"V{i}", entity_ts=BASE_TS + i) for i in range(50)]
    records = pack(BASE_TS, pings)
    assert len(records) == 1
    feed_ts, out = unpack(records[0])
    assert feed_ts == BASE_TS
    assert out == pings


def test_chunking_at_fleet_scale() -> None:
    pings = [make_ping(vehicle_id=f"V{i}") for i in range(3500)]
    records = pack(BASE_TS, pings)
    assert len(records) == -(-3500 // CHUNK_POSITIONS)  # ceil
    total = sum(len(unpack(r)[1]) for r in records)
    assert total == 3500
    # Every record must stay far below the 1MB Kinesis limit.
    assert all(len(r) < 900_000 for r in records)


def test_none_fields_survive_roundtrip() -> None:
    p = make_ping(trip_id=None, route_id=None, speed_mps=None, bearing=None)
    _, out = unpack(pack(BASE_TS, [p])[0])
    assert out[0].trip_id is None
    assert out[0].speed_mps is None
