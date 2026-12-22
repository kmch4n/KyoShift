"""Serving the built page beside the API."""

from pathlib import Path

from fastapi.testclient import TestClient

from kyoshift.api.app import create_app
from kyoshift.domain.models import FacilitySnapshot
from kyoshift.settings import Settings


def client(root: Path, snapshot: FacilitySnapshot, web: Path) -> TestClient:
    settings = Settings(
        _env_file=None, gtfs_dir=root, web_dir=web, contact="contact@example.com"
    )
    return TestClient(create_app(settings=settings, snapshot=snapshot))


def test_page_is_served_beside_the_api(
    two_feeds: Path, snapshot: FacilitySnapshot, tmp_path: Path
) -> None:
    web = tmp_path / "dist"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<p>page</p>")
    (web / "assets" / "app-1.js").write_text("1")
    (tmp_path / "secret.txt").write_text("secret")
    cl = client(two_feeds, snapshot, web)

    page = cl.get("/")
    assert page.text == "<p>page</p>"
    assert page.headers["Cache-Control"] == "no-cache"
    policy = page.headers["Content-Security-Policy"]
    assert "default-src 'none'" in policy
    assert "frame-ancestors 'none'" in policy
    assert "unsafe" not in policy
    assert page.headers["Referrer-Policy"] == "no-referrer"
    assert "immutable" in cl.get("/assets/app-1.js").headers["Cache-Control"]

    assert cl.get("/health").json() == {"status": "ok"}
    assert cl.get("/v1/sources").status_code == 200
    assert cl.get("/site.json").json() == {"contact": "contact@example.com"}
    assert cl.get("/assets/missing.js").status_code == 404
    assert cl.get("/%2e%2e/secret.txt").status_code == 404


def test_without_a_build_only_the_api_is_served(
    two_feeds: Path, snapshot: FacilitySnapshot, tmp_path: Path
) -> None:
    cl = client(two_feeds, snapshot, tmp_path / "missing")
    assert cl.get("/").status_code == 404
    assert cl.get("/health").status_code == 200
