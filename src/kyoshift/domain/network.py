"""A timetable prepared once for journey searches on any date.

Trips of one service with the same stops form a pattern. Within a pattern no
trip overtakes another, so the first one that can be boarded is also the first
at every later stop. Everything is stored twice: as published, and mirrored in
time (negated clocks, reversed trips), so one search serves both directions.
"""

import math
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from operator import le
from typing import Literal, NamedTuple

from kyoshift.domain.geo import EARTH_RADIUS_M, straight_line_m
from kyoshift.domain.services import last_call_seconds
from kyoshift.domain.stops import feed_mode
from kyoshift.domain.timetable import Feed, Stop, Trip

CHANGE_SECONDS = 120
CHANGE_WALK_M = 400
PLACE_WALK_M = 1_000
DETOUR = 1.3
PACES: tuple[Pace, ...] = ("normal", "slow")
METRES_PER_MINUTE = {"normal": 4_000 / 60, "slow": 3_000 / 60}

type Pace = Literal["normal", "slow"]
type Point = tuple[float, float]
type Place = frozenset[Point]


class Platform(NamedTuple):
    feed_id: str
    stop: Stop
    station: str | None  # Set for the subway only: changes inside need no walk.

    @property
    def id(self) -> str:
        return f"{self.feed_id}:{self.stop.id}"

    @property
    def point(self) -> Point:
        return self.stop.latitude, self.stop.longitude


class Pattern(NamedTuple):
    """Trips by time; `departures[position][n]` belongs to `trips[n]`."""

    feed: int
    stops: tuple[int, ...]
    can_board: tuple[bool, ...]
    can_alight: tuple[bool, ...]
    arrivals: list[list[int]]
    departures: list[list[int]]
    trips: tuple[Trip, ...]


class Change(NamedTuple):
    stop: int
    metres: int
    seconds: dict[Pace, int]


@dataclass(frozen=True, slots=True)
class View:
    """The network in one direction of time."""

    patterns: list[Pattern]
    boardings: list[list[tuple[int, int]]]  # Pattern and position, by stop.
    changes: list[list[Change]]  # Allowed changes between rides, by stop.
    minimum: dict[int, dict[int, int]]


@dataclass(frozen=True, slots=True)
class PreparedTimetable:
    feeds: tuple[Feed, ...]
    last_calls: tuple[int, ...]
    platforms: tuple[Platform, ...]
    index: dict[tuple[str, str], int]  # Platform number by feed and stop ID.
    by_latitude: tuple[tuple[float, int], ...]
    by_service: dict[tuple[int, str], list[int]]
    published: View
    mirrored: View

    def near(self, place: Place, limit: float) -> dict[int, float]:
        """Distance from the closest point of a place, for stops within a limit."""
        reach = math.degrees(limit / EARTH_RADIUS_M) + 1e-6
        found: dict[int, float] = {}
        for latitude, longitude in place:
            low = bisect_left(self.by_latitude, (latitude - reach, -1))
            high = bisect_right(self.by_latitude, (latitude + reach, math.inf))
            for _, stop in self.by_latitude[low:high]:
                there = self.platforms[stop].stop
                # A degree of longitude is over half one of latitude in Japan.
                if abs(there.longitude - longitude) > 2 * reach:
                    continue
                distance = straight_line_m(
                    latitude, longitude, there.latitude, there.longitude
                )
                if distance <= min(limit, found.get(stop, limit)):
                    found[stop] = distance
        return found

    def same_station(self, a: int, b: int) -> bool:
        first, second = self.platforms[a], self.platforms[b]
        return a == b or (
            first.station is not None
            and (first.feed_id, first.station) == (second.feed_id, second.station)
        )

    def change_metres(self, a: int, b: int) -> float:
        if self.same_station(a, b):
            return 0
        return straight_line_m(*self.platforms[a].point, *self.platforms[b].point)


def gap(a: Place, b: Place) -> float:
    return min(straight_line_m(*p, *q) for p in a for q in b)


def whole_metres(distance: float) -> int:
    return math.ceil(round(distance, 6))


def walk_seconds(distance: float, pace: Pace) -> int:
    return math.ceil(round(distance * DETOUR / METRES_PER_MINUTE[pace], 6)) * 60


