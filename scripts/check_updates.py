"""Say which packaged data has a newer version, is old, or is about to end.

It downloads no data and changes nothing. .github/workflows/sources.yml runs it.
Usage: check_updates.py [https://HOST], the public site whose timetables are checked.
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx2
from update_places import AGENT, UpdateError, fetch, published_on

from kyoshift.adapters.calendar_files import load_holidays, load_seasons
from kyoshift.adapters.history_sources import HEIAN_BLOCKS
from kyoshift.adapters.kyoto_toilets import load_snapshot
from kyoshift.adapters.place_files import PLACE_SOURCES, load_blocks, load_places
from kyoshift.adapters.place_sources import CityFile, Origin
from kyoshift.domain.models import SourceMetadata

TOILET_FILE = CityFile("00307", r".*")
OLD = timedelta(days=180)
SOON = timedelta(days=30)


@dataclass(frozen=True)
class Copy:
    source: SourceMetadata
    origins: tuple[Origin, ...] = ()


def copies() -> list[Copy]:
    origins = {one.id: one.files for one in PLACE_SOURCES}
    origins[HEIAN_BLOCKS.metadata.id] = HEIAN_BLOCKS.files
    packaged = [*(one.source for one in load_places()), load_blocks().source]
    return [
        Copy(load_snapshot().source, (TOILET_FILE,)),
        *(Copy(source, origins[source.id]) for source in packaged),
        Copy(load_seasons().source),
        Copy(load_holidays().source),
    ]


def outdated(cl: httpx2.Client, copy: Copy, today: date) -> str | None:
    """What to do about one copy, or None when nothing is needed."""
    name = copy.source.id
    try:
        dates = [published_on(cl, origin) for origin in copy.origins]
    except UpdateError as error:
        return f"{name}: cannot be checked: {error}"
    except Exception as error:  # A published page can be wrong in any way.
        return f"{name}: cannot be checked: {type(error).__name__}"
    taken = copy.source.retrieved_at
    if dates and dates[0] is not None:
        # The copy keeps the date of its first file only; others count from the day
        # they were downloaded.
        ours = [copy.source.updated_on] + [taken and taken.date()] * len(dates[1:])
        for newest, had in zip(dates, ours, strict=True):
            if newest is not None and (had is None or newest > had):
                return f"{name}: the publisher has {newest}, the copy is from {had}"
        return None
    if taken is None or today - taken.date() > OLD:
        return f"{name}: the copy is older than {OLD.days} days"
    return None


def ending(cl: httpx2.Client, site: str, today: date) -> list[str]:
    """Timetables of the public site that cannot be used for much longer."""
    try:
        entries = json.loads(fetch(cl, "GET", f"{site}/v1/sources"))["data"]
        feeds = [one for one in entries if one["feed"]]
        found = []
        for one in feeds:
            ends = [one["feed"][key] for key in ("valid_to", "usable_until")]
            if ends[0] is None:
                found.append(f"{one['source']['id']}: the timetable is not loaded")
                continue
            last = min(date.fromisoformat(end) for end in ends if end)
            if last - today <= SOON:
                found.append(f"{one['source']['id']}: the timetable ends on {last}")
        return found if feeds else ["the site names no timetables"]
    except UpdateError as error:
        return [f"the site cannot be checked: {error}"]
    except Exception as error:
        return [f"the site cannot be checked: {type(error).__name__}"]


def main(
    argv: list[str] | None = None,
    transport: httpx2.BaseTransport | None = None,
    today: date | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", nargs="?")
    site = parser.parse_args(argv).site
    day = today or datetime.now(ZoneInfo("Asia/Tokyo")).date()
    with (
        httpx2.Client(
            timeout=30,
            follow_redirects=True,
            headers={"User-Agent": AGENT},
            transport=transport,
        ) as cl,
        ThreadPoolExecutor(4) as pool,
    ):
        results = pool.map(lambda copy: outdated(cl, copy, day), copies())
        found = [result for result in results if result]
        if site:
            found += ending(cl, site.rstrip("/"), day)
    holidays = date(load_holidays().last_year, 12, 31)
    if holidays - day <= SOON:
        found.append(f"cabinet-office-holidays: the list ends on {holidays}")
    print("\n".join(found) or "nothing to do", file=sys.stderr if found else sys.stdout)
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
