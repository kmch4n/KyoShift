"""Download the national holidays and the season records, and replace our copies."""

import argparse
import hashlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx2
from pydantic import BaseModel
from update_places import AGENT, MOST_LOST, UpdateError, fetch

from kyoshift.adapters.calendar_files import (
    HOLIDAYS,
    HOLIDAYS_URL,
    SEASONS,
    SEASONS_URL,
    parse_holidays,
    parse_seasons,
)
from kyoshift.domain.hours import Holidays
from kyoshift.domain.seasons import SeasonSnapshot

FEWEST = 14  # Holidays in a year; since 2016 there are at least 15.
OUTPUT = Path(__file__).resolve().parents[1] / "src/kyoshift/data"


def holidays(raw: bytes, now: datetime) -> Holidays:
    days = parse_holidays(raw)
    last = max(days).year
    # A list that ends early would make closed places look open.
    listed = [day for day in days if day.year == last]
    if last > now.year + 1 or len(listed) < FEWEST or max(listed).month < 11:
        raise UpdateError(f"the holidays of {last} cannot be right")
    return Holidays(
        source=HOLIDAYS.model_copy(update={"retrieved_at": now}),
        original_sha256=[hashlib.sha256(raw).hexdigest()],
        first_year=min(days).year,
        last_year=last,
        days=days,
    )


def seasons(raw: bytes, now: datetime) -> SeasonSnapshot:
    return SeasonSnapshot(
        source=SEASONS.model_copy(update={"retrieved_at": now}),
        original_sha256=[hashlib.sha256(raw).hexdigest()],
        signs=parse_seasons(raw),
    )


def install(record: BaseModel, size: int, key: str, path: Path) -> None:
    if path.exists():
        before = len(json.loads(path.read_bytes())[key])
        if size < before * (1 - MOST_LOST):
            raise UpdateError(f"only {size} of {before} records are left")
    data = record.model_dump(mode="json", exclude_defaults=True)
    if isinstance(data[key][0], str):
        data[key].sort()
    pending = path.with_suffix(".new")
    text = json.dumps(data, ensure_ascii=False, indent=4) + "\n"
    pending.write_text(text, encoding="utf-8")
    os.replace(pending, path)


def main(
    argv: list[str] | None = None, transport: httpx2.BaseTransport | None = None
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    folder = parser.parse_args(argv).output
    now = datetime.now(UTC).replace(microsecond=0)
    failed = 0
    with httpx2.Client(
        timeout=60, headers={"User-Agent": AGENT}, transport=transport
    ) as cl:
        for name in ("holidays", "seasons"):
            try:
                if name == "holidays":
                    days = holidays(fetch(cl, "GET", HOLIDAYS_URL), now)
                    install(days, len(days), "days", folder / "holidays.json")
                else:
                    signs = seasons(fetch(cl, "GET", SEASONS_URL), now)
                    install(signs, len(signs), "signs", folder / "seasons.json")
                print(f"{name}: updated")
            except Exception as error:  # A published file can be wrong in any way.
                failed += 1
                reason = str(error) if isinstance(error, UpdateError) else ""
                print(
                    f"{name}: not updated: {reason or type(error).__name__}",
                    file=sys.stderr,
                )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
