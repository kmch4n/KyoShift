"""Networks built around one journey whose connections sit on a rule boundary.

Random timetables rarely make a rule decide the answer. Here every connection
leaves one minute too early, exactly in time, or with slack, few other trips
compete, and stops lie on a line so that distances are easy to follow.
"""

import math
import random
from collections.abc import Iterable
from dataclasses import dataclass

from reference.search import DAY, KMH, Call, Network, Place, Request, Stop, Trip

METRE = 1 / 111_194.93
MINUTE = 60
FAR = 5_000


def stop_at(name: str, metres_north: float, station: str | None = None) -> Stop:
    return Stop(name, 35 + metres_north * METRE, 135.75, station)


@dataclass(frozen=True)
class _Ride:
    """Positions are metres along the line, times are minutes."""

    start: Stop
    departs: int
    end: Stop
    arrives: int


class _Builder:
    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.kmh = rng.choice(tuple(KMH.values()))
        self.metres: dict[str, int] = {}
        self.stops: list[Stop] = []
        self.rides: list[_Ride] = []
        self.min_change: dict[tuple[str, str], int] = {}
        self.forbidden: set[tuple[str, str]] = set()
        self.spoilt = False
        self.walked = False  # The previous segment had no ride.

    def spoil(self, chance: float) -> bool:
        """Break the journey at most once, so that one rule alone decides it."""
        if self.spoilt or self.rng.random() >= chance:
            return False
        self.spoilt = True
        return True

    def stop(self, metres: int, station: str | None = None) -> Stop:
        made = stop_at(f"s{len(self.stops)}", metres, station)
        self.metres[made.id] = metres
        self.stops.append(made)
        return made

    def walk(self, metres: int) -> int:
        return math.ceil(metres * 1.3 / (self.kmh * 1000 / 60))

    def change(self, a: Stop, b: Stop) -> int:
        near = a.id == b.id or (a.station is not None and a.station == b.station)
        apart = 0 if near else abs(self.metres[a.id] - self.metres[b.id])
        minimum = self.min_change.get((a.id, b.id), 0) // MINUTE
        return max(self.walk(apart) + 2, minimum)

    def alight(self, metres: int) -> Stop:
        grouped = self.rng.random() < 0.3
        return self.stop(metres, f"S{len(self.stops)}" if grouped else None)

    def onward(self, last: Stop, after_visit: bool = False) -> Stop:
        """The next platform, with a transfer rule on some of the pairs."""
        metres, rng = self.metres[last.id], self.rng
        if last.station is not None:
            chosen = self.stop(metres + 300, last.station)
        elif rng.random() < 0.4:
            chosen = last
        else:
            apart = 401 if self.spoil(0.1) else rng.choice((30, 300, 300, 399))
            chosen = self.stop(metres + apart)
        pair = (last.id, chosen.id)
        kind = rng.random()
        if self.walked:  # Only a long change time still matters after the walk.
            self.min_change[pair] = 1500
            self.walked = False
        elif kind < 0.3:
            self.min_change[pair] = rng.choice((60, 420, 720))
        elif kind < 0.4:
            self.min_change[pair[::-1]] = rng.choice((420, 720))
        elif kind < 0.5:
            self.forbidden.add(pair[::-1])
        elif after_visit or self.spoil(0.15):  # Harmless after a visit.
            self.forbidden.add(pair)
        return chosen


