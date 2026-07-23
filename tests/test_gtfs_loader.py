import io
import zipfile

from services.gtfs_loader.parse import parse_gtfs, route_display_names


def make_zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


FULL = {
    "feed_info.txt": "feed_publisher_name,feed_version\nOTD,v2026-07\n",
    "routes.txt": (
        "route_id,route_short_name,route_long_name\n"
        "1456,534UP,Mehrauli Terminal to Anand Vihar ISBT\n"
        "22,,Ring Road Service\n"
        "9,9,9\n"
    ),
    "trips.txt": "trip_id,route_id,service_id\nt1,1456,WK\nt2,22,WK\n",
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\ns1,Kashmere Gate,28.667,77.228\ns2,BadLat,notanum,77.1\n",
}


def test_parse_full_feed() -> None:
    data = parse_gtfs(make_zip(FULL), fallback_version="fb")
    assert data.feed_version == "v2026-07"
    assert len(data.routes) == 3
    assert data.routes[0] == ("1456", "534UP", "Mehrauli Terminal to Anand Vihar ISBT")
    assert data.trips == [("t1", "1456", "WK"), ("t2", "22", "WK")]
    assert data.stops[0] == ("s1", "Kashmere Gate", 28.667, 77.228)
    assert data.stops[1][2] is None  # unparseable lat -> None, row kept


def test_fallback_version_without_feed_info() -> None:
    files = {k: v for k, v in FULL.items() if k != "feed_info.txt"}
    data = parse_gtfs(make_zip(files), fallback_version="2026-07-23")
    assert data.feed_version == "2026-07-23"


def test_missing_optional_files() -> None:
    data = parse_gtfs(make_zip({"routes.txt": FULL["routes.txt"]}), fallback_version="fb")
    assert len(data.routes) == 3
    assert data.trips == []
    assert data.stops == []


def test_route_display_names() -> None:
    data = parse_gtfs(make_zip(FULL), fallback_version="fb")
    names = route_display_names(data)
    assert names["1456"] == "534UP - Mehrauli Terminal to Anand Vihar ISBT"
    assert names["22"] == "Ring Road Service"   # no short name
    assert names["9"] == "9"                    # short == long, no duplication
