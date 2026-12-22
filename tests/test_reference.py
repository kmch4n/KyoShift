"""Hand-calculated results for the judge. Times are minutes after midnight."""

import ast
from pathlib import Path
from typing import Any

import pytest
from reference import search
from reference.generate import generate, place
from reference.planted import stop_at
from reference.search import DAY, Call, Network, Request, Stop, Trip, Values, solve

A, B, C = (stop_at(name, km * 1000) for name, km in (("a", 0), ("b", 5), ("c", 10)))


def trip(name: str, *calls: tuple[Stop, int], day: int = 0, **flags: Any) -> Trip:
    return Trip(
        name,
        frozenset({day}),
        tuple(Call(s.id, m * 60, m * 60, **flags) for s, m in calls),
    )


def run(
    trips: list[Trip],
    *via: Stop,
    at: int = 600,
    mode: Any = "depart_after",
    visits: tuple[int, ...] = (),
    stops: tuple[Stop, ...] = (A, B, C),
    limit: int = 5,
    pace: Any = "normal",
    **rules: Any,
) -> list[tuple[int, int, int, int]]:
    request = Request(tuple(place(s) for s in via), visits, mode, at * 60, pace, limit)
    result = solve(Network(stops, tuple(trips), **rules), request)
    return [(v.departure // 60, v.arrival // 60, v.rides, v.walking_m) for v in result]


def test_exact_minute_can_be_boarded_but_not_one_earlier() -> None:
    trips = [trip("1", (A, 599), (B, 610)), trip("2", (A, 600), (B, 615))]
    assert run(trips, A, B) == [(600, 615, 1, 0)]


@pytest.mark.parametrize(("departs", "caught"), [(612, True), (611, False)])
def test_same_stop_change_needs_two_minutes(departs: int, caught: bool) -> None:
    trips = [trip("1", (A, 600), (B, 610)), trip("2", (B, departs), (C, 620))]
    assert run(trips, A, C) == ([(600, 620, 2, 0)] if caught else [])


@pytest.mark.parametrize(("departs", "caught"), [(618, True), (617, False)])
def test_change_between_stops_adds_walk(departs: int, caught: bool) -> None:
    # 300 m * 1.3 at 4 km/h is 5.85, so 6 minutes, plus 2.
    near = stop_at("n", 5300)
    trips = [trip("1", (A, 600), (B, 610)), trip("2", (near, departs), (C, 630))]
    expected = [(600, 630, 2, 300)] if caught else []
    assert run(trips, A, C, stops=(A, B, C, near)) == expected


def test_same_station_needs_no_walk() -> None:
    b1, b2 = stop_at("b1", 5000, "S"), stop_at("b2", 5300, "S")
    trips = [trip("1", (A, 600), (b1, 610)), trip("2", (b2, 612), (C, 620))]
    assert run(trips, A, C, stops=(A, b1, b2, C)) == [(600, 620, 2, 0)]


@pytest.mark.parametrize(("distance", "caught"), [(399, True), (401, False)])
def test_change_walk_limit(distance: int, caught: bool) -> None:
    near = stop_at("n", 5000 + distance)
    trips = [trip("1", (A, 600), (B, 610)), trip("2", (near, 650), (C, 660))]
    assert bool(run(trips, A, C, stops=(A, B, C, near))) is caught


def test_feed_minimum_only_lengthens_and_type_three_forbids() -> None:
    trips = [trip("1", (A, 600), (B, 610)), trip("2", (B, 612), (C, 620))]
    pair = ("b", "b")
    assert run(trips, A, C, min_change={pair: 60}) == [(600, 620, 2, 0)]
    assert run(trips, A, C, min_change={pair: 180}) == []
    assert run(trips, A, C, forbidden=frozenset({pair})) == []


def test_visit_uses_longer_of_visit_and_change_and_ignores_type_three() -> None:
    def onward(departs: int, minutes: int) -> bool:
        trips = [trip("1", (A, 600), (B, 610)), trip("2", (B, departs), (C, 640))]
        return bool(
            run(
                trips,
                *(A, B, C),
                visits=(minutes,),
                forbidden=frozenset({("b", "b")}),
            )
        )

    assert [onward(611, 1), onward(612, 1)] == [False, True]
    assert [onward(624, 15), onward(625, 15)] == [False, True]


def test_ride_limit_starts_again_after_visit() -> None:
    line = [stop_at(str(n), n * 5000) for n in range(5)]
    trips = [
        trip(str(n), (line[n], 600 + 10 * n), (line[n + 1], 605 + 10 * n))
        for n in range(4)
    ]
    assert run(trips, line[0], line[3], stops=tuple(line)) == [(600, 625, 3, 0)]
    assert run(trips, line[0], line[4], stops=tuple(line)) == []
    assert run(trips, line[0], line[2], line[4], visits=(5,), stops=tuple(line)) == [
        (600, 635, 4, 0)
    ]


@pytest.mark.parametrize(("distance", "found"), [(999, True), (1001, False)])
def test_access_walk_limit_and_latest_departure(distance: int, found: bool) -> None:
    # 999 m * 1.3 at 4 km/h is 19.5, so 20 minutes.
    start = stop_at("start", -distance)
    result = run([trip("1", (A, 700), (B, 710))], start, B)
    assert result == ([(680, 710, 1, 999)] if found else [])


def test_slow_pace_and_walk_only_journeys_appear_once() -> None:
    near = stop_at("n", 500)
    assert run([], A, near) == [(600, 610, 0, 500)]
    assert run([], A, near, pace="slow") == [(600, 613, 0, 500)]
    assert run([], A, near, mode="arrive_by") == [(590, 600, 0, 500)]
    assert run([], A, A) == [(600, 600, 0, 0)]


def test_departure_is_latest_for_whole_chain() -> None:
    trips = [
        trip("1", (A, 605), (B, 615)),
        trip("2", (A, 620), (B, 630)),
        trip("3", (B, 660), (C, 670)),
    ]
    assert run(trips, A, B, C, visits=(10,)) == [(620, 670, 2, 0)]


def test_arrive_by_prefers_latest_departure() -> None:
    trips = [
        trip("1", (A, 560), (B, 570)),
        trip("2", (A, 580), (B, 600)),
        trip("3", (A, 590), (B, 601)),
    ]
    assert run(trips, A, B, mode="arrive_by") == [(580, 600, 1, 0), (560, 570, 1, 0)]


def test_less_walking_survives_and_dominated_option_does_not() -> None:
    far = stop_at("far", 5500)
    trips = [
        trip("1", (A, 600), (B, 620)),
        trip("2", (A, 600), (far, 605)),
        trip("3", (A, 600), (B, 621)),
    ]
    options = run(trips, A, B, stops=(A, B, far))
    assert options == [(600, 615, 1, 500), (600, 620, 1, 0)]
    assert run(trips, A, B, stops=(A, B, far), limit=1) == options[:1]


def test_window_reaches_neighbouring_service_days_but_no_further() -> None:
    late = trip("late", (A, 24 * 60 + 10), (B, 24 * 60 + 20), day=-1)
    early = trip("early", (A, 330), (B, 340), day=1)
    assert run([late], A, B, at=5) == [(10, 20, 1, 0)]
    assert run([early], A, B, at=23 * 60 + 50) == [(1770, 1780, 1, 0)]
    assert run([early], A, B, at=330) == []
    assert DAY == 1440 * 60


@pytest.mark.parametrize(("minute", "found"), [(2040, True), (2041, False)])
def test_window_is_exactly_24_hours(minute: int, found: bool) -> None:
    trips = [trip("1", (A, minute - 10), (B, minute))]
    assert bool(run(trips, A, B, at=600)) is found
    earliest = [trip("1", (A, 3600 - minute), (B, 3000))]
    result = run(earliest, A, B, at=3000, mode="arrive_by")
    assert bool(result) is found


def test_boarding_and_alighting_restrictions() -> None:
    assert run([trip("1", (A, 600), (B, 610), board=False)], A, B) == []
    assert run([trip("1", (A, 600), (B, 610), alight=False)], A, B) == []


def test_loop_trip_uses_the_right_visit_of_a_stop() -> None:
    loop = trip("loop", (B, 600), (A, 605), (C, 610), (B, 620))
    assert run([loop], A, B) == [(605, 620, 1, 0)]


@pytest.mark.parametrize(("departs", "caught"), [(618, True), (617, False)])
def test_change_time_after_a_visit_includes_the_walk(
    departs: int, caught: bool
) -> None:
    # The visit place contains both platforms, so only the change time matters.
    near = stop_at("n", 5300)
    trips = [trip("1", (A, 600), (B, 610)), trip("2", (near, departs), (C, 630))]
    request = Request(
        (place(A), place(B, near), place(C)), (1,), "depart_after", 600 * 60
    )
    result = solve(Network((A, B, C, near), tuple(trips)), request)
    assert [v.arrival // 60 for v in result] == ([630] if caught else [])


@pytest.mark.parametrize(("departs", "caught"), [(625, True), (624, False)])
def test_change_time_outlasts_a_walked_segment(departs: int, caught: bool) -> None:
    # Two visits of 1 minute and two walks of 1 minute end at 614.
    trips = [trip("1", (A, 600), (B, 610)), trip("2", (B, departs), (C, 640))]
    via = (A, B, stop_at("near", 5050), C)
    found = run(trips, *via, visits=(1, 1), min_change={("b", "b"): 900})
    assert found == ([(600, 640, 2, 100)] if caught else [])


def test_transfer_rules_have_a_direction() -> None:
    b1, b2 = stop_at("b1", 5000), stop_at("b2", 5030)
    trips = [trip("1", (A, 600), (b1, 610)), trip("2", (b2, 613), (C, 620))]
    stops = (A, b1, b2, C)
    there, back = ("b1", "b2"), ("b2", "b1")
    found = [(600, 620, 2, 30)]
    assert run(trips, A, C, stops=stops, min_change={back: 600}) == found
    assert run(trips, A, C, stops=stops, min_change={there: 600}) == []
    assert run(trips, A, C, stops=stops, forbidden=frozenset({back})) == found
    assert run(trips, A, C, stops=stops, forbidden=frozenset({there})) == []


@pytest.mark.parametrize("mode", ["depart_after", "arrive_by"])
def test_ties_prefer_fewer_rides_then_less_walking(mode: str) -> None:
    far, farther = stop_at("f", 10_200), stop_at("g", 10_300)
    trips = [
        trip("1", (A, 600), (B, 610)),
        trip("2", (B, 620), (C, 640)),
        trip("3", (A, 600), (far, 636)),
        trip("4", (A, 600), (farther, 634)),
    ]
    at = 600 if mode == "depart_after" else 640
    options = run(trips, A, C, stops=(A, B, C, far, farther), mode=mode, at=at)
    assert options == [(600, 640, 1, 200), (600, 640, 2, 0)]


def test_equal_first_value_is_settled_by_the_second() -> None:
    far = stop_at("f", 10_200)
    direct = trip("1", (A, 602), (far, 636))
    chain = [trip("2", (A, 605), (B, 610)), trip("3", (B, 620), (C, 640))]
    options = run([direct, *chain], A, C, stops=(A, B, C, far))
    assert options == [(605, 640, 2, 0), (602, 640, 1, 200)]

    chain = [trip("2", (A, 602), (B, 610)), trip("3", (B, 620), (C, 638))]
    options = run(
        [direct, *chain], A, C, stops=(A, B, C, far), mode="arrive_by", at=640
    )
    assert options == [(602, 638, 2, 0), (602, 640, 1, 200)]


@pytest.mark.parametrize(("distance", "found"), [(999, True), (1001, False)])
def test_egress_walk_limit(distance: int, found: bool) -> None:
    end = stop_at("end", 5000 + distance)
    result = run([trip("1", (A, 600), (B, 610))], A, end)
    assert result == ([(600, 630, 1, 999)] if found else [])


@pytest.mark.parametrize(("at", "found"), [(599, True), (600, True), (601, False)])
def test_leaving_before_the_requested_time_is_refused(at: int, found: bool) -> None:
    # 300 m takes 6 minutes, so boarding at 606 means leaving at 600.
    start = stop_at("start", -300)
    assert bool(run([trip("1", (A, 606), (B, 610))], start, B, at=at)) is found


@pytest.mark.parametrize(("minutes", "found"), [(1440, True), (1441, False)])
def test_journey_without_rides_must_fit_the_window(minutes: int, found: bool) -> None:
    assert bool(run([], A, A, A, visits=(minutes,))) is found


def test_generator_is_repeatable_and_covers_interesting_cases() -> None:
    assert generate(7) == generate(7)
    results: list[list[Values]] = [solve(*generate(seed)) for seed in range(300)]
    found = [value for result in results for value in result]
    assert sum(bool(result) for result in results) > 120
    assert {0, 1, 2, 3} <= {value.rides for value in found}
    assert any(len(result) > 1 for result in results)
    assert any(value.arrival >= 2 * DAY > value.departure for value in found)


def test_judge_shares_no_code_with_the_product() -> None:
    for path in Path(search.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = (
                [alias.name for alias in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
                if isinstance(node, ast.ImportFrom)
                else []
            )
            assert not any(name.startswith("kyoshift") for name in names)
