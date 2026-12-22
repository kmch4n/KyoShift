"""Acceptance must never report success for something it did not check."""

import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "accept.py"
FEEDS = ("kyoto-city-bus", "kyoto-city-subway")


def accept(root: Path, script: Path = SCRIPT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            *(sys.executable, script, "--date", "2026-12-23"),
            *("--feeds", root / "gtfs", "--output", root / "out"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def write_feeds(root: Path, info: str) -> None:
    for feed in FEEDS:
        folder = root / "gtfs" / feed
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / "feed.zip", "w") as archive:
            archive.writestr("feed_info.txt", info)


def feed_info(start: str, end: str) -> str:
    return f"\ufefffeed_start_date,feed_end_date\r\n{start},{end}\r\n"


def test_missing_feeds_fail(tmp_path: Path) -> None:
    result = accept(tmp_path)
    assert result.returncode == 1
    assert all(f"{feed}: missing" in result.stdout for feed in FEEDS)


def test_unreadable_feed_fails(tmp_path: Path) -> None:
    write_feeds(tmp_path, "nothing useful")
    (tmp_path / "gtfs" / FEEDS[0] / "feed.zip").write_text("Invalid key")
    result = accept(tmp_path)
    assert result.returncode == 1
    assert result.stdout.count("unreadable") == 2


@pytest.mark.parametrize(
    ("start", "end"), [("20251202", "20261222"), ("20261224", "20270331")]
)
def test_feed_not_covering_date_fails(tmp_path: Path, start: str, end: str) -> None:
    write_feeds(tmp_path, feed_info(start, end))
    result = accept(tmp_path)
    assert result.returncode == 1
    assert "does not cover 2026-12-23" in result.stdout


def test_no_registered_checks_is_not_a_pass(tmp_path: Path) -> None:
    write_feeds(tmp_path, feed_info("20261223", "20261223"))
    result = accept(tmp_path, wrapper(tmp_path, "accept.CHECKS.clear()"))
    assert result.returncode == 1
    assert "no acceptance checks" in result.stdout
    report = json.loads((tmp_path / "out" / "latest.json").read_text())
    assert report["passed"] is False
    assert report["completed_checks"] == []
    assert report["problems"]


def wrapper(root: Path, setup: str) -> Path:
    path = root / "wrapper.py"
    path.write_text(
        f"import sys\nsys.path.insert(0, {str(SCRIPT.parent)!r})\nimport accept\n"
        f"{setup}\nraise SystemExit(accept.main())\n"
    )
    return path


@pytest.mark.parametrize(
    ("body", "code", "completed"),
    [
        ("return []", 0, ["probe"]),
        ("return ['bad row']", 1, ["probe"]),
        ("raise ValueError('boom')", 1, []),
        ("raise SystemExit(0)", 1, []),
    ],
)
def test_registered_check_outcomes(
    tmp_path: Path, body: str, code: int, completed: list[str]
) -> None:
    write_feeds(tmp_path, feed_info("20261223", "20261223"))
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "latest.json").write_text('{"passed": true}')
    setup = (
        f"def probe(feeds, day):\n    {body}\n"
        "accept.CHECKS.clear()\naccept.CHECKS['probe'] = probe"
    )
    result = accept(tmp_path, wrapper(tmp_path, setup))
    assert result.returncode == code
    report = json.loads((tmp_path / "out" / "latest.json").read_text())
    assert report["passed"] is (code == 0)
    assert report["completed_checks"] == completed