def prepare(feeds: Iterable[Feed]) -> PreparedTimetable:
    """Combine feeds; stops of different feeds never share an identity."""
    feeds = tuple(feeds)
    if len({feed.id for feed in feeds}) != len(feeds):
        raise ValueError("feed IDs must be unique")
    platforms = tuple(
        Platform(feed.id, stop, stop.parent_station if subway else None)
        for feed in feeds
        for subway in (feed_mode(feed) == "subway",)
        for stop in feed.stops.values()
        if not stop.is_station
    )
    index = {(p.feed_id, p.stop.id): n for n, p in enumerate(platforms)}

    patterns: list[Pattern] = []
    by_service: defaultdict[tuple[int, str], list[int]] = defaultdict(list)
    minimum: defaultdict[int, dict[int, int]] = defaultdict(dict)
    forbidden: set[tuple[int, int]] = set()
    for number, feed in enumerate(feeds):
        for service_id, pattern in _patterns(number, feed, index):
            by_service[number, service_id].append(len(patterns))
            patterns.append(pattern)
        for (start, end), seconds in feed.minimum_changes.items():
            minimum[index[feed.id, start]][index[feed.id, end]] = seconds
        forbidden |= {
            (index[feed.id, start], index[feed.id, end])
            for start, end in feed.forbidden_changes
        }

    reversed_minimum: defaultdict[int, dict[int, int]] = defaultdict(dict)
    for a, others in minimum.items():
        for b, seconds in others.items():
            reversed_minimum[b][a] = seconds
    timetable = PreparedTimetable(
        feeds=feeds,
        last_calls=tuple(last_call_seconds(feed) for feed in feeds),
        platforms=platforms,
        index=index,
        by_latitude=tuple(
            sorted((p.stop.latitude, n) for n, p in enumerate(platforms))
        ),
        by_service=dict(by_service),
        published=_view(patterns, len(platforms), dict(minimum)),
        mirrored=_view(
            [_mirror(p) for p in patterns], len(platforms), dict(reversed_minimum)
        ),
    )
    _add_changes(timetable, forbidden)
    return timetable


def _patterns(
    number: int, feed: Feed, index: dict[tuple[str, str], int]
) -> Iterator[tuple[str, Pattern]]:
    alike: defaultdict[tuple[object, ...], list[tuple[list[int], Trip]]]
    alike = defaultdict(list)
    for trip in feed.trips.values():
        calls = trip.calls
        key = (
            trip.service_id,
            *((c.stop_id, c.can_board, c.can_alight) for c in calls),
        )
        times = [time for call in calls for time in (call.arrival, call.departure)]
        if calls:
            alike[key].append((times, trip))
    for members in alike.values():
        members.sort(key=lambda member: (member[0], member[1].id))
        # Trips that overtake go to the first column where they do not.
        columns: list[list[tuple[list[int], Trip]]] = []
        for member in members:
            for column in columns:
                if all(map(le, column[-1][0], member[0], strict=True)):
                    column.append(member)
                    break
            else:
                columns.append([member])
        for column in columns:
            trips = tuple(trip for _, trip in column)
            by_call = [
                list(times) for times in zip(*(t for t, _ in column), strict=True)
            ]
            calls = trips[0].calls
            yield (
                trips[0].service_id,
                Pattern(
                    feed=number,
                    stops=tuple(index[feed.id, call.stop_id] for call in calls),
                    can_board=tuple(call.can_board for call in calls),
                    can_alight=tuple(call.can_alight for call in calls),
                    arrivals=by_call[::2],
                    departures=by_call[1::2],
                    trips=trips,
                ),
            )


def _mirror(pattern: Pattern) -> Pattern:
    def flip(columns: list[list[int]]) -> list[list[int]]:
        return [[-time for time in reversed(column)] for column in reversed(columns)]

    return Pattern(
        feed=pattern.feed,
        stops=pattern.stops[::-1],
        can_board=pattern.can_alight[::-1],
        can_alight=pattern.can_board[::-1],
        arrivals=flip(pattern.departures),
        departures=flip(pattern.arrivals),
        trips=pattern.trips[::-1],
    )


def _view(
    patterns: list[Pattern], stops: int, minimum: dict[int, dict[int, int]]
) -> View:
    boardings: list[list[tuple[int, int]]] = [[] for _ in range(stops)]
    for number, pattern in enumerate(patterns):
        for position, stop in enumerate(pattern.stops[:-1]):
            if pattern.can_board[position]:
                boardings[stop].append((number, position))
    return View(patterns, boardings, [[] for _ in range(stops)], minimum)


def _add_changes(timetable: PreparedTimetable, forbidden: set[tuple[int, int]]) -> None:
    stations: defaultdict[tuple[str, str], list[int]] = defaultdict(list)
    for number, (feed_id, _, station) in enumerate(timetable.platforms):
        if station:
            stations[feed_id, station].append(number)
    for a, platform in enumerate(timetable.platforms):
        distances = timetable.near(frozenset({platform.point}), CHANGE_WALK_M)
        for b in (a, *stations.get((platform.feed_id, platform.station or ""), ())):
            distances[b] = 0
        for b, distance in distances.items():
            if (a, b) in forbidden:
                continue
            least = timetable.published.minimum.get(a, {}).get(b, 0)
            seconds: dict[Pace, int] = {
                pace: max(walk_seconds(distance, pace) + CHANGE_SECONDS, least)
                for pace in PACES
            }
            metres = whole_metres(distance)
            if timetable.published.boardings[b]:
                timetable.published.changes[a].append(Change(b, metres, seconds))
            if timetable.mirrored.boardings[a]:
                timetable.mirrored.changes[b].append(Change(a, metres, seconds))
