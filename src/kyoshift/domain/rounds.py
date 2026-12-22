"""Values of the best journeys: a round-based search over trip patterns.

1. A backward pass finds, for every stop, segment and ride number, the latest
   clock from which the end is still reachable, and so the latest departure.
2. A forward pass, one ride at a time, keeps at each stop every combination of
   clock, departure, rides and walking that no other one matches or beats, and
   drops those the first pass rules out. It takes departures in steps from the
   latest back and keeps its labels between steps. Every option above the
   current step is final, so it stops as soon as enough are found.
3. When labels pile up, the first pass is repeated for every option found, to
   find the latest clocks from which a journey still ends sooner. Later steps
   leave earlier, so a label past those clocks is dropped unless it can still
   save a ride or walking.
4. When one step alone piles up labels, it starts again, looking only slightly
   past the earliest possible end, then further. Options are listed by departure
   and then by end, so once enough leave at the latest departure, none that ends
   later can come before them.
"""

import math
from bisect import bisect_left, bisect_right
from collections import defaultdict
from typing import NamedTuple

from kyoshift.domain.query import MAX_RIDES, Latest, Link, Query

STEP_SECONDS = 600
CROWD = 5_000
CROWDED_STEP = 10_000
MOST_LABELS = 60_000  # Usually one to four seconds of work.
SPREADS = (1_800, 7_200)  # Seconds past the earliest end to look at first.
NEVER = -(10**9)


class Label(NamedTuple):
    """A partial journey; smaller is better in every value."""

    time: int
    lateness: int  # Negated departure.
    rides: int
    metres: int
    used: int = 0  # Rides of the current segment, whose number is limited.


type Bags = dict[int, list[Label]]
# Labels boarding at each position, by run and trip.
type _Boarded = defaultdict[tuple[int, int], list[tuple[int, Label]]]


class _Bounds(NamedTuple):
    """Latest useful clocks, by segment and ride number, then stop."""

    board: list[list[Latest]]
    alight: list[list[Latest]]
    leave: list[int]  # Leaving each place to ride.
    departure: int
    end: int  # When the journey must be over.


class _Rival(NamedTuple):
    """A final option, which every journey still to be found must beat."""

    rides: int
    metres: int
    bounds: _Bounds  # Latest clocks whose journeys it does not rule out.


class SearchTooLarge(Exception):
    """The answer would take too much work; there is no partial answer."""


class _Crowded(Exception):
    """A step made more labels than it is worth finishing in one go."""


def _matched(bag: list[Label], label: Label) -> bool:
    time, lateness, rides, metres, used = label
    for t, d, r, m, u in bag:
        if t <= time and d <= lateness and r <= rides and m <= metres and u <= used:
            return True
    return False


def _keep(bag: list[Label], label: Label) -> bool:
    if _matched(bag, label):
        return False
    time, lateness, rides, metres, used = label
    bag[:] = [
        old
        for old in bag
        if old[0] < time
        or old[1] < lateness
        or old[2] < rides
        or old[3] < metres
        or old[4] < used
    ]
    bag.append(label)
    return True


def _bounds(query: Query, end: int) -> _Bounds:
    near, links = query.near, query.links
    start, count = query.start, query.segments
    board: list[list[Latest]] = [[{}, {}, {}] for _ in range(count)]
    alight: list[list[Latest]] = [[{}, {}, {}] for _ in range(count)]
    leave = [NEVER] * count + [end]
    for i in reversed(range(count)):
        finish = max(
            leave[j] - links[i + 1, j].seconds
            for j in range(i + 1, count + 1)
            if (i + 1, j) in links
        )
        for used in reversed(range(MAX_RIDES)):
            latest = {stop: finish - link.seconds for stop, link in near[i + 1].items()}
            if used + 1 < MAX_RIDES:
                _before_changes(query, board[i][used + 1], latest)
            latest = {a: time for a, time in latest.items() if time >= start}
            alight[i][used] = latest
            board[i][used] = _latest_boardings(query, latest)
        leave[i] = max(
            (
                board[i][0].get(stop, NEVER) - link.seconds
                for stop, link in near[i].items()
            ),
            default=NEVER,
        )
    departure = max(
        leave[j] - links[0, j].seconds for j in range(count + 1) if (0, j) in links
    )
    return _Bounds(board, alight, leave, departure, end)


