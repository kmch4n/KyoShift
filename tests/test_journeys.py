"""Journey search against the judge, the rules, and named cases."""

import math
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from itertools import combinations, cycle
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from reference import search as judge
from reference.generate import generate, generate_lines, generate_shuttles, place
from reference.planted import stop_at

from kyoshift.domain import rounds
from kyoshift.domain.journeys import (
    Option,
    Request,
    RideLeg,
    VisitLeg,
    WaitLeg,
    WalkLeg,
    search,
)
from kyoshift.domain.network import prepare
from kyoshift.domain.timetable import Call, Feed, Route, Service, Stop, Trip

SEEDS = 2_000
DAY = 86_400
TOKYO = ZoneInfo("Asia/Tokyo")
FIRST_DAY = date(2026, 12, 22)
MIDNIGHT = datetime(2026, 12, 22, tzinfo=TOKYO)


def to_feed(network: judge.Network, feed_id: str = "line", route_type: int = 1) -> Feed:
    """Trips that run on the same days share a service, so that they can overtake."""

    def service(days: frozenset[int]) -> str:
        return "".join(map(str, sorted(days))) or "never"

    return Feed(
        id=feed_id,
        version=None,
        valid_from=FIRST_DAY - timedelta(days=7),
        valid_to=FIRST_DAY + timedelta(days=7),
        stops={
            s.id: Stop(s.id, s.id, s.lat, s.lon, parent_station=s.station)
            for s in network.stops
        },
        routes={"r": Route("r", "Route", route_type)},
        trips={
            t.id: Trip(
                t.id,
                "r",
                service(t.days),
                "Terminus",
                tuple(
                    Call(c.stop, c.arrival, c.departure, c.board, c.alight, None)
                    for c in t.calls
                ),
            )
            for t in network.trips
        },
        services={
            service(t.days): Service(
                added=frozenset(FIRST_DAY + timedelta(days=day) for day in t.days)
            )
            for t in network.trips
        },
        minimum_changes=network.min_change,
        forbidden_changes=network.forbidden,
        untimed_calls=0,
    )


def to_request(request: judge.Request) -> Request:
    return Request(
        places=request.places,
        time=MIDNIGHT + timedelta(seconds=request.time),
        visit_minutes=request.visit_minutes,
        arrive_by=request.mode == "arrive_by",
        pace=request.pace,
        limit=request.limit,
    )


def clock(moment: datetime) -> int:
    return round((moment - MIDNIGHT).total_seconds())


def values(option: Option) -> judge.Values:
    return judge.Values(
        clock(option.departure),
        clock(option.arrival),
        option.rides,
        option.walking_m,
    )


def walk_seconds(metres: float, pace: str) -> int:
    per_minute = {"normal": 4000, "slow": 3000}[pace] / 60
    return math.ceil(round(metres * 1.3 / per_minute, 6)) * 60


def check_legs(network: judge.Network, request: judge.Request, option: Option) -> None:
    """Replay an option leg by leg, using only the network and the rules."""
    stops = {s.id: s for s in network.stops}
    trips = {t.id: t for t in network.trips}

    def same_station(a: str, b: str) -> bool:
        return a == b or None is not stops[a].station == stops[b].station

    def touching(a: judge.Place, b: judge.Place) -> bool:
        return judge.gap(a, b) < 1e-6

    begin = request.time - (DAY if request.mode == "arrive_by" else 0)
    assert begin <= clock(option.departure) <= clock(option.arrival) <= begin + DAY
    now = option.departure
    here, platform = request.places[0], None
    previous: RideLeg | None = None
    segment = used = rides = walked = 0
    for n, leg in enumerate(option.legs):
        assert leg.departure == now <= leg.arrival
        now = leg.arrival
        seconds = clock(leg.arrival) - clock(leg.departure)
        if isinstance(leg, WaitLeg):
            assert seconds > 0 and previous
            assert isinstance(option.legs[n + 1], RideLeg)
        elif isinstance(leg, VisitLeg):
            assert leg.visit == segment
            assert seconds == request.visit_minutes[segment] * 60
            segment, used = segment + 1, 0
            assert touching(here, request.places[segment])
            here, platform = request.places[segment], None
        elif isinstance(leg, WalkLeg):
            assert (leg.start and leg.start.stop.id) == platform
            platform = leg.end and leg.end.stop.id
            there = place(stops[platform]) if platform else request.places[segment + 1]
            distance = judge.gap(here, there)
            assert distance <= (400 if leg.start and leg.end else 1000)
            assert leg.metres == math.ceil(round(distance, 6)) > 0
            assert seconds == walk_seconds(distance, request.pace)
            walked += leg.metres
            here = there
        else:
            board, alight = leg.board.stop.id, leg.alight.stop.id
            assert touching(here, place(stops[board])) or (
                platform and same_station(platform, board)
            )
            day = (leg.service_day - FIRST_DAY).days
            trip = trips[leg.trip_id]
            assert day in trip.days
            on = (board, clock(leg.departure) - day * DAY, True)
            off = (alight, clock(leg.arrival) - day * DAY, True)
            assert any(
                on == (a.stop, a.departure, a.board)
                and off == (b.stop, b.arrival, b.alight)
                for a, b in combinations(trip.calls, 2)
            )
            if previous:
                last = previous.alight.stop.id
                walk = 0
                if not same_station(last, board):
                    distance = judge.gap(place(stops[last]), place(stops[board]))
                    walk = walk_seconds(distance, request.pace)
                least = max(walk + 120, network.min_change.get((last, board), 0))
                assert clock(leg.departure) - clock(previous.arrival) >= least
                assert not used or (last, board) not in network.forbidden
            previous, used, rides = leg, used + 1, rides + 1
            assert used <= 3
            here, platform = place(stops[alight]), alight
    assert now == option.arrival
    assert segment == len(request.visit_minutes)
    assert touching(here, request.places[-1])
    assert (rides, walked) == (option.rides, option.walking_m)


