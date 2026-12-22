"""The journey contract over two synthetic feeds and a toilet."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from threading import Event, Semaphore
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from two_feeds import LUGGAGE, STATION, TEMPLE, write_two_feeds

from kyoshift.api import routes
from kyoshift.api.app import create_app
from kyoshift.domain import rounds
from kyoshift.domain.models import Coordinates, FacilitySnapshot
from kyoshift.settings import Settings


@pytest.fixture
def cl(two_feeds: Path, snapshot: FacilitySnapshot) -> TestClient:
    return client(two_feeds, snapshot)


def client(
    root: Path, snapshot: FacilitySnapshot, today: date = date(2026, 12, 23)
) -> TestClient:
    first, *rest = snapshot.facilities
    near = first.model_copy(
        update={"coordinates": Coordinates(latitude=35.0510, longitude=135.75)}
    )
    facilities = snapshot.model_copy(update={"facilities": [near, *rest]})
    settings = Settings(_env_file=None, gtfs_dir=root)
    app = create_app(settings=settings, snapshot=facilities, today=lambda: today)
    return TestClient(app)


def body(after: str = "2026-12-23T10:00:00+09:00", **changes: Any) -> dict[str, Any]:
    return {
        "origin": {"stop_group_id": STATION},
        "destination": {"stop_group_id": TEMPLE},
        "time": {"depart_after": after},
        **changes,
    }


def ask(cl: TestClient, wanted: dict[str, Any]) -> dict[str, Any]:
    response = cl.post("/v1/journeys", json=wanted)
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def clock(value: str) -> str:
    assert value.endswith("+09:00")
    return value[11:16]


LUGGAGE_VISIT = {
    "place": {"stop_group_id": LUGGAGE},
    "label": " 荷物預かり ",
    "minutes": 30,
}


def test_j1_drop_bags_then_travel(cl: TestClient) -> None:
    direct = ask(cl, body())["options"][0]
    errand = ask(cl, body(visits=[LUGGAGE_VISIT]))["options"][0]
    assert (clock(direct["departure"]), clock(direct["arrival"])) == ("10:00", "10:40")
    assert (clock(errand["departure"]), clock(errand["arrival"])) == ("10:00", "11:20")
    assert errand["total_minutes"] == 80
    assert errand["rides"] == 2

    # 56 m on foot is 2 minutes, so the bus at 10:20 leaves during the visit.
    legs = [
        (leg["type"], clock(leg["departure"]), clock(leg["arrival"]))
        for leg in errand["legs"]
    ]
    assert legs == [
        ("ride", "10:00", "10:10"),
        ("walk", "10:10", "10:12"),
        ("visit", "10:12", "10:42"),
        ("wait", "10:42", "11:00"),
        ("ride", "11:00", "11:20"),
    ]
    ride, walk, visit = errand["legs"][:3]
    assert ride["feed_id"] == "kyoto-city-subway"
    assert ride["route_name"] == "試験線"
    assert ride["headsign"] is None
    assert ride["service_date"] == "2026-12-23"
    assert ride["board"] == {
        "id": "s1",
        "label": "1",
        "coordinates": {"latitude": 35.0, "longitude": 135.75},
        "feed_id": "kyoto-city-subway",
        "name": "試験中央",
    }
    assert walk["basis"] == "straight_line_estimate"
    assert (walk["distance_m"], walk["minutes"]) == (56, 2)
    assert walk["start"]["name"] == "試験北"
    assert walk["end"] is None
    assert (visit["visit"], visit["label"], visit["minutes"]) == (0, " 荷物預かり ", 30)
    assert errand["legs"][4]["headsign"] == "試験寺"


def test_j2_toilet_on_the_way(cl: TestClient) -> None:
    visit = {"place": {"facility_id": "fixture:B"}, "minutes": 5}
    result = ask(cl, body(visits=[visit]))
    option = result["options"][0]
    # 2 minutes there, 5 inside and 3 back to the stop: exactly the 10:20 bus.
    assert clock(option["arrival"]) == "10:40"
    assert [leg["label"] for leg in option["legs"] if leg["type"] == "visit"] == [None]
    assert [source["id"] for source in result["sources"]] == [
        *("kyoto-city-bus", "kyoto-city-subway", "kyoto-city-toilets"),
    ]


def test_j3_latest_departure_for_an_appointment(cl: TestClient) -> None:
    time = {"arrive_by": "2026-12-23T11:50:00+09:00"}
    option = ask(cl, body(time=time, visits=[LUGGAGE_VISIT]))["options"][0]
    assert (clock(option["departure"]), clock(option["arrival"])) == ("10:20", "11:50")
    time = {"arrive_by": "2026-12-23T11:49:00+09:00"}
    option = ask(cl, body(time=time, visits=[LUGGAGE_VISIT]))["options"][0]
    assert (clock(option["departure"]), clock(option["arrival"])) == ("10:00", "11:20")
    time = {"arrive_by": "2026-12-23T11:19:00+09:00"}
    assert ask(cl, body(time=time, visits=[LUGGAGE_VISIT]))["options"] == []


def test_response_states_its_basis_and_feeds(cl: TestClient) -> None:
    result = ask(cl, body())
    assert result["timing_basis"] == "timetable"
    assert result["warnings"] == []
    assert result["feeds"][0] == {
        "feed_id": "kyoto-city-bus",
        "version": "v1",
        "valid_from": "2026-12-01",
        "valid_to": "2027-03-31",
    }
    assert "正確・完全" in result["sources"][0]["notices"][1]


def test_other_offsets_mean_the_same_moment(cl: TestClient) -> None:
    assert ask(cl, body("2026-12-23T01:00:00Z")) == ask(cl, body())


def test_coordinates_and_walk_only(cl: TestClient) -> None:
    result = ask(
        cl,
        body(
            origin={"lat": 35.0, "lon": 135.75},
            destination={"lat": 35.0045, "lon": 135.75},
        ),
    )
    option = result["options"][0]
    assert option["rides"] == 0
    assert option["warnings"] == []
    assert [leg["type"] for leg in option["legs"]] == ["walk"]


@pytest.mark.parametrize(
    ("time", "arrival", "warned"),
    [
        ("2026-12-23T10:30:00+09:00", "11:20", False),
        ("2026-12-23T12:00:00+09:00", "00:30", False),
        # The 24:10 bus still belongs to the day before.
        ("2026-12-24T00:10:00+09:00", "00:30", False),
        ("2026-12-24T00:11:00+09:00", "05:50", True),
        # Nothing of the day before can still be running.
        ("2026-12-24T00:31:00+09:00", "05:50", False),
    ],
)
def test_next_service_day_warning(
    cl: TestClient, time: str, arrival: str, warned: bool
) -> None:
    wanted = body(time, origin={"stop_group_id": LUGGAGE}, limit=1)
    option = ask(cl, wanted)["options"][0]
    assert clock(option["arrival"]) == arrival
    assert option["warnings"] == (["next_service_day"] if warned else [])


def test_every_choice_reaches_the_search(cl: TestClient) -> None:
    assert len(ask(cl, body(limit=1))["options"]) == 1
    assert len(ask(cl, body(limit=5))["options"]) == 2
    walk: dict[str, Any] = {
        "origin": {"lat": 35.0, "lon": 135.75},
        "destination": {"lat": 35.0045, "lon": 135.75},
    }
    normal = ask(cl, body(**walk))["options"][0]
    slow = ask(cl, body(**walk, pace="slow"))["options"][0]
    assert (normal["walking_m"], normal["total_minutes"]) == (501, 10)
    assert (slow["walking_m"], slow["total_minutes"]) == (501, 14)


def test_ride_ends_where_the_traveller_gets_off(cl: TestClient) -> None:
    ride, walk, *_, last = ask(cl, body())["options"][0]["legs"]
    assert (ride["alight"]["id"], last["alight"]["id"]) == ("s2", "t")
    assert (walk["start"]["id"], walk["end"]["id"]) == ("s2", "l")


def test_arriving_by_a_time_never_warns_about_the_next_day(cl: TestClient) -> None:
    time = {"arrive_by": "2026-12-24T06:00:00+09:00"}
    option = ask(cl, body(time=time, origin={"stop_group_id": LUGGAGE}))["options"][0]
    assert clock(option["departure"]) == "05:30"
    assert option["warnings"] == []


@pytest.mark.parametrize("shorter", ["kyoto-city-bus", "kyoto-city-subway"])
def test_coverage_is_what_both_feeds_cover(
    tmp_path: Path, snapshot: FacilitySnapshot, shorter: str
) -> None:
    write_two_feeds(tmp_path, valid_to={shorter: "20261224"})
    both = client(tmp_path, snapshot)
    late = refused(both, body("2026-12-25T10:00:00+09:00"), 422)
    assert late == NOT_COVERED | {"valid_to": "2026-12-24"}
    result = ask(both, body("2026-12-24T10:00:00+09:00"))
    assert result["warnings"] == ["adjacent_service_day_not_covered"]


def refused(cl: TestClient, wanted: dict[str, Any], status: int) -> Any:
    response = cl.post("/v1/journeys", json=wanted)
    assert response.status_code == status, response.text
    return response.json()["detail"]


NOT_COVERED = {
    "code": "service_date_not_covered",
    "valid_from": "2026-12-01",
    "valid_to": "2027-03-31",
}


@pytest.mark.parametrize(
    "time",
    [
        *("2026-11-30T23:59:00+09:00", "2027-04-01T00:00:00+09:00"),
        *("0001-01-01T00:00:00+09:00", "9999-12-31T23:59:59-09:00"),
    ],
)
def test_uncovered_date(cl: TestClient, time: str) -> None:
    assert refused(cl, body(time), 422) == NOT_COVERED
    assert refused(cl, body(time={"arrive_by": time}), 422) == NOT_COVERED


def test_uncovered_neighbour_warns_or_refuses(cl: TestClient) -> None:
    result = ask(cl, body("2027-03-31T10:00:00+09:00"))
    assert result["warnings"] == ["adjacent_service_day_not_covered"]
    assert result["options"]
    assert refused(cl, body("2027-03-31T10:30:00+09:00"), 422) == NOT_COVERED
    early = body(time={"arrive_by": "2026-12-01T05:00:00+09:00"})
    assert refused(cl, early, 422) == NOT_COVERED


def test_nothing_found_on_covered_days_is_an_empty_list(cl: TestClient) -> None:
    far = {"lat": 35.5, "lon": 135.75}
    result = ask(cl, body(destination=far))
    assert (result["options"], result["warnings"]) == ([], [])


def test_unknown_places(cl: TestClient) -> None:
    unknown = {"place": {"facility_id": "none"}, "minutes": 5}
    assert refused(cl, body(visits=[LUGGAGE_VISIT, unknown]), 404) == {
        "code": "place_not_found",
        "place": "visits.1",
    }
    wanted = body(origin={"stop_group_id": "none"})
    assert refused(cl, wanted, 404)["place"] == "origin"
    wanted = body(destination={"facility_id": "fixture:C"})
    assert refused(cl, wanted, 422)["code"] == "place_without_coordinates"


PLACE = {"stop_group_id": TEMPLE}


@pytest.mark.parametrize(
    "changes",
    [
        {"origin": {}},
        {"origin": {"lat": 35.0}},
        {"origin": {**PLACE, "lat": 35.0, "lon": 135.0}},
        {"origin": {**PLACE, "facility_id": "x"}},
        {"origin": {"lat": 91.0, "lon": 135.0}},
        {"origin": {"lat": "35", "lon": 135.0}},
        {"origin": {**PLACE, "name": "x"}},
        {"visits": [LUGGAGE_VISIT] * 4},
        {"visits": [{"place": PLACE, "minutes": 0}]},
        {"visits": [{"place": PLACE, "minutes": 241}]},
        {"visits": [{"place": PLACE, "minutes": True}]},
        {"visits": [{"place": PLACE, "minutes": 5, "label": "あ" * 51}]},
        {"time": {}},
        {"time": {"depart_after": "2026-12-23T10:00:00"}},
        {"time": {"depart_after": 1_800_000_000}},
        {"time": {"depart_after": "1800000000"}},
        {"time": {"depart_after": "2026-12-23"}},
        {
            "time": {
                "depart_after": "2026-12-23T10:00:00+09:00",
                "arrive_by": "2026-12-23T11:00:00+09:00",
            }
        },
        {"pace": "fast"},
        {"limit": 0},
        {"limit": 6},
    ],
)
def test_invalid_shape(cl: TestClient, changes: dict[str, Any]) -> None:
    problems = refused(cl, body(**changes), 422)
    assert all(set(problem) == {"type", "loc", "msg"} for problem in problems)


@pytest.mark.parametrize("value", ["NaN", "Infinity", "1e999"])
def test_numbers_json_cannot_hold(cl: TestClient, value: str) -> None:
    text = (
        f'{{"origin": {{"lat": {value}, "lon": 135}}, "destination": '
        '{"lat": 35, "lon": 135}, "time": {"depart_after": "2026-12-23T10:00:00Z"}}'
    )
    response = cl.post(
        "/v1/journeys", content=text, headers={"content-type": "application/json"}
    )
    assert response.status_code == 422


def test_errors_are_few_and_hide_unknown_field_names(cl: TestClient) -> None:
    unknown: dict[str, Any] = {f"秘密{n}": 1 for n in range(1000)}
    response = cl.post("/v1/journeys", json=body(**unknown))
    assert response.status_code == 422
    assert len(response.json()["detail"]) == 20
    assert "秘密" not in str(response.json())


def test_errors_do_not_repeat_what_was_sent(cl: TestClient) -> None:
    visit = {"place": PLACE, "minutes": 0, "label": "秘密の用事"}
    response = cl.post("/v1/journeys", json=body(visits=[visit]))
    assert response.status_code == 422
    assert "秘密" not in response.json().__repr__()


def test_too_large_a_search_is_an_error_not_a_shorter_list(
    cl: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rounds, "MOST_LABELS", 1)
    assert refused(cl, body(), 422) == {"code": "search_too_large"}


@pytest.mark.parametrize(("waiting", "seconds"), [(8, 0.05), (0, 60)])
def test_searches_beyond_the_limit_are_refused_then_accepted_again(
    two_feeds: Path,
    snapshot: FacilitySnapshot,
    monkeypatch: pytest.MonkeyPatch,
    waiting: int,
    seconds: float,
) -> None:
    """Refused after waiting in vain, or at once when no more may wait."""
    started, finish = Semaphore(0), Event()

    def slow(*_: Any) -> Any:
        started.release()
        assert finish.wait(10)
        raise HTTPException(418)

    monkeypatch.setattr(routes, "MAX_WAITING", waiting)
    monkeypatch.setattr(routes, "SEARCH_WAIT_SECONDS", seconds)
    monkeypatch.setattr(routes, "plan", slow)
    cl = client(two_feeds, snapshot)
    with ThreadPoolExecutor(routes.MAX_SEARCHES) as pool:
        running = [
            pool.submit(cl.post, "/v1/journeys", json=body())
            for _ in range(routes.MAX_SEARCHES)
        ]
        try:
            for _ in running:
                assert started.acquire(timeout=10)
            refusal = cl.post("/v1/journeys", json=body())
            assert not finish.is_set()
            assert refusal.status_code == 503
            assert refusal.json() == {"detail": {"code": "busy"}}
            assert refusal.headers["Retry-After"] == "5"
        finally:
            finish.set()
        assert {done.result().status_code for done in running} == {418}
    # Failed searches give their place back.
    assert refused(cl, body(), 418)


def test_unusable_feed(two_feeds: Path, snapshot: FacilitySnapshot) -> None:
    expired = client(two_feeds, snapshot, today=date(2027, 3, 13))
    code = {"code": "transit_data_unavailable"}
    assert refused(expired, body(), 503) == code
    (two_feeds / "kyoto-city-bus" / "feed.zip").unlink()
    assert refused(client(two_feeds, snapshot), body(), 503) == code
