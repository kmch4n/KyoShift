"""The outside check must notice each way the site can be unusable."""

import json
from http.client import IncompleteRead
from pathlib import Path

import check_site
import pytest

SITE = "https://kyoshift.test"
GOOD = {
    "/": (200, "<title>KyoShift</title>"),
    "/v1/journeys": (200, json.dumps({"options": [{}]})),
    "/v1/weather": (200, json.dumps({"status": "current"})),
    "/openapi.json": (404, "{}"),
    "/v1/sources": (403, "{}"),
}


def answers(
    monkeypatch: pytest.MonkeyPatch, changed: dict[str, tuple[int, str]]
) -> None:
    served = GOOD | changed

    def ask(url: str, body: object = None, headers: object = None) -> tuple[int, str]:
        return served[url.removeprefix(SITE)]

    monkeypatch.setattr(check_site, "ask", ask)
    monkeypatch.setattr(check_site, "PAUSE_SECONDS", 0)
    monkeypatch.setattr("sys.argv", ["check_site.py", SITE + "/"])


@pytest.mark.parametrize("documentation", [401, 404])
def test_a_working_site_passes(
    monkeypatch: pytest.MonkeyPatch, documentation: int
) -> None:
    answers(monkeypatch, {"/openapi.json": (documentation, "{}")})
    assert check_site.main() == 0


@pytest.mark.parametrize(
    "changed",
    [
        {"/": (503, "KyoShift")},
        {"/": (200, "another site")},
        {"/v1/journeys": (503, '{"detail": {"code": "transit_data_unavailable"}}')},
        {"/v1/journeys": (200, '{"options": []}')},
        {"/v1/journeys": (200, "<html>")},
        {"/v1/weather": (404, "{}")},
        {"/v1/weather": (200, '{"status": "stale"}')},
        {"/openapi.json": (200, "{}")},
        {"/v1/sources": (200, "{}")},
    ],
)
def test_each_fault_is_reported(
    monkeypatch: pytest.MonkeyPatch, changed: dict[str, tuple[int, str]]
) -> None:
    answers(monkeypatch, changed)
    assert check_site.main() == 1


@pytest.mark.parametrize("error", [OSError(), IncompleteRead(b"")])
def test_an_unreachable_site_is_reported(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    answers(monkeypatch, {})

    def ask(*_: object, **__: object) -> tuple[int, str]:
        raise error

    monkeypatch.setattr(check_site, "ask", ask)
    assert check_site.main() == 1


def test_proposed_files_agree_with_each_other() -> None:
    hosting = Path(__file__).parents[1] / "docs" / "hosting"
    unit = (hosting / "kyoshift.service").read_text()
    site = (hosting / "apache-site.conf").read_text()
    assert "--host 127.0.0.1 --port 8094" in unit
    assert "http://127.0.0.1:8094/" in site
    assert "\nUser=kyoshift-app\n" in unit  # Never the name of the group.
    live = (hosting / "kyoshift-live.service").read_text()
    assert "KYOSHIFT_LIVE_DIR=/srv/kyoshift/live " in unit
    assert "--output /srv/kyoshift/live\n" in live
    assert "\nReadWritePaths=/srv/kyoshift/live\n" in live
    assert "\nIPAddressDeny=any\n" in unit  # Only the other unit goes outside.
    assert "KYOSHIFT_API_DOCS" not in unit
    assert "KYOSHIFT_DOCS_KEY=" not in unit  # Secrets stay on the host.
    assert "KYOSHIFT_RATE_LIMITS" not in unit
