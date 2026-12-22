"""The transit feeds KyoShift uses, and how they are stored locally."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from pydantic import AwareDatetime, Field

from kyoshift.domain.models import Record

DEFAULT_FEED_DIR = Path(__file__).resolve().parents[2] / ".run" / "gtfs"
ARCHIVE = "feed.zip"
MANIFEST = "manifest.json"


@dataclass(frozen=True, slots=True)
class FeedConfig:
    id: str
    title: str
    archive_name: str
    catalog_url: str
    # Last day the data may be used, when permission ends before validity.
    usable_until: date | None = None


CATALOG = "https://ckan.odpt.org/dataset/kyoto_municipal_transportation_"
FEEDS = {
    feed.id: feed
    for feed in (
        FeedConfig(
            id="kyoto-city-bus",
            title="京都市営バス",
            archive_name="Kyoto_City_Bus_GTFS.zip",
            catalog_url=f"{CATALOG}kyoto_city_bus_gtfs",
        ),
        FeedConfig(
            id="kyoto-city-subway",
            title="京都市営地下鉄",
            archive_name="Kyoto_City_Subway_GTFS.zip",
            catalog_url=f"{CATALOG}kyoto_city_subway_gtfs",
            usable_until=date(2027, 3, 12),
        ),
    )
}


class FeedManifest(Record):
    """Provenance recorded next to a downloaded archive."""

    feed_id: str
    published_on: date
    version: str | None
    valid_from: date
    valid_to: date
    retrieved_at: AwareDatetime
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
