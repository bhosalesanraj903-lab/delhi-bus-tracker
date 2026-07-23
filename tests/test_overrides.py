from services.gtfs_loader.parse import apply_overrides


def test_override_replaces_and_adds() -> None:
    names = {"1456": "534UP - Mehrauli to Anand Vihar"}
    csv_text = "route_id,name\n1456,Route 534 UP\n3068,Nehru Place - Badarpur\n"
    names, applied = apply_overrides(names, csv_text)
    assert applied == 2
    assert names["1456"] == "Route 534 UP"
    assert names["3068"] == "Nehru Place - Badarpur"


def test_blank_names_ignored() -> None:
    names, applied = apply_overrides({}, "route_id,name\n3068,\n3415,  \n1812,Real Name\n")
    assert applied == 1
    assert names == {"1812": "Real Name"}


def test_extra_columns_tolerated() -> None:
    names, applied = apply_overrides({}, "route_id,bus_count,name\n42,17,The Answer\n")
    assert applied == 1
    assert names["42"] == "The Answer"
