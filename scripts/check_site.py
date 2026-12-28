"""Check an installation from outside, as a visitor's browser would use it.

Run after installing or updating, and hourly by .github/workflows/watch.yml.
Usage: check_site.py https://kyoshift.example
"""

import json
import sys
import time
from datetime import datetime, timedelta
from http.client import HTTPException
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ATTEMPTS = 3
PAUSE_SECONDS = 20  # Longer than a restart takes.


def ask(
    url: str, body: object = None, headers: dict[str, str] | None = None
) -> tuple[int, str]:
    sent = {"User-Agent": "KyoShift-check", "Content-Type": "application/json"}
    data = None if body is None else json.dumps(body).encode()
    try:
        with urlopen(Request(url, data, sent | (headers or {})), timeout=35) as answer:
            return answer.status, answer.read().decode()
    except HTTPError as error:
        return error.code, error.read().decode(errors="replace")


def journey() -> dict[str, Any]:
    """From Kyoto Station to near Kinkaku-ji, tomorrow at ten."""
    tomorrow = datetime.now(ZoneInfo("Asia/Tokyo")) + timedelta(days=1)
    leaving = tomorrow.replace(hour=10, minute=0, second=0, microsecond=0)
    return {
        "origin": {"lat": 34.9858, "lon": 135.7588},
        "destination": {"lat": 35.0394, "lon": 135.7292},
        "time": {"depart_after": leaving.isoformat()},
        "limit": 1,
    }


def problems(site: str) -> list[str]:
    found = []
    status, text = ask(f"{site}/")
    if status != 200 or "KyoShift" not in text:
        found.append(f"page: {status}")
    status, text = ask(f"{site}/v1/journeys", journey())
    if status != 200 or not json.loads(text)["options"]:
        found.append(f"timetable data: {status}")
    status, text = ask(f"{site}/v1/weather")
    forecast = json.loads(text)["status"] if status == 200 else status
    if forecast != "current":
        found.append(f"live data: {forecast}")
    status, _ = ask(f"{site}/openapi.json")
    if status not in (401, 404):  # Behind a key, or off.
        found.append(f"documentation is open: {status}")
    status, _ = ask(f"{site}/v1/sources", headers={"Origin": "https://other.example"})
    if status != 403:
        found.append(f"another site is not refused: {status}")
    return found


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].startswith(("https://", "http://127.")):
        print("usage: check_site.py https://HOST")
        return 2
    site = sys.argv[1].rstrip("/")
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(PAUSE_SECONDS)
        try:
            found = problems(site)
        except (OSError, HTTPException, ValueError, KeyError, TypeError) as error:
            found = [f"no usable answer: {type(error).__name__}"]
        if not found:
            print("available")
            return 0
        print("; ".join(found), flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
