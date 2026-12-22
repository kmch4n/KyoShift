"""Compare real journeys with the raw files, the rules and another search."""

import math
import os
import random
import time
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import cache
from itertools import pairwise, permutations
from pathlib import Path
from zoneinfo import ZoneInfo

import raw_feeds
from reference.scan import Scan, first_option_problem
from reference.search import CHANGE_WALK_M, MAX_RIDES, PLACE_WALK_M, Trip
from reference.search import Request as Wanted

from kyoshift.adapters.gtfs import read_feed
from kyoshift.domain.journeys import (
    Option,
    Request,
    RideLeg,
    VisitLeg,
    WaitLeg,
    WalkLeg,
    search,
)
from kyoshift.domain.network import Place, prepare
from kyoshift.domain.stops import StopGroup, group_stops
from kyoshift.feeds import FEEDS

type Labels = tuple[dict[str, str], dict[tuple[str, str, int], str]]

TOKYO = ZoneInfo("Asia/Tokyo")
REQUESTS = 200
USUAL_SECONDS = 0.5  # For 95% of requests.
SLOWEST_SECONDS = 2.0
SUBWAYS = {"kyoto-city-subway"}
BUSY = {
    *("京都", "京都駅前", "四条", "四条河原町", "烏丸御池", "今出川", "北大路"),
    *("清水道", "祇園", "金閣寺道", "銀閣寺道", "東山三条", "二条城前", "嵐山"),
}


@dataclass(frozen=True)
class Case:
    day: date
    request: Request

    def __str__(self) -> str:
        """Enough to repeat the request, without any timetable data."""
        kind = "arrive by" if self.request.arrive_by else "depart after"
        return f"{kind} {self.request.time:%Y-%m-%d %H:%M} {self.request.places}"


load_feed = cache(read_feed)  # The checks share the slow part.


def cases(groups: list[StopGroup], days: list[date]) -> Iterator[Case]:
    rng = random.Random(20261222)
    busy = [group for group in groups if group.name in BUSY]
    for day in days:
        for number in range(math.ceil(REQUESTS / len(days))):
            visits = rng.choice((0, 0, 1, 1, 2, 3, 3))
            pool = busy if number % 2 else groups
            chosen = [rng.choice(pool) for _ in range(visits + 2)]
            places: list[Place] = [
                frozenset((stop.latitude, stop.longitude) for stop in group.platforms)
                for group in chosen
            ]
            if rng.random() < 0.2:  # A point near the stop, not a stop itself.
                latitude, longitude = min(places[-1])
                places[-1] = frozenset({(latitude + 0.002, longitude - 0.001)})
            midnight = datetime(day.year, day.month, day.day, tzinfo=TOKYO)
            # Mostly daytime; evenings can mean waiting for the next morning.
            first, last = ((0, 24), (17, 22), (7, 22), (7, 22), (7, 22))[number % 5]
            minute = rng.randrange(first * 60, last * 60)
            stays = tuple(rng.choice((5, 15, 30, 90, 240)) for _ in range(visits))
            yield Case(
                day,
                Request(
                    places=tuple(places),
                    time=midnight + timedelta(minutes=minute),
                    visit_minutes=stays,
                    arrive_by=rng.random() < 0.4,
                    pace=rng.choice(("normal", "slow")),
                    limit=rng.choice((1, 3, 5)),
                ),
            )