def _before_changes(query: Query, board: Latest, latest: Latest) -> None:
    """Raise the latest arrivals to those that still catch a next ride."""
    pace, changes = query.pace, query.opposite.changes
    for b, time in board.items():
        for a, _, seconds in changes[b]:
            before = time - seconds[pace]
            if before > latest.get(a, NEVER):
                latest[a] = before


def _latest_boardings(query: Query, alight: Latest) -> Latest:
    start, runs = query.start, query.runs
    # The last trip in time for each place where a run is worth leaving.
    useful: defaultdict[int, dict[int, int]] = defaultdict(dict)
    for stop, time in alight.items():
        for run, position, arrivals in query.alightings(stop):
            trip = bisect_right(arrivals, time - runs[run].offset) - 1
            if trip >= 0:
                useful[run][position] = trip
    latest: Latest = {}
    for run, trips in useful.items():
        pattern, offset, _ = runs[run]
        trip = -1
        for position in range(max(trips), -1, -1):
            if trip >= 0 and pattern.can_board[position]:
                time = pattern.departures[position][trip] + offset
                if time >= start and time > latest.get(pattern.stops[position], NEVER):
                    latest[pattern.stops[position]] = time
            trip = max(trip, trips.get(position, -1))
    return latest


def _copy(segments: list[Bags]) -> list[Bags]:
    return [{stop: bag[:] for stop, bag in bags.items()} for bags in segments]


