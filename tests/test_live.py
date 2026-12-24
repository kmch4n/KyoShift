"""Live data: conversion, reading, and exactly when it is withheld."""

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
import update_live
import update_places
from fastapi.testclient import TestClient

from kyoshift.adapters import live_feeds
from kyoshift.adapters.live_feeds import (
    TOKYO,
    LiveFiles,
    parse_forecast,
    parse_ports,
)
from kyoshift.api.app import create_app
from kyoshift.domain.live import BicycleFile, operator_status, still_ahead
from kyoshift.settings import Settings

SEEN = datetime(2026, 12, 23, 17, 30, tzinfo=TOKYO)
INFORMATION = {
    "data": {
        "stations": [
            {"station_id": "1", "name": "駅前", "lat": 35, "lon": 135.7, "capacity": 9},
            {"station_id": "2", "name": "寺前", "lat": 35, "lon": 135.701}
            | {"vehicle_capacity": "4", "rental_uris": {"web": "https://x.jp/2"}},
            {"station_id": "3", "name": "東京", "lat": 35.7, "lon": 139.7},
            {"station_id": "4", "name": "撤去済み", "lat": 35, "lon": 135.7},
            {"station_id": "5", "name": "状態なし", "lat": 35, "lon": 135.7},
        ]
    }
}


def port_state(number: str, **changes: Any) -> dict[str, Any]:
    return {
        "station_id": number,
        "is_renting": True,
        "is_returning": True,
        "is_installed": True,
        "last_reported": int(SEEN.timestamp()),
        "num_bikes_available": 3,
        "num_docks_available": 6,
    } | changes


STATUS = {
    "data": {
        "stations": [
            port_state("1"),
            port_state("2", is_renting=False),
            port_state("3"),
            port_state("4", is_installed=False),
        ]
    }
}


def table(times: list[str], *areas: dict[str, Any]) -> dict[str, Any]:
    return {"timeDefines": times, "areas": list(areas)}


def at(day: int, hour: int = 0) -> str:
    return f"2026-12-{day}T{hour:02}:00:00+09:00"


SOUTH = {"area": {"name": "南部", "code": "260010"}}
NORTH = {"area": {"name": "北部", "code": "260020"}}
KYOTO = {"area": {"name": "京都", "code": "61286"}}
FORECAST = [
    {
        "publishingOffice": "京都地方気象台",
        "reportDatetime": "2026-12-23T11:00:00+09:00",
        "timeSeries": [
            table(
                [at(23, 11), at(24)],
                NORTH | {"weatherCodes": ["400", "400"], "weathers": ["雪", "雪"]},
                SOUTH
                | {"weatherCodes": ["214", "102"], "weathers": ["くもり　雨", "晴れ"]},
            ),
            table(
                [at(23, 12), at(23, 18), at(24)], SOUTH | {"pops": ["0", "80", "30"]}
            ),
            table(
                [at(23, 9), at(23), at(24), at(24, 9)],
                KYOTO | {"temps": ["12", "12", "7", "15"]},
            ),
        ],
    },
    {
        "reportDatetime": "2026-12-22T17:00:00+09:00",
        "timeSeries": [
            table(
                [at(24), at(25)],
                SOUTH | {"weatherCodes": ["999", "203"], "pops": ["70", "80"]},
            ),
            table(
                [at(24), at(25)],
                KYOTO | {"tempsMin": ["1", "7"], "tempsMax": ["2", "11"]},
            ),
        ],
    },
]


def test_ports_join_both_files() -> None:
    ports = parse_ports("hello-cycling", INFORMATION, STATUS).ports
    assert [port.id for port in ports] == ["hello-cycling:1", "hello-cycling:2"]
    assert [port.capacity for port in ports] == [9, 4]
    assert ports[1].renting is False and ports[1].url == "https://x.jp/2"
    assert ports[0].observed_at == SEEN


def test_forecast_by_day() -> None:
    forecast = parse_forecast(FORECAST)
    today, tomorrow, later = forecast.days
    assert forecast.area == "南部"
    assert (today.weather_text, today.low_c, today.high_c) == ("くもり 雨", None, 12)
    assert [(one.start.hour, one.percent) for one in today.rain] == [(12, 0), (18, 80)]
    assert today.rain[1].end == datetime(2026, 12, 24, tzinfo=TOKYO)
    assert (tomorrow.weather_code, tomorrow.low_c, tomorrow.high_c) == ("102", 7, 15)
    # The older weekly value must not stand beside the near one.
    assert tomorrow.rain[0].percent == 30 and tomorrow.rain_percent is None
    assert tomorrow.from_weekly == []
    assert later.from_weekly == ["weather_code", "rain_percent", "low_c", "high_c"]
    assert forecast.weekly_issued_at == datetime(2026, 12, 22, 17, tzinfo=TOKYO)
    assert (later.weather_code, later.weather_text, later.rain_percent) == (
        "203",
        None,
        80,
    )


