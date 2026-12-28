"""Contracts of the place endpoints with invented places."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from kyoshift.api.app import create_app
from kyoshift.domain.models import Coordinates, FacilitySnapshot, SourceMetadata
from kyoshift.domain.places import (
    Category,
    Feature,
    FoundPlace,
    Match,
    Place,
    PlaceIndex,
    PlaceSnapshot,
)
from kyoshift.settings import Settings
from kyoshift.transit import load_transit


def place(
    key: str,
    category: Category = "bench",
    latitude: float | None = 35.0,
    name: str | None = None,
    **features: bool,
) -> Place:
    stated: dict[Feature, bool] = features  # type: ignore[assignment]
    return Place(
        id=f"made:{key}",
        source_id="made",
        category=category,
        name=name,
        coordinates=None
        if latitude is None
        else Coordinates(latitude=latitude, longitude=135),
        features=stated,
    )


MADE = PlaceSnapshot(
    source=SourceMetadata(
        id="made", title="m", publisher="m", url="u", attribution="a"
    ),
    original_sha256=["0" * 64],
    places=[
        place("a"),
        place("b", "baby_care", 35.002, "ＫＹＯＴＯ 駅", diaper_changing=True),
        place("c", "baby_care", 35.001, diaper_changing=False),
        place("d", "baby_care", 35.001),
        place("e", "sight", None, "所在不明の寺"),
    ],
)


@pytest.fixture
def cl(snapshot: FacilitySnapshot) -> TestClient:
    config = Settings(_env_file=None, rate_limits=False)
    return TestClient(create_app(config, snapshot, places=[MADE]))


def ids(cl: TestClient, query: str) -> list[str]:
    answer = cl.get(f"/v1/places?{query}")
    assert answer.status_code == 200, answer.text
    return [one["id"].partition(":")[2] for one in answer.json()["data"]]


def test_answers_name_every_counted_source_and_their_limits(cl: TestClient) -> None:
    query = "lat=35&lon=135&radius_m=1000"
    page = cl.get(f"/v1/places?{query}&limit=1&offset=50").json()
    assert page["data"] == [] and page["total"] > 0
    assert [one["id"] for one in page["sources"]] == ["kyoto-city-toilets", "made"]
    assert page["distance_kind"] == "straight_line"
    assert len(page["notices"]) == 2
    assert cl.get("/v1/places").json()["distance_kind"] is None
    around = cl.get("/v1/around?lat=35&lon=135&each=1").json()
    assert [one["id"] for one in around["sources"]] == [
        "kyoto-city-toilets",
        "made",
        "docomo-bike-share",
        "hello-cycling",
    ]


def test_sources_list_places_and_live_data_apart_from_the_page(cl: TestClient) -> None:
    entries = cl.get("/v1/sources").json()["data"]
    kinds = {one["source"]["id"]: one["integration"] for one in entries}
    assert kinds["made"] == "place_snapshot"
    assert kinds["kyoto-city-toilets"] == "place_snapshot"
    assert {name for name, kind in kinds.items() if kind == "live_file"} == {
        "docomo-bike-share",
        "hello-cycling",
        "jma-forecast",
    }


def test_only_the_page_is_turned_into_records(
    cl: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Turning every match into a record made one client slow down all others."""
    made: list[str] = []
    record = Match.record

    def counted(match: Match) -> FoundPlace:
        made.append(match.place.id)
        return record(match)

    monkeypatch.setattr(Match, "record", counted)
    cl.get("/v1/places?limit=1")
    assert len(made) == 1
    made.clear()
    cl.get("/v1/around?lat=35&lon=135&radius_m=2000&each=1")
    assert made == ["fixture:A", "made:c", "made:a"]  # One per category.


def test_filters(cl: TestClient) -> None:
    assert ids(cl, "source=made") == ["a", "b", "c", "d", "e"]
    assert ids(cl, "category=sight&category=bench") == ["a", "e"]
    assert ids(cl, "feature=diaper_changing") == ["b"]
    assert ids(cl, "q=kyoto駅") == ["b"]
    assert ids(cl, "source=made&limit=2&offset=1") == ["b", "c"]
    assert ids(cl, "source=other") == []