def check_journeys(feeds: Path, day: date) -> list[str]:
    saturday = day + timedelta(days=(5 - day.weekday()) % 7 or 7)
    days = sorted({day, saturday, date(2027, 1, 1), date(2027, 3, 22)})
    loaded = [load_feed(feeds / feed_id / "feed.zip", feed_id) for feed_id in FEEDS]
    groups = [group for feed in loaded for group in group_stops(feed)]
    timetable = prepare(loaded)

    answers: list[tuple[Case, tuple[Option, ...]]] = []
    seconds: list[float] = []
    for case in cases(groups, days):
        started = time.perf_counter()
        options = search(timetable, case.request)
        seconds.append(time.perf_counter() - started)
        answers.append((case, options))
    seconds.sort()
    usual, slowest = seconds[int(len(seconds) * 0.95) - 1], seconds[-1]
    found = sum(bool(options) for _, options in answers)
    print(f"{len(answers)} requests, {found} with options")
    print(f"95% within {usual:.3f} s, slowest {slowest:.3f} s")

    problems = []
    if usual > USUAL_SECONDS or slowest > SLOWEST_SECONDS:
        problems.append(f"too slow: 95% within {usual:.3f} s, slowest {slowest:.3f} s")
    if found < len(answers) * 0.8:
        problems.append(f"only {found} of {len(answers)} requests had options")
    parts = [[answer for answer in answers if answer[0].day == d] for d in days]
    with ProcessPoolExecutor(min(len(days), os.cpu_count() or 1)) as pool:
        for part in pool.map(verify, [feeds] * len(days), days, parts):
            problems += part
    return problems


def verify(
    feeds: Path, day: date, answers: list[tuple[Case, tuple[Option, ...]]]
) -> list[str]:
    network = raw_feeds.raw_network([feeds / id for id in FEEDS], day, SUBWAYS)
    trips = {trip.id: trip for trip in network.trips}
    labels = {id: raw_feeds.raw_labels(feeds / id) for id in FEEDS}
    platforms = {id: raw_feeds.raw_platforms(feeds / id) for id in FEEDS}
    scans = cache(lambda pace: Scan(network, pace))
    midnight = datetime(day.year, day.month, day.day, tzinfo=TOKYO)

    def clock(moment: datetime) -> int:
        return int((moment - midnight).total_seconds())

    problems = []
    for case, options in answers:
        request = case.request
        scan = scans(request.pace)
        wanted = Wanted(
            request.places,
            request.visit_minutes,
            "arrive_by" if request.arrive_by else "depart_after",
            clock(request.time),
            request.pace,
        )
        best = None
        if options:
            first = options[0]
            best = clock(first.departure if request.arrive_by else first.arrival)
        found = [first_option_problem(scan, wanted, best)]
        found.append(_order_problem(options, request))
        for option in options:
            found.append(_option_problem(option, case, scan, trips))
            found.append(_label_problem(option, labels))
            found.append(_platform_problem(option, platforms))
        problems += [f"{case}: {problem}" for problem in found if problem]
    return problems


def _order_problem(options: tuple[Option, ...], request: Request) -> str | None:
    values = []
    for option in options:
        leave, arrive = -option.departure.timestamp(), option.arrival.timestamp()
        first = (leave, arrive) if request.arrive_by else (arrive, leave)
        values.append((*first, option.rides, option.walking_m))
    if len(values) > request.limit or any(a >= b for a, b in pairwise(values)):
        return "options are too many, repeated or out of order"
    for a, b in permutations(values, 2):
        if all(x <= y for x, y in zip(a, b, strict=True)):
            return "an option is no better than another in any way"
    return None


def _label_problem(option: Option, labels: dict[str, Labels]) -> str | None:
    for leg in option.legs:
        if isinstance(leg, RideLeg):
            names, signs = labels[leg.feed_id]
            midnight = datetime.combine(leg.service_day, datetime.min.time(), TOKYO)
            start = int((leg.departure - midnight).total_seconds())
            sign = signs.get((leg.trip_id, leg.board.stop.id, start))
            if (leg.route_name, leg.headsign or "") != (names.get(leg.trip_id), sign):
                return "route name or headsign differs from the raw files"
    return None


def _platform_problem(
    option: Option, platforms: dict[str, dict[str, tuple[str, str]]]
) -> str | None:
    for leg in option.legs:
        if isinstance(leg, RideLeg):
            for platform in (leg.board, leg.alight):
                shown = platform.stop.name, platform.stop.platform or ""
                if shown != platforms[leg.feed_id].get(platform.stop.id):
                    return "stop name or platform differs from the raw files"
    return None