def test_forecast_drops_what_is_over() -> None:
    forecast = parse_forecast(FORECAST)
    forecast = forecast.model_copy(update={"weekly_issued_at": forecast.issued_at})
    evening = still_ahead(forecast, datetime(2026, 12, 23, 18, tzinfo=TOKYO))
    assert evening is not None
    assert [one.percent for one in evening.days[0].rain] == [80]
    morning = still_ahead(forecast, datetime(2026, 12, 24, 0, tzinfo=TOKYO))
    assert morning is not None and morning.days[0].day.day == 24
    utc = still_ahead(forecast, datetime(2026, 12, 23, 15, tzinfo=UTC))
    assert utc is not None and utc.days[0].day.day == 24
    limit = forecast.issued_at + timedelta(hours=24)
    assert still_ahead(forecast, limit) is not None
    assert still_ahead(forecast, limit + timedelta(seconds=1)) is None


def test_forecast_is_withheld_when_its_weekly_part_is_old() -> None:
    forecast = parse_forecast(FORECAST)
    limit = forecast.weekly_issued_at + timedelta(hours=24)
    assert still_ahead(forecast, limit) is not None
    assert still_ahead(forecast, limit + timedelta(seconds=1)) is None


def test_one_odd_port_does_not_stop_the_others() -> None:
    def feeds(odd: int) -> tuple[Any, Any]:
        stations = [
            {"station_id": str(n), "name": "p", "lat": 35, "lon": 135.7}
            | {"rental_uris": {"web": "javascript:alert(1)"} if n else None}
            for n in range(40)
        ]
        states = [
            port_state(str(n), num_bikes_available=-1 if n < odd else 1)
            for n in range(40)
        ]
        return {"data": {"stations": stations}}, {"data": {"stations": states}}

    ports = parse_ports("hello-cycling", *feeds(1)).ports
    assert len(ports) == 39 and {port.url for port in ports} == {None}
    with pytest.raises(ValueError, match="cannot be read"):
        parse_ports("hello-cycling", *feeds(3))


def test_an_impossible_time_is_one_unreadable_port() -> None:
    names = [str(number) for number in range(40)]
    stations = [
        {"station_id": name, "name": "p", "lat": 35, "lon": 135.7} for name in names
    ]
    states = [port_state(name) for name in names]
    states[0]["last_reported"] = 1e20
    feeds = ({"data": {"stations": stations}}, {"data": {"stations": states}})
    assert len(parse_ports("hello-cycling", *feeds).ports) == 39


def test_operator_is_current_while_any_port_is() -> None:
    [first, second] = parse_ports("hello-cycling", INFORMATION, STATUS).ports
    for other in (timedelta(hours=1), timedelta(hours=-1)):
        odd = second.model_copy(update={"observed_at": SEEN + other})
        file = BicycleFile(source_id="hello-cycling", ports=[first, odd])
        assert operator_status(file, SEEN) == "current"


def answers(request: httpx2.Request) -> httpx2.Response:
    path = request.url.path
    if "forecast" in path:
        return httpx2.Response(200, json=FORECAST)
    if "docomo" in path:
        return httpx2.Response(503)
    return httpx2.Response(200, json=INFORMATION if "information" in path else STATUS)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """Files written by the script, with one operator failing."""
    transport = httpx2.MockTransport(answers)
    assert update_live.main(["--output", str(tmp_path / "live")], transport) == 1
    return tmp_path / "live"


def ask(folder: Path, path: str, moment: datetime) -> Any:
    config = Settings(_env_file=None, live_dir=folder, rate_limits=False)
    app = create_app(config, places=[], now=lambda: moment)
    answer = TestClient(app).get(path)
    assert answer.status_code == 200, answer.text
    return answer.json()


PORTS = "/v1/bicycles?lat=35&lon=135.7"


@pytest.mark.parametrize(
    ("later", "status", "count"),
    [
        (timedelta(minutes=15), "current", 3),
        (timedelta(minutes=15, seconds=1), "stale", None),
        (timedelta(minutes=-2), "current", 3),
        (timedelta(minutes=-2, seconds=-1), "stale", None),
    ],
)
def test_counts_are_withheld_when_old(
    folder: Path, later: timedelta, status: str, count: int | None
) -> None:
    answer = ask(folder, PORTS, SEEN + later)
    near = answer["data"][0]
    assert (near["status"], near["bicycles"], near["free_docks"]) == (
        status,
        count,
        None if count is None else 6,
    )
    expected = None if count is None else True
    assert (near["renting"], near["returning"]) == (expected, expected)
    assert [one["id"] for one in answer["sources"]] == [
        "docomo-bike-share",
        "hello-cycling",
    ]
    assert {one["source_id"]: one["status"] for one in answer["operators"]} == {
        "docomo-bike-share": "unavailable",
        "hello-cycling": status,
    }


