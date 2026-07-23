from services.common.cleaning import CleaningState, is_duplicate_feed

from .fixtures import BASE_TS


def test_first_feed_is_not_duplicate() -> None:
    state = CleaningState()
    assert not is_duplicate_feed(state, BASE_TS)


def test_unchanged_header_ts_skips_batch() -> None:
    state = CleaningState()
    assert not is_duplicate_feed(state, BASE_TS)
    assert is_duplicate_feed(state, BASE_TS)


def test_regressed_header_ts_skips_batch() -> None:
    state = CleaningState()
    assert not is_duplicate_feed(state, BASE_TS)
    assert is_duplicate_feed(state, BASE_TS - 10)


def test_advanced_header_ts_accepted() -> None:
    state = CleaningState()
    assert not is_duplicate_feed(state, BASE_TS)
    assert not is_duplicate_feed(state, BASE_TS + 10)