class Rounds:
    def __init__(self, query: Query, opposite: Query) -> None:
        self.query, self.opposite = query, opposite
        self.bounds = _bounds(query, query.end)
        self.ends: dict[int, _Bounds] = {}
        self.work = 0  # Labels made so far.
        self.spare: float = CROWDED_STEP  # Labels this step may still make.
        segments = range(query.segments)
        self.rivals: list[_Rival] = []
        self.rides_after = [self._rides_after(i) for i in segments]
        self.found: list[Label] = []
        # Labels ready to leave a place, ready to board and arrived, by segment.
        self.at_place: list[list[Label]] = [[] for _ in segments]
        self.ready: list[Bags] = [{} for _ in segments]
        self.arrived: list[Bags] = [{} for _ in segments]
        # Those of the current step that have yet to go on.
        self.fresh_at_place: list[list[Label]] = [[] for _ in segments]
        self.fresh_ready: list[list[tuple[int, Label]]] = [[] for _ in segments]

    def best(self, limit: int) -> list[Label]:
        """Return the first values in order, latest departure first."""
        start, before = self.query.start, self.bounds.departure + 1
        while len(self.found) < limit and before > start:
            cutoff = max(start, before - STEP_SECONDS)
            self._search(cutoff, before, limit)
            # Skip hours without service, such as the night, in one step.
            before = self._departure_before(cutoff) + 1
            if len(self.found) < limit and before > start and self._is_crowded():
                self.rivals = [
                    self._rival(label, label.time - 1) for label in self.found
                ]
        self.found.sort(key=lambda v: (v.lateness, v.time, v.rides, v.metres))
        return self.found[:limit]

    def _search(self, cutoff: int, before: int, limit: int) -> None:
        """Take one step, in parts by when the journey ends if it is crowded."""
        query, bounds, rivals = self.query, self.bounds, self.rivals
        found, at_place = self.found[:], [bag[:] for bag in self.at_place]
        ready, arrived = _copy(self.ready), _copy(self.arrived)

        def again(end_bounds: _Bounds) -> None:
            self.found, self.at_place = found[:], [bag[:] for bag in at_place]
            self.ready, self.arrived = _copy(ready), _copy(arrived)
            self.fresh_at_place = [[] for _ in at_place]
            self.fresh_ready = [[] for _ in at_place]
            self.bounds, self.spare = end_bounds, math.inf
            self._step(cutoff, before)
            self.bounds = bounds

        self.spare = CROWDED_STEP
        try:
            self._step(cutoff, before)
            return
        except _Crowded:
            pass
        latest = before - 1
        earliest = -_bounds(self.opposite, -latest).departure
        for spread in SPREADS:
            if (end := earliest + spread) >= query.end:
                break
            again(_bounds(query, end))
            leading = [label for label in self.found if -label.lateness >= latest]
            if len(leading) >= limit:
                return
            # Nothing leaves later than these, so they rule out what ends later.
            # They must be found again, as their labels are needed for tracing.
            self.rivals = rivals + [
                self._rival(label, label.time)
                for label in leading
                if label not in found
            ]
        again(bounds)

    def _rival(self, label: Label, end: int) -> _Rival:
        """An option that rules out journeys ending after a clock."""
        if end not in self.ends:
            self.ends[end] = _bounds(self.query, end)
        return _Rival(label.rides, label.metres, self.ends[end])

    def _is_crowded(self) -> bool:
        """Whether handling more labels would cost more than ruling them out."""
        bags = (bag for ready in self.ready for bag in ready.values())
        return sum(map(len, bags)) > CROWD

    def _rides_after(self, i: int) -> int:
        """The fewest rides that can follow once segment `i` is done."""
        query, fewest = self.query, [0] * (self.query.segments + 1)
        for j in reversed(range(i + 1, query.segments)):
            walks = [
                k for k in range(j + 1, query.segments + 1) if (j, k) in query.links
            ]
            fewest[j] = min([1 + fewest[j + 1], *(fewest[k] for k in walks)])
        return min(
            fewest[k]
            for k in range(i + 1, query.segments + 1)
            if (i + 1, k) in query.links
        )

    def _beaten(self, i: int, stop: int, label: Label, board: bool) -> bool:
        """Whether no way on from here can beat every option already final."""
        time, _, rides, metres, used = label
        for rival in self.rivals:
            if (
                metres < rival.metres
                or rides + self.rides_after[i] + board < rival.rides
            ):
                continue
            bounds = rival.bounds.board if board else rival.bounds.alight
            if time > bounds[i][used - (not board)].get(stop, NEVER):
                return True
        return False

    def _departure_before(self, cutoff: int) -> int:
        """The latest time before the cutoff to set out, on foot or to ride."""
        query, found = self.query, self.query.start - 1
        if walk := query.links.get((0, query.segments)):
            if query.start <= query.end - walk.seconds < cutoff:
                found = query.end - walk.seconds
        for i in range(query.segments):
            if not (lead := query.links.get((0, i))):
                break
            for stop, link in query.near[i].items():
                seconds = lead.seconds + link.seconds
                until = self.bounds.board[i][0].get(stop, NEVER)
                until = min(until, cutoff + seconds - 1)
                for run, _, departures in query.boardings(stop):
                    offset = query.runs[run].offset
                    trip = bisect_right(departures, until - offset) - 1
                    if trip >= 0:
                        found = max(found, departures[trip] + offset - seconds)
        return found

    def _step(self, cutoff: int, before: int) -> None:
        """Find every option that departs from the cutoff until `before`."""
        query = self.query
        if walk := query.links.get((0, query.segments)):
            departure = query.end - walk.seconds
            if cutoff <= departure < before and query.end <= self.bounds.end:
                _keep(self.found, Label(query.end, -departure, 0, walk.metres))
        for i in range(query.segments):
            for label in self.fresh_at_place[i]:
                if label in self.at_place[i]:
                    for stop, link in query.near[i].items():
                        self._make_ready(i, stop, label, link)
            self.fresh_at_place[i] = []
            boarded = self._first_boardings(i, cutoff, before)
            for stop, label in self._segment(i, boarded):
                if label in self.arrived[i][stop]:
                    self._visit(i, stop, label)

    def _make_ready(self, i: int, stop: int, label: Label, link: Link) -> None:
        """Bring a label to a stop, unless no useful trip leaves after that."""
        t, d, r, m, used = label
        time = t + link.seconds
        if time <= self.bounds.board[i][used].get(stop, NEVER):
            moved = Label(time, d, r, m + link.metres, used)
            if self._beaten(i, stop, moved, board=True):
                return
            if _keep(self.ready[i].setdefault(stop, []), moved):
                self.fresh_ready[i].append((stop, moved))
                self._count()
                self.spare -= 1
                if self.spare < 0:
                    raise _Crowded

    def _count(self) -> None:
        self.work += 1
        if self.work > MOST_LABELS:
            raise SearchTooLarge

    def _first_boardings(self, i: int, cutoff: int, before: int) -> _Boarded:
        """Board every trip that starts a journey after walking to place `i`."""
        query, latest = self.query, self.bounds.board[i][0]
        boarded: _Boarded = defaultdict(list)
        if not (lead := query.links.get((0, i))):
            return boarded
        for stop, link in query.near[i].items():
            if stop not in latest:
                continue
            seconds, metres = lead.seconds + link.seconds, lead.metres + link.metres
            until = min(latest[stop], before + seconds - 1)
            for run, position, departures in query.boardings(stop):
                offset = query.runs[run].offset
                first = bisect_left(departures, cutoff + seconds - offset)
                last = bisect_right(departures, until - offset)
                for trip in range(first, last):
                    time = departures[trip] + offset
                    label = Label(time, seconds - time, 0, metres)
                    boarded[run, trip].append((position, label))
        return boarded

    def _segment(self, i: int, boarded: _Boarded) -> list[tuple[int, Label]]:
        """Ride up to three times; return the new labels at the stops reached."""
        query = self.query
        pace = query.pace
        arrived: list[tuple[int, Label]] = []
        for used in range(MAX_RIDES):
            fresh, self.fresh_ready[i] = self.fresh_ready[i], []
            for stop, label in fresh:
                if label not in self.ready[i][stop]:
                    continue
                for run, position, departures in query.boardings(stop):
                    trip = bisect_left(departures, label.time - query.runs[run].offset)
                    if trip < len(departures):
                        boarded[run, trip].append((position, label))
            reached = self._ride(i, boarded, self.bounds.alight[i][used])
            arrived += reached
            if used + 1 == MAX_RIDES:
                break
            for stop, label in reached:
                if label in self.arrived[i][stop]:
                    for b, metres, seconds in query.view.changes[stop]:
                        self._make_ready(i, b, label, Link(seconds[pace], metres))
            boarded = defaultdict(list)
        return arrived

    def _ride(
        self, i: int, boarded: _Boarded, latest: Latest
    ) -> list[tuple[int, Label]]:
        reached: list[tuple[int, Label]] = []
        for (run, trip), entries in boarded.items():
            pattern, offset, _ = self.query.runs[run]
            entries.sort()
            on_board: list[Label] = []
            waiting = 0
            for position in range(entries[0][0], len(pattern.stops)):
                stop = pattern.stops[position]
                if on_board and pattern.can_alight[position] and stop in latest:
                    time = pattern.arrivals[position][trip] + offset
                    if time <= latest[stop]:
                        bag = self.arrived[i].setdefault(stop, [])
                        for riding in on_board:
                            label = riding._replace(time=time)
                            if _matched(self.found, label) or self._beaten(
                                i, stop, label, board=False
                            ):
                                continue
                            if _keep(bag, label):
                                reached.append((stop, label))
                                self._count()
                                self._complete(i, stop, label)
                while waiting < len(entries) and entries[waiting][0] == position:
                    _, d, r, m, used = entries[waiting][1]
                    _keep(on_board, Label(0, d, r + 1, m, used + 1))
                    waiting += 1
        return reached

    def _complete(self, i: int, stop: int, label: Label) -> None:
        """Record the journey when the rest can be walked."""
        link = self.query.links.get((i + 1, self.query.segments))
        egress = self.query.near[i + 1].get(stop)
        if link and egress:
            t, d, r, m, _ = label
            time = t + egress.seconds + link.seconds
            if time <= self.bounds.end:
                _keep(self.found, Label(time, d, r, m + egress.metres + link.metres))

    def _visit(self, i: int, stop: int, label: Label) -> None:
        """Carry a label through the next visits to where riding resumes."""
        query = self.query
        if not (egress := query.near[i + 1].get(stop)):
            return
        t, d, r, m, _ = label
        for j in range(i + 1, query.segments):
            if not (link := query.links.get((i + 1, j))):
                break
            time = t + egress.seconds + link.seconds
            if time > self.bounds.leave[j]:
                continue
            through = Label(time, d, r, m + egress.metres + link.metres)
            if exceptions := query.exceptions[i, j].get(stop):
                for b, access in query.near[j].items():
                    seconds = max(access.seconds, t + exceptions.get(b, 0) - time)
                    self._make_ready(j, b, through, Link(seconds, access.metres))
            elif _keep(self.at_place[j], through):
                self.fresh_at_place[j].append(through)
