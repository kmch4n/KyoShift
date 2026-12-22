"""Local feeds behind the API, using synthetic archives only."""

import hashlib
import json
import shutil
from datetime import UTC, date, datetime, tzinfo
from pathlib import Path
from typing import Self

import pytest
from fastapi.testclient import TestClient
from gtfs_files import FILES, write_feed

from kyoshift import transit
from kyoshift.adapters.gtfs import read_feed
from kyoshift.api import app
from kyoshift.api.app import create_app
from kyoshift.domain.timetable import Feed
from kyoshift.settings import Settings
from kyoshift.transit import load_transit, normalize

SUBWAY_STOPS = (
    "stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station\n"
    "s,試験,35.0,135.75,1,\ns1,試験,35.0,135.75,0,s\ns2,試験,35.0,135.75,0,s\n"
)


SUBWAY_TIMES = (
    "trip_id,stop_id,stop_sequence,arrival_time,departure_time\n"
    "t1,s1,1,10:00:00,10:00:00\nt1,s2,2,10:02:00,10:02:00\n"
)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = tmp_path / "gtfs"
    store(root, "kyoto-city-bus")
    store(
        root,
        "kyoto-city-subway",
        stops=SUBWAY_STOPS,
        routes=FILES["routes.txt"].replace(",3\n", ",1\n"),
        stop_times=SUBWAY_TIMES,
        transfers=None,
    )
    return root


def store(root: Path, feed_id: str, **changes: str | None) -> None:
    archive = write_feed(root / feed_id / "feed.zip", **changes)
    manifest = {
        "feed_id": feed_id,
        "published_on": "2026-12-17",
        "version": "v1",
        "valid_from": "2026-12-01",
        "valid_to": "2027-03-31",
        "retrieved_at": "2026-12-22T00:00:00Z",
        "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
    }
    (root / feed_id / "manifest.json").write_text(json.dumps(manifest))


def client(root: Path, today: date = date(2026, 12, 23)) -> TestClient:
    settings = Settings(_env_file=None, gtfs_dir=root)
    return TestClient(create_app(settings=settings, today=lambda: today))


def names(cl: TestClient, query: str) -> list[tuple[str, str]]:
    response = cl.get("/v1/stops", params={"q": query})
    assert response.status_code == 200
    return [(row["mode"], row["name"]) for row in response.json()["data"]]


def test_search_covers_both_feeds_with_exact_names_first(root: Path) -> None:
    cl = client(root)
    assert names(cl, "試験") == [
        *[("subway", "試験"), ("bus", "試験橋")],
        *[("bus", "試験駅"), ("bus", "試験駅前")],
    ]
    assert names(cl, "試験駅") == [
        *[("subway", "試験"), ("bus", "試験駅"), ("bus", "試験駅前")],
    ]
    assert names(cl, "駅前") == [("bus", "試験駅前")]
    assert names(cl, "無い") == []


def test_result_contains_platforms_and_sources(root: Path) -> None:
    body = client(root).get("/v1/stops", params={"q": "試験駅", "limit": 1}).json()
    assert body["total"] == 3
    assert body["data"] == [
        {
            "id": "kyoto-city-subway:s",
            "name": "試験",
            "mode": "subway",
            "coordinates": {"latitude": 35.0, "longitude": 135.75},
            "platforms": [
                {
                    "id": stop,
                    "label": None,
                    "coordinates": {"latitude": 35.0, "longitude": 135.75},
                }
                for stop in ("s1", "s2")
            ],
        }
    ]
    assert [source["id"] for source in body["sources"]] == [
        "kyoto-city-bus",
        "kyoto-city-subway",
    ]
    assert body["sources"][0]["retrieved_at"] == "2026-12-22T00:00:00Z"
    assert "公共交通オープンデータセンター" in body["sources"][0]["notices"][0]


def test_width_case_and_spaces_are_ignored(root: Path) -> None:
    assert normalize(" ＫＹＯＴＯ　駅 ") == "kyoto駅"
    assert names(client(root), " 試 験　橋 ") == [("bus", "試験橋")]


@pytest.mark.parametrize("query", ["", "%20", "q" * 101])
def test_invalid_query(root: Path, query: str) -> None:
    assert client(root).get(f"/v1/stops?q={query}").status_code == 422


def unavailable(cl: TestClient) -> bool:
    response = cl.get("/v1/stops", params={"q": "試験"})
    return response.status_code == 503 and response.json() == {
        "detail": {"code": "transit_data_unavailable"}
    }


@pytest.mark.parametrize("damage", ["archive", "manifest", "digest", "swapped"])
def test_one_unusable_feed_stops_transit_but_not_the_rest(
    root: Path, damage: str, caplog: pytest.LogCaptureFixture
) -> None:
    folder = root / "kyoto-city-subway"
    if damage == "archive":
        (folder / "feed.zip").unlink()
    elif damage == "manifest":
        (folder / "manifest.json").write_text("{}")
    elif damage == "digest":
        write_feed(folder / "feed.zip")
    else:
        text = (folder / "manifest.json").read_text()
        (folder / "manifest.json").write_text(text.replace("subway", "bus"))
    cl = client(root)
    assert unavailable(cl)
    assert "kyoto-city-subway" in caplog.text
    assert cl.get("/health").status_code == 200
    assert cl.get("/v1/facilities").status_code == 200
    states = {
        row["source"]["id"]: row["integration"]
        for row in cl.get("/v1/sources").json()["data"]
    }
    assert states["kyoto-city-bus"] == "local_feed"
    assert states["kyoto-city-subway"] == "unavailable_feed"


def test_permission_end_is_checked_on_each_request(root: Path) -> None:
    day = date(2027, 3, 12)
    settings = Settings(_env_file=None, gtfs_dir=root)
    cl = TestClient(create_app(settings=settings, today=lambda: day))
    assert not unavailable(cl)
    day = date(2027, 3, 13)
    assert unavailable(cl)


def test_feed_replaced_on_disk_waits_for_restart(root: Path) -> None:
    cl = client(root)
    renamed = FILES["stops.txt"].replace("試験橋", "新試験橋")
    store(root, "kyoto-city-bus", stops=renamed)
    assert names(cl, "新試験橋") == []
    assert names(client(root), "新試験橋") == [("bus", "新試験橋")]


def test_feed_replaced_while_loading_is_read_again(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link, old, new = (root / name for name in ("kyoto-city-bus", "old", "new"))
    store(root / "made", "kyoto-city-bus")
    (root / "made" / "kyoto-city-bus").rename(new)
    link.rename(old)
    link.symlink_to(old)

    def replaced(path: Path, feed_id: str) -> Feed:
        if path.parent == old:
            link.unlink()
            link.symlink_to(new)
            shutil.rmtree(old)
        return read_feed(path, feed_id)

    monkeypatch.setattr(transit, "read_feed", replaced)
    assert names(client(root), "試験橋") == [("bus", "試験橋")]


def test_day_changes_at_midnight_in_tokyo(monkeypatch: pytest.MonkeyPatch) -> None:
    class Clock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> Self:
            return cls(2027, 3, 12, 15, 0, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(app, "datetime", Clock)
    assert app.tokyo_today() == date(2027, 3, 13)


def test_loading_reads_only_configured_feeds(root: Path) -> None:
    store(root, "another-feed")
    assert [loaded.config.id for loaded in load_transit(root).feeds] == [
        "kyoto-city-bus",
        "kyoto-city-subway",
    ]
