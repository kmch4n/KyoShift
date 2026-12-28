"""Contracts of related records, places along a way, opening times and seasons."""

from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kyoshift.adapters.place_sources import scheduled
from kyoshift.api.app import create_app
from kyoshift.domain.models import Coordinates, FacilitySnapshot, SourceMetadata
from kyoshift.domain.places import Category, Place, PlaceSnapshot
from kyoshift.domain.seasons import days_from
from kyoshift.domain.way import Way
from kyoshift.settings import Settings

METRE = 1 / 111_195
LEFT_OUT = ("openstreetmap", "ritsumeikan-heian-excavations")


def made(source: str, *places: Place) -> PlaceSnapshot:
    return scheduled(
        PlaceSnapshot(
            source=SourceMetadata(
                id=source, title="m", publisher="m", url="u", attribution="a"
            ),
            original_sha256=["0" * 64],
            places=list(places),
        )
    )


def place(
    key: str,
    category: Category,
    north: float,
    name: str | None = None,
    hours: str | None = None,
    closed: str | None = None,
) -> Place:
    return Place(
        id=key,
        source_id=key.partition(":")[0],
        category=category,
        name=name,
        coordinates=Coordinates(latitude=35.1 + north * METRE, longitude=135),
        hours_text=hours,
        closed_text=closed,
    )


@pytest.fixture
def cl(snapshot: FacilitySnapshot) -> TestClient:
    sights = made(
        "one",
        place("one:temple", "sight", 100, "見本寺", "9時～17時", "火曜日"),
        place("one:garden", "sight", 200, "見本園", "9時～17時", "不定休"),
        place("one:bar", "shop", 300, "見本店", "17:00～翌2:00", "無休"),
        place("one:bench", "bench", 50),
    )
    history = made(
        "two",
        place("two:temple", "historic_place", 120, "見本寺"),
        place("two:hall", "heritage", 130, "見本寺本堂"),
    )
    config = Settings(_env_file=None, rate_limits=False)
    return TestClient(create_app(config, snapshot, places=[sights, history]))


def get(cl: TestClient, path: str) -> Any:
    answer = cl.get(f"/v1/{path}")
    assert answer.status_code == 200, answer.text
    return answer.json()


def keys(answer: Any) -> list[str]:
    return [one["id"].partition(":")[2] for one in answer["data"]]


def test_one_place_with_everything_tied_to_it(cl: TestClient) -> None:
    answer = get(cl, "places/one:temple")
    assert [(one["relation"], one["place"]["id"]) for one in answer["related"]] == [
        ("same_place", "two:temple"),
        ("part", "two:hall"),
    ]
    assert answer["related"][0]["distance_m"] == pytest.approx(20, abs=0.1)
    assert [one["id"] for one in answer["sources"]] == ["one", "two"]
    assert any("related" in one for one in answer["notices"])
    alone = get(cl, "places/one:garden")
    assert alone["related"] == [] and len(alone["notices"]) == 1


def test_open_places_only(cl: TestClient) -> None:
    query = "places?source=one&open_at=2026-12-16T"
    noon = get(cl, f"{query}12:00")
    assert keys(noon) == ["temple"] and noon["total"] == 1
    assert noon["opening"] == {"open": 1, "closed": 1, "unknown": 2}
    assert len(noon["notices"]) == 3
    assert keys(get(cl, f"{query}01:59")) == ["bar"]
    assert get(cl, "places?source=one")["opening"] is None
    schedule = noon["data"][0]["schedule"]
    assert (schedule["opens"], schedule["closes"]) == ("09:00", "17:00")
    assert schedule["closed_weekdays"][0]["weekday"] == "tue"


UP = "point=35.1,135.0&point=35.103,135.0"


def test_places_come_in_walking_order(cl: TestClient) -> None:
    answer = get(cl, f"along?{UP}")
    assert keys(answer) == ["bench", "temple", "temple", "hall", "garden", "bar"]
    assert answer["data"][1]["along_m"] == pytest.approx(100, abs=0.1)
    assert answer["length_m"] == pytest.approx(333.6, abs=0.1)
    assert answer["categories"][0] == {
        "id": "sight",
        "name": "観光地・観光施設",
        "total": 2,
    }
    back = "point=35.103,135.0&point=35.1,135.0"
    assert keys(get(cl, f"along?{back}"))[0] == "bar"
    page = get(cl, f"along?{UP}&category=sight&category=bench&limit=1&offset=1")
    assert keys(page) == ["temple"] and page["total"] == 3
    late = get(cl, f"along?{UP}&open_at=2026-12-16T18:00")
    assert keys(late) == ["bar"]
    assert late["opening"] == {"open": 1, "closed": 1, "unknown": 4}
    assert [one["id"] for one in answer["sources"]] == ["one", "two"]
    assert [one["id"] for one in late["sources"]] == ["one", "cabinet-office-holidays"]


