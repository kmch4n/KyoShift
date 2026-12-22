"""Exact journey search over a prepared timetable.

`rounds` finds the values of the best options, `tracing` picks the journey to
show for each, and this module turns it into legs.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from kyoshift.domain.network import Platform, PreparedTimetable, gap
from kyoshift.domain.query import Link, Query, Request
from kyoshift.domain.rounds import Rounds, SearchTooLarge
from kyoshift.domain.tracing import Ride, Tracer

__all__ = [
    "Leg",
    "Option",
    "Request",
    "RideLeg",
    "SearchTooLarge",
    "VisitLeg",
    "WaitLeg",
    "WalkLeg",
    "search",
]


@dataclass(frozen=True, slots=True)
class RideLeg:
    departure: datetime
    arrival: datetime
    feed_id: str
    trip_id: str
    service_day: date
    route_name: str
    headsign: str | None
    board: Platform
    alight: Platform


@dataclass(frozen=True, slots=True)
class WalkLeg:
    """A walk; an end without a platform is the requested place."""

    departure: datetime
    arrival: datetime
    metres: int
    start: Platform | None
    end: Platform | None


@dataclass(frozen=True, slots=True)
class WaitLeg:
    departure: datetime
    arrival: datetime


@dataclass(frozen=True, slots=True)
class VisitLeg:
    departure: datetime
    arrival: datetime
    visit: int  # Position in the request's visits.


type Leg = RideLeg | WalkLeg | WaitLeg | VisitLeg


@dataclass(frozen=True, slots=True)
class Option:
    departure: datetime
    arrival: datetime
    rides: int
    walking_m: int
    legs: tuple[Leg, ...]


def search(timetable: PreparedTimetable, request: Request) -> tuple[Option, ...]:
    """Return the best options in order; empty when nothing fits the window.

    Raises SearchTooLarge rather than leaving any option out.
    """
    forward = Query(timetable, request, mirrored=False)
    mirrored = Query(timetable, request, mirrored=True)
    query, opposite = (forward, mirrored) if request.arrive_by else (mirrored, forward)
    rounds = Rounds(query, opposite)
    options = []
    for values in rounds.best(request.limit):
        departure, arrival = -values.lateness, values.time
        if query.mirrored:
            departure, arrival = -arrival, -departure
        rides = Tracer(opposite, rounds, values).rides()
        options.append(
            Option(
                departure=forward.midnight + timedelta(seconds=departure),
                arrival=forward.midnight + timedelta(seconds=arrival),
                rides=values.rides,
                walking_m=values.metres,
                legs=tuple(_legs(forward, request, departure, rides)),
            )
        )
    return tuple(options)


def _legs(
    query: Query, request: Request, clock: int, rides: tuple[Ride, ...]
) -> Iterator[Leg]:
    timetable, platforms = query.timetable, query.timetable.platforms
    now = query.midnight + timedelta(seconds=clock)

    def walk(link: Link, start: int | None, end: int | None) -> Iterator[Leg]:
        nonlocal now
        if link.metres:
            left, now = now, now + timedelta(seconds=link.seconds)
            yield WalkLeg(
                departure=left,
                arrival=now,
                metres=link.metres,
                start=None if start is None else platforms[start],
                end=None if end is None else platforms[end],
            )

    for i in range(query.segments):
        at: int | None = None
        for ride in rides:
            if ride.segment != i:
                continue
            feed = timetable.feeds[ride.feed]
            midnight = query.midnight + (ride.day - query.midnight.date())
            on, off = ride.trip.calls[ride.board], ride.trip.calls[ride.alight]
            board = timetable.index[feed.id, on.stop_id]
            alight = timetable.index[feed.id, off.stop_id]
            if at is None:
                yield from walk(query.near[i][board], None, board)
            else:
                yield from walk(
                    query.link(timetable.change_metres(at, board)), at, board
                )
            departure = midnight + timedelta(seconds=on.departure)
            if now < departure:
                yield WaitLeg(now, departure)
            now = midnight + timedelta(seconds=off.arrival)
            yield RideLeg(
                departure=departure,
                arrival=now,
                feed_id=feed.id,
                trip_id=ride.trip.id,
                service_day=ride.day,
                route_name=feed.routes[ride.trip.route_id].name,
                headsign=on.headsign or ride.trip.headsign,
                board=platforms[board],
                alight=platforms[alight],
            )
            at = alight
        if at is None:
            yield from walk(query.link(gap(*query.places[i : i + 2])), None, None)
        else:
            yield from walk(query.near[i + 1][at], at, None)
        if i + 1 < query.segments:
            left, now = now, now + timedelta(minutes=request.visit_minutes[i])
            yield VisitLeg(left, now, i)