def test_values_equal_the_judge_and_legs_obey_the_rules() -> None:
    options = 0
    for seed in range(SEEDS):
        network, request = generate(seed)
        found = search(prepare([to_feed(network)]), to_request(request))
        assert [values(o) for o in found] == judge.solve(network, request), seed
        for option in found:
            check_legs(network, request, option)
        options += len(found)
    assert options > 1000


def test_lines_with_several_trips_equal_the_judge() -> None:
    options = 0
    for seed in range(SEEDS):
        network, request = generate_lines(seed)
        found = search(prepare([to_feed(network)]), to_request(request))
        assert [values(o) for o in found] == judge.solve(network, request), seed
        options += len(found)
    assert options > 1000


def always_crowded(monkeypatch: pytest.MonkeyPatch) -> None:
    """Small networks never pile up labels, so treat every step as if they did."""
    monkeypatch.setattr(rounds, "CROWD", -1)
    monkeypatch.setattr(rounds, "STEP_SECONDS", 60)
    monkeypatch.setattr(rounds, "CROWDED_STEP", 0)
    monkeypatch.setattr(rounds, "SPREADS", (0, 300, 900))


@pytest.mark.parametrize("step", [60, 600])
def test_shortcuts_for_crowded_searches_change_nothing(
    monkeypatch: pytest.MonkeyPatch, step: int
) -> None:
    always_crowded(monkeypatch)
    monkeypatch.setattr(rounds, "STEP_SECONDS", step)
    for make in (generate, generate_lines, generate_shuttles):
        for seed in range(500):
            network, request = make(seed)
            request = replace(request, limit=1 + seed % 5)
            found = search(prepare([to_feed(network)]), to_request(request))
            assert [values(o) for o in found] == judge.solve(network, request), seed
            for option in found:
                check_legs(network, request, option)


class _Listing(judge._Search):
    """The judge, also noting the IDs of every journey behind each value."""

    def __init__(self, network: judge.Network, request: judge.Request) -> None:
        super().__init__(network, request)
        self.trip_ids = [trip.id for trip in network.trips for _ in trip.days]
        self.path: list[tuple[str, str]] = []
        self.alighted: list[str] = []
        self.ids: dict[judge.Values, set[tuple[str, ...]]] = {}

    def ride(
        self, at: int, state: judge.State, run: int, index: int, used: int
    ) -> None:
        self.path.append((self.trip_ids[run], self.runs[run][index][0].stop))
        if state.alighted:
            self.alighted.append(state.alighted.stop)
        super().ride(at, state, run, index, used)
        self.path.pop()
        if state.alighted:
            self.alighted.pop()

    def arrive(self, at: int, state: judge.State) -> None:
        if at < len(self.request.places) - 1:
            super().arrive(at, state)
            return
        known, self.found = self.found, set()
        super().arrive(at, state)
        ends = [*self.alighted, state.alighted.stop] if state.alighted else []
        ids = [
            f"line:{part}"
            for (trip, board), alight in zip(self.path, ends, strict=True)
            for part in (trip, board, alight)
        ]
        for value in self.found:
            self.ids.setdefault(value, set()).add(tuple(ids))
        self.found |= known


