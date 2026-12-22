"""Download one ODPT feed, validate it, then replace the local copy."""

import argparse
import fcntl
import hashlib
import json
import logging
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx2
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from kyoshift.adapters.gtfs import FeedError, read_feed
from kyoshift.domain.services import covers
from kyoshift.feeds import (
    ARCHIVE,
    FEEDS,
    MANIFEST,
    FeedConfig,
    FeedManifest,
)
from kyoshift.settings import Settings

URL = "https://api.odpt.org/api/v4/files/odpt/KyotoMunicipalTransportation/"
STORAGE_HOST = "dataodpt.blob.core.windows.net"
MAX_DOWNLOAD_BYTES = 100_000_000
VERSIONS = ".versions"


class UpdateError(Exception):
    """A failure that is safe to print: never contains a URL or the token."""


class OdptSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # The center's token. The challenge token only works on api-challenge.
    token: SecretStr | None = Field(default=None, validation_alias="ODPT_AccessToken")


def download(
    cl: httpx2.Client, feed: FeedConfig, published_on: date, token: SecretStr
) -> bytes:
    """Fetch the archive through the center's one redirect to its file storage."""
    params = {
        "date": published_on.strftime("%Y%m%d"),
        "acl:consumerKey": token.get_secret_value(),
    }
    try:
        response = cl.get(URL + feed.archive_name, params=params)
        if response.status_code != 302:
            raise UpdateError(f"download refused: HTTP {response.status_code}")
        location = httpx2.URL(response.headers.get("location", ""))
        if (location.scheme, location.host) != ("https", STORAGE_HOST):
            raise UpdateError("redirected to an unexpected host")
        content = bytearray()
        with cl.stream("GET", location) as stream:
            if stream.status_code != 200:
                raise UpdateError(f"download failed: HTTP {stream.status_code}")
            for chunk in stream.iter_bytes():
                content += chunk
                if len(content) > MAX_DOWNLOAD_BYTES:
                    raise UpdateError("download is over the size limit")
    except UpdateError:
        raise
    except Exception as error:
        # Any other error may carry a URL with the token or a signature.
        raise UpdateError(f"download failed: {type(error).__name__}") from None
    return bytes(content)


@contextmanager
def only_update(versions: Path) -> Iterator[None]:
    """Let one update of a feed run at a time."""
    versions.mkdir(parents=True, exist_ok=True)
    with (versions / ".lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise UpdateError("another update of this feed is running") from None
        yield


def install(
    content: bytes, feed: FeedConfig, published_on: date, root: Path, now: datetime
) -> FeedManifest:
    """Validate the archive and switch to it in one step."""
    today = now.astimezone(ZoneInfo("Asia/Tokyo")).date()
    if feed.usable_until and today > feed.usable_until:
        raise UpdateError(f"permission to use this feed ended on {feed.usable_until}")
    if (root / feed.id).exists() and not (root / feed.id).is_symlink():
        raise UpdateError("something other than a link is in the place of the feed")
    with only_update(root / VERSIONS / feed.id):
        return _install(content, feed, published_on, root, now, today)


def _install(
    content: bytes,
    feed: FeedConfig,
    published_on: date,
    root: Path,
    now: datetime,
    today: date,
) -> FeedManifest:
    versions = root / VERSIONS / feed.id
    staging = Path(tempfile.mkdtemp(dir=versions))
    link = root / feed.id
    try:
        (staging / ARCHIVE).write_bytes(content)
        parsed = read_feed(staging / ARCHIVE, feed.id)
        if not covers(parsed, today):
            raise UpdateError(
                f"feed is valid {parsed.valid_from} to {parsed.valid_to}, not today"
            )
        manifest = FeedManifest(
            feed_id=feed.id,
            published_on=published_on,
            version=parsed.version,
            valid_from=parsed.valid_from,
            valid_to=parsed.valid_to,
            retrieved_at=now,
            sha256=hashlib.sha256(content).hexdigest(),
        )
        (staging / MANIFEST).write_text(
            json.dumps(manifest.model_dump(mode="json"), ensure_ascii=False, indent=4)
            + "\n",
            encoding="utf-8",
        )
        # Replacing a symbolic link is atomic, so readers never see a mixture.
        pending = staging / "link"
        pending.symlink_to(Path(VERSIONS) / feed.id / staging.name)
        os.replace(pending, link)
    finally:
        # Whatever happened, keep only the version in use. This also clears what
        # an interrupted run left behind.
        for version in versions.iterdir():
            if version.is_dir() and version.resolve() != link.resolve():
                shutil.rmtree(version, ignore_errors=True)
    return manifest


def published_date(value: str) -> date:
    if not re.fullmatch(r"\d{8}", value, re.ASCII):  # strptime takes fewer digits.
        raise ValueError
    return datetime.strptime(value, "%Y%m%d").date()


def main(
    argv: list[str] | None = None,
    settings: OdptSettings | None = None,
    transport: httpx2.BaseTransport | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--feed", required=True, choices=sorted(FEEDS))
    parser.add_argument(
        "--date",
        required=True,
        type=published_date,
        help="publication date shown in the catalog, as YYYYMMDD",
    )
    parser.add_argument("--output", type=Path, default=Settings().gtfs_dir)
    args = parser.parse_args(argv)

    # These libraries log full request URLs, which contain the token.
    for name in ("httpx2", "httpcore2"):
        logging.getLogger(name).setLevel(logging.CRITICAL)
    token = (settings or OdptSettings()).token
    try:
        if not token or not token.get_secret_value():
            raise UpdateError("ODPT_AccessToken is not set")
        with httpx2.Client(timeout=30, trust_env=False, transport=transport) as cl:
            content = download(cl, FEEDS[args.feed], args.date, token)
        manifest = install(
            content, FEEDS[args.feed], args.date, args.output, datetime.now(UTC)
        )
    except (UpdateError, FeedError, OSError) as error:
        print(f"{args.feed}: not updated: {error}", file=sys.stderr)
        return 1
    print(
        f"{args.feed}: {manifest.version}, valid {manifest.valid_from} to "
        f"{manifest.valid_to}, sha256 {manifest.sha256[:12]}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
