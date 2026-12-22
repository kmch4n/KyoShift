"""The one journey to return for given values: the smallest sequence of IDs.

The search keeps values, not journeys, and may drop a part of the wanted one in
favour of an equally good part. This looks at every journey with exactly the
given values, from the far end back. The labels kept by the search tell which
stops, rides and distances can still lead to the other end.
"""

from bisect import bisect_left, bisect_right
from datetime import date
from typing import NamedTuple

from kyoshift.domain.query import MAX_RIDES, Query
from kyoshift.domain.rounds import Label, Rounds
from kyoshift.domain.timetable import Trip


class Ride(NamedTuple):
    segment: int
    day: date
    feed: int
    trip: Trip
    board: int  # Call numbers.
    alight: int


class _Trace(NamedTuple):
    """Rides with their sort key: all IDs first, the rest only to settle ties."""

    ids: tuple[str, ...]
    ties: tuple[tuple[int, date, int, int], ...]
    rides: tuple[Ride, ...]


class Tracer:
    """Works in a query of the opposite direction to that of the rounds."""

    def __init__(self, query: Query, rounds: Rounds, values: Label) -> None:
        self.query = query
        self.rounds = rounds
        self.values = values
        self.known: dict[tuple[int, ...], _Trace | None] = {}

    def rides(self) -> tuple[Ride, ...]:
        query, values = self.query, self.values
        if not values.rides:
            return ()
        best: _Trace | None = None
        for i in range(query.segments):
            if not (lead := query.links.get((0, i))):
                break
            for stop, link in query.near[i].items():
                time = -values.time + lead.seconds + link.seconds
                left = values.metres - lead.metres - link.metres
                if left >= 0:
                    trace = self._board(i, 0, stop, time, time, values.rides, left)
                    best = _smaller(best, trace)
        assert best is not None
        return best.rides

    def _reachable(self, bag: list[Label], time: int, rides: int, left: int) -> int:
        """Last clock at which the kept labels still meet this journey, or `time`
        less one when none does."""
        return max(
            (
                -t
                for t, d, r, m, _ in bag
                if -t >= time and d <= self.values.lateness and r <= rides and m <= left
            ),
            default=time - 1,
        )

    def _change(
        self, i: int, used: int, stop: int, ready: int, rides: int, left: int
    ) -> _Trace | None:
        bag = self.rounds.arrived[-1 - i].get(stop, [])
        until = self._reachable(bag, ready, rides, left)
        if until < ready:
            return None
        return self._board(i, used, stop, ready, until, rides, left)

    def _board(
        self,
        i: int,
        used: int,
        stop: int,
        ready: int,
        until: int,
        rides: int,
        left: int,
    ) -> _Trace | None:
        """Best rest when boarding at a stop between two clocks."""
        best: _Trace | None = None
        for run, position, departures in self.query.boardings(stop):
            offset = self.query.runs[run].offset
            first = bisect_left(departures, ready - offset)
            last = bisect_right(departures, until - offset)
            for trip in range(first, last):
                trace = self._ride(i, used, run, position, trip, rides, left)
                best = _smaller(best, trace)
        return best

    def _ride(
        self, i: int, used: int, run: int, start: int, trip: int, rides: int, left: int
    ) -> _Trace | None:
        key = (i, used, run, start, trip, rides, left)
        if key in self.known:
            return self.known[key]
        pattern, offset, day = self.query.runs[run]
        best: _Trace | None = None
        for position in range(start + 1, len(pattern.stops)):
            stop = pattern.stops[position]
            time = pattern.arrivals[position][trip] + offset
            if not pattern.can_alight[position]:
                continue
            if time > self.values.lateness:
                break
            rest = self._alight(i, used, stop, time, rides - 1, left)
            if rest is None:
                continue
            best = _smaller(best, self._join(i, run, trip, start, position, day, rest))
        self.known[key] = best
        return best

    def _alight(
        self, i: int, used: int, stop: int, time: int, rides: int, left: int
    ) -> _Trace | None:
        key = (i, used, stop, time, rides, left)
        if key in self.known:
            return self.known[key]
        query = self.query
        best: _Trace | None = None
        egress = query.near[i + 1].get(stop)
        if not rides:
            link = query.links.get((i + 1, query.segments))
            if (
                egress
                and link
                and time + egress.seconds + link.seconds == self.values.lateness
                and egress.metres + link.metres == left
            ):
                best = _Trace((), (), ())
            self.known[key] = best
            return best
        bag = self.rounds.ready[-1 - i].get(stop, [])
        if self._reachable(bag, time, rides, left) < time:
            self.known[key] = None
            return None
        if used + 1 < MAX_RIDES:
            for b, metres, seconds in query.view.changes[stop]:
                ready = time + seconds[query.pace]
                best = _smaller(
                    best,
                    self._change(i, used + 1, b, ready, rides, left - metres),
                )
        for j in range(i + 1, query.segments):
            if not egress or not (link := query.links.get((i + 1, j))):
                break
            exceptions = query.exceptions[i, j].get(stop, {})
            for b, access in query.near[j].items():
                ready = time + max(
                    egress.seconds + link.seconds + access.seconds,
                    exceptions.get(b, 0),
                )
                metres = egress.metres + link.metres + access.metres
                best = _smaller(
                    best, self._change(j, 0, b, ready, rides, left - metres)
                )
        self.known[key] = best
        return best

    def _join(
        self,
        i: int,
        run: int,
        trip: int,
        board: int,
        alight: int,
        day: date,
        rest: _Trace,
    ) -> _Trace:
        query = self.query
        pattern = query.runs[run].pattern
        if query.mirrored:
            last = len(pattern.stops) - 1
            board, alight = last - alight, last - board
            i = query.segments - 1 - i
        chosen = pattern.trips[trip]
        feed_id = query.timetable.feeds[pattern.feed].id
        ids = (
            f"{feed_id}:{chosen.id}",
            f"{feed_id}:{chosen.calls[board].stop_id}",
            f"{feed_id}:{chosen.calls[alight].stop_id}",
        )
        tie = (i, day, board, alight)
        ride = Ride(i, day, pattern.feed, chosen, board, alight)
        if query.mirrored:
            return _Trace(rest.ids + ids, (*rest.ties, tie), (*rest.rides, ride))
        return _Trace(ids + rest.ids, (tie, *rest.ties), (ride, *rest.rides))


def _smaller(a: _Trace | None, b: _Trace | None) -> _Trace | None:
    if a is None or b is None:
        return a or b
    return min(a, b, key=lambda trace: trace[:2])
