"""Download the published place lists and replace the packaged snapshots."""

import argparse
import hashlib
import html
import json
import os
import re
import sys
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import quote, urlencode, urljoin

import httpx2

from kyoshift.adapters.history_sources import (
    HEIAN_BLOCKS,
    HERITAGE_SITE,
    BlockSource,
)
from kyoshift.adapters.place_files import PLACE_SOURCES
from kyoshift.adapters.place_sources import (
    CITY_PORTAL,
    CatalogFile,
    CityFile,
    FreeFile,
    HeritageSearch,
    Layer,
    LinkedFile,
    Origin,
    PlaceSource,
    Query,
)
from kyoshift.adapters.tables import TableError
from kyoshift.domain.heian import BlockSnapshot
from kyoshift.domain.places import PlaceIndex, PlaceSnapshot

OUTPUT = Path(__file__).resolve().parents[1] / "src/kyoshift/data/places"
ITEMS = "https://www.arcgis.com/sharing/rest/content/items"
CATALOG = "https://data.bodik.jp/api/3/action/package_show"
MAX_DOWNLOAD_BYTES = 50_000_000
MOST_LOST = 0.3
AGENT = "open-data-import/1.0"
Source = PlaceSource | BlockSource
Snapshot = PlaceSnapshot | BlockSnapshot


class UpdateError(Exception):
    """This source was not replaced."""


@dataclass(frozen=True)
class Download:
    content: bytes
    updated_on: date | None


def fetch(
    cl: httpx2.Client, method: str, url: str, form: dict[str, str] | None = None
) -> bytes:
    content = bytearray()
    with cl.stream(method, url, data=form) as answer:
        if answer.status_code != 200:
            raise UpdateError(f"HTTP {answer.status_code} from {answer.url.host}")
        for chunk in answer.iter_bytes():
            content += chunk
            if len(content) > MAX_DOWNLOAD_BYTES:
                raise UpdateError("the download is over the size limit")
    return bytes(content)


@dataclass(frozen=True)
class CityEntry:
    number: str
    name: str
    updated_on: date


def find_in_city(cl: httpx2.Client, wanted: CityFile) -> CityEntry:
    """The portal lists the newest file first."""
    page = fetch(cl, "GET", f"{CITY_PORTAL}/dataset/{wanted.dataset}/").decode()
    if "creativecommons.org/licenses/by/4.0/" not in page:
        raise UpdateError(f"dataset {wanted.dataset} does not name its license")
    pattern = (
        r"resource/\?id=(\d+)' method.*?name='upload_file' type='hidden' "
        r"value='([^']*)'.*?更新：(\d{4}-\d\d-\d\d)"
    )
    for number, name, updated in re.findall(pattern, page, re.DOTALL):
        if re.search(wanted.title + "$", html.unescape(name)):
            return CityEntry(number, html.unescape(name), date.fromisoformat(updated))
    raise UpdateError(f"dataset {wanted.dataset} has no matching file")


def from_city(cl: httpx2.Client, wanted: CityFile) -> Download:
    found = find_in_city(cl, wanted)
    form = {"upload_file": found.name, "upload_url": "", "download": "Download"}
    content = fetch(cl, "POST", f"{CITY_PORTAL}/resource/?id={found.number}", form)
    if content.lstrip()[:1] == b"<":
        raise UpdateError("the portal sent a page instead of the file")
    return Download(content, found.updated_on)


def find_in_catalog(cl: httpx2.Client, wanted: CatalogFile) -> tuple[str, date]:
    answer = json.loads(fetch(cl, "GET", f"{CATALOG}?id={wanted.package}"))["result"]
    if answer["license_id"] != "cc-by-40-intl":
        raise UpdateError(f"the license is now {answer['license_id']}")
    found = [one for one in answer["resources"] if one["format"].upper() == "CSV"]
    if len(found) != 1:
        raise UpdateError(f"{wanted.package} has {len(found)} CSV files")
    changed = found[0]["last_modified"] or found[0]["created"]
    return found[0]["url"], date.fromisoformat(changed[:10])


def find_link(cl: httpx2.Client, wanted: LinkedFile) -> tuple[str, date]:
    page = fetch(cl, "GET", wanted.page).decode()
    if "creativecommons.org/licenses/by/4.0/" not in page:
        raise UpdateError(f"{wanted.page} does not name its license")
    files = list(re.finditer(wanted.pattern, page))
    if not files:
        raise UpdateError(f"{wanted.page} links to no matching file")
    newest = max(files, key=lambda found: found[1])
    changed = datetime.strptime(newest[1], "%Y%m%d").date()
    return urljoin(wanted.page, newest[0]), changed


def from_free_file(cl: httpx2.Client, wanted: FreeFile) -> Download:
    page = fetch(cl, "GET", wanted.page).decode()
    link = rf'href="{re.escape(wanted.file)}"(?:(?!href="LOD).)*publicdomain/zero/1\.0/'
    if not re.search(link, page, re.DOTALL):
        raise UpdateError(f"{wanted.page} no longer puts the file under CC0")
    return Download(fetch(cl, "GET", urljoin(wanted.page, wanted.file)), None)


def find_layer(cl: httpx2.Client, wanted: Layer) -> tuple[str, date]:
    """The license is a sentence in the terms or the description of the item."""
    service = quote(wanted.service, safe=":/")
    item = json.loads(fetch(cl, "GET", f"{service}?f=json"))["serviceItemId"]
    about = json.loads(fetch(cl, "GET", f"{ITEMS}/{item}?f=json"))
    terms = f"{about.get('licenseInfo')} {about.get('description')}"
    if "CC-BY-SA" not in "".join(re.sub(r"<[^>]*>", " ", terms).split()):
        raise UpdateError("the map layer no longer names CC-BY-SA")
    query = urlencode(
        {
            "where": "1=1",
            "outFields": ",".join(wanted.fields),
            "outSR": 4326,
            "f": "geojson",
        }
    )
    changed = datetime.fromtimestamp(about["modified"] / 1000, UTC).date()
    url = f"{service}/{wanted.number}/query?{query}"
    return url, changed


