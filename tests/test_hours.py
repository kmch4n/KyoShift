"""Published opening times are read completely or not at all."""

from datetime import date, datetime
from typing import Any

import pytest

from kyoshift.adapters.calendar_files import load_holidays
from kyoshift.adapters.place_files import load_places
from kyoshift.domain.hours import (
    Holidays,
    Schedule,
    read_closing_days,
    read_hours,
    read_schedule,
    state_at,
)

HOLIDAYS = load_holidays()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("9時～17時", ("09:00", "17:00", False, None)),
        ("９：００〜１７：００", ("09:00", "17:00", False, None)),
        ("午前8時45分\nから午後6時45分まで", ("08:45", "18:45", False, None)),
        ("午前8時から午前0時まで", ("08:00", "00:00", True, None)),
        ("9時～16時30分（入館は16時まで）", ("09:00", "16:30", False, "16:00")),
        ("11:00～21:30（L.O21:00）", ("11:00", "21:30", False, "21:00")),
        ("5:00〜翌1:00", ("05:00", "01:00", True, None)),
        ("5:00〜00:50", ("05:00", "00:50", True, None)),
        ("17:00～2:00", ("17:00", "02:00", True, None)),
        ("17:00～翌6:00", ("17:00", "06:00", True, None)),
        ("午前9時～0時", ("09:00", "00:00", True, None)),
        ("7時～24時", ("07:00", "00:00", True, None)),
        ("Mo-Su 09:00-16:00", ("09:00", "16:00", False, None)),
        ("24H", ("00:00", "00:00", True, None)),
        ("0:00〜0:00", ("00:00", "00:00", True, None)),
        ("終日", ("00:00", "00:00", True, None)),
    ],
)
def test_times_that_are_read(
    text: str, expected: tuple[str, str, bool, str | None]
) -> None:
    found = read_hours(text)
    assert found is not None
    assert (
        found.opens,
        found.closes,
        found.closes_next_day,
        found.last_entry,
    ) == expected


@pytest.mark.parametrize(
    "text",
    [
        "午前6時頃から午後6時頃まで",
        "拝観自由",
        "年中無休",
        "10時～",
        "10：0018：30",
        "10:00～7:00",
        "9:75～17:00",
        "25:00～26:00",
        "午後13時～午後5時",
        "9時～17時（入館は18時まで）",
        "9時～17時（夏期は延長あり）",
        "午前9時～5時",
        "午前9時～1時",
        "午後1時～5時",
        "10時～5時",
        "17:00～2:01",
        "17:00～翌6:01",
        "11:30～14:30 17:00～21:00",
        "平日 10時～18時30分日曜日、祝日 11時～18時",
        "終日\n（多機能トイレのみ、午前９時から午後４時３０分まで）",
        "",
    ],
)
def test_times_that_are_not_read(text: str) -> None:
    assert read_hours(text) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("休日：年中無休", {}),
        ("なし", {}),
        (
            "第2・第4月曜日（祝日の場合は翌日）",
            {
                "closed_weekdays": [
                    {"weekday": "mon", "weeks": [2, 4], "on_holiday": "next_day"}
                ]
            },
        ),
        (
            "水曜日（祝日の場合は開館、翌平日休館）、12/29～1/3",
            {
                "closed_weekdays": [{"weekday": "wed", "on_holiday": "next_weekday"}],
                "closed_dates": [{"first": "12-29", "last": "01-03"}],
            },
        ),
        (
            "木曜日（祝日を除く）、年末年始（12月28日～1月4日）",
            {
                "closed_weekdays": [{"weekday": "thu", "on_holiday": "open"}],
                "closed_dates": [{"first": "12-28", "last": "01-04"}],
            },
        ),
        (
            "土・日・祝",
            {
                "closed_weekdays": [{"weekday": "sat"}, {"weekday": "sun"}],
                "closed_on_holidays": True,
            },
        ),
        (
            "土日祝、お盆、年末年始",
            {
                "closed_weekdays": [{"weekday": "sat"}, {"weekday": "sun"}],
                "closed_on_holidays": True,
                "undated": ["obon", "year_end"],
            },
        ),
        ("元旦", {"closed_dates": [{"first": "01-01", "last": "01-01"}]}),
    ],
)
def test_closing_days_that_are_read(text: str, expected: dict[str, Any]) -> None:
    found = read_closing_days(text)
    assert found is not None
    names = {"closed_weekdays", "closed_on_holidays", "closed_dates", "undated"}
    assert found.model_dump(include=names, exclude_defaults=True) == expected


@pytest.mark.parametrize(
    "text",
    [
        "不定休",
        "水曜日、不定休",
        "休日：44197",
        "火曜日、水曜日（祝日の場合は翌日）",
        "月曜日、展示替え期間",
        "月曜日火曜日",
        "月曜日、",
        "2/30",
        "木曜日（特別拝観中は無休）",
        "祝日を除く月曜日～金曜日",
        "",
    ],
)
def test_closing_days_that_are_not_read(text: str) -> None:
    assert read_closing_days(text) is None


def test_both_texts_are_needed_unless_the_source_has_only_one() -> None:
    assert read_schedule("9時～17時", None) is None
    assert read_schedule("9時～17時", "不定休") is None
    assert read_schedule(None, "無休") is None
    found = read_schedule("終日", None, has_closing_days=False)
    assert found is not None and not found.closing_days_stated


