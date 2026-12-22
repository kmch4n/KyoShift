"""Real-data acceptance. Anything that was not checked counts as a failure."""

import argparse
import csv
import io
import json
import zipfile
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from kyoshift.adapters.gtfs import read_feed
from kyoshift.domain.services import active_services
from kyoshift.feeds import FEEDS
from kyoshift.settings import Settings

ROOT = Path(__file__).resolve().parents[1]

type Check = Callable[[Path, date], list[str]]


def raw_rows(folder: Path, name: str) -> list[dict[str, str]]:
    """Read a file plainly, sharing no code with the feed reader."""
    with zipfile.ZipFile(folder / "feed.zip") as archive:
        if name not in archive.namelist():
            return []
        text = archive.read(name).decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text, newline="")))


def raw_active_trips(folder: Path, day: date) -> set[str]:
    stamp = day.strftime("%Y%m%d")
    active = {
        row["service_id"]
        for row in raw_rows(folder, "calendar.txt")
        if row["start_date"] <= stamp <= row["end_date"]
        and row[day.strftime("%A").lower()] == "1"
    }
    for row in raw_rows(folder, "calendar_dates.txt"):
        if row["date"] == stamp and row["exception_type"] == "1":
            active.add(row["service_id"])
        elif row["date"] == stamp:
            active.discard(row["service_id"])
    trips = raw_rows(folder, "trips.txt")
    return {row["trip_id"] for row in trips if row["service_id"] in active}


def sample_days(day: date) -> list[date]:
    """The date itself, a weekend, New Year, the vernal equinox, the last day."""
    saturday = day + timedelta(days=(5 - day.weekday()) % 7)
    fixed = (date(2027, 1, 1), date(2027, 3, 21), date(2027, 3, 31))
    return sorted({day, saturday, saturday + timedelta(days=1), *fixed})


def check_trips_by_date(feeds: Path, day: date) -> list[str]:
    problems = []
    for feed_id in FEEDS:
        feed = read_feed(feeds / feed_id / "feed.zip", feed_id)
        for sample in sample_days(day):
            expected = raw_active_trips(feeds / feed_id, sample)
            services = active_services(feed, sample)
            actual = {t.id for t in feed.trips.values() if t.service_id in services}
            print(f"{feed_id} {sample}: {len(actual)} trips, raw {len(expected)}")
            if not expected:
                problems.append(f"{feed_id} {sample}: no trips in the raw files")
            if actual != expected:
                problems.append(f"{feed_id} {sample}: trips differ from raw files")
    return problems


# Each check takes the feed folder and a service date, and returns its problems.
CHECKS: dict[str, Check] = {"trips by date": check_trips_by_date}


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
    parser.add_argument("--feeds", type=Path, default=Settings().gtfs_dir)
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
