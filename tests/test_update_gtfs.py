"""The update command: validation before replacement, and no leaked secrets."""

import importlib.util
import json
import logging
import os
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import ModuleType

import httpx2
import pytest
from gtfs_files import write_feed
from pydantic import SecretStr

from kyoshift.adapters.gtfs import read_feed
from kyoshift.feeds import FEEDS, FeedManifest

TOKEN = "secret-token-value"
SIGNED = "https://dataodpt.blob.core.windows.net/f.zip?sig=secret-signature"
BUS = "kyoto-city-bus"

type Handler = Callable[[httpx2.Request], httpx2.Response]


def load() -> ModuleType:
    path = Path(__file__).resolve().parents[1] / "scripts" / "update_gtfs.py"
    spec = importlib.util.spec_from_file_location("update_gtfs", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["update_gtfs"] = module
    spec.loader.exec_module(module)
    return module


update = load()


def archive(tmp_path: Path, start: date | None = None, version: str = "v1") -> bytes:
    """A feed valid from `start` (default: yesterday, by the real clock) for a month."""
    first = start or datetime.now(UTC).date() - timedelta(days=1)
    last = first + timedelta(days=30)
    info = (
        "feed_start_date,feed_end_date,feed_version\n"
        f"{first:%Y%m%d},{last:%Y%m%d},{version}\n"
    )
    return write_feed(tmp_path / "made.zip", feed_info=info).read_bytes()


def serve(content: bytes, seen: list[httpx2.Request] | None = None) -> Handler:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if seen is not None:
            seen.append(request)
        if request.url.host == "api.odpt.org":
            return httpx2.Response(302, headers={"location": SIGNED})
        return httpx2.Response(200, content=content)

    return handler


def run(root: Path, handler: Handler, token: str | None = TOKEN) -> int:
    settings = update.OdptSettings(_env_file=None)
    settings.token = SecretStr(token) if token is not None else None
    result: int = update.main(
        ["--feed", BUS, "--date", "20261217", "--output", str(root)],
        settings,
        httpx2.MockTransport(handler),
    )
    return result


def test_download_is_validated_recorded_and_installed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[httpx2.Request] = []
    assert run(tmp_path / "out", serve(archive(tmp_path), seen)) == 0
    folder = tmp_path / "out" / BUS
    manifest = FeedManifest.model_validate_json((folder / "manifest.json").read_text())
    assert manifest.published_on == date(2026, 12, 17)
    assert manifest.version == "v1"
    assert manifest.sha256[:12] in capsys.readouterr().out
    assert read_feed(folder / "feed.zip", BUS).version == "v1"

    first, second = seen
    assert first.url.path.endswith("/Kyoto_City_Bus_GTFS.zip")
    assert dict(first.url.params) == {"date": "20261217", "acl:consumerKey": TOKEN}
    assert TOKEN not in str(second.url)


def test_new_feed_replaces_old_and_leaves_nothing_behind(tmp_path: Path) -> None:
    root = tmp_path / "out"
    for version in ("v1", "v2"):
        assert run(root, serve(archive(tmp_path, version=version))) == 0
    assert read_feed(root / BUS / "feed.zip", BUS).version == "v2"
    assert len(versions(root)) == 1
    assert sorted(p.name for p in (root / BUS).iterdir()) == [
        "feed.zip",
        "manifest.json",
    ]


def refuse(request: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(403, text=f"Invalid {request.url}")


def time_out(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ReadTimeout(f"timeout for {request.url}", request=request)


def redirect_elsewhere(request: httpx2.Request) -> httpx2.Response:
    assert request.url.host == "api.odpt.org"
    return httpx2.Response(302, headers={"location": "https://example.com/f.zip"})


def redirect_without_tls(request: httpx2.Request) -> httpx2.Response:
    assert request.url.host == "api.odpt.org"
    plain = SIGNED.replace("https://", "http://")
    return httpx2.Response(302, headers={"location": plain})


def unexpected_error(request: httpx2.Request) -> httpx2.Response:
    raise ValueError(f"cannot handle {request.url}")


def system_error(request: httpx2.Request) -> httpx2.Response:
    raise OSError(f"cannot reach {request.url}")


def storage_fails(request: httpx2.Request) -> httpx2.Response:
    if request.url.host == "api.odpt.org":
        return httpx2.Response(302, headers={"location": SIGNED})
    return httpx2.Response(500, text=str(request.url))


@pytest.mark.parametrize(
    ("handler", "message"),
    [
        (refuse, "HTTP 403"),
        (time_out, "ReadTimeout"),
        (redirect_elsewhere, "unexpected host"),
        (redirect_without_tls, "unexpected host"),
        (unexpected_error, "ValueError"),
        (system_error, "OSError"),
        (storage_fails, "HTTP 500"),
        (serve(b"not a zip"), "unreadable"),
    ],
)
def test_failure_keeps_previous_feed_and_hides_secrets(
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    handler: Handler,
    message: str,
) -> None:
    root = tmp_path / "out"
    assert run(root, serve(archive(tmp_path))) == 0
    before = (root / BUS).resolve()
    with caplog.at_level(logging.WARNING):
        assert run(root, handler) == 1
    captured = capfd.readouterr()
    text = captured.out + captured.err + caplog.text
    assert message in text
    assert TOKEN not in text
    assert "secret-signature" not in text
    assert (root / BUS).resolve() == before
    assert read_feed(root / BUS / "feed.zip", BUS).version == "v1"
    assert len(versions(root)) == 1


def test_http_library_logging_never_shows_the_token(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        run(tmp_path / "out", serve(archive(tmp_path)))
    assert TOKEN not in caplog.text
    assert "secret-signature" not in caplog.text
    # The transport used in tests never reaches this library, which logs as well.
    assert not logging.getLogger("httpcore2.http11").isEnabledFor(logging.ERROR)


def versions(root: Path, feed_id: str = BUS) -> list[Path]:
    folder = root / ".versions" / feed_id
    return [path for path in folder.iterdir() if path.is_dir()]


def test_interruption_after_the_switch_keeps_the_new_feed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "out"
    assert run(root, serve(archive(tmp_path))) == 0
    replace = os.replace

    def interrupted(source: Path, target: Path) -> None:
        replace(source, target)
        raise KeyboardInterrupt

    monkeypatch.setattr(os, "replace", interrupted)
    with pytest.raises(KeyboardInterrupt):
        run(root, serve(archive(tmp_path, version="v2")))
    assert read_feed(root / BUS / "feed.zip", BUS).version == "v2"
    assert versions(root) == [(root / BUS).resolve()]


def test_leftovers_are_cleared_for_this_feed_only(tmp_path: Path) -> None:
    root = tmp_path / "out"
    for name in (f"{BUS}/killed", f"{BUS}-night/live"):
        (root / ".versions" / name).mkdir(parents=True)
    assert run(root, serve(archive(tmp_path))) == 0
    assert versions(root) == [(root / BUS).resolve()]
    assert len(versions(root, f"{BUS}-night")) == 1


def test_directory_in_place_of_the_link_is_left_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    kept = tmp_path / BUS / "feed.zip"
    kept.parent.mkdir()
    kept.write_text("mine")
    assert run(tmp_path, serve(archive(tmp_path))) == 1
    assert "other than a link" in capsys.readouterr().err
    assert kept.read_text() == "mine"


def test_configured_folder_is_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "configured"
    monkeypatch.setenv("KYOSHIFT_GTFS_DIR", str(root))
    settings = update.OdptSettings(_env_file=None)
    settings.token = SecretStr(TOKEN)
    transport = httpx2.MockTransport(serve(archive(tmp_path)))
    arguments = ["--feed", BUS, "--date", "20261217"]
    assert update.main(arguments, settings, transport) == 0
    assert (root / BUS / "feed.zip").is_file()


def test_second_update_of_the_same_feed_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "out"
    with update.only_update(root / ".versions" / BUS):
        assert run(root, serve(archive(tmp_path))) == 1
    assert "another update" in capsys.readouterr().err
    assert run(root, serve(archive(tmp_path))) == 0


@pytest.mark.parametrize("value", ["2026121", "202611", "2026-12-17", "20261232"])
def test_malformed_publication_date(tmp_path: Path, value: str) -> None:
    with pytest.raises(SystemExit):
        update.main(["--feed", BUS, "--date", value, "--output", str(tmp_path)])
    assert not list(tmp_path.iterdir())


def test_feed_not_valid_today_is_not_installed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    content = archive(tmp_path, start=date(2025, 1, 1))
    assert run(tmp_path / "out", serve(content)) == 1
    assert "not today" in capsys.readouterr().err
    assert not (tmp_path / "out" / BUS).exists()


def test_download_size_is_limited(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(update, "MAX_DOWNLOAD_BYTES", 10)
    assert run(tmp_path / "out", serve(archive(tmp_path))) == 1
    assert "size limit" in capsys.readouterr().err


@pytest.mark.parametrize("token", [None, ""])
def test_missing_token_makes_no_request(
    tmp_path: Path, token: str | None, capsys: pytest.CaptureFixture[str]
) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("no request expected")

    assert run(tmp_path / "out", handler, token) == 1
    assert "ODPT_AccessToken is not set" in capsys.readouterr().err


def test_permission_end_is_enforced(tmp_path: Path) -> None:
    subway = FEEDS["kyoto-city-subway"]
    content = write_feed(tmp_path / "made.zip").read_bytes()
    published = date(2026, 7, 3)
    last = datetime(2027, 3, 12, 14, 59, tzinfo=UTC)  # 23:59 in Tokyo
    update.install(content, subway, published, tmp_path / "out", last)
    with pytest.raises(update.UpdateError, match="permission"):
        update.install(
            *(content, subway, published, tmp_path / "out"),
            last + timedelta(minutes=1),
        )


def test_manifest_is_readable_json(tmp_path: Path) -> None:
    run(tmp_path / "out", serve(archive(tmp_path)))
    text = (tmp_path / "out" / BUS / "manifest.json").read_text(encoding="utf-8")
    assert json.loads(text)["feed_id"] == BUS
    assert text.startswith('{\n    "feed_id"')
