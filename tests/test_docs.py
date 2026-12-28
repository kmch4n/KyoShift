"""The description page is complete, needs its key, and loads nothing."""

import base64
import re
from pathlib import Path
from typing import Any, get_args

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from kyoshift.api.app import create_app
from kyoshift.api.docs import FEATURES, STYLE
from kyoshift.api.journey_models import JourneyRequest
from kyoshift.api.reference import JOURNEY_EXAMPLE, PLACE_FIELDS, SECTIONS
from kyoshift.domain.places import CATEGORIES, Feature, Place
from kyoshift.settings import Settings

KEY = "an invented key, 鍵, long enough"
PATHS = ("/docs", "/openapi.json")


def client(**settings: Any) -> TestClient:
    # Shared clients are made before the fixture that hides a developer's feeds.
    settings |= {"gtfs_dir": Path("no-feeds"), "live_dir": Path("no-live")}
    return TestClient(create_app(Settings(_env_file=None, **settings)))


@pytest.fixture(scope="module")
def cl() -> TestClient:
    return client(docs_key=SecretStr(KEY), rate_limits=False)


@pytest.fixture(scope="module")
def local() -> TestClient:
    return client(api_docs=True, rate_limits=False)


def basic(text: str) -> dict[str, str]:
    return {"Authorization": f"Basic {base64.b64encode(text.encode()).decode()}"}


@pytest.mark.parametrize("path", PATHS)
def test_only_the_key_opens_it(cl: TestClient, path: str) -> None:
    for name in ("", "anybody"):
        answer = cl.get(path, headers=basic(f"{name}:{KEY}"))
        assert answer.status_code == 200
        assert answer.headers["cache-control"] == "no-store"
    wrong: list[Any] = [
        {},
        basic(f"{KEY}:"),
        basic(KEY),
        basic(f"x:{KEY} "),
        basic(f"x:{KEY[:-1]}"),
        basic("x:"),
        {"Authorization": f"Bearer {KEY}".encode()},
        {"Authorization": "Basic"},
        {"Authorization": "Basic ***"},
        {"Authorization": "Basic é".encode()},
    ]
    for headers in wrong:
        answer = cl.get(path, headers=headers)
        assert answer.status_code == 401
        assert answer.json() == {"detail": {"code": "key_required"}}
        assert answer.headers["www-authenticate"].startswith("Basic ")
        assert "KyoShift API の説明" not in answer.text


def test_a_key_does_not_change_the_data(cl: TestClient) -> None:
    assert cl.get("/v1/categories").status_code == 200


@pytest.mark.parametrize("key", [None, ""])
def test_without_a_key_there_is_no_page(key: str | None) -> None:
    off = client(docs_key=key)
    assert [off.get(path).status_code for path in PATHS] == [404, 404]


def test_a_short_key_is_refused_and_not_shown() -> None:
    with pytest.raises(ValidationError) as caught:
        Settings(_env_file=None, docs_key=SecretStr("nineteen characters"))
    assert "nineteen" not in str(caught.value)


def test_the_key_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KYOSHIFT_DOCS_KEY", KEY)
    settings = Settings(_env_file=None)
    assert settings.docs_key and settings.docs_key.get_secret_value() == KEY
    assert KEY not in repr(settings)


def test_trying_keys_is_limited() -> None:
    limited = client(docs_key=SecretStr(KEY))
    answers = [limited.get("/docs").status_code for _ in range(70)]
    assert answers[:60] == [401] * 60 and 429 in answers[60:]


def test_every_endpoint_and_parameter_is_described(local: TestClient) -> None:
    schema = local.get("/openapi.json").json()
    served = {
        (method.upper(), path): {one["name"] for one in found.get("parameters", [])}
        for path, methods in schema["paths"].items()
        for method, found in methods.items()
        if path.startswith("/v1/")
    }
    served["POST", "/v1/journeys"] = set(JourneyRequest.model_fields)
    described = {
        (one.method, one.path): set(one.parameters)
        for section in SECTIONS
        for one in section.endpoints
    }
    assert described == served
    assert set(PLACE_FIELDS) == set(Place.model_fields)
    assert set(FEATURES) == set(get_args(Feature))


def test_the_answers_have_the_named_fields(local: TestClient) -> None:
    schema = local.get("/openapi.json").json()
    text = str(schema)
    names = [
        name
        for section in SECTIONS
        for one in section.endpoints
        for names, _ in one.answer
        for name in names.split(" / ")
    ]
    assert [name for name in names if f"'{name}'" not in text] == []


def test_every_example_works(local: TestClient) -> None:
    for section in SECTIONS:
        for one in section.endpoints:
            for _, url in one.examples:
                # Without timetables, stops cannot be searched.
                expected = 503 if one.path == "/v1/stops" else 200
                assert local.get(url).status_code == expected, url
    wanted = JourneyRequest.model_validate_json(JOURNEY_EXAMPLE).model_dump()
    visit = wanted["visits"][0]
    longest = {**visit, "minutes": 240, "label": "x" * 50}
    JourneyRequest.model_validate({**wanted, "visits": [longest] * 3, "limit": 5})
    for wrong in (
        {"limit": 6},
        {"visits": [longest] * 4},
        {"visits": [{**visit, "minutes": 241}]},
        {"visits": [{**visit, "label": "x" * 51}]},
    ):
        with pytest.raises(ValidationError):
            JourneyRequest.model_validate({**wanted, **wrong})
    assert local.get("/v1/places/kyoto-toilet:1").status_code == 200


def test_the_page(local: TestClient) -> None:
    answer = local.get("/docs")
    text = answer.text
    assert answer.headers["content-type"] == "text/html; charset=utf-8"
    assert "default-src 'none'" in answer.headers["content-security-policy"]
    assert "<script" not in text and "http" not in text
    for code in CATEGORIES:
        assert f"<code>{code}</code>" in text
    assert "100文字まで" in text
    assert "0より大きく10000以下" in text and "1以上100以下、省略すると20" in text
    ids = set(re.findall(r'id="([\w-]+)"', text))
    assert set(re.findall(r'href="#([\w-]+)"', text)) <= ids


def test_the_colours_are_those_of_the_web_page() -> None:
    tokens = Path(__file__).parents[1] / "web/src/styles/tokens.css"
    ours = set(re.findall(r"--color-(?!accent)[\w-]+: [^;]+;", STYLE))
    assert ours and ours <= set(
        re.findall(r"--color-[\w-]+: [^;]+;", tokens.read_text())
    )
