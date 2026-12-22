"""Read official feeds plainly, sharing no code with the product's reader."""

import csv
import io
import sys
import zipfile
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, timedelta
from functools import cache
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1] / "tests"))

from reference.search import Call, Network, Stop, Trip  # noqa: E402


def raw_rows(folder: Path, name: str) -> list[dict[str, str]]:
    with zipfile.ZipFile(folder / "feed.zip") as archive:
        if name not in archive.namelist():
            return []
        text = archive.read(name).decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text, newline="")))


def raw_active_trips(folder: Path, day: date) -> set[str]:
    stamp = day.strftime("%Y%m%d")
    active = {
        row["service_id"]
        for row in raw_rows(folder, "calendar.txt")
        if row["start_date"] <= stamp <= row["end_date"]
        and row[day.strftime("%A").lower()] == "1"
    }
    for row in raw_rows(folder, "calendar_dates.txt"):
        if row["date"] == stamp and row["exception_type"] == "1":
            active.add(row["service_id"])
        elif row["date"] == stamp:
            active.discard(row["service_id"])
    trips = raw_rows(folder, "trips.txt")
    return {row["trip_id"] for row in trips if row["service_id"] in active}


def _seconds(value: str) -> int:
    hours, minutes, seconds = value.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds)


@cache
def _raw_calls(folder: Path, prefix: str) -> dict[str, tuple[Call, ...]]:
    found: defaultdict[str, list[tuple[int, Call]]] = defaultdict(list)
    for row in raw_rows(folder, "stop_times.txt"):
        call = Call(
            prefix + row["stop_id"],
            _seconds(row["arrival_time"]),
            _seconds(row["departure_time"]),
            row.get("pickup_type", "") in ("", "0"),
            row.get("drop_off_type", "") in ("", "0"),
        )
        found[row["trip_id"]].append((int(row["stop_sequence"]), call))
    return {
        trip_id: tuple(call for _, call in sorted(calls, key=lambda item: item[0]))
        for trip_id, calls in found.items()
    }


def raw_labels(folder: Path) -> tuple[dict[str, str], dict[tuple[str, str, int], str]]:
    """Route names by trip, and signs by trip, boarding stop and time."""
    routes = {
        row["route_id"]: row.get("route_short_name") or row.get("route_long_name", "")
        for row in raw_rows(folder, "routes.txt")
    }
    names, signs = {}, {}
    for row in raw_rows(folder, "trips.txt"):
        names[row["trip_id"]] = routes[row["route_id"]].strip()
        signs[row["trip_id"]] = row.get("trip_headsign", "").strip()
    return names, {
        (row["trip_id"], row["stop_id"], _seconds(row["departure_time"])): row.get(
            "stop_headsign", ""
        ).strip()
        or signs[row["trip_id"]]
        for row in raw_rows(folder, "stop_times.txt")
    }


def raw_platforms(folder: Path) -> dict[str, tuple[str, str]]:
    """Name and platform code of every stop."""
    return {
        row["stop_id"]: (row["stop_name"].strip(), row.get("platform_code", "").strip())
        for row in raw_rows(folder, "stops.txt")
    }


def raw_network(folders: Iterable[Path], day: date, subways: set[str]) -> Network:
    """Every feed around one date; service day n is `day` plus n days."""
    stops: list[Stop] = []
    trips: list[Trip] = []
    for folder in folders:
        prefix = f"{folder.name}:"
        rules = raw_rows(folder, "transfers.txt")
        if any(row["transfer_type"] in ("2", "3") for row in rules):
            raise ValueError(f"{folder.name} has transfer rules this check ignores")
        stops += [
            Stop(
                prefix + row["stop_id"],
                float(row["stop_lat"]),
                float(row["stop_lon"]),
                (row.get("parent_station") or None) if folder.name in subways else None,
            )
            for row in raw_rows(folder, "stops.txt")
            if row.get("location_type", "") in ("", "0")
        ]
        active = {
            offset: raw_active_trips(folder, day + timedelta(days=offset))
            for offset in (-1, 0, 1)
        }
        for trip_id, calls in _raw_calls(folder, prefix).items():
            days = frozenset(n for n, running in active.items() if trip_id in running)
            if days:
                trips.append(Trip(prefix + trip_id, days, calls))
    return Network(tuple(stops), tuple(trips))
