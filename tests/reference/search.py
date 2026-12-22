"""Enumerate every journey the specification allows, for small networks only.

Written for obviousness, not speed: no pruning by quality until the very end.
Times are seconds from an arbitrary midnight; service day n starts at n * DAY.
"""

import math
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Literal, NamedTuple

DAY = 86_400
WINDOW = DAY
CHANGE = 120
MAX_RIDES = 3
PLACE_WALK_M = 1_000
CHANGE_WALK_M = 400
KMH = {"normal": 4, "slow": 3}


@dataclass(frozen=True)
class Stop:
    id: str
    lat: float
    lon: float
    station: str | None = None


@dataclass(frozen=True)
class Call:
    stop: str
    arrival: int
    departure: int
    board: bool = True
    alight: bool = True


@dataclass(frozen=True)
class Trip:
    id: str
    days: frozenset[int]
    calls: tuple[Call, ...]


@dataclass(frozen=True)
class Network:
    stops: tuple[Stop, ...]
    trips: tuple[Trip, ...]
    min_change: dict[tuple[str, str], int] = field(default_factory=dict)
    forbidden: frozenset[tuple[str, str]] = frozenset()


# A place is a set of points; a stop group is the set of its platforms.
Place = frozenset[tuple[float, float]]


@dataclass(frozen=True)
class Request:
    places: tuple[Place, ...]
    visit_minutes: tuple[int, ...]
    mode: Literal["depart_after", "arrive_by"]
    time: int
    pace: Literal["normal", "slow"] = "normal"
    limit: int = 5


class Values(NamedTuple):
    departure: int
    arrival: int
    rides: int
    walking_m: int


class Alighted(NamedTuple):
    stop: str
    time: int


@dataclass(frozen=True)
class State:
    """A traveller. Before the first ride `clock` counts from departure."""

    clock: int
    departure: int | None = None
    alighted: Alighted | None = None
    rides: int = 0
    walking_m: int = 0


