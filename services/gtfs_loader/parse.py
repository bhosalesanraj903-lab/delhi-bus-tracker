"""Parse a static GTFS zip into typed dim rows. Pure logic, no I/O beyond the zip."""
from __future__ import annotations

import csv
import io
import zipfile
from dataclasses import dataclass


@dataclass(slots=True)
class GtfsData:
    feed_version: str
    routes: list[tuple[str, str | None, str | None]]        # route_id, short, long
    trips: list[tuple[str, str | None, str | None]]         # trip_id, route_id, service_id
    stops: list[tuple[str, str | None, float | None, float | None]]  # stop_id, name, lat, lon


def _rows(zf: zipfile.ZipFile, name: str) -> list[dict[str, str]]:
    try:
        raw = zf.read(name)
    except KeyError:
        return []
    text = raw.decode("utf-8-sig", errors="replace")
    return list(csv.DictReader(io.StringIO(text)))


def _f(row: dict[str, str], key: str) -> str | None:
    val = (row.get(key) or "").strip()
    return val or None


def parse_gtfs(zip_bytes: bytes, fallback_version: str) -> GtfsData:
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        feed_info = _rows(zf, "feed_info.txt")
        feed_version = (
            _f(feed_info[0], "feed_version") if feed_info else None
        ) or fallback_version

        routes = [
            (r["route_id"].strip(), _f(r, "route_short_name"), _f(r, "route_long_name"))
            for r in _rows(zf, "routes.txt")
            if _f(r, "route_id")
        ]
        trips = [
            (t["trip_id"].strip(), _f(t, "route_id"), _f(t, "service_id"))
            for t in _rows(zf, "trips.txt")
            if _f(t, "trip_id")
        ]
        stops = []
        for s in _rows(zf, "stops.txt"):
            if not _f(s, "stop_id"):
                continue
            try:
                lat = float(s["stop_lat"]) if _f(s, "stop_lat") else None
                lon = float(s["stop_lon"]) if _f(s, "stop_lon") else None
            except ValueError:
                lat = lon = None
            stops.append((s["stop_id"].strip(), _f(s, "stop_name"), lat, lon))

    return GtfsData(feed_version=feed_version, routes=routes, trips=trips, stops=stops)


def apply_overrides(names: dict[str, str], csv_text: str) -> tuple[dict[str, str], int]:
    """Merge manual route-name overrides (columns: route_id,name) over the
    static-derived names. Blank names are ignored, so a worklist template
    with unfilled rows is harmless. Returns (names, applied_count)."""
    applied = 0
    for row in csv.DictReader(io.StringIO(csv_text)):
        rid = (row.get("route_id") or "").strip()
        name = (row.get("name") or "").strip()
        if rid and name:
            names[rid] = name
            applied += 1
    return names, applied


def route_display_names(data: GtfsData) -> dict[str, str]:
    """route_id → best human-readable name for the live map."""
    names: dict[str, str] = {}
    for route_id, short, long_ in data.routes:
        if short and long_ and short != long_:
            names[route_id] = f"{short} - {long_}"
        else:
            names[route_id] = long_ or short or route_id
    return names
