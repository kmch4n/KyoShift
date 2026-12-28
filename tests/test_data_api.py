"""HTTP contracts use injected snapshots and never need live data services."""

import pytest
from fastapi.testclient import TestClient

from kyoshift.api.app import create_app
from kyoshift.domain.models import FacilitySnapshot
from kyoshift.settings import Settings


def test_toilets_keep_their_provenance(snapshot: FacilitySnapshot) -> None:
    query = "category=toilet&source=kyoto-city-toilets&feature=wheelchair_toilet"
    with TestClient(create_app(snapshot=snapshot, places=[])) as cl:
        result = cl.get(f"/v1/places?{query}").json()
        assert cl.get("/v1/facilities").status_code == 404
    assert result["total"] == 1
    assert result["data"][0]["features"] == {
        "wheelchair_toilet": True,
        "ostomate": False,
    }
    assert result["data"][0]["hours_text"] == "午前9時から午後5時まで"
    assert result["sources"][0]["license_name"] == "CC BY 4.0"
    assert result["sources"][0]["updated_on"] == "2026-09-04"
    assert "京都市" in result["sources"][0]["attribution"]


@pytest.mark.parametrize(
    "query",
    [
        "lat=35",
        "lon=135",
        "radius_m=500",
        "lat=91&lon=135",
        "lat=35&lon=181",
        "lat=nan&lon=135",
        "lat=35&lon=inf",
        "lat=35&lon=135&radius_m=nan",
        "lat=35&lon=135&radius_m=10001",
        "limit=0",
        "limit=101",
        "offset=-1",
        "q=%20",
        "feature=unknown",
    ],
)
def test_invalid_place_queries(query: str, snapshot: FacilitySnapshot) -> None:
    with TestClient(create_app(snapshot=snapshot)) as cl:
        assert cl.get(f"/v1/places?{query}").status_code == 422


def test_catalog_without_downloaded_feeds() -> None:
    with TestClient(create_app()) as cl:
        response = cl.get("/v1/sources")
    assert response.status_code == 200
    sources = {row["source"]["id"]: row for row in response.json()["data"]}
    assert sources["kyoto-city-toilets"]["integration"] == "place_snapshot"
    assert sources["kyoto-city-bus"]["integration"] == "unavailable_feed"
    assert sources["kyoto-city-subway"]["feed"]["usable_until"] == "2027-03-12"
    assert sources["kyoto-luggage-guidance"]["integration"] == "reference_only"
    assert sources["kyoto-comfort-forecast"]["integration"] == "application_required"


def test_real_packaged_snapshot_is_served() -> None:
    settings = Settings(_env_file=None, api_docs=True)
    with TestClient(create_app(settings)) as cl:
        result = cl.get("/v1/places?source=kyoto-city-toilets&q=清水&limit=100")
        schema = cl.get("/openapi.json").json()
    assert result.status_code == 200
    assert result.json()["total"] > 0
    assert all(
        "清水" in row["name"]
        or "清水" in (row["address"] or "")
        or "清水" in (row["name_reading"] or "")
        for row in result.json()["data"]
    )
    assert {"/v1/sources", "/v1/places", "/v1/stops"}.issubset(schema["paths"])
