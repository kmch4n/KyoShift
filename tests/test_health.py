"""Check the initial HTTP contract without a live server or source data."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kyoshift.api.app import create_app
from kyoshift.settings import Settings


def test_health_without_configuration(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("ODPT_CONSUMER_KEY", raising=False)

    with TestClient(create_app()) as cl:
        response = cl.get("/health")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"status": "ok"}


def test_health_contract_is_published_in_openapi() -> None:
    settings = Settings(_env_file=None, api_docs=True)
    with TestClient(create_app(settings)) as cl:
        response = cl.get("/openapi.json")

    assert response.status_code == 200
    operation = response.json()["paths"]["/health"]["get"]
    assert "200" in operation["responses"]
