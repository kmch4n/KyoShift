"""The season and holiday imports with invented files."""

import io
import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import httpx2
import pytest
import update_calendar
from update_calendar import holidays
from update_places import UpdateError

from kyoshift.adapters.calendar_files import (
    HOLIDAYS_URL,
    load_seasons,
    parse_holidays,
    parse_seasons,
    parse_sign,
)
from kyoshift.adapters.tables import TableError

HEADING = "国民の祝日・休日月日,名称\n"
HEAD = (
    "番号,地点名,1953,rm,1954,rm,1955,rm,e,平年値,rm,最早値,rm,最早年,最晩値,rm,最晩年"
)


def table(row: str, name: str = "かえでの落葉") -> bytes:
    return f"16,{name}\n{HEAD}\n401,稚内,{row}\n759,京都　　,{row}\n".encode("cp932")


GOOD = "1210,8,104,9,1220,3,,1218,8,1202,8,1981,104,8,1960"


def test_one_sign() -> None:
    sign = parse_sign("016", table(GOOD))
    assert sign is not None
    assert (sign.name, sign.normal) == ("かえでの落葉", "12-18")
    assert sign.latest.model_dump() == {"year": 1960, "day": "01-04"}
    # The mark 3 is for a doubtful value.
    assert [(one.year, one.day) for one in sign.records] == [
        (1953, "12-10"),
        (1954, "01-04"),
    ]
    assert (sign.years, sign.last_year) == (2, 1954)


def test_signs_without_a_normal_day_are_left_out() -> None:
    assert parse_sign("111", table(GOOD.replace(",1218,", ",0,"))) is None
    assert parse_sign("016", b"16,x\n" + HEAD.encode("cp932") + b"\n") is None


@pytest.mark.parametrize("row", [GOOD + ",1", GOOD.replace("1210", "12100")])
def test_a_changed_table_is_refused(row: str) -> None:
    with pytest.raises(TableError):
        parse_sign("016", table(row))


def packed() -> bytes:
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr("a/016.csv", table(GOOD))
        archive.writestr("a/004.csv", table(GOOD.replace("1218", "326"), "さくら"))
        archive.writestr("a/readme.txt", "x")
    return content.getvalue()


def test_an_archive_in_order_of_the_year() -> None:
    assert [sign.id for sign in parse_seasons(packed())] == ["004", "016"]


def test_holidays_need_their_heading() -> None:
    with pytest.raises(TableError):
        parse_holidays(b"<html>")


@pytest.mark.parametrize(("year", "count"), [(2026, 13), (2026, 20), (2207, 15)])
def test_a_doubtful_last_year_is_refused(year: int, count: int) -> None:
    rows = "".join(f"{year}/1/{n},祝日\n" for n in range(1, count + 1))
    with pytest.raises(UpdateError, match=f"holidays of {year}"):
        holidays((HEADING + rows).encode("cp932"), datetime(2026, 12, 28, tzinfo=UTC))


def test_a_failed_download_keeps_the_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    days = HEADING + "".join(f"2026/1/{n},祝日\n" for n in range(1, 15))
    days += "2026/11/23,祝日\n"

    def answer(request: httpx2.Request) -> httpx2.Response:
        if str(request.url) == HOLIDAYS_URL:
            return httpx2.Response(200, content=days.encode("cp932"))
        return httpx2.Response(503)

    (tmp_path / "seasons.json").write_text('{"signs": [1]}')
    transport = httpx2.MockTransport(answer)
    assert update_calendar.main(["--output", str(tmp_path)], transport) == 1
    assert "seasons: not updated: HTTP 503" in capsys.readouterr().err
    assert (tmp_path / "seasons.json").read_text() == '{"signs": [1]}'
    saved = json.loads((tmp_path / "holidays.json").read_text())
    assert saved["days"] == [f"2026-01-{n:02}" for n in range(1, 15)] + ["2026-11-23"]
    assert (saved["first_year"], saved["last_year"]) == (2026, 2026)
    # Far fewer than before is a mistake of the publisher.
    many = {"days": [f"2027-01-{n:02}" for n in range(1, 29)]}
    (tmp_path / "holidays.json").write_text(json.dumps(many))
    assert update_calendar.main(["--output", str(tmp_path)], transport) == 1
    assert "only 15 of 28" in capsys.readouterr().err


def test_the_packaged_records() -> None:
    signs = load_seasons().signs
    assert len(signs) == 31
    assert all(len(sign.records) == 10 for sign in signs)
    assert [sign.normal for sign in signs] == sorted(sign.normal for sign in signs)
