"""What the application refuses, limits and leaves unsaid once it is public."""

import asyncio
import logging
from functools import partial
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.types import Message

from kyoshift.api.app import create_app
from kyoshift.api.guard import LOOKUPS, MAX_BODY, SEARCHES, Allowance, Guard, sender
from kyoshift.domain.models import FacilitySnapshot
from kyoshift.settings import Settings

SOURCES = "/v1/sources"
JOURNEYS = "/v1/journeys"


@pytest.fixture
def cl(two_feeds: Path, snapshot: FacilitySnapshot) -> TestClient:
    settings = Settings(_env_file=None, gtfs_dir=two_feeds)
    return TestClient(
        create_app(settings=settings, snapshot=snapshot),
        base_url="https://kyoshift.test",
    )


def test_documentation_is_off_unless_asked_for(
    cl: TestClient, two_feeds: Path, snapshot: FacilitySnapshot
) -> None:
    paths = ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect")
    assert [cl.get(path).status_code for path in paths] == [404] * 4
    settings = Settings(_env_file=None, gtfs_dir=two_feeds, api_docs=True)
    local = TestClient(create_app(settings=settings, snapshot=snapshot))
    assert local.get("/openapi.json").status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://other.test"},
        {"Origin": "https://kyoshift.test.other.test"},
        {"Origin": "https://kyoshift.test:444"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
        {"Origin": "https://kyoshift.test", "Sec-Fetch-Site": "cross-site"},
    ],
)
def test_other_sites_cannot_use_the_data(
    cl: TestClient, headers: dict[str, str]
) -> None:
    for method, path in (
        ("GET", SOURCES),
        ("OPTIONS", JOURNEYS),
        ("GET", "/site.json"),
    ):
        answer = cl.request(method, path, headers=headers)
        assert answer.status_code == 403
        assert answer.json() == {"detail": {"code": "other_origin"}}
        assert "access-control-allow-origin" not in answer.headers
    # Following a link to the site from elsewhere is still fine.
    assert cl.get("/health", headers=headers).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": "https://kyoshift.test"},
        {"Origin": "https://KyoShift.test", "Sec-Fetch-Site": "same-origin"},
        {"Sec-Fetch-Site": "none"},
    ],
)
def test_the_page_itself_can(cl: TestClient, headers: dict[str, str]) -> None:
    assert cl.get(SOURCES, headers=headers).status_code == 200


def test_searches_and_lookups_are_limited_apart(
    cl: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # On a busy machine these requests take long enough to earn another one.
    stopped = partial(Allowance, clock=lambda: 0.0)
    monkeypatch.setattr("kyoshift.api.guard.Allowance", stopped)
    codes = [cl.post(JOURNEYS, json={}).status_code for _ in range(SEARCHES.burst + 1)]
    assert codes == [422] * SEARCHES.burst + [429]
    refused = cl.post(JOURNEYS, json={})
    assert refused.json() == {"detail": {"code": "rate_limited"}}
    assert 1 <= int(refused.headers["Retry-After"]) <= SEARCHES.seconds
    codes = [cl.get(SOURCES).status_code for _ in range(LOOKUPS.burst + 1)]
    assert codes == [200] * LOOKUPS.burst + [429]
    assert cl.get("/health").status_code == 200


def test_limits_can_be_off_for_tests(
    two_feeds: Path, snapshot: FacilitySnapshot
) -> None:
    settings = Settings(_env_file=None, gtfs_dir=two_feeds, rate_limits=False)
    cl = TestClient(create_app(settings=settings, snapshot=snapshot))
    codes = {cl.post(JOURNEYS, json={}).status_code for _ in range(SEARCHES.burst + 5)}
    assert codes == {422}


def test_an_allowance_refills_with_time_and_per_sender() -> None:
    now = 0.0
    allowance = Allowance(burst=2, seconds=4, clock=lambda: now)
    assert [allowance.wait("a"), allowance.wait("a")] == [0, 0]
    assert allowance.wait("a") == 4
    assert allowance.wait("b") == 0
    now = 3.0
    assert allowance.wait("a") == 1
    now = 4.0
    assert allowance.wait("a") == 0
    assert allowance.wait("a") == 4
    now = 1000.0
    assert [allowance.wait("a") for _ in range(3)] == [0, 0, 4]


def test_an_allowance_remembers_a_bounded_number_of_senders() -> None:
    allowance = Allowance(burst=1, seconds=60, clock=lambda: 0.0, senders=2)
    assert [allowance.wait(name) for name in "abab"] == [0, 0, 60, 60]
    assert allowance.wait("c") == 0
    assert len(allowance) == 2
    assert allowance.wait("b") == 60


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("192.0.2.1", "192.0.2.1"),
        ("::ffff:192.0.2.1", "192.0.2.1"),
        ("2001:db8:1:2:3:4:5:6", "2001:db8:1:2::"),
        ("2001:db8:1:2:ffff::1", "2001:db8:1:2::"),
        ("testclient", "testclient"),
    ],
)
def test_one_connection_counts_as_one_sender(address: str, expected: str) -> None:
    assert sender({"client": (address, 1)}) == expected