def metres(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * 6_371_000 * math.asin(math.sqrt(min(1.0, h)))


def gap(a: Place, b: Place) -> float:
    return min(metres(p, q) for p in a for q in b)


class _Search:
    def __init__(self, network: Network, request: Request) -> None:
        self.network = network
        self.request = request
        self.stops = {stop.id: stop for stop in network.stops}
        self.points = {s.id: frozenset({(s.lat, s.lon)}) for s in network.stops}
        after = request.mode == "depart_after"
        self.start = request.time if after else request.time - WINDOW
        self.end = self.start + WINDOW
        self.found: set[Values] = set()
        self.runs = [
            [(c, c.arrival + day * DAY, c.departure + day * DAY) for c in trip.calls]
            for trip in network.trips
            for day in trip.days
        ]

    def walk_seconds(self, distance: float) -> int:
        speed = KMH[self.request.pace] * 1000 / 60
        return math.ceil(round(distance * 1.3 / speed, 6)) * 60

    def change_seconds(self, a: str, b: str) -> int:
        """Change time, ignoring whether the change is allowed."""
        station = self.stops[a].station
        same = a == b or (station is not None and station == self.stops[b].station)
        walk = 0 if same else self.walk_seconds(gap(self.points[a], self.points[b]))
        return max(walk + CHANGE, self.network.min_change.get((a, b), 0))

    def change_metres(self, a: str, b: str) -> float | None:
        """Walking distance of a change, or None when it is not allowed."""
        if (a, b) in self.network.forbidden:
            return None
        station = self.stops[a].station
        if a == b or (station is not None and station == self.stops[b].station):
            return 0
        distance = gap(self.points[a], self.points[b])
        return distance if distance <= CHANGE_WALK_M else None

    def boardings(self) -> Iterator[tuple[int, int, str, int]]:
        for run, calls in enumerate(self.runs):
            for index, (call, _, departure) in enumerate(calls):
                if call.board and self.start <= departure <= self.end:
                    yield run, index, call.stop, departure

    def solve(self) -> list[Values]:
        self.leave(0, State(clock=0))
        return choose(self.found, self.request)

    def leave(self, at: int, state: State) -> None:
        """Travel from place `at` to the next one, on foot or by riding."""
        here, there = self.request.places[at : at + 2]
        distance = gap(here, there)
        if distance <= PLACE_WALK_M:
            self.arrive(at + 1, self.walked(state, distance))
        for run, index, stop, departs in self.boardings():
            access = gap(here, self.points[stop])
            if access > PLACE_WALK_M:
                continue
            ready = self.walked(state, access)
            if ready.departure is None:
                leaves = departs - ready.clock
                if leaves < self.start:
                    continue
            else:
                assert ready.alighted is not None
                floor = ready.alighted.time + self.change_seconds(
                    ready.alighted.stop, stop
                )
                if departs < max(ready.clock, floor):
                    continue
                leaves = ready.departure
            boarded = State(
                departs, leaves, ready.alighted, state.rides + 1, ready.walking_m
            )
            self.ride(at, boarded, run, index, 1)

    def ride(self, at: int, state: State, run: int, index: int, used: int) -> None:
        for call, arrives, _ in self.runs[run][index + 1 :]:
            if not call.alight or arrives > self.end:
                continue
            down = State(
                arrives,
                state.departure,
                Alighted(call.stop, arrives),
                state.rides,
                state.walking_m,
            )
            egress = gap(self.points[call.stop], self.request.places[at + 1])
            if egress <= PLACE_WALK_M:
                self.arrive(at + 1, self.walked(down, egress))
            if used == MAX_RIDES:
                continue
            for next_run, next_index, stop, departs in self.boardings():
                distance = self.change_metres(call.stop, stop)
                if distance is None:
                    continue
                if departs < arrives + self.change_seconds(call.stop, stop):
                    continue
                boarded = State(
                    departs,
                    state.departure,
                    down.alighted,
                    state.rides + 1,
                    state.walking_m + math.ceil(round(distance, 6)),
                )
                self.ride(at, boarded, next_run, next_index, used + 1)

    def arrive(self, at: int, state: State) -> None:
        if at < len(self.request.places) - 1:
            minutes = self.request.visit_minutes[at - 1]
            later = state.clock + minutes * 60
            self.leave(at, State(later, *self._rest(state)))
        elif state.departure is not None:
            if state.clock <= self.end:
                self.found.add(
                    Values(state.departure, state.clock, state.rides, state.walking_m)
                )
        elif state.clock <= WINDOW:
            after = self.request.mode == "depart_after"
            departure = self.start if after else self.end - state.clock
            self.found.add(
                Values(departure, departure + state.clock, 0, state.walking_m)
            )

    def walked(self, state: State, distance: float) -> State:
        return State(
            state.clock + self.walk_seconds(distance),
            state.departure,
            state.alighted,
            state.rides,
            state.walking_m + math.ceil(round(distance, 6)),
        )

    @staticmethod
    def _rest(state: State) -> tuple[int | None, Alighted | None, int, int]:
        return state.departure, state.alighted, state.rides, state.walking_m


def beats(a: Values, b: Values) -> bool:
    return a != b and (
        a.departure >= b.departure
        and a.arrival <= b.arrival
        and a.rides <= b.rides
        and a.walking_m <= b.walking_m
    )


def choose(found: set[Values], request: Request) -> list[Values]:
    kept = [v for v in found if not any(beats(other, v) for other in found)]
    if request.mode == "depart_after":
        kept.sort(key=lambda v: (v.arrival, -v.departure, v.rides, v.walking_m))
    else:
        kept.sort(key=lambda v: (-v.departure, v.arrival, v.rides, v.walking_m))
    return kept[: request.limit]


def solve(network: Network, request: Request) -> list[Values]:
    return _Search(network, request).solve()
