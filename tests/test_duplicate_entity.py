from services.common.cleaning import CleaningState, RejectCounts, clean_entity
from services.common.models import QualityFlags

from .fixtures import BASE_TS, make_ping


def test_first_ping_for_vehicle_accepted() -> None:
    state, counts = CleaningState(), RejectCounts()
    assert clean_entity(state, make_ping(), counts) is not None
    assert counts.accepted == 1


def test_same_entity_ts_rejected() -> None:
    state, counts = CleaningState(), RejectCounts()
    clean_entity(state, make_ping(entity_ts=BASE_TS), counts)
    assert clean_entity(state, make_ping(entity_ts=BASE_TS), counts) is None
    assert counts.duplicate_entity == 1


def test_older_entity_ts_rejected() -> None:
    state, counts = CleaningState(), RejectCounts()
    clean_entity(state, make_ping(entity_ts=BASE_TS), counts)
    assert clean_entity(state, make_ping(entity_ts=BASE_TS - 5), counts) is None
    assert counts.duplicate_entity == 1


def test_next_accepted_ping_carries_had_duplicate_flag() -> None:
    state, counts = CleaningState(), RejectCounts()
    clean_entity(state, make_ping(entity_ts=BASE_TS), counts)
    clean_entity(state, make_ping(entity_ts=BASE_TS), counts)  # rejected dup
    result = clean_entity(state, make_ping(entity_ts=BASE_TS + 10, lat=28.6316), counts)
    assert result is not None
    assert result.quality_flags & QualityFlags.HAD_DUPLICATE


def test_vehicles_deduped_independently() -> None:
    state, counts = CleaningState(), RejectCounts()
    clean_entity(state, make_ping(vehicle_id="A", entity_ts=BASE_TS), counts)
    assert clean_entity(state, make_ping(vehicle_id="B", entity_ts=BASE_TS), counts) is not None