def test_large_bodies_are_refused_whether_or_not_announced(cl: TestClient) -> None:
    big = b" " * (MAX_BODY + 1)
    for content in (big, iter([big[:9000], big[9000:]])):
        answer = cl.post(JOURNEYS, content=content)
        assert answer.status_code == 413
        assert answer.json() == {"detail": {"code": "request_too_large"}}
    # Exactly the limit, in pieces, still reaches the application whole.
    body = b'{"origin": 1}'.ljust(MAX_BODY)
    pieces = iter([body[:5], body[5:]])
    answer = cl.post(
        JOURNEYS, content=pieces, headers={"Content-Type": "application/json"}
    )
    assert answer.status_code == 422
    assert ["body", "origin"] in [p["loc"] for p in answer.json()["detail"]]


def test_an_unfinished_request_is_dropped() -> None:
    async def app(*_: object) -> None:
        raise AssertionError("must not run")

    messages: list[Message] = [
        {"type": "http.request", "body": b'{"a":1}', "more_body": True},
        {"type": "http.disconnect"},
    ]
    sent: list[Message] = []

    async def receive() -> Message:
        return messages.pop(0)

    async def send(message: Message) -> None:
        sent.append(message)

    scope = {"type": "http", "path": JOURNEYS, "headers": [], "client": ("a", 1)}
    asyncio.run(Guard(app)(scope, receive, send))
    assert sent == []


def test_a_fault_reveals_nothing_to_anyone(caplog: pytest.LogCaptureFixture) -> None:
    app = FastAPI()
    app.add_middleware(Guard)

    @app.get("/v1/fault")
    def fault() -> None:
        raise ValueError("清水寺 35.0")

    with caplog.at_level(logging.DEBUG):
        answer = TestClient(app).get("/v1/fault")
    assert answer.status_code == 500
    assert answer.json() == {"detail": {"code": "internal_error"}}
    assert "ValueError" in caplog.text
    assert "test_guard.py" in caplog.text
    assert "35.0" not in caplog.text.replace('raise ValueError("清水寺 35.0")', "")


def test_every_answer_carries_the_safe_headers(cl: TestClient) -> None:
    for path, code in ((SOURCES, 200), ("/v1/stops", 422), ("/nothing", 404)):
        answer = cl.get(path)
        assert answer.status_code == code
        assert answer.headers["X-Content-Type-Options"] == "nosniff"
        assert answer.headers["Referrer-Policy"] == "no-referrer"
        assert answer.headers["Cross-Origin-Resource-Policy"] == "same-origin"
    assert cl.get(SOURCES).headers["Cache-Control"] == "no-store"