def ride_ids(option: Option) -> tuple[str, ...]:
    return tuple(
        part
        for leg in option.legs
        if isinstance(leg, RideLeg)
        for part in (f"{leg.feed_id}:{leg.trip_id}", leg.board.id, leg.alight.id)
    )


def test_equal_values_are_shown_with_the_smallest_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    choices = 0
    for seed in range(1000):
        if seed == 500:
            always_crowded(monkeypatch)
        network, request = generate(seed)
        # Copies under other names, sorting before and after the original.
        copies = (
            replace(trip, id=f"{name}{trip.id}")
            for trip, name in zip(network.trips, cycle("az-"), strict=False)
            if name != "-"
        )
        network = replace(network, trips=(*network.trips, *copies))
        listing = _Listing(network, request)
        expected = listing.solve()
        found = search(prepare([to_feed(network)]), to_request(request))
        assert [values(option) for option in found] == expected, seed
        for option in found:
            candidates = listing.ids[values(option)]
            assert ride_ids(option) == min(candidates), seed
            choices += len(candidates) > 1
    assert choices > 300


def test_parent_stations_count_for_the_subway_only() -> None:
    differing = 0
    for seed in range(400):
        network, request = generate(seed)
        plain = replace(
            network, stops=tuple(replace(s, station=None) for s in network.stops)
        )
        bus = prepare([to_feed(network, route_type=3)])
        expected = judge.solve(plain, request)
        assert [values(o) for o in search(bus, to_request(request))] == expected
        differing += expected != judge.solve(network, request)
    assert differing >= 5


# Named cases. Times are minutes after midnight of the first day.

A, B, C = (stop_at(name, km * 1000) for name, km in (("a", 0), ("b", 5), ("c", 10)))


def trip(name: str, *calls: tuple[judge.Stop, int], day: int = 0) -> judge.Trip:
    return judge.Trip(
        name,
        frozenset({day}),
        tuple(judge.Call(s.id, m * 60, m * 60) for s, m in calls),
    )


def feed_of(
    *trips: judge.Trip, stops: tuple[judge.Stop, ...] = (A, B, C), feed_id: str = "line"
) -> Feed:
    return to_feed(judge.Network(stops, trips), feed_id)


def ask(*places: judge.Place, at: int = 600, **options: Any) -> Request:
    return Request(places, MIDNIGHT + timedelta(minutes=at), **options)


