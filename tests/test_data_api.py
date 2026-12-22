"""HTTP contracts use injected snapshots and never need live data services."""

import pytest
from fastapi.testclient import TestClient

from kyoshift.api.app import create_app
from kyoshift.domain.models import FacilitySnapshot
from kyoshift.settings import Settings


def test_facility_provenance_and_unknown_availability(
    snapshot: FacilitySnapshot,
) -> None:
    with TestClient(
        create_app(
            settings=Settings(_env_file=None, kcb_api_key=None), snapshot=snapshot
        )
    ) as cl:
        response = cl.get("/v1/facilities", params={"wheelchair": "true"})
    assert response.status_code == 200
    result = response.json()
    assert result["total"] == 1
    assert result["data"][0]["equipment"]["baby_support"] is None
    assert result["data"][0]["availability"] == "unknown"
    assert result["data"][0]["opening_hours_text"] == "午前9時から午後5時まで"
    assert result["source"]["license_name"] == "CC BY 4.0"
    assert result["source"]["updated_on"] == "2026-09-04"
    assert "京都市" in result["source"]["attribution"]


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
        "wheelchair=unknown",
    ],
)
def test_invalid_facility_queries(query: str, snapshot: FacilitySnapshot) -> None:
    with TestClient(
        create_app(
            settings=Settings(_env_file=None, kcb_api_key=None), snapshot=snapshot
        )
    ) as cl:
        assert cl.get(f"/v1/facilities?{query}").status_code == 422


def test_catalog_and_unconfigured_kcb() -> None:
    with TestClient(
        create_app(settings=Settings(_env_file=None, kcb_api_key=None))
    ) as cl:
        response = cl.get("/v1/sources")
        stops = cl.get("/v1/stops?q=京都駅")
    assert response.status_code == 200
    sources = {row["source"]["id"]: row for row in response.json()["data"]}
    assert sources["kyoto-city-toilets"]["integration"] == "snapshot"
    assert sources["kcb-api"]["integration"] == "unconfigured_api"
    assert sources["kyoto-luggage-guidance"]["integration"] == "reference_only"
    assert sources["kyoto-comfort-forecast"]["integration"] == "application_required"
    assert stops.status_code == 503
    assert stops.json() == {"detail": {"code": "source_not_configured"}}


def test_real_packaged_snapshot_is_served() -> None:
    with TestClient(
        create_app(settings=Settings(_env_file=None, kcb_api_key=None))
    ) as cl:
        result = cl.get("/v1/facilities", params={"q": "清水", "limit": 100})
        schema = cl.get("/openapi.json").json()
    assert result.status_code == 200
    assert result.json()["total"] > 0
    assert all(
        "清水" in row["name"]
        or "清水" in (row["address"] or "")
        or "清水" in (row["name_reading"] or "")
        for row in result.json()["data"]
    )
    assert {"/v1/sources", "/v1/facilities", "/v1/stops"}.issubset(schema["paths"])
