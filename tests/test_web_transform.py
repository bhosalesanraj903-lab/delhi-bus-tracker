import json

from services.web.transform import build_response

from .fixtures import BASE_TS


def _blob(entity_ts: int = BASE_TS, **over) -> str:
    doc = {
        "lat": 28.63, "lon": 77.21, "route_id": "r1",
        "entity_ts": entity_ts, "quality_flags": 0,
    }
    doc.update(over)
    return json.dumps(doc)


def test_fresh_feed() -> None:
    resp = build_response({"V1": _blob(BASE_TS - 15)}, feed_ts=BASE_TS - 5, now=BASE_TS)
    assert resp["count"] == 1
    assert resp["feed_age_sec"] == 5
    assert not resp["delayed"]
    assert resp["vehicles"][0]["age_sec"] == 15


def test_delayed_feed_flagged() -> None:
    resp = build_response({}, feed_ts=BASE_TS - 120, now=BASE_TS)
    assert resp["delayed"]
    assert resp["count"] == 0


def test_missing_feed_ts_is_delayed() -> None:
    resp = build_response({"V1": _blob()}, feed_ts=None, now=BASE_TS)
    assert resp["delayed"]
    assert resp["feed_age_sec"] is None


def test_clock_skew_clamped() -> None:
    resp = build_response({"V1": _blob(BASE_TS + 30)}, feed_ts=BASE_TS + 10, now=BASE_TS)
    assert resp["vehicles"][0]["age_sec"] == 0
    assert resp["feed_age_sec"] == 0


def test_corrupt_blob_skipped() -> None:
    resp = build_response({"V1": "not json", "V2": _blob()}, feed_ts=BASE_TS, now=BASE_TS)
    assert resp["count"] == 1
    assert resp["vehicles"][0]["id"] == "V2"
