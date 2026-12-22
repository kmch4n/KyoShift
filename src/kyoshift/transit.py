"""Load the configured feeds once, and say plainly when they cannot be used."""

import hashlib
import logging
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from pydantic import ValidationError

from kyoshift.adapters.gtfs import FeedError, read_feed
from kyoshift.domain.network import prepare
from kyoshift.domain.services import ServiceDays, service_days
from kyoshift.domain.stops import StopGroup, group_stops
from kyoshift.domain.timetable import Feed
from kyoshift.feeds import ARCHIVE, FEEDS, MANIFEST, FeedConfig, FeedManifest

logger = logging.getLogger(__name__)


class TransitUnavailable(Exception):
    """At least one configured feed is missing, invalid, or no longer permitted."""


@dataclass(frozen=True, slots=True)
class LoadedFeed:
    config: FeedConfig
    manifest: FeedManifest | None = None
    feed: Feed | None = None

    def usable_on(self, today: date) -> bool:
        limit = self.config.usable_until
        return self.feed is not None and (limit is None or today <= limit)


class TransitData:
    """Immutable after loading; a feed replaced on disk needs a restart."""

    def __init__(self, feeds: Iterable[LoadedFeed]) -> None:
        self.feeds = tuple(feeds)
        self._groups = tuple(
            group
            for loaded in self.feeds
            if loaded.feed is not None
            for group in group_stops(loaded.feed)
        )
        self.groups = {group.id: group for group in self._groups}
        self.timetable = prepare(
            loaded.feed for loaded in self.feeds if loaded.feed is not None
        )

    def require(self, today: date) -> None:
        if not self.feeds or not all(feed.usable_on(today) for feed in self.feeds):
            raise TransitUnavailable

    def service_days(self, start: datetime, end: datetime) -> list[ServiceDays]:
        """Per feed, the service days that a journey in [start, end] can use."""
        timetable = self.timetable
        return [
            service_days(feed, start, end, last_call)
            for feed, last_call in zip(
                timetable.feeds, timetable.last_calls, strict=True
            )
        ]

    def search_stops(self, query: str) -> list[StopGroup]:
        """Exact names first, then names starting with, then containing, the query."""
        wanted = normalize(query)
        ranked = []
        for group in self._groups:
            names = [normalize(group.name)]
            if group.mode == "subway":  # The feed calls 京都駅 just 京都.
                names.append(f"{names[0]}駅")
            if (rank := min(_rank(name, wanted) for name in names)) < 3:
                ranked.append((rank, len(names[0]), names[0], group.id, group))
        return [entry[-1] for entry in sorted(ranked, key=lambda entry: entry[:-1])]


def normalize(text: str) -> str:
    """Ignore width, case and spaces, which vary with the input method."""
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def _rank(name: str, wanted: str) -> int:
    if name == wanted:
        return 0
    if name.startswith(wanted):
        return 1
    return 2 if wanted in name else 3


def load_transit(root: Path) -> TransitData:
    return TransitData(_current(root / config.id, config) for config in FEEDS.values())


def _current(link: Path, config: FeedConfig) -> LoadedFeed:
    """Read the version in use, again if an update replaced it meanwhile."""
    folder = link.resolve()
    loaded = _load(folder, config)
    if loaded.feed is None and link.resolve() != folder:
        loaded = _load(link.resolve(), config)
    return loaded


def _load(folder: Path, config: FeedConfig) -> LoadedFeed:
    try:
        manifest = FeedManifest.model_validate_json((folder / MANIFEST).read_bytes())
        digest = hashlib.sha256((folder / ARCHIVE).read_bytes()).hexdigest()
        if manifest.feed_id != config.id or manifest.sha256 != digest:
            raise FeedError(MANIFEST, "does not describe the archive")
        feed = read_feed(folder / ARCHIVE, config.id)
    except (OSError, ValidationError, FeedError) as error:
        reason = error if isinstance(error, FeedError) else type(error).__name__
        logger.error("Feed %s cannot be used: %s", config.id, reason)
        return LoadedFeed(config)
    return LoadedFeed(config, manifest, feed)
