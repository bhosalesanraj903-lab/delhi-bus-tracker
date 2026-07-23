"""End-to-end logic test: decode → pack → unpack → clean, no AWS involved.

Simulates what actually happens across poller and a consumer for two
consecutive polls with realistic dirt: a stuck vehicle (duplicate entity),
a teleporting vehicle (glitch), and a stale vehicle.
"""
from services.common.cleaning import CleaningState, RejectCounts, clean_entity
from services.common.codec import pack, unpack
from services.poller.decode import decode_feed

from .fixtures import BASE_LAT, BASE_TS, make_feed, make_ping


def _consume(records: list[bytes], state: CleaningState, counts: RejectCounts) -> int:
    accepted = 0
    for rec in records:
        _, pings = unpack(rec)
        for ping in pings:
            if clean_entity(state, ping, counts) is not None:
                accepted += 1
    return accepted


def test_two_polls_with_dirt() -> None:
    state, counts = CleaningState(), RejectCounts()

    # Poll 1: three vehicles, all fresh.
    poll1 = [
        make_ping(vehicle_id="STUCK", entity_ts=BASE_TS),
        make_ping(vehicle_id="JUMPER", entity_ts=BASE_TS),
        make_ping(vehicle_id="STALE", entity_ts=BASE_TS - 300, feed_ts=BASE_TS),
    ]
    feed_ts, decoded = decode_feed(make_feed(BASE_TS, poll1))
    assert _consume(pack(feed_ts, decoded), state, counts) == 3
    assert counts.stale_flagged == 1

    # Poll 2: STUCK repeats its timestamp, JUMPER teleports 11km, STALE moves on.
    poll2 = [
        make_ping(vehicle_id="STUCK", entity_ts=BASE_TS),
        make_ping(vehicle_id="JUMPER", entity_ts=BASE_TS + 10, lat=BASE_LAT + 0.1),
        make_ping(vehicle_id="STALE", entity_ts=BASE_TS - 290, feed_ts=BASE_TS + 10),
    ]
    feed_ts2, decoded2 = decode_feed(make_feed(BASE_TS + 10, poll2))
    assert _consume(pack(feed_ts2, decoded2), state, counts) == 1  # only STALE
    assert counts.duplicate_entity == 1
    assert counts.gps_glitch == 1
