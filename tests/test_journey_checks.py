"""The real-data check must notice a wrong journey, whatever is wrong with it."""

from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import journey_checks
import pytest
from journey_checks import TOKYO, Case, verify
from two_feeds import LUGGAGE, STATION, TEMPLE

from kyoshift.adapters.gtfs import read_feed
from kyoshift.domain.journeys import Option, Request, RideLeg, WaitLeg, search
from kyoshift.domain.network import prepare
from kyoshift.domain.stops import group_stops
from kyoshift.feeds import FEEDS

DAY = date(2026, 12, 23)
MINUTE = timedelta(minutes=1)


@pytest.fixture
def answer(two_feeds: Path) -> tuple[Case, tuple[Option, ...]]:
    feeds = [read_feed(two_feeds / id / "feed.zip", id) for id in FEEDS]
    places = {
        group.id: frozenset((stop.latitude, stop.longitude) for stop in group.platforms)
        for feed in feeds
        for group in group_stops(feed)
    }
    request = Request(
        places=(places[STATION], places[LUGGAGE], places[TEMPLE]),
        time=datetime(2026, 12, 23, 10, tzinfo=TOKYO),
        visit_minutes=(30,),
    )
    return Case(DAY, request), search(prepare(feeds), request)


def test_correct_answers_pass(
    two_feeds: Path, answer: tuple[Case, tuple[Option, ...]]
) -> None:
    case, options = answer
    kinds = [type(leg).__name__ for leg in options[0].legs]
    assert kinds == ["RideLeg", "WalkLeg", "VisitLeg", "WaitLeg", "RideLeg"]
    assert verify(two_feeds, DAY, [(case, options)]) == []


def leg(index: int, **changes: Any) -> Callable[[Option], Option]:
    def change(option: Option) -> Option:
        legs = list(option.legs)
        legs[index] = replace(legs[index], **changes)
        return replace(option, legs=tuple(legs))

    return change


def _renamed(options: tuple[Option, ...]) -> tuple[Option, ...]:
    ride = options[0].legs[0]
    assert isinstance(ride, RideLeg)
    stop = replace(ride.board.stop, name="別の駅")
    return (leg(0, board=ride.board._replace(stop=stop))(options[0]), *options[1:])


def shifted(index: int, minutes: int) -> Callable[[Option], Option]:
    """Move one ride in time, keeping its neighbours joined to it."""

    def change(option: Option) -> Option:
        legs = list(option.legs)
        ride = legs[index]
        by = minutes * MINUTE
        legs[index] = replace(
            ride, departure=ride.departure + by, arrival=ride.arrival + by
        )
        legs[index - 1] = replace(legs[index - 1], arrival=ride.departure + by)
        return replace(option, legs=tuple(legs), arrival=option.arrival + by)

    return change


def without(index: int) -> Callable[[Option], Option]:
    return lambda option: replace(
        option, legs=option.legs[:index] + option.legs[index + 1 :]
    )


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (leg(0, trip_id="s2"), "not in the raw timetable"),
        (leg(0, trip_id="none"), "does not run"),
        (leg(0, service_day=date(2026, 12, 25)), "does not run"),
        (leg(1, metres=500), "wrong distance"),
        (leg(3, arrival=datetime(2026, 12, 23, 10, 50, tzinfo=TOKYO)), "follow"),
        (leg(2, visit=1), "visits are out of order"),
        (leg(4, headsign="別の行先"), "headsign differs"),
        (leg(0, route_name="別の路線"), "route name"),
        (leg(1, metres=55), "wrong distance"),
        (shifted(4, 5), "not in the raw timetable"),
        (without(1), "do not follow"),
        (without(4), "does not end with a ride"),
        (
            lambda option: replace(option, legs=option.legs[:3]),
            "away from the destination",
        ),
        (lambda option: replace(option, rides=1), "totals differ"),
        (lambda option: replace(option, walking_m=0), "totals differ"),
        (lambda option: replace(option, arrival=option.arrival + MINUTE), "earliest"),
    ],
)
def test_wrong_answers_are_noticed(
    two_feeds: Path,
    answer: tuple[Case, tuple[Option, ...]],
    change: Callable[[Option], Option],
    reason: str,
) -> None:
    case, options = answer
    problems = verify(two_feeds, DAY, [(case, (change(options[0]),))])
    assert any(reason in problem for problem in problems), problems


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda options: options[::-1], "out of order"),
        (lambda options: options[:1] * 2, "repeated"),
        (lambda options: options * 2, "too many"),
        (_renamed, "platform differs"),
        (lambda options: (options[0], replace(options[0], rides=9)), "no better"),
    ],
)
def test_wrong_lists_are_noticed(
    two_feeds: Path,
    answer: tuple[Case, tuple[Option, ...]],
    change: Callable[[tuple[Option, ...]], tuple[Option, ...]],
    reason: str,
) -> None:
    case, options = answer
    assert len(options) == 2
    problems = verify(two_feeds, DAY, [(case, change(options))])
    assert any(reason in problem for problem in problems), problems


def test_leaving_too_early_is_noticed(
    two_feeds: Path, answer: tuple[Case, tuple[Option, ...]]
) -> None:
    case, (option, *_) = answer
    early = option.departure - 10 * MINUTE
    waited = replace(
        option, departure=early, legs=(WaitLeg(early, option.departure), *option.legs)
    )
    problems = verify(two_feeds, DAY, [(case, (waited,))])
    assert any("before the first ride" in problem for problem in problems)


def test_missing_answer_is_noticed(
    two_feeds: Path, answer: tuple[Case, tuple[Option, ...]]
) -> None:
    assert "not None" in verify(two_feeds, DAY, [(answer[0], ())])[0]


@pytest.mark.parametrize(
    ("limit", "value"), [("USUAL_SECONDS", 0.0), ("SLOWEST_SECONDS", 0.0)]
)
def test_slow_search_fails(
    two_feeds: Path, monkeypatch: pytest.MonkeyPatch, limit: str, value: float
) -> None:
    monkeypatch.setattr(journey_checks, "REQUESTS", 4)
    monkeypatch.setattr(journey_checks, limit, value)
    assert "too slow" in journey_checks.check_journeys(two_feeds, DAY)[0]