def brief(options: tuple[Option, ...]) -> list[tuple[int, int, int, int]]:
    return [(v[0] // 60, v[1] // 60, v[2], v[3]) for v in map(values, options)]


def test_loop_trip_boards_and_alights_at_the_right_visit() -> None:
    loop = trip("loop", (B, 600), (A, 605), (C, 610), (B, 620), (A, 630))
    found = search(prepare([feed_of(loop)]), ask(place(A), place(B)))
    assert brief(found) == [(605, 620, 1, 0)]
    found = search(prepare([feed_of(loop)]), ask(place(B), place(A)))
    assert brief(found) == [(600, 605, 1, 0), (620, 630, 1, 0)]


@pytest.mark.parametrize("arrive_by", [False, True])
def test_same_or_overlapping_group_takes_no_time(arrive_by: bool) -> None:
    timetable = prepare([feed_of()])
    for destination in (place(A, B), place(B, C)):
        found = search(timetable, ask(place(A, B), destination, arrive_by=arrive_by))
        assert brief(found) == [(600, 600, 0, 0)]
        assert found[0].legs == ()


def test_final_option_does_not_rule_out_more_rides_that_end_sooner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(rounds, "CROWD", -1)
    end = stop_at("end", 15_000)
    trips = [
        trip("direct", (A, 650), (end, 700)),
        trip("1", (A, 600), (B, 610)),
        trip("2", (B, 620), (C, 630)),
        trip("3", (C, 640), (end, 650)),
    ]
    timetable = prepare([feed_of(*trips, stops=(A, B, C, end))])
    request = ask(place(A), place(end), at=700, arrive_by=True)
    assert brief(search(timetable, request)) == [(650, 700, 1, 0), (600, 650, 3, 0)]


@pytest.mark.parametrize("arrive_by", [True, False])
def test_walk_past_the_part_searched_does_not_hide_a_sooner_journey(
    monkeypatch: pytest.MonkeyPatch, arrive_by: bool
) -> None:
    # Riding on from A ends early, so A is searched first; walking from it ends
    # after the journey by way of Q, which that first part does not reach.
    monkeypatch.setattr(rounds, "CROWDED_STEP", 0)
    spots = {"o": -9000, "d": 0, "a": 800, "q": -850, "m": 20_000, "n": 30_000}
    at = {name: stop_at(name, metres) for name, metres in spots.items()}
    rides = ["o600m602", "m604n606", "n608d610", "o600a630", "a632d640", "o600q627"]
    trips = []
    for ride in rides:
        calls: tuple[tuple[judge.Stop, int], ...]
        calls = (at[ride[0]], int(ride[1:4])), (at[ride[4]], int(ride[5:]))
        if not arrive_by:  # The same map, mirrored in time around 700.
            calls = tuple((stop, 1400 - minute) for stop, minute in calls[::-1])
        trips.append(trip(ride, *calls))
    timetable = prepare([feed_of(*trips, stops=tuple(at.values()))])
    ends = [place(at["o"]), place(at["d"])]
    request = (
        ask(*ends, at=800, arrive_by=True) if arrive_by else ask(*ends[::-1], at=600)
    )
    third = (600, 644, 1, 850) if arrive_by else (756, 800, 1, 850)
    assert brief(search(timetable, request))[2] == third


def test_walking_all_the_way_does_not_hide_a_sooner_journey(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stops = tuple(stop_at(f"g{n}", n * 950) for n in range(4))
    a, b, c, d = stops
    trips = (
        trip("1", (a, 600), (b, 601)),
        trip("2", (b, 603), (c, 604)),
        trip("3", (c, 606), (d, 607)),
    )
    timetable = prepare([feed_of(*trips, stops=stops)])
    request = ask(
        *map(place, stops),
        at=677,
        visit_minutes=(1, 1),
        arrive_by=True,
        pace="slow",
    )
    expected = search(timetable, request)
    monkeypatch.setattr(rounds, "CROWDED_STEP", 0)
    assert search(timetable, request) == expected


def test_tie_goes_to_the_smallest_trip_then_stop() -> None:
    twin = replace(B, id="b0")
    early = trip("t1", (A, 600), (B, 610), (twin, 610))
    late = trip("t2", (A, 600), (twin, 610))
    timetable = prepare([feed_of(late, early, stops=(A, B, twin))])
    (option,) = search(timetable, ask(place(A), place(B, twin)))
    assert ride_ids(option) == ("line:t1", "line:a", "line:b")


def test_used_up_ride_limit_does_not_hide_a_journey_with_rides_left() -> None:
    # Leaving at 632 reaches "s" sooner with as many rides, but three of them
    # after the visit, so it must walk on. Leaving at 600 can ride to the end.
    origin, one, two, visit, x, y, s = (
        stop_at(name, n * 5000)
        for n, name in enumerate(("o", "1", "2", "v", "x", "y", "s"))
    )
    end = stop_at("end", 30_900)
    trips = [
        trip("1", (origin, 600), (one, 605)),
        trip("2", (one, 610), (two, 615)),
        trip("3", (two, 620), (visit, 630)),
        trip("4", (visit, 640), (s, 700)),
        trip("5", (origin, 632), (visit, 645)),
        trip("6", (visit, 650), (x, 655)),
        trip("7", (x, 660), (y, 665)),
        trip("8", (y, 670), (s, 690)),
        trip("9", (s, 710), (end, 720)),
    ]
    feed = feed_of(*trips, stops=(origin, one, two, visit, x, y, s, end))
    request = ask(
        *(place(origin), place(visit), place(end)),
        at=720,
        visit_minutes=(1,),
        arrive_by=True,
    )
    assert brief(search(prepare([feed]), request)) == [
        (632, 708, 4, 900),
        (600, 720, 5, 0),
    ]


def test_legs_carry_everything_needed_to_follow_them() -> None:
    near = stop_at("near", 5300)
    first = trip("1", (A, 610), (B, 620))
    second = trip("2", (near, 660), (C, 670))
    feed = feed_of(first, second, stops=(A, B, C, near))
    calls = feed.trips["2"].calls
    signed = replace(
        feed.trips["2"], calls=(calls[0]._replace(headsign="Via C"), *calls[1:])
    )
    feed = replace(feed, trips={**feed.trips, "2": signed})
    start = frozenset({(stop_at("", -500).lat, A.lon)})
    (option,) = search(
        prepare([feed]), ask(start, place(B, near), place(C), visit_minutes=(30,))
    )
    legs = [
        (type(leg), *(clock(t) // 60 for t in (leg.departure, leg.arrival)))
        for leg in option.legs
    ]
    assert legs == [
        (WalkLeg, 600, 610),
        (RideLeg, 610, 620),
        (VisitLeg, 620, 650),
        (WaitLeg, 650, 660),
        (RideLeg, 660, 670),
    ]
    one, two = (leg for leg in option.legs if isinstance(leg, RideLeg))
    assert (one.headsign, two.headsign) == ("Terminus", "Via C")
    assert (one.route_name, one.service_day) == ("Route", FIRST_DAY)
    assert option.departure.utcoffset() == timedelta(hours=9)


def test_feeds_combine_by_walking_and_never_share_ids() -> None:
    # Both feeds call their stops "a" and "b", at different places.
    b2, a2 = replace(C, id="b"), stop_at("a", 5300)
    bus = feed_of(trip("1", (A, 600), (B, 610)), stops=(A, B), feed_id="bus")
    rail = [
        feed_of(trip("1", (a2, minute), (b2, 630)), stops=(a2, b2), feed_id="rail")
        for minute in (617, 618)
    ]
    request = ask(place(A), place(C))
    assert search(prepare([bus, rail[0]]), request) == ()
    (option,) = search(prepare([bus, rail[1]]), request)
    assert ride_ids(option) == ("bus:1", "bus:a", "bus:b", "rail:1", "rail:a", "rail:b")
    with pytest.raises(ValueError, match="unique"):
        prepare([bus, bus])


def test_stations_of_different_feeds_are_not_one_station() -> None:
    here, there = replace(B, station="S"), replace(stop_at("b", 5300), station="S")
    first = feed_of(trip("1", (A, 600), (here, 610)), stops=(A, here), feed_id="x")
    walked = [
        feed_of(trip("1", (there, at), (C, 640)), stops=(there, C), feed_id="y")
        for at in (617, 618)
    ]
    request = ask(place(A), place(C))
    assert search(prepare([first, walked[0]]), request) == ()
    (option,) = search(prepare([first, walked[1]]), request)
    assert brief((option,)) == [(600, 640, 2, 300)]
    assert [leg.metres for leg in option.legs if isinstance(leg, WalkLeg)] == [300]


def test_stops_to_the_east_are_as_near_as_those_to_the_north() -> None:
    degrees = 900 / (111_195 * math.cos(math.radians(A.lat)))
    east = judge.Stop("east", A.lat, A.lon + degrees)
    feed = feed_of(trip("1", (east, 700), (C, 710)), stops=(A, east, C))
    (option,) = search(prepare([feed]), ask(place(A), place(C)))
    assert option.rides == 1
    assert 899 <= option.walking_m <= 901


def test_one_timetable_answers_any_date_and_ignores_uncovered_days() -> None:
    late = trip("late", (A, 1450), (B, 1460))
    early = trip("early", (A, 330), (B, 340), day=1)
    feed = feed_of(late, early)
    timetable = prepare([feed])
    route = place(A), place(B)
    assert brief(search(timetable, ask(*route, at=1435))) == [
        (1450, 1460, 1, 0),
        (1770, 1780, 1, 0),
    ]
    (option,) = search(timetable, ask(*route, at=1445, limit=1))
    assert [x.service_day for x in option.legs if isinstance(x, RideLeg)] == [FIRST_DAY]
    assert brief(search(timetable, ask(*route, at=1440 + 300))) == [(1770, 1780, 1, 0)]
    assert search(timetable, ask(*route, at=5000)) == ()
    ended = prepare([replace(feed, valid_to=FIRST_DAY)])
    assert brief(search(ended, ask(*route, at=1435))) == [(1450, 1460, 1, 0)]


def test_time_may_use_any_offset() -> None:
    trips = (trip("1", (A, 600), (B, 610)), trip("early", (A, 300), (B, 310)))
    timetable = prepare([feed_of(*trips)])
    request = Request(
        (place(A), place(B)), ask(place(A), place(B)).time.astimezone(UTC)
    )
    assert brief(search(timetable, request)) == [(600, 610, 1, 0)]


@pytest.mark.parametrize(
    "wrong",
    [
        {"visit_minutes": (5,)},
        {"places": (place(A), frozenset())},
        {"time": datetime(2026, 12, 22)},
        {"limit": 0},
    ],
)
def test_malformed_request_is_refused(wrong: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        replace(ask(place(A), place(B)), **wrong)