def schedule(hours: str, closed: str) -> Schedule:
    found = read_schedule(hours, closed)
    assert found is not None
    return found


def state(hours: str, closed: str, moment: str) -> str:
    return state_at(schedule(hours, closed), datetime.fromisoformat(moment), HOLIDAYS)


@pytest.mark.parametrize(
    ("hours", "moment", "expected"),
    [
        ("9時～17時", "2026-12-15T08:59", "closed"),
        ("9時～17時", "2026-12-15T09:00", "open"),
        ("9時～17時", "2026-12-15T16:59", "open"),
        ("9時～17時", "2026-12-15T17:00", "closed"),
        ("9時～17時（入館は16時まで）", "2026-12-15T16:00", "open"),
        ("9時～17時（入館は16時まで）", "2026-12-15T16:01", "closed"),
        ("17:00～翌2:00", "2026-12-15T01:59", "open"),
        ("17:00～翌2:00", "2026-12-15T02:00", "closed"),
        ("17:00～翌2:00", "2026-12-15T23:59", "open"),
        ("17:00～翌2:00（受付は翌1:00まで）", "2026-12-15T01:01", "closed"),
        ("24時間", "2026-12-15T00:00", "open"),
    ],
)
def test_the_limits_of_a_day(hours: str, moment: str, expected: str) -> None:
    assert state(hours, "無休", moment) == expected


def test_after_midnight_the_day_before_counts() -> None:
    """Closed on Tuesdays: 00:30 on Wednesday still belongs to Tuesday."""
    bar = ("17:00～翌2:00", "火曜日")
    assert state(*bar, "2026-12-15T00:30") == "open"
    assert state(*bar, "2026-12-16T00:30") == "closed"
    assert state("24時間", "火曜日", "2026-12-16T00:00") == "open"


# In 2027: Monday 11 January and Monday 22 March are holidays; 3 to 5 May too.
@pytest.mark.parametrize(
    ("closed", "day", "expected"),
    [
        ("月曜日", "2027-01-11", "closed"),
        ("月曜日（祝日の場合は開館）", "2027-01-11", "open"),
        ("月曜日（祝日の場合は開館）", "2027-01-12", "open"),
        ("月曜日（祝日の場合は翌日）", "2027-01-11", "open"),
        ("月曜日（祝日の場合は翌日）", "2027-01-12", "closed"),
        ("月曜日（祝日の場合は翌日）", "2027-01-19", "open"),
        ("月曜日（祝日の場合は翌日）", "2027-01-18", "closed"),
        ("月曜日（祝日の場合は翌日）", "2027-05-04", "unknown"),
        ("月曜日（祝日の場合は翌日）", "2027-05-05", "unknown"),
        ("月曜日（祝日の場合は翌日）", "2027-05-06", "unknown"),
        ("月曜日（祝日の場合は翌日）", "2027-05-07", "open"),
        ("月曜日（祝日の場合は翌平日）", "2027-05-04", "open"),
        ("月曜日（祝日の場合は翌平日）", "2027-05-06", "closed"),
        ("月曜日（祝日の場合は翌平日）", "2027-05-07", "open"),
        ("日曜日（祝日の場合は翌平日）", "2027-03-23", "closed"),
        ("祝日", "2027-01-11", "closed"),
        ("祝日", "2028-01-10", "unknown"),
        ("月曜日", "2028-01-10", "closed"),
        ("月曜日（祝日の場合は翌日）", "2028-01-12", "unknown"),
        ("第2月曜日", "2027-02-08", "closed"),
        ("第2月曜日", "2027-02-15", "open"),
        ("第5日曜日", "2027-01-31", "closed"),
        ("12/29～1/3", "2026-12-28", "open"),
        ("12/29～1/3", "2026-12-29", "closed"),
        ("12/29～1/3", "2027-01-03", "closed"),
        ("12/29～1/3", "2027-01-04", "open"),
        ("年末年始", "2026-12-24", "open"),
        ("年末年始", "2026-12-25", "unknown"),
        ("年末年始", "2027-01-07", "unknown"),
        ("年末年始", "2027-01-08", "open"),
        ("木曜日、年末年始", "2026-12-31", "closed"),
        ("お盆", "2027-08-09", "open"),
        ("お盆", "2027-08-10", "unknown"),
        ("お盆", "2027-08-18", "unknown"),
        ("お盆", "2027-08-19", "open"),
    ],
)
def test_closing_days(closed: str, day: str, expected: str) -> None:
    assert state("9時～17時", closed, f"{day}T12:00") == expected


def test_the_packaged_holidays() -> None:
    assert isinstance(HOLIDAYS, Holidays)
    assert (HOLIDAYS.first_year, HOLIDAYS.last_year) == (1955, 2027)
    assert {date(2027, 1, 1), date(2027, 3, 22)} <= HOLIDAYS.days


def test_packaged_places_keep_their_texts_beside_the_schedule() -> None:
    places = [place for snapshot in load_places() for place in snapshot.places]
    read = [place for place in places if place.schedule]
    assert len(read) > 1500
    assert all(place.hours_text for place in read)
    assert not any(place.category == "aed" for place in read)
    shut = [place for place in places if "休館中" in (place.name or "")]
    assert shut and not any(place.schedule for place in shut)
    vague = ("頃", "不定", "臨時", "HP", "ホームページ")
    texts = [f"{place.hours_text}{place.closed_text}" for place in read]
    assert not any(word in text for word in vague for text in texts)
