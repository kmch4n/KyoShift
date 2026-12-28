"""What the check of the sources reports, with invented answers."""

import json
from datetime import UTC, date, datetime, timedelta

import check_updates
import httpx2
import pytest
from check_updates import Copy, ending, outdated

from kyoshift.adapters.place_sources import CityFile, FreeFile, Origin
from kyoshift.domain.models import SourceMetadata

TODAY = date(2026, 12, 28)
NOT_LOADED = {"valid_to": None, "usable_until": "2027-03-12"}
CITY = CityFile("1", r"list\.csv")
PAGE = """<a href="https://creativecommons.org/licenses/by/4.0/">
<form action='/resource/?id=8' method='post'>
<input name='upload_file' type='hidden' value='list.csv'>更新：2026-08-08"""


def copy(
    origin: Origin | None, updated: date | None = None, age: int | None = None
) -> Copy:
    taken = None
    if age is not None:
        taken = datetime(2026, 12, 28, tzinfo=UTC) - timedelta(days=age)
    source = SourceMetadata(
        id="made",
        title="m",
        publisher="m",
        url="u",
        attribution="a",
        updated_on=updated,
        retrieved_at=taken,
    )
    return Copy(source, (origin,) if origin else ())


def cl(status: int, text: str) -> httpx2.Client:
    transport = httpx2.MockTransport(lambda _: httpx2.Response(status, text=text))
    return httpx2.Client(transport=transport)


def test_a_dated_source() -> None:
    page = cl(200, PAGE)
    assert outdated(page, copy(CITY, date(2026, 8, 8)), TODAY) is None
    assert outdated(page, copy(CITY, date(2026, 8, 7)), TODAY) == (
        "made: the publisher has 2026-08-08, the copy is from 2026-08-07"
    )
    assert outdated(cl(503, ""), copy(CITY, date(2026, 8, 8)), TODAY) == (
        "made: cannot be checked: HTTP 503 from data.city.kyoto.lg.jp"
    )
    unlicensed = cl(200, PAGE.replace("/by/", "/by-nc/"))
    assert "does not name its license" in str(outdated(unlicensed, copy(CITY), TODAY))


@pytest.mark.parametrize("origin", [None, FreeFile("https://trees.example/", "a.csv")])
def test_a_source_without_a_date(origin: Origin | None) -> None:
    silent = cl(500, "")  # Nothing is asked for.
    assert outdated(silent, copy(origin, age=180), TODAY) is None
    assert "older than 180 days" in str(outdated(silent, copy(origin, age=181), TODAY))
    assert "older than 180 days" in str(outdated(silent, copy(origin), TODAY))


def test_a_second_file_counts_from_the_download() -> None:
    page = cl(200, PAGE)
    for age, newer in ((142, False), (143, True)):  # 8 and 7 August.
        both = Copy(copy(CITY, date(2026, 8, 8), age).source, (CITY, CITY))
        assert (outdated(page, both, TODAY) is not None) == newer


def feed(valid_to: str, usable_until: str | None) -> dict[str, object]:
    dates = {"valid_to": valid_to, "usable_until": usable_until}
    return {"source": {"id": "bus"}, "feed": dates}


@pytest.mark.parametrize(
    ("entry", "expected"),
    [
        (feed("2027-01-28", None), []),
        (feed("2027-01-27", None), ["bus: the timetable ends on 2027-01-27"]),
        (feed("2027-03-31", "2027-01-10"), ["bus: the timetable ends on 2027-01-10"]),
        (
            {**feed("", "2027-03-12"), "feed": NOT_LOADED},
            ["bus: the timetable is not loaded"],
        ),
        ({"source": {"id": "x"}, "feed": None}, ["the site names no timetables"]),
        (feed("soon", None), ["the site cannot be checked: ValueError"]),
    ],
)
def test_timetables(entry: dict[str, object], expected: list[str]) -> None:
    answer = cl(200, json.dumps({"data": [entry]}))
    assert ending(answer, "https://site.example", TODAY) == expected


def test_everything_packaged_is_looked_at(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert len(check_updates.copies()) == 20
    refused = httpx2.MockTransport(lambda _: httpx2.Response(403))
    assert check_updates.main([], refused, TODAY) == 1
    told = capsys.readouterr().err.splitlines()
    assert len(told) == 15 and all("HTTP 403" in line for line in told)
    monkeypatch.setattr(check_updates, "copies", lambda: [])
    assert check_updates.main([], refused, TODAY) == 0
    assert check_updates.main([], refused, date(2027, 12, 1)) == 1
    assert "the list ends on 2027-12-31" in capsys.readouterr().err
