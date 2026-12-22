"""Real-data acceptance. Anything that was not checked counts as a failure."""

import argparse
import csv
import io
import json
import zipfile
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
FEEDS = ("kyoto-city-bus", "kyoto-city-subway")

# Each check takes the feed folder and a service date, and returns its problems.
CHECKS: dict[str, Callable[[Path, date], list[str]]] = {}


def feed_problem(archive_path: Path, day: date) -> str | None:
    if not archive_path.is_file():
        return "missing"
    try:
        with zipfile.ZipFile(archive_path) as archive:
            text = archive.read("feed_info.txt").decode("utf-8-sig")
        row = next(csv.DictReader(io.StringIO(text)))
        start, end = (
            datetime.strptime(row[key], "%Y%m%d").date()
            for key in ("feed_start_date", "feed_end_date")
        )
    except Exception as error:  # Damaged archives fail in many different ways.
        return f"unreadable ({type(error).__name__})"
    if not start <= day <= end:
        return f"does not cover {day}; valid {start} to {end}"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    today = datetime.now(ZoneInfo("Asia/Tokyo")).date()
    parser.add_argument("--date", type=date.fromisoformat, default=today)
    parser.add_argument("--feeds", type=Path, default=ROOT / ".run" / "gtfs")
    parser.add_argument("--output", type=Path, default=ROOT / ".run" / "acceptance")
    args = parser.parse_args()

    args.output.mkdir(parents=True, exist_ok=True)
    report_path = args.output / "latest.json"
    report_path.unlink(missing_ok=True)

    problems = [
        f"{feed}: {problem}"
        for feed in FEEDS
        if (problem := feed_problem(args.feeds / feed / "feed.zip", args.date))
    ]
    completed: list[str] = []
    if not problems:
        for name, check in CHECKS.items():
            try:
                found = check(args.feeds, args.date)
            except (Exception, SystemExit) as error:
                problems.append(f"{name}: crashed ({type(error).__name__}: {error})")
                continue
            problems += [f"{name}: {item}" for item in found]
            completed.append(name)
        if not CHECKS:
            problems.append("no acceptance checks are registered yet")

    report = {
        "date": args.date.isoformat(),
        "passed": not problems,
        "completed_checks": completed,
        "problems": problems,
    }
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=4) + "\n", encoding="utf-8"
    )
    lines = [f"completed: {name}" for name in completed]
    print("\n".join([*lines, *problems, "FAILED" if problems else "PASSED"]))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
