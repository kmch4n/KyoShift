"""Read a GTFS archive, rejecting anything that could mislead a traveller.

Archives are untrusted: only the named members are read, within size limits,
and nothing is extracted to disk.
"""

import csv
import io
import re
import zipfile
import zlib
from collections import defaultdict
from collections.abc import Callable, Iterator, Set
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from kyoshift.domain.timetable import Call, Feed, Route, Service, Stop, Trip

MAX_MEMBERS = 64
MAX_MEMBER_BYTES = 200_000_000
MAX_TOTAL_BYTES = 400_000_000
LATITUDES = (34.0, 36.0)
LONGITUDES = (135.0, 137.0)
WEEKDAYS = (
    *("monday", "tuesday", "wednesday", "thursday"),
    *("friday", "saturday", "sunday"),
)
MAX_CHANGE_SECONDS = 86_400
# Python only bounds the output of these two while a member is being read.
METHODS = {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
TIME = re.compile(r"(\d{1,2}):([0-5]\d):([0-5]\d)", re.ASCII)

type Pair = tuple[str, str]


class FeedError(Exception):
    """A defect in a feed, located well enough to report to its publisher."""

    def __init__(self, file: str, reason: str, row: int | None = None) -> None:
        self.file = file
        self.reason = reason
        self.row = row
        where = file if row is None else f"{file} line {row}"
        super().__init__(f"{where}: {reason}")


@dataclass(slots=True)
class _Row:
    file: str
    line: int
    values: dict[str, str]

    def fail(self, reason: str) -> FeedError:
        return FeedError(self.file, reason, self.line)

    def get(self, column: str) -> str:
        return self.values.get(column, "")

    def need(self, column: str) -> str:
        if not (value := self.get(column)):
            raise self.fail(f"{column} is blank")
        return value

    def parse[T](self, column: str, convert: Callable[[str], T]) -> T:
        value = self.need(column)
        try:
            return convert(value)
        except ValueError:
            raise self.fail(f"{column} is invalid: {value[:40]!r}") from None

    def choice(self, column: str, allowed: str, default: str | None = None) -> str:
        value = self.get(column) or default or self.need(column)
        if len(value) != 1 or value not in allowed:
            raise self.fail(f"{column} is invalid: {value[:40]!r}")
        return value


class _Archive:
    def __init__(self, archive: zipfile.ZipFile) -> None:
        self._archive = archive
        members = archive.infolist()
        names = [member.filename for member in members]
        if len(members) > MAX_MEMBERS:
            raise FeedError("archive", "too many members")
        if len(set(names)) != len(names):
            raise FeedError("archive", "duplicate member names")
        if sum(member.file_size for member in members) > MAX_TOTAL_BYTES or any(
            member.file_size > MAX_MEMBER_BYTES for member in members
        ):
            raise FeedError("archive", "uncompressed size is over the limit")
        if any(member.compress_type not in METHODS for member in members):
            raise FeedError("archive", "unsupported compression method")
        self._names = frozenset(names)

    def __contains__(self, name: str) -> bool:
        return name in self._names

    def rows(self, name: str, *required: str) -> Iterator[_Row]:
        if name not in self:
            raise FeedError(name, "file is missing")
        try:
            with (
                self._archive.open(name) as raw,
                io.TextIOWrapper(raw, "utf-8-sig", newline="") as text,
            ):
                reader = csv.reader(text, strict=True)
                header = [column.strip() for column in next(reader, [])]
                if len(set(header)) != len(header):
                    raise FeedError(name, "duplicate columns")
                for column in required:
                    if column not in header:
                        raise FeedError(name, f"column {column} is missing")
                for cells in reader:
                    if not cells:
                        continue
                    if len(cells) != len(header):
                        raise FeedError(name, "wrong number of values", reader.line_num)
                    values = zip(header, map(str.strip, cells), strict=True)
                    yield _Row(name, reader.line_num, dict(values))
        except (
            *(UnicodeDecodeError, csv.Error, zipfile.BadZipFile, zlib.error),
            *(EOFError, OSError, RuntimeError, NotImplementedError),
        ) as error:
            raise FeedError(name, f"unreadable ({type(error).__name__})") from None


def read_feed(path: Path, feed_id: str) -> Feed:
    """Read and validate a whole feed, or raise FeedError."""
    try:
        with zipfile.ZipFile(path) as opened:
            return _read(_Archive(opened), feed_id)
    except (
        *(OSError, zipfile.BadZipFile),
        *(NotImplementedError, UnicodeDecodeError),
    ) as error:
        raise FeedError("archive", f"unreadable ({type(error).__name__})") from None


def _read(archive: _Archive, feed_id: str) -> Feed:
    version, valid_from, valid_to = _feed_info(archive)
    if "frequencies.txt" in archive and any(archive.rows("frequencies.txt")):
        raise FeedError("frequencies.txt", "frequency-based trips are not supported")
    stops = _stops(archive)
    routes = _routes(archive)
    services = _services(archive)
    trips, untimed = _trips(archive, routes, services, stops)
    minimum, forbidden = _changes(archive, stops)
    return Feed(
        id=feed_id,
        version=version,
        valid_from=valid_from,
        valid_to=valid_to,
        stops=stops,
        routes=routes,
        trips=trips,
        services=services,
        minimum_changes=minimum,
        forbidden_changes=forbidden,
        untimed_calls=untimed,
    )


@lru_cache(10_000)  # A feed repeats the same few values in most rows.
def _integer(value: str) -> int:
    """Stricter than int(), which accepts underscores and other digits."""
    if not re.fullmatch(r"\d{1,9}", value, re.ASCII):
        raise ValueError
    return int(value)


def _decimal(value: str) -> float:
    if not re.fullmatch(r"-?\d{1,3}(\.\d{1,20})?", value, re.ASCII):
        raise ValueError
    return float(value)


def _date(value: str) -> date:
    if not re.fullmatch(r"\d{8}", value, re.ASCII):
        raise ValueError
    return date(int(value[:4]), int(value[4:6]), int(value[6:]))


def _add[T](target: dict[str, T], row: _Row, column: str, key: str, value: T) -> None:
    if key in target:
        raise row.fail(f"{column} is duplicated: {key!r}")
    target[key] = value


def _feed_info(archive: _Archive) -> tuple[str | None, date, date]:
    name = "feed_info.txt"
    rows = list(archive.rows(name, "feed_start_date", "feed_end_date"))
    if len(rows) != 1:
        raise FeedError(name, "exactly one row is required")
    row = rows[0]
    start, end = row.parse("feed_start_date", _date), row.parse("feed_end_date", _date)
    if start > end:
        raise row.fail("validity ends before it starts")
    return row.get("feed_version") or None, start, end


def _coordinate(row: _Row, column: str, limits: tuple[float, float]) -> float:
    value = row.parse(column, _decimal)
    if not limits[0] <= value <= limits[1]:
        raise row.fail(f"{column} is outside the service area: {value}")
    return value


def _stops(archive: _Archive) -> dict[str, Stop]:
    stops: dict[str, Stop] = {}
    parents: list[tuple[_Row, str, str]] = []
    kinds: dict[str, str] = {}
    for row in archive.rows(
        "stops.txt", "stop_id", "stop_name", "stop_lat", "stop_lon"
    ):
        stop_id = row.need("stop_id")
        kind = row.choice("location_type", "01234", "0")
        _add(kinds, row, "stop_id", stop_id, kind)
        if parent := row.get("parent_station"):
            parents.append((row, kind, parent))
        if kind not in "01":  # Entrances and nodes are not used for journeys.
            continue
        stops[stop_id] = Stop(
            id=stop_id,
            name=row.need("stop_name"),
            latitude=_coordinate(row, "stop_lat", LATITUDES),
            longitude=_coordinate(row, "stop_lon", LONGITUDES),
            platform=row.get("platform_code") or None,
            parent_station=parent or None,
            is_station=kind == "1",
        )
    for row, kind, parent in parents:
        if kinds.get(parent) != ("0" if kind == "4" else "1"):
            raise row.fail(f"parent_station is not usable: {parent!r}")
        if kind == "1":
            raise row.fail("a station cannot have a parent_station")
    return stops


def _routes(archive: _Archive) -> dict[str, Route]:
    routes: dict[str, Route] = {}
    for row in archive.rows("routes.txt", "route_id", "route_type"):
        route_id = row.need("route_id")
        name = row.get("route_short_name") or row.need("route_long_name")
        route = Route(route_id, name, row.parse("route_type", _integer))
        _add(routes, row, "route_id", route_id, route)
    return routes


def _services(archive: _Archive) -> dict[str, Service]:
    weekly: dict[str, tuple[tuple[bool, ...], date, date]] = {}
    if "calendar.txt" in archive:
        for row in archive.rows(
            "calendar.txt", "service_id", *WEEKDAYS, "start_date", "end_date"
        ):
            days = tuple(row.choice(day, "01") == "1" for day in WEEKDAYS)
            start, end = row.parse("start_date", _date), row.parse("end_date", _date)
            if start > end:
                raise row.fail("service ends before it starts")
            _add(weekly, row, "service_id", row.need("service_id"), (days, start, end))
    elif "calendar_dates.txt" not in archive:
        raise FeedError("calendar.txt", "file is missing, as is calendar_dates.txt")

    dated: defaultdict[str, dict[date, bool]] = defaultdict(dict)
    if "calendar_dates.txt" in archive:
        for row in archive.rows(
            "calendar_dates.txt", "service_id", "date", "exception_type"
        ):
            service_id, day = row.need("service_id"), row.parse("date", _date)
            if day in dated[service_id]:
                raise row.fail(f"exception is duplicated: {service_id!r} on {day}")
            dated[service_id][day] = row.choice("exception_type", "12") == "1"

    services = {}
    for service_id in weekly.keys() | dated.keys():
        days, start, end = weekly.get(service_id, ((False,) * 7, date.min, date.min))
        exceptions = dated.get(service_id, {})
        services[service_id] = Service(
            weekdays=days,
            start=start,
            end=end,
            added=frozenset(day for day, runs in exceptions.items() if runs),
            removed=frozenset(day for day, runs in exceptions.items() if not runs),
        )
    return services


@lru_cache(10_000)
def _seconds(value: str) -> int:
    if not (match := TIME.fullmatch(value)):
        raise ValueError
    hours, minutes, seconds = map(int, match.groups())
    return hours * 3600 + minutes * 60 + seconds


def _trips(
    archive: _Archive,
    routes: dict[str, Route],
    services: dict[str, Service],
    stops: dict[str, Stop],
) -> tuple[dict[str, Trip], int]:
    details: dict[str, tuple[str, str, str | None]] = {}
    for row in archive.rows("trips.txt", "route_id", "service_id", "trip_id"):
        route_id, service_id = row.need("route_id"), row.need("service_id")
        if route_id not in routes:
            raise row.fail(f"route_id is unknown: {route_id!r}")
        if service_id not in services:
            raise row.fail(f"service_id is unknown: {service_id!r}")
        detail = (route_id, service_id, row.get("trip_headsign") or None)
        _add(details, row, "trip_id", row.need("trip_id"), detail)

    calls, untimed = _calls(archive, details.keys(), stops)
    trips = {
        trip_id: Trip(trip_id, *detail, calls=calls.get(trip_id, ()))
        for trip_id, detail in details.items()
    }
    if not any(len(trip.calls) > 1 for trip in trips.values()):
        raise FeedError("stop_times.txt", "no trip can be ridden")
    return trips, untimed


def _calls(
    archive: _Archive, trip_ids: Set[str], stops: dict[str, Stop]
) -> tuple[dict[str, tuple[Call, ...]], int]:
    found: defaultdict[str, dict[int, tuple[int, Call | None]]] = defaultdict(dict)
    for row in archive.rows(
        "stop_times.txt",
        *("trip_id", "stop_id", "stop_sequence", "arrival_time", "departure_time"),
    ):
        trip_id, stop_id = row.need("trip_id"), row.need("stop_id")
        if trip_id not in trip_ids:
            raise row.fail(f"trip_id is unknown: {trip_id!r}")
        if (stop := stops.get(stop_id)) is None or stop.is_station:
            raise row.fail(f"stop_id is not a platform: {stop_id!r}")
        sequence = row.parse("stop_sequence", _integer)
        if sequence in found[trip_id]:
            raise row.fail(f"stop_sequence is duplicated: {sequence}")
        found[trip_id][sequence] = (row.line, _call(row, stop_id))

    result, untimed = {}, 0
    for trip_id, by_sequence in found.items():
        ordered = [by_sequence[sequence] for sequence in sorted(by_sequence)]
        timed: list[Call] = []
        for index, (line, call) in enumerate(ordered):
            if call is None:
                if index in (0, len(ordered) - 1):
                    raise FeedError(
                        "stop_times.txt", "first or last time is blank", line
                    )
                untimed += 1
                continue
            if timed and call.arrival < timed[-1].departure:
                raise FeedError("stop_times.txt", "time decreases along trip", line)
            timed.append(call)
        result[trip_id] = tuple(timed)
    return result, untimed


def _call(row: _Row, stop_id: str) -> Call | None:
    pickup = row.choice("pickup_type", "0123", "0")
    drop_off = row.choice("drop_off_type", "0123", "0")
    if not row.get("arrival_time") and not row.get("departure_time"):
        return None
    # One of the two may be omitted; the stop is then served without a wait.
    arrival_column = "arrival_time" if row.get("arrival_time") else "departure_time"
    departure_column = "departure_time" if row.get("departure_time") else "arrival_time"
    arrival = row.parse(arrival_column, _seconds)
    departure = row.parse(departure_column, _seconds)
    if departure < arrival:
        raise row.fail("departure is before arrival")
    return Call(
        stop_id,
        arrival,
        departure,
        pickup == "0",
        drop_off == "0",
        row.get("stop_headsign") or None,
    )


def _changes(
    archive: _Archive, stops: dict[str, Stop]
) -> tuple[dict[Pair, int], frozenset[Pair]]:
    """Expand station rules to platforms; the most specific rule wins."""
    if "transfers.txt" not in archive:
        return {}, frozenset()
    platforms: defaultdict[str, list[str]] = defaultdict(list)
    for stop in stops.values():
        if not stop.is_station:
            platforms[stop.id].append(stop.id)
            if stop.parent_station:
                platforms[stop.parent_station].append(stop.id)

    rules: dict[Pair, tuple[str, int]] = {}
    for row in archive.rows("transfers.txt", "transfer_type"):
        kind = row.choice("transfer_type", "012345", "0")
        if kind in "45":  # Staying on board needs no change rule.
            continue
        if any(
            row.get(f"{end}_{scope}")
            for end in ("from", "to")
            for scope in ("route_id", "trip_id")
        ):
            raise row.fail("route or trip specific transfers are not supported")
        pair = row.need("from_stop_id"), row.need("to_stop_id")
        for stop_id in pair:
            if stop_id not in stops:
                raise row.fail(f"transfer stop is unknown: {stop_id!r}")
        if pair in rules:
            raise row.fail(f"transfer is duplicated: {pair}")
        seconds = row.parse("min_transfer_time", _integer) if kind == "2" else 0
        if seconds > MAX_CHANGE_SECONDS:
            raise row.fail("min_transfer_time is over a day")
        rules[pair] = kind, seconds

    expanded: dict[Pair, tuple[str, int]] = {}
    by_specificity = sorted(
        rules, key=lambda pair: sum(not stops[stop_id].is_station for stop_id in pair)
    )
    for pair in by_specificity:
        for start in platforms[pair[0]]:
            for end in platforms[pair[1]]:
                expanded[start, end] = rules[pair]
    minimum = {pair: seconds for pair, (kind, seconds) in expanded.items() if seconds}
    forbidden = frozenset(p for p, (kind, _) in expanded.items() if kind == "3")
    return minimum, forbidden
