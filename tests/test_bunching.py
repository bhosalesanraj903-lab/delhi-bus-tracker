from services.web.bunching import find_bunching

BASE_LAT, BASE_LON = 28.6315, 77.2167


def veh(id: str, route: str | None = "r1", dlat: float = 0.0, age: int = 10) -> dict:
    return {"id": id, "route_id": route, "lat": BASE_LAT + dlat, "lon": BASE_LON, "age_sec": age}


def test_close_pair_same_route_detected() -> None:
    # ~220m apart
    pairs = find_bunching([veh("A"), veh("B", dlat=0.002)])
    assert len(pairs) == 1
    assert pairs[0]["a"] == "A" and pairs[0]["b"] == "B"
    assert 180 < pairs[0]["dist_m"] < 260


def test_different_routes_never_pair() -> None:
    assert find_bunching([veh("A", route="r1"), veh("B", route="r2", dlat=0.0001)]) == []


def test_far_apart_same_route_not_paired() -> None:
    # ~1.1km apart
    assert find_bunching([veh("A"), veh("B", dlat=0.01)]) == []


def test_stale_bus_excluded() -> None:
    assert find_bunching([veh("A"), veh("B", dlat=0.001, age=300)]) == []


def test_null_route_ignored() -> None:
    assert find_bunching([veh("A", route=None), veh("B", route=None)]) == []


def test_three_bus_cluster_gives_three_pairs() -> None:
    pairs = find_bunching([veh("A"), veh("B", dlat=0.001), veh("C", dlat=0.002)])
    assert len(pairs) == 3
    assert pairs[0]["dist_m"] <= pairs[1]["dist_m"] <= pairs[2]["dist_m"]
