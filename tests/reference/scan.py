"""The earliest arrival on a full-size timetable, by scanning every trip.

It answers one question the judge also answers, fast enough for real feeds. It
shares the judge's distance and rounding helpers, but no code with the product.
"""

import math
from collections.abc import Iterable
from typing import NamedTuple

from reference.search import (
    CHANGE,
    CHANGE_WALK_M,
    DAY,
    KMH,
    MAX_RIDES,
    PLACE_WALK_M,
    WINDOW,
    Network,
    Place,
    Request,
    gap,
)

METRES_PER_DEGREE = 111_000


class _At(NamedTuple):
    """Standing at a place at `clock`, having last alighted at `stop`."""

    clock: int
    stop: str | None = None
    alighted: int = 0


class _Run(NamedTuple):
    first: int
    last: int
    calls: list[tuple[str, int, int, bool, bool]]


class Scan:
    def __init__(self, network: Network, pace: str = "normal") -> None:
        self.network = network
        self.speed = KMH[pace] * 1000 / 60
        self.stops = {stop.id: stop for stop in network.stops}
        self.points = {s.id: frozenset({(s.lat, s.lon)}) for s in network.stops}
        self.runs = sorted(
            _Run(
                trip.calls[0].arrival + day * DAY,
                trip.calls[-1].departure + day * DAY,
                [
                    (
                        call.stop,
                        call.arrival + day * DAY,
                        call.departure + day * DAY,
                        call.board,
                        call.alight,
                    )
                    for call in trip.calls
                ],
            )
            for trip in network.trips
            for day in trip.days
        )
        self.changes = {a: list(self._changes(a)) for a in self.stops}

    def walk(self, metres: float) -> int:
        return math.ceil(round(metres * 1.3 / self.speed, 6)) * 60

    def same(self, a: str, b: str) -> bool:
        station = self.stops[a].station
        return a == b or (station is not None and station == self.stops[b].station)

    def change(self, a: str, b: str) -> int:
        walk = 0 if self.same(a, b) else self.walk(gap(self.points[a], self.points[b]))
        return max(walk + CHANGE, self.network.min_change.get((a, b), 0))

    def distance(self, a: str | Place, b: str | Place) -> float:
        """Between two stops, places, or one of each."""
        first, second = (self.points[x] if isinstance(x, str) else x for x in (a, b))
        return 0 if a == b else gap(first, second)

    def _changes(self, a: str) -> Iterable[tuple[str, int]]:
        here = self.stops[a]
        for b, there in self.stops.items():
            if (a, b) in self.network.forbidden:
                continue
            if not self.same(a, b):
                if abs(here.lat - there.lat) * METRES_PER_DEGREE > CHANGE_WALK_M + 10:
                    continue
                if gap(self.points[a], self.points[b]) > CHANGE_WALK_M:
                    continue
            yield b, self.change(a, b)

    def earliest(self, request: Request, start: int, end: int) -> int | None:
        """When the last place can be reached, leaving at `start` or later."""
        for hours in (1, 3, 8, 24):
            # A journey over by `until` uses no trip that starts after it.
            until = min(end, start + hours * 3600)
            arrival = self._travel(request, start, until)
            if arrival is not None or until == end:
                return arrival
        return None

    def _travel(self, request: Request, start: int, until: int) -> int | None:
        standing = [_At(start)]
        for index, (here, there) in enumerate(
            zip(request.places, request.places[1:], strict=False)
        ):
            if index:
                minutes = request.visit_minutes[index - 1]
                standing = [s._replace(clock=s.clock + minutes * 60) for s in standing]
            reached = self._segment(standing, here, there, until)
            standing = _useful(at for at in reached if at.clock <= until)
        return min((at.clock for at in standing), default=None)

    def _segment(
        self, standing: list[_At], here: Place, there: Place, until: int
    ) -> Iterable[_At]:
        distance = gap(here, there)
        if distance <= PLACE_WALK_M:
            for at in standing:
                yield at._replace(clock=at.clock + self.walk(distance))

        ready: dict[str, int] = {}
        for stop, metres in self.around(here).items():
            for at in standing:
                time = at.clock + self.walk(metres)
                if at.stop is not None:
                    time = max(time, at.alighted + self.change(at.stop, stop))
                ready[stop] = min(time, ready.get(stop, time))

        around = self.around(there)
        for _ in range(MAX_RIDES):
            alighted = self._ride(ready, until)
            ready = {}
            for stop, time in alighted.items():
                if stop in around:
                    yield _At(time + self.walk(around[stop]), stop, time)
                for onward, seconds in self.changes[stop]:
                    later = time + seconds
                    ready[onward] = min(later, ready.get(onward, later))

    def around(self, place: Place, limit: float = PLACE_WALK_M) -> dict[str, float]:
        """Distance of the stops within a limit of a place."""
        near = {stop: gap(place, point) for stop, point in self.points.items()}
        return {stop: far for stop, far in near.items() if far <= limit}

    def _ride(self, ready: dict[str, int], until: int) -> dict[str, int]:
        """Earliest time to get off at each stop after one more ride."""
        alighted: dict[str, int] = {}
        if not ready:
            return alighted
        soonest = min(ready.values())
        for run in self.runs:
            if run.first > until:
                break
            if run.last < soonest:
                continue
            aboard = False
            for stop, arrival, departure, board, alight in run.calls:
                if arrival > until:
                    break
                if aboard and alight and arrival < alighted.get(stop, until + 1):
                    alighted[stop] = arrival
                if not aboard and board and departure >= ready.get(stop, until + 1):
                    aboard = True
        return alighted


def _useful(states: Iterable[_At]) -> list[_At]:
    """Per stop last alighted at, drop states that are later in both times."""
    kept: dict[str | None, list[_At]] = {}
    for at in sorted(states, key=lambda at: (at.clock, at.alighted)):
        others = kept.setdefault(at.stop, [])
        if not others or at.alighted < others[-1].alighted:
            others.append(at)
    return [at for others in kept.values() for at in others]


def first_option_problem(scan: Scan, request: Request, best: int | None) -> str | None:
    """Check the arrival, or for `arrive_by` the departure, of the first option."""
    if request.mode == "depart_after":
        actual = scan.earliest(request, request.time, request.time + WINDOW)
        return None if actual == best else f"earliest arrival is {actual}, not {best}"
    start = request.time - WINDOW
    if best is None:
        found = scan.earliest(request, start, request.time)
        return None if found is None else "an option exists"
    if best < start or scan.earliest(request, best, request.time) is None:
        return "the option cannot arrive in time"
    if scan.earliest(request, best + 1, request.time) is not None:
        return "a later departure exists"
    return None
