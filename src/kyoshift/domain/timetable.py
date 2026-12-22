"""Validated timetable data, independent of files and HTTP."""

from dataclasses import dataclass
from datetime import date
from typing import NamedTuple


@dataclass(frozen=True, slots=True)
class Stop:
    id: str
    name: str
    latitude: float
    longitude: float
    platform: str | None = None
    parent_station: str | None = None
    is_station: bool = False


@dataclass(frozen=True, slots=True)
class Route:
    id: str
    name: str
    type: int


class Call(NamedTuple):
    """One timed stop of a trip, in seconds after its service day's midnight."""

    stop_id: str
    arrival: int
    departure: int
    can_board: bool
    can_alight: bool
    headsign: str | None


@dataclass(frozen=True, slots=True)
class Trip:
    id: str
    route_id: str
    service_id: str
    headsign: str | None
    calls: tuple[Call, ...]


@dataclass(frozen=True, slots=True)
class Service:
    """Weekly pattern (Monday first) with dated additions and removals."""

    weekdays: tuple[bool, ...] = (False,) * 7
    start: date = date.min
    end: date = date.min
    added: frozenset[date] = frozenset()
    removed: frozenset[date] = frozenset()


@dataclass(frozen=True, slots=True)
class Feed:
    id: str
    version: str | None
    valid_from: date
    valid_to: date
    stops: dict[str, Stop]
    routes: dict[str, Route]
    trips: dict[str, Trip]
    services: dict[str, Service]
    # Seconds, and forbidden pairs, between platforms.
    minimum_changes: dict[tuple[str, str], int]
    forbidden_changes: frozenset[tuple[str, str]]
    untimed_calls: int