def _option_problem(
    option: Option, case: Case, scan: Scan, trips: dict[str, Trip]
) -> str | None:
    """Follow the legs from the request alone, trusting nothing they claim."""
    request = case.request
    midnight = datetime(case.day.year, case.day.month, case.day.day, tzinfo=TOKYO)
    now = option.departure
    last: tuple[str, datetime] | None = None  # Last stop got off at, and when.
    here: str | Place = request.places[0]  # The stop or requested place stood at.
    place = rides = total_rides = metres = 0

    for number, leg in enumerate(option.legs):
        if leg.departure != now or leg.arrival < now:
            return "legs do not follow each other"
        now = leg.arrival
        if isinstance(leg, RideLeg):
            board, alight = leg.board.id, leg.alight.id
            trip = trips.get(f"{leg.feed_id}:{leg.trip_id}")
            day = (leg.service_day - case.day).days
            if trip is None or day not in trip.days:
                return "trip does not run on that service day"
            start = int((leg.departure - midnight).total_seconds()) - day * 86_400
            end = int((leg.arrival - midnight).total_seconds()) - day * 86_400
            if not any(
                on.stop == board
                and on.departure == start
                and on.board
                and any(
                    off.stop == alight and off.arrival == end and off.alight
                    for off in trip.calls[n + 1 :]
                )
                for n, on in enumerate(trip.calls)
            ):
                return "ride is not in the raw timetable"
            joined = isinstance(here, str) and scan.same(here, board)
            if not joined and scan.distance(here, board) > 0:
                return "ride starts away from the traveller"
            if last is not None:
                needed = timedelta(seconds=scan.change(last[0], board))
                if leg.departure < last[1] + needed:
                    return "change is too short"
            last, here = (alight, leg.arrival), alight
            rides, total_rides = rides + 1, total_rides + 1
            if rides > MAX_RIDES:
                return "too many rides"
        elif isinstance(leg, WalkLeg):
            target = request.places[min(place + 1, len(request.places) - 1)]
            start_id = leg.start.id if leg.start else None
            end_id = leg.end.id if leg.end else None
            if (start_id or request.places[place]) != here:
                return "walk starts elsewhere"
            there = end_id or target
            distance = scan.distance(here, there)
            limit = CHANGE_WALK_M if start_id and end_id else PLACE_WALK_M
            if distance > limit or leg.metres != math.ceil(round(distance, 6)):
                return "walk has a wrong distance"
            if (leg.arrival - leg.departure).total_seconds() != scan.walk(distance):
                return "walk has a wrong duration"
            metres += leg.metres
            here = there
        elif isinstance(leg, WaitLeg):
            following = option.legs[number + 1 : number + 2]
            if leg.arrival == leg.departure or not total_rides:
                return "wait is empty or before the first ride"
            if not isinstance(following[0] if following else None, RideLeg):
                return "wait does not end with a ride"
        elif isinstance(leg, VisitLeg):
            if leg.visit != place:
                return "visits are out of order"
            if scan.distance(here, request.places[place + 1]) > 0:
                return "visit is away from its place"
            if leg.arrival - leg.departure != timedelta(
                minutes=request.visit_minutes[place]
            ):
                return "visit has a wrong duration"
            place, rides, here = place + 1, 0, request.places[place + 1]

    if place != len(request.visit_minutes):
        return "a visit is missing"
    if scan.distance(here, request.places[-1]) > 0:
        return "journey ends away from the destination"
    if (now, total_rides, metres) != (option.arrival, option.rides, option.walking_m):
        return "totals differ from the legs"
    if request.arrive_by:
        inside = request.time - timedelta(days=1) <= option.departure
        inside = inside and option.arrival <= request.time
    else:
        inside = request.time <= option.departure
        inside = inside and option.arrival <= request.time + timedelta(days=1)
    return None if inside else "journey is outside the window"