def planted(rng: random.Random) -> tuple[Network, Request]:
    build = _Builder(rng)
    clock = base = rng.choice((8 * 60, 23 * 60 + 40, 0))
    here: tuple[int, ...] = (0,)
    places = [here]
    visits: list[int] = []
    last: Stop | None = None
    alighted = 0
    segments = rng.choice((1, 1, 1, 2, 2, 3, 4))
    for segment in range(segments):
        if segment:
            visits.append(rng.choice((1, 1, 5, 15)))
            clock += visits[-1]
        between_visits = 0 < segment < segments - 1
        if between_visits and rng.random() < 0.4:
            distance = rng.choice((50, 50, 300, 999))
            here = (max(here) + distance,)
            clock += build.walk(distance)
            places.append(here)
            build.walked = True
            continue
        first = len(build.rides)
        for ride in range(rng.choice((1, 1, 2, 2, 3, 3, 4))):
            if ride:
                assert last is not None
                board = build.onward(last)
                ready = alighted + build.change(last, board)
            elif last is not None and rng.random() < 0.7:
                board = build.onward(last, after_visit=True)
                away = min(abs(p - build.metres[board.id]) for p in here)
                ready = clock + build.walk(away)
                ready = max(ready, alighted + build.change(last, board))
            else:
                away = 1001 if build.spoil(0.05) else rng.choice((0, 0, 50, 999))
                board = build.stop(max(here) + away)
                ready = clock + build.walk(away)
                if last is not None:
                    ready = max(ready, alighted + build.change(last, board))
            slack = 0
            if build.rides:
                slack = -1 if build.spoil(0.25) else rng.choice((0, 0, 1))
            departs = max(ready + slack, 0)
            last = build.alight(build.metres[board.id] + FAR)
            alighted = departs + rng.randint(5, 9)
            build.rides.append(_Ride(board, departs, last, alighted))
        assert last is not None
        _compete(build, build.rides[first:])
        reached = build.metres[last.id]
        kind = rng.random()
        if kind < 0.5:
            here = (reached,)
        elif kind < 0.8:
            here = (reached, reached + 300)
        else:
            away = 1001 if build.spoil(0.2) else rng.choice((50, 500, 999))
            here = (reached + away,)
        clock = alighted + build.walk(min(here) - reached)
        places.append(here)

    after = rng.random() < 0.5
    margin = rng.choice((0, 5) if build.spoilt else (-1, 0, 1, 5))
    time = base - margin if after else clock + margin
    network = Network(
        tuple(build.stops),
        tuple(_trips(rng, build.rides)),
        build.min_change,
        frozenset(build.forbidden),
    )
    return network, Request(
        tuple(_place(metres) for metres in places),
        tuple(visits),
        "depart_after" if after else "arrive_by",
        time * MINUTE + DAY,
        "normal" if build.kmh == KMH["normal"] else "slow",
        rng.choice((1, 3, 5)),
    )


def _compete(build: _Builder, chain: list[_Ride]) -> None:
    """A direct ride with nearly the same values, or one that overtakes."""
    rng = build.rng
    first, last = chain[0], chain[-1]
    kind = rng.random()
    if kind < 0.45:
        end = last.end
        departs = first.departs + rng.choice((-1, 0, 0, 1))
        arrives = last.arrives + rng.choice((-1, 0, 0, 1))
        if rng.random() < 0.6:  # Walk back to the same place at the same time.
            end = build.stop(build.metres[end.id] + 200)
            arrives -= build.walk(200)
        arrives = max(arrives, departs + 1)
        build.rides.append(_Ride(first.start, departs, end, arrives))
    elif kind < 0.7:
        ride = rng.choice(chain)
        build.rides.append(
            _Ride(ride.start, ride.departs + 1, ride.end, ride.arrives - 1)
        )


def _trips(rng: random.Random, rides: Iterable[_Ride]) -> list[Trip]:
    later = rng.random() < 0.4
    trips: list[Trip] = []
    for index, ride in enumerate(rides):
        for shift in (0, 25) if later and index else (0,):
            departs, arrives = ride.departs + shift, ride.arrives + shift
            day = 1
            if departs >= 1440 and rng.random() < 0.5:
                departs, arrives, day = departs - 1440, arrives - 1440, 2
            days = frozenset() if rng.random() < 0.02 else frozenset({day})
            calls = (
                _call(ride.start, departs, board=rng.random() > 0.02),
                _call(ride.end, arrives, alight=rng.random() > 0.02),
            )
            trips.append(Trip(f"p{len(trips)}", days, calls))
    return trips


def _call(stop: Stop, minute: int, board: bool = True, alight: bool = True) -> Call:
    return Call(stop.id, minute * MINUTE, minute * MINUTE, board, alight)


def _place(metres: tuple[int, ...]) -> Place:
    stops = [stop_at("", value) for value in metres]
    return frozenset((stop.lat, stop.lon) for stop in stops)