def test_ports_nearest_first_within_the_radius(folder: Path) -> None:
    def names(query: str) -> list[str]:
        answer = ask(folder, f"/v1/bicycles?{query}", SEEN)
        return [one["name"] for one in answer["data"]]

    assert names("lat=35&lon=135.701") == ["寺前", "駅前"]
    assert names("lat=35&lon=135.7&radius_m=91") == ["駅前"]
    assert names("lat=35&lon=135.7&radius_m=92") == ["駅前", "寺前"]


def test_files_can_be_read_by_the_service_group(folder: Path) -> None:
    assert (folder / "hello-cycling.json").stat().st_mode & 0o777 == 0o640


@pytest.mark.parametrize("script", [update_live, update_places])
def test_downloads_have_a_size_limit(
    script: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(script, "MAX_DOWNLOAD_BYTES", 9)
    transport = httpx2.MockTransport(lambda _: httpx2.Response(200, content=b"1" * 10))
    fetch = (
        (lambda cl: update_live.fetch(cl, "https://x.jp"))
        if script is update_live
        else (lambda cl: update_places.fetch(cl, "GET", "https://x.jp"))
    )
    with (
        httpx2.Client(transport=transport) as cl,
        pytest.raises(Exception, match="limit"),
    ):
        fetch(cl)


def test_weather_status(folder: Path) -> None:
    earlier = SEEN - timedelta(hours=1)
    assert ask(folder, "/v1/weather", earlier)["data"]["days"][0]["high_c"] == 12
    old = ask(folder, "/v1/weather", SEEN + timedelta(days=2))
    assert (old["status"], old["data"]) == ("stale", None)
    none = ask(folder / "nowhere", "/v1/weather", SEEN)
    assert (none["status"], none["data"]) == ("unavailable", None)


def test_failure_keeps_the_previous_file(folder: Path) -> None:
    before = (folder / "hello-cycling.json").read_bytes()
    broken = httpx2.MockTransport(lambda _: httpx2.Response(200, json={"data": {}}))
    assert update_live.main(["--output", str(folder)], broken) == 1
    assert (folder / "hello-cycling.json").read_bytes() == before
    assert {path.name for path in folder.iterdir()} == {
        "hello-cycling.json",
        "jma-forecast.json",
    }


def test_files_are_read_again_only_when_replaced(folder: Path) -> None:
    files = LiveFiles(folder)
    first = files.forecast()
    assert first is not None and files.forecast() is first
    path = folder / "jma-forecast.json"
    record = json.loads(path.read_text(encoding="utf-8")) | {"office": "別の気象台"}
    path.with_suffix(".new").write_text(json.dumps(record), encoding="utf-8")
    path.with_suffix(".new").replace(path)
    second = files.forecast()
    assert second is not None and second.office == "別の気象台"
    path.write_text("{", encoding="utf-8")
    assert files.forecast() is None


@pytest.mark.parametrize("kind", ["pipe", "link", "folder", "large"])
def test_only_plain_files_of_a_sensible_size_are_read(
    folder: Path, kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = folder / "jma-forecast.json"
    good = path.rename(folder / "elsewhere.json")
    if kind == "pipe":
        os.mkfifo(path)
    elif kind == "link":
        path.symlink_to(good)
    elif kind == "folder":
        path.mkdir()
    else:
        good.rename(path)
        monkeypatch.setattr(live_feeds, "MAX_FILE_BYTES", 100)
    assert LiveFiles(folder).forecast() is None


def test_a_slow_answer_is_given_up(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(update_live, "MAX_SECONDS", -1)
    before = {path.name: path.read_bytes() for path in folder.iterdir()}
    assert (
        update_live.main(["--output", str(folder)], httpx2.MockTransport(answers)) == 1
    )
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == before


def test_a_failed_write_leaves_nothing_behind(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = sorted(folder.iterdir())

    def full(*_: object) -> None:
        raise OSError

    monkeypatch.setattr(os, "chmod", full)
    assert (
        update_live.main(["--output", str(folder)], httpx2.MockTransport(answers)) == 1
    )
    assert sorted(folder.iterdir()) == before


def test_too_frequent_updates_are_refused() -> None:
    with pytest.raises(SystemExit):
        update_live.main(["--every", "59"])
