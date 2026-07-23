from services.common.cleaning import CleaningState, RejectCounts, clean_entity, haversine_m
from services.common.models import QualityFlags

from .fixtures import BASE_LAT, BASE_LON, BASE_TS, make_ping


def test_haversine_known_distance() -> None:
    # Connaught Place to India Gate is roughly 2.2 km.
    d = haversine_m(28.6315, 77.2167, 28.6129, 77.2295)
    assert 2000 < d < 2600


def test_teleport_rejected() -> None:
    state, counts = CleaningState(), RejectCounts()
    clean_entity(state, make_ping(entity_ts=BASE_TS), counts)
    # ~11 km north in 10 seconds => ~4000 km/h
    teleport = make_ping(entity_ts=BASE_TS + 10, lat=BASE_LAT + 0.1)
    assert clean_entity(state, teleport, counts) is None
    assert counts.gps_glitch == 1


def test_normal_movement_accepted() -> None:
    state, counts = CleaningState(), RejectCounts()
    clean_entity(state, make_ping(entity_ts=BASE_TS), counts)
    # ~110 m in 10 seconds => ~40 km/h
    moved = make_ping(entity_ts=BASE_TS + 10, lat=BASE_LAT + 0.001)
    assert clean_entity(state, moved, counts) is not None


def test_glitch_does_not_advance_last_position() -> None:
    state, counts = CleaningState(), RejectCounts()
    clean_entity(state, make_ping(entity_ts=BASE_TS), counts)
    clean_entity(state, make_ping(entity_ts=BASE_TS + 10, lat=BASE_LAT + 0.1), counts)
    # Same spot as the original point, plausible speed from there: accepted,
    # and flagged because a glitch was rejected since the last accept.
    back = make_ping(entity_ts=BASE_TS + 20, lat=BASE_LAT + 0.0005)
    result = clean_entity(state, back, counts)
    assert result is not None
    assert result.quality_flags & QualityFlags.GLITCH_REJECTED_PRIOR


def test_first_ping_never_glitch_checked() -> None:
    state, counts = CleaningState(), RejectCounts()
    assert clean_entity(state, make_ping(lat=0.0, lon=0.0), counts) is not None
