"""Service dates, window coverage and stop grouping."""

from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from gtfs_files import write_feed

from kyoshift.adapters.gtfs import read_feed
from kyoshift.domain.services import (
    active_services,
    covers,
    last_call_seconds,
    service_days,
)
from kyoshift.domain.stops import group_stops
from kyoshift.domain.timetable import Feed, Route, Stop

TOKYO = ZoneInfo("Asia/Tokyo")


@pytest.fixture
def feed(tmp_path: Path) -> Feed:
    return read_feed(write_feed(tmp_path / "feed.zip"), "test")


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 12, 25), {"wk"}),  # Friday
        (date(2026, 12, 26), set()),  # Saturday
        (date(2027, 1, 1), {"hol"}),  # Friday replaced by the holiday service
        (date(2026, 12, 1), {"wk"}),  # First day
        (date(2027, 3, 31), {"wk"}),  # Last day
        (date(2026, 11, 30), set()),
        (date(2027, 4, 1), set()),
    ],
)
def test_active_services(feed: Feed, day: date, expected: set[str]) -> None:
    assert active_services(feed, day) == expected


def test_added_date_works_outside_weekly_range(feed: Feed) -> None:
    day = date(2027, 6, 1)
    service = replace(feed.services["wk"], added=frozenset({day}))
    changed = replace(feed, services={"wk": service})
    assert active_services(changed, day) == {"wk"}
    assert not covers(changed, day)


def days(feed: Feed, start: str, hours: int = 24) -> tuple[list[str], list[str]]:
    begin = datetime.fromisoformat(start).replace(tzinfo=TOKYO)
    end = begin + timedelta(hours=hours)
    found = service_days(feed, begin, end, last_call_seconds(feed))
    return [str(d)[5:] for d in found.covered], [str(d)[5:] for d in found.uncovered]


def test_window_loads_every_service_day_it_can_touch(feed: Feed) -> None:
    # The last call of a service day is 25:10.
    assert last_call_seconds(feed) == 25 * 3600 + 600
    assert days(feed, "2026-12-23T01:10") == (["12-22", "12-23", "12-24"], [])
    assert days(feed, "2026-12-23T01:11") == (["12-23", "12-24"], [])
    assert days(feed, "2026-12-23T23:50") == (["12-23", "12-24"], [])
    assert days(feed, "2026-12-23T10:00", hours=2) == (["12-23"], [])


def test_last_call_counts_the_wait_at_the_end(feed: Feed) -> None:
    trip = feed.trips["t2"]
    waiting = trip.calls[-1]._replace(departure=26 * 3600)
    changed = replace(trip, calls=(*trip.calls[:-1], waiting))
    assert last_call_seconds(replace(feed, trips={"t2": changed})) == 26 * 3600


def test_unknown_neighbouring_days_are_not_treated_as_empty(feed: Feed) -> None:
    assert days(feed, "2026-12-01T00:10") == (["12-01", "12-02"], ["11-30"])
    assert days(feed, "2027-03-31T23:50") == (["03-31"], ["04-01"])


def of_type(feed: Feed, *kinds: int) -> Feed:
    routes = {str(kind): Route(str(kind), "", kind) for kind in kinds}
    return replace(feed, routes=routes)


def test_subway_groups_follow_stations(feed: Feed) -> None:
    groups = {group.id: group for group in group_stops(of_type(feed, 1))}
    assert set(groups) == {"test:a", "test:b", "test:s"}
    station = groups["test:s"]
    assert (station.name, station.latitude, station.mode) == ("試験駅", 35.02, "subway")
    assert [stop.id for stop in station.platforms] == ["s1", "s2"]


@pytest.mark.parametrize(("north", "together"), [(35.021, True), (35.03, False)])
def test_bus_groups_ignore_stations(feed: Feed, north: float, together: bool) -> None:
    moved = replace(feed.stops["s2"], latitude=north)
    groups = group_stops(replace(feed, stops={**feed.stops, "s2": moved}))
    found = [[p.id for p in g.platforms] for g in groups if g.name == "試験駅"]
    assert found == ([["s1", "s2"]] if together else [["s1"], ["s2"]])


def test_feed_with_several_route_types_has_no_single_mode(feed: Feed) -> None:
    assert {group.mode for group in group_stops(of_type(feed, 1, 3))} == {"other"}


def with_stops(feed: Feed, *metres: float) -> Feed:
    stops = {
        f"n{index}": Stop(f"n{index}", "同名", 35 + north / 111_194.93, 135.75)
        for index, north in enumerate(metres)
    }
    return replace(feed, stops=stops)


@pytest.mark.parametrize(
    ("metres", "expected"),
    [
        ((0, 299), [["n0", "n1"]]),
        ((0, 301), [["n0"], ["n1"]]),
        # A chain of close stops must not stretch a group past the limit.
        ((0, 250, 500), [["n0", "n1"], ["n2"]]),
    ],
)
def test_same_name_groups_only_within_300_m(
    feed: Feed, metres: tuple[float, ...], expected: list[list[str]]
) -> None:
    groups = group_stops(with_stops(feed, *metres))
    assert [[stop.id for stop in group.platforms] for group in groups] == expected


def test_group_ids_do_not_depend_on_file_order(feed: Feed) -> None:
    many = with_stops(feed, 0, 250, 500, 5000)
    reordered = replace(many, stops=dict(reversed(many.stops.items())))
    assert group_stops(many) == group_stops(reordered)