def test_only_near_the_line(cl: TestClient) -> None:
    beside = "point=35.1,135.0005&point=35.103,135.0005"  # 45.5 m to the east.
    assert get(cl, f"along?{beside}&within_m=45")["total"] == 0
    assert get(cl, f"along?{beside}&within_m=46")["total"] == 6
    # The ends are round: the bench lies 50 m before this line.
    ahead = "point=35.1009,135&point=35.103,135"
    assert "bench" not in keys(get(cl, f"along?{ahead}&within_m=50"))
    assert "bench" in keys(get(cl, f"along?{ahead}&within_m=51"))


def test_the_longest_way(cl: TestClient) -> None:
    for metres, status in ((9_999, 200), (10_001, 422)):
        end = 35.1 + metres * METRE
        answer = cl.get(f"/v1/along?point=35.1,135&point={end:.6f},135")
        assert answer.status_code == status


def test_share_alike_sources_stay_apart(snapshot: FacilitySnapshot) -> None:
    lists = [
        made("one", place("one:1", "sight", 0, "見本寺")),
        *(made(name, place(f"{name}:1", "culture", 0, "見本寺")) for name in LEFT_OUT),
    ]
    config = Settings(_env_file=None, rate_limits=False)
    cl = TestClient(create_app(config, snapshot, places=lists))
    assert get(cl, "places/one:1")["related"] == []


def test_a_way_may_stand_still_and_cross_itself() -> None:
    def at(north: float, east: float) -> Coordinates:
        return Coordinates(latitude=north * METRE, longitude=east * METRE)

    still = Way([at(0, 0), at(0, 0)])
    assert still.length_m == 0
    assert still.locate(at(3, 4)) == pytest.approx((5, 0))
    there_and_back = Way([at(0, 0), at(100, 0), at(0, 0)])
    assert there_and_back.length_m == pytest.approx(200, abs=0.1)
    assert there_and_back.locate(at(30, 0)) == pytest.approx((0, 30), abs=0.1)


def test_seasons(cl: TestClient) -> None:
    whole = get(cl, "seasons")
    assert whole["total"] == len(whole["data"]) == 31
    assert whole["source"]["publisher"] == "気象庁"
    assert whole["data"][0]["days_from_normal"] is None
    cherry = next(one for one in whole["data"] if one["name"] == "さくらの開花")
    assert (cherry["normal"], cherry["earliest"]) == (
        "03-26",
        {"year": 2021, "day": "03-16"},
    )
    near = get(cl, "seasons?on=2027-03-26&within_days=0")
    assert {one["name"] for one in near["data"]} == {"さくらの開花", "ひばりの初鳴"}
    winter = get(cl, "seasons?on=2027-01-02")
    assert [(one["name"], one["days_from_normal"]) for one in winter["data"]] == [
        ("かえでの落葉", 15)
    ]


@pytest.mark.parametrize(
    ("normal", "day", "expected"),
    [
        ("12-31", date(2027, 1, 2), 2),
        ("01-02", date(2026, 12, 31), -2),
        ("02-29", date(2027, 3, 1), 0),
        ("02-29", date(2028, 2, 28), -1),
    ],
)
def test_the_nearest_normal_day(normal: str, day: date, expected: int) -> None:
    assert days_from(normal, day) == expected


@pytest.mark.parametrize(
    "path",
    [
        "along",
        "along?point=35,135",
        "along?" + "&".join(["point=35,135"] * 21),
        "along?point=35,135&point=95,135",
        "along?point=35,135&point=35",
        "along?point=35,135&point=nan,135",
        "along?point=35,135&point=35.2,135",
        f"along?{UP}&within_m=501",
        f"along?{UP}&category=nothing",
        f"along?{UP}&open_at=2026-12-16",
        "places?open_at=2026-02-30T12:00",
        "places?open_at=2026-12-16T25:00",
        "places?open_at=2026-12-16T12:00%2B09:00",
        "places?open_at=1790000000",
        "places?open_at=0001-01-01T00:30",
        f"along?{UP}&open_at=9999-12-31T23:59",
        "seasons?on=2027-02-29",
        "seasons?on=0001-01-01",
        "seasons?on=20270101",
        "seasons?within_days=3",
        "seasons?on=2027-01-01&within_days=61",
    ],
)
def test_invalid_queries(cl: TestClient, path: str) -> None:
    assert cl.get(f"/v1/{path}").status_code == 422