def from_heritage(cl: httpx2.Client, wanted: HeritageSearch) -> Download:
    """The site's own CSV button: a form that needs the token of its page."""
    page = fetch(cl, "GET", f"{HERITAGE_SITE}/bsys/index").decode()
    token = re.search(r'name="_csrfToken"[^>]*value="(\w+)"', page)
    if token is None:
        raise UpdateError("the search page has no form")
    form = {"_method": "POST", "_csrfToken": token[1], "freeword": wanted.phrase}
    content = fetch(cl, "POST", f"{HERITAGE_SITE}/utile/csv-list", form)
    if content.lstrip()[:1] == b"<":
        raise UpdateError("the site sent a page instead of the file")
    return Download(content, None)


def find(
    cl: httpx2.Client, wanted: CatalogFile | LinkedFile | Layer
) -> tuple[str, date]:
    """The address of a dated file, once its license is confirmed."""
    if isinstance(wanted, CatalogFile):
        return find_in_catalog(cl, wanted)
    if isinstance(wanted, LinkedFile):
        return find_link(cl, wanted)
    return find_layer(cl, wanted)


def published_on(cl: httpx2.Client, wanted: Origin) -> date | None:
    """When the publisher last changed a file; None when it does not say."""
    if isinstance(wanted, CityFile):
        return find_in_city(cl, wanted).updated_on
    if isinstance(wanted, CatalogFile | LinkedFile | Layer):
        return find(cl, wanted)[1]
    return None


def get(cl: httpx2.Client, wanted: Origin) -> Download:
    if isinstance(wanted, CityFile):
        return from_city(cl, wanted)
    if isinstance(wanted, CatalogFile | LinkedFile | Layer):
        url, changed = find(cl, wanted)
        return Download(fetch(cl, "GET", url), changed)
    if isinstance(wanted, HeritageSearch):
        return from_heritage(cl, wanted)
    if isinstance(wanted, FreeFile):
        return from_free_file(cl, wanted)
    assert isinstance(wanted, Query)
    return Download(fetch(cl, "POST", wanted.url, {wanted.field: wanted.text}), None)


def convert(source: Source, downloads: list[Download], now: datetime) -> Snapshot:
    contents = [one.content for one in downloads]
    metadata = source.metadata.model_copy(
        update={"retrieved_at": now, "updated_on": downloads[0].updated_on}
    )
    digests = [hashlib.sha256(content).hexdigest() for content in contents]
    if isinstance(source, BlockSource):
        blocks = sorted(source.parse(contents), key=lambda block: block.name)
        return BlockSnapshot(source=metadata, original_sha256=digests, blocks=blocks)
    snapshot = PlaceSnapshot(
        source=metadata,
        original_sha256=digests,
        places=sorted(source.parse(contents), key=lambda place: place.id),
    )
    PlaceIndex([snapshot])  # Refuses repeated IDs.
    return snapshot


def install(snapshot: Snapshot, folder: Path, allow_shrink: bool) -> int:
    """Replace the file in one step; return how many records it had before."""
    path = folder / f"{snapshot.source.id}.json"
    before = 0
    if path.exists():
        before = len(type(snapshot).model_validate_json(path.read_bytes()))
        if len(snapshot) < before * (1 - MOST_LOST) and not allow_shrink:
            raise UpdateError(f"only {len(snapshot)} of {before} records are left")
    data = snapshot.model_dump(mode="json", exclude_defaults=True)
    folder.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".new")
    pending.write_text(
        json.dumps(data, ensure_ascii=False, indent=4) + "\n", encoding="utf-8"
    )
    os.replace(pending, path)
    return before


def update(cl: httpx2.Client, source: Source, folder: Path, allow_shrink: bool) -> str:
    try:
        downloads = [get(cl, wanted) for wanted in source.files]
        snapshot = convert(source, downloads, datetime.now(UTC).replace(microsecond=0))
        before = install(snapshot, folder, allow_shrink)
    except (UpdateError, TableError) as error:
        raise UpdateError(str(error)) from error
    except Exception as error:  # A published file can be wrong in any way.
        raise UpdateError(type(error).__name__) from error
    counts = f"{len(snapshot)} records (before {before})"
    if isinstance(snapshot, BlockSnapshot):
        return counts
    lost = sum(place.coordinates is None for place in snapshot.places)
    return f"{counts}, {lost} without a position"


def main(
    argv: list[str] | None = None,
    sources: Iterable[Source] = (*PLACE_SOURCES, HEIAN_BLOCKS),
    transport: httpx2.BaseTransport | None = None,
) -> int:
    known = {source.id: source for source in sources}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="*", help="all of them when none is named")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--allow-shrink", action="store_true")
    args = parser.parse_args(argv)
    if unknown := set(args.source) - set(known):
        parser.error(f"unknown source: {', '.join(sorted(unknown))}")
    chosen = [known[name] for name in args.source or known]
    failed = 0
    with (
        httpx2.Client(
            timeout=90,
            follow_redirects=True,
            headers={"User-Agent": AGENT},
            transport=transport,
        ) as cl,
        ThreadPoolExecutor(4) as pool,
    ):
        jobs = [
            (one.id, pool.submit(update, cl, one, args.output, args.allow_shrink))
            for one in chosen
        ]
        for name, job in jobs:
            try:
                print(f"{name}: {job.result()}")
            except UpdateError as error:
                failed += 1
                print(f"{name}: not updated: {error}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
