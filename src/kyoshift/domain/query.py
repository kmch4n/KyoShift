"""One request resolved against the timetable, in either direction of time.

Clocks are seconds from midnight of the requested day. In a mirrored query they
are negated and the places are reversed, so "leave as late as possible and
arrive by" and "arrive as early as possible and depart after" are one question.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

from kyoshift.domain.network import (
    CHANGE_SECONDS,
    PLACE_WALK_M,
    Pace,
    Pattern,
    Place,
    PreparedTimetable,
    gap,
    walk_seconds,
    whole_metres,
)
from kyoshift.domain.services import active_services, service_days

TOKYO = ZoneInfo("Asia/Tokyo")
WINDOW = timedelta(hours=24)
DAY_SECONDS = 86_400
MAX_RIDES = 3

type Latest = dict[int, int]
type Boarding = tuple[int, int, list[int]]  # Run, position, departures there.


@dataclass(frozen=True, slots=True)
class Request:
    """Origin, visits and destination in order; `time` is a departure or arrival."""

    places: tuple[Place, ...]
    time: datetime
    visit_minutes: tuple[int, ...] = ()
    arrive_by: bool = False
    pace: Pace = "normal"
    limit: int = 3

    def __post_init__(self) -> None:
        if len(self.places) != len(self.visit_minutes) + 2 or not all(self.places):
            raise ValueError("an origin, a destination and one place per visit needed")
        if self.time.tzinfo is None:
            raise ValueError("time needs a UTC offset")
        if self.limit < 1 or any(minutes < 1 for minutes in self.visit_minutes):
            raise ValueError("limit and visit minutes must be positive")


class Run(NamedTuple):
    """A pattern on one service day, `offset` seconds from the requested day."""

    pattern: Pattern
    offset: int
    day: date


class Link(NamedTuple):
    seconds: int
    metres: int


class Query:
    def __init__(
        self, timetable: PreparedTimetable, request: Request, mirrored: bool
    ) -> None:
        self.timetable = timetable
        self.pace: Pace = request.pace
        self.mirrored = mirrored
        self.view = timetable.mirrored if mirrored else timetable.published
        self.opposite = timetable.published if mirrored else timetable.mirrored

        local = request.time.astimezone(TOKYO)
        self.midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
        moment = int((local - self.midnight).total_seconds())
        window = int(WINDOW.total_seconds())
        if request.arrive_by:
            start, end = moment - window, moment
        else:
            moment += bool(local.microsecond)
            start, end = moment, moment + window
        self.start, self.end = (-end, -start) if mirrored else (start, end)

        step = -1 if mirrored else 1
        self.places = request.places[::step]
        self.near = [
            {
                stop: self.link(distance)
                for stop, distance in timetable.near(place, PLACE_WALK_M).items()
            }
            for place in self.places
        ]
        self.visits = (0, *(m * 60 for m in request.visit_minutes[::step]), 0)
        self.segments = len(self.places) - 1
        self.links = self._links()
        self.exceptions: dict[tuple[int, int], dict[int, Latest]] = {
            (i, j): self._exceptions(i, j)
            for i in range(self.segments)
            for j in range(i + 1, self.segments)
            if (i + 1, j) in self.links
        }
        self.runs, self._runs_of = self._active_runs()
        self._boardings: dict[int, list[Boarding]] = {}
        self._alightings: dict[int, list[Boarding]] = {}

    def _links(self) -> dict[tuple[int, int], Link]:
        """From arriving at one place to being ready to leave a later one,
        making the visits and walking all the way."""
        links = {}
        for first in range(len(self.places)):
            seconds, metres = self.visits[first], 0
            links[first, first] = Link(seconds, metres)
            for last in range(first + 1, len(self.places)):
                distance = gap(self.places[last - 1], self.places[last])
                if distance > PLACE_WALK_M:
                    break
                seconds += walk_seconds(distance, self.pace) + self.visits[last]
                metres += whole_metres(distance)
                links[first, last] = Link(seconds, metres)
        return links

    def _exceptions(self, i: int, j: int) -> dict[int, Latest]:
        """Stops around visits whose own change time exceeds the way through."""
        through = self.links[i + 1, j].seconds
        spread = sum(
            max(gap(frozenset({p}), frozenset({q})) for p in place for q in place)
            for place in self.places[i + 1 : j + 1]
        )
        # Without visits, the way through is shorter than the straight line by no
        # more than the size of the places; a minute allows for rounding.
        visiting = sum(self.visits[i + 1 : j + 1])
        everywhere = visiting < CHANGE_SECONDS + walk_seconds(spread, self.pace) + 60
        found: dict[int, Latest] = {}
        for a, egress in self.near[i + 1].items():
            minimum = self.view.minimum.get(a, {})
            for b in self.near[j] if everywhere else minimum.keys() & self.near[j]:
                walk = walk_seconds(self.timetable.change_metres(a, b), self.pace)
                change = max(walk + CHANGE_SECONDS, minimum.get(b, 0))
                if change > egress.seconds + through + self.near[j][b].seconds:
                    found.setdefault(a, {})[b] = change
        return found

    def _active_runs(self) -> tuple[list[Run], dict[int, list[int]]]:
        first, last = self.start, self.end
        if self.mirrored:
            first, last = -last, -first
        runs: list[Run] = []
        runs_of: defaultdict[int, list[int]] = defaultdict(list)
        for number, feed in enumerate(self.timetable.feeds):
            days = service_days(
                feed,
                self.midnight + timedelta(seconds=first),
                self.midnight + timedelta(seconds=last),
                self.timetable.last_calls[number],
            )
            for day in days.covered:
                offset = (day - self.midnight.date()).days * DAY_SECONDS
                if self.mirrored:
                    offset = -offset
                for service_id in active_services(feed, day):
                    for n in self.timetable.by_service.get((number, service_id), ()):
                        pattern = self.view.patterns[n]
                        if (
                            pattern.departures[0][0] + offset <= self.end
                            and pattern.arrivals[-1][-1] + offset >= self.start
                        ):
                            runs_of[n].append(len(runs))
                            runs.append(Run(pattern, offset, day))
        return runs, runs_of

    def link(self, distance: float) -> Link:
        return Link(walk_seconds(distance, self.pace), whole_metres(distance))

    def boardings(self, stop: int) -> list[Boarding]:
        if (found := self._boardings.get(stop)) is None:
            found = self._boardings[stop] = [
                (run, position, self.runs[run].pattern.departures[position])
                for pattern, position in self.view.boardings[stop]
                for run in self._runs_of.get(pattern, ())
            ]
        return found

    def alightings(self, stop: int) -> list[Boarding]:
        """Where rides may end at a stop, with the arrivals there."""
        if (found := self._alightings.get(stop)) is None:
            found = self._alightings[stop] = []
            for number, reversed_position in self.opposite.boardings[stop]:
                position = (
                    -1 - reversed_position + len(self.view.patterns[number].stops)
                )
                arrivals = self.view.patterns[number].arrivals[position]
                for run in self._runs_of.get(number, ()):
                    found.append((run, position, arrivals))
        return found
