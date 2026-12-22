"""Mocked upstream contracts and sanitized failures; no production keys."""

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import AnyHttpUrl, SecretStr, ValidationError

from kyoshift.api.app import create_app
from kyoshift.settings import Settings

SECRET = "synthetic-key-not-a-production-secret"


def settings() -> Settings:
    return Settings(
        _env_file=None,
        kcb_base_url=AnyHttpUrl("http://127.0.0.1:8081/kcb_api/"),
        kcb_api_key=SecretStr(SECRET),
    )


def test_upstream_mapping_and_attribution() -> None:
    def handle(request: httpx2.Request) -> httpx2.Response:
        assert request.method == "GET"
        assert request.url.path == "/kcb_api/stops/search"
        assert request.url.params["q"] == "京都駅"
        assert request.url.params["limit"] == "2"
        assert request.headers["X-API-Key"] == SECRET
        assert SECRET not in str(request.url)
        return httpx2.Response(
            200,
            json={
                "success": True,
                "query": "京都駅",
                "count": 1,
                "stops": [
                    {
                        "stop_name": "京都駅前",
                        "stop_ids": ["synthetic-1", "synthetic-2"],
                    }
                ],
            },
        )

    with TestClient(
        create_app(settings=settings(), transport=httpx2.MockTransport(handle))
    ) as cl:
        response = cl.get("/v1/stops", params={"q": " 京都駅 ", "limit": 2})
        catalog = cl.get("/v1/sources")
    assert response.status_code == 200
    result = response.json()
    assert result["data"] == [
        {"name": "京都駅前", "platform_ids": ["synthetic-1", "synthetic-2"]}
    ]
    assert result["total"] == 1
    assert result["source"]["retrieved_at"] is not None
    assert result["source"]["updated_on"] is None
    assert len(result["source"]["notices"]) == 3
    assert SECRET not in response.text + catalog.text
    assert catalog.json()["data"][1]["integration"] == "configured_api"


@pytest.mark.parametrize("status", [301, 401, 403, 429, 500])
def test_upstream_http_errors_are_not_forwarded(status: int) -> None:
    calls = 0

    def handle(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        return httpx2.Response(
            status,
            text=f"private upstream body {SECRET}",
            headers={"Location": "https://other.example/private"},
        )

    with TestClient(
        create_app(settings=settings(), transport=httpx2.MockTransport(handle))
    ) as cl:
        response = cl.get("/v1/stops?q=京都")
    assert response.status_code == 502
    assert response.json() == {"detail": {"code": "upstream_error"}}
    assert calls == 1
    assert SECRET not in response.text


@pytest.mark.parametrize(
    "payload",
    [
        b"not json",
        b'{"success": false, "count": 0, "stops": []}',
        b'{"success": true, "count": 1, "stops": []}',
        b'{"success": true, "count": 1, "stops": [{"stop_name":"x","stop_ids":[]}]}',
    ],
)
def test_malformed_upstream_payload_is_sanitized(payload: bytes) -> None:
    def handle(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=payload)

    with TestClient(
        create_app(settings=settings(), transport=httpx2.MockTransport(handle))
    ) as cl:
        response = cl.get("/v1/stops?q=京都")
    assert response.status_code == 502
    assert response.json() == {"detail": {"code": "upstream_error"}}


def test_timeout_is_distinct_from_other_source_failures() -> None:
    def handle(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout(f"private timeout {SECRET}", request=request)

    with TestClient(
        create_app(settings=settings(), transport=httpx2.MockTransport(handle))
    ) as cl:
        response = cl.get("/v1/stops?q=京都")
    assert response.status_code == 504
    assert response.json() == {"detail": {"code": "upstream_timeout"}}


@pytest.mark.parametrize("query", ["", "q=%20", "q=京都&limit=0", "q=京都&limit=51"])
def test_invalid_stop_queries_do_not_call_upstream(query: str) -> None:
    def handle(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("Invalid query reached the upstream")

    with TestClient(
        create_app(settings=settings(), transport=httpx2.MockTransport(handle))
    ) as cl:
        assert cl.get(f"/v1/stops?{query}").status_code == 422


@pytest.mark.parametrize(
    "url",
    [
        "http://remote.example/kcb_api/",
        "https://user:password@example.com/",
        "https://example.com/?key=secret",
        "https://example.com/#fragment",
    ],
)
def test_configuration_rejects_insecure_or_credential_bearing_urls(url: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, kcb_base_url=AnyHttpUrl(url), kcb_api_key=None)
