from services.common.cleaning import CleaningState, RejectCounts, clean_entity
from services.common.models import QualityFlags

from .fixtures import BASE_TS, make_ping


def test_fresh_ping_not_flagged() -> None:
    state, counts = CleaningState(), RejectCounts()
    result = clean_entity(state, make_ping(entity_ts=BASE_TS, feed_ts=BASE_TS + 30), counts)
    assert result is not None
    assert result.staleness_sec == 30
    assert not result.quality_flags & QualityFlags.STALE


def test_stale_ping_flagged_but_accepted() -> None:
    state, counts = CleaningState(), RejectCounts()
    result = clean_entity(state, make_ping(entity_ts=BASE_TS, feed_ts=BASE_TS + 300), counts)
    assert result is not None
    assert result.staleness_sec == 300
    assert result.quality_flags & QualityFlags.STALE
    assert counts.stale_flagged == 1


def test_negative_skew_clamped_to_zero() -> None:
    state, counts = CleaningState(), RejectCounts()
    # Entity timestamp ahead of feed timestamp (clock skew).
    result = clean_entity(state, make_ping(entity_ts=BASE_TS + 60, feed_ts=BASE_TS), counts)
    assert result is not None
    assert result.staleness_sec == 0
    assert not result.quality_flags & QualityFlags.STALE


def test_null_trip_flagged() -> None:
    state, counts = CleaningState(), RejectCounts()
    result = clean_entity(state, make_ping(trip_id=None), counts)
    assert result is not None
    assert result.quality_flags & QualityFlags.NO_TRIP
    assert counts.no_trip == 1