def test_near_places_come_first_and_unlocated_ones_never(cl: TestClient) -> None:
    near = "source=made&lat=35&lon=135"
    assert ids(cl, near) == ["a", "c", "d", "b"]
    assert ids(cl, f"{near}&radius_m=111.1") == ["a"]
    assert ids(cl, f"{near}&radius_m=111.3") == ["a", "c", "d"]


def test_order_is_by_distance_on_both_sides(cl: TestClient) -> None:
    near = "source=made&lat=35.0012&lon=135"
    assert ids(cl, near) == ["c", "d", "b", "a"]


def test_toilets_are_places_too(cl: TestClient) -> None:
    answer = cl.get("/v1/places?category=toilet&feature=wheelchair_toilet").json()
    assert [one["id"] for one in answer["data"]] == ["fixture:B"]
    assert answer["data"][0]["features"] == {
        "wheelchair_toilet": True,
        "ostomate": False,
    }
    assert [one["id"] for one in answer["sources"]] == ["kyoto-city-toilets"]


def test_one_place(cl: TestClient) -> None:
    assert cl.get("/v1/places/made:b").json()["data"]["name"] == "ＫＹＯＴＯ 駅"
    missing = cl.get("/v1/places/made:zz")
    assert (missing.status_code, missing.json()) == (
        404,
        {"detail": {"code": "place_not_found"}},
    )


def test_categories_count_every_source(cl: TestClient) -> None:
    counts = {one["id"]: one for one in cl.get("/v1/categories").json()["data"]}
    assert counts["baby_care"]["by_source"] == {"made": 3}
    assert counts["toilet"]["total"] == 3
    assert counts["wifi"] == {
        "id": "wifi",
        "name": "公衆Wi-Fi",
        "total": 0,
        "by_source": {},
    }


def test_around_names_empty_categories_and_missing_data(cl: TestClient) -> None:
    answer = cl.get("/v1/around?lat=35&lon=135&radius_m=150&each=1").json()
    groups = {one["id"]: one for one in answer["places"]}
    assert groups["baby_care"]["total"] == 2
    assert [one["id"] for one in groups["baby_care"]["nearest"]] == ["made:c"]
    assert groups["wifi"]["total"] == 0
    assert answer["weather"]["status"] == "unavailable"
    assert answer["stops"] == {"status": "unavailable", "total": 0, "nearest": []}
    assert {one["status"] for one in answer["bicycles"]["operators"]} == {"unavailable"}
    assert "0件" in answer["notices"][0]


def test_around_finds_stops(two_feeds, snapshot: FacilitySnapshot) -> None:  # type: ignore[no-untyped-def]
    transit = load_transit(two_feeds)
    first = next(iter(transit.groups.values()))
    app = create_app(
        Settings(_env_file=None, rate_limits=False),
        snapshot,
        transit,
        lambda: date(2026, 12, 22),
        places=[MADE],
    )
    query = {"lat": first.platforms[0].latitude, "lon": first.platforms[0].longitude}
    stops = TestClient(app).get("/v1/around", params=query).json()["stops"]
    assert stops["status"] == "available"
    assert stops["nearest"][0]["distance_m"] == 0


@pytest.mark.parametrize(
    "path",
    [
        "places?category=nothing",
        "places?feature=nothing",
        "places?lat=35",
        "places?radius_m=5",
        "places?q=%20",
        "places?limit=101",
        "bicycles?lat=35",
        "bicycles?lat=35&lon=nan",
        "around?lat=35&lon=135&radius_m=2001",
        "around?lat=35&lon=135&each=11",
    ],
)
def test_invalid_queries(cl: TestClient, path: str) -> None:
    assert cl.get(f"/v1/{path}").status_code == 422


def test_index_refuses_mixed_up_data() -> None:
    with pytest.raises(ValueError, match="loaded twice"):
        PlaceIndex([MADE, MADE])
    twice = MADE.model_copy(update={"places": [MADE.places[0]] * 2})
    with pytest.raises(ValueError, match="used twice"):
        PlaceIndex([twice])
