"""Integration status is distinct from source reachability and availability."""

from collections.abc import Iterable
from datetime import date

from kyoshift.domain.models import (
    FeedStatus,
    SourceEntry,
    SourceMetadata,
    SourcesResponse,
)
from kyoshift.transit import LoadedFeed, TransitData

ODPT_NOTICES = [
    "本アプリケーションが利用する公共交通データは、公共交通オープンデータセンターにおいて提供されるものです。",
    "公共交通事業者により提供されたデータを元にしていますが、必ずしも正確・完全なものとは限りません。",
    "本アプリケーションの表示内容について、公共交通事業者への直接の問合せは行わないでください。",
]


def feed_source(loaded: LoadedFeed) -> SourceMetadata:
    manifest = loaded.manifest
    return SourceMetadata(
        id=loaded.config.id,
        title=loaded.config.title,
        publisher="京都市交通局",
        url=loaded.config.catalog_url,
        license_name="公共交通オープンデータ基本ライセンス",
        license_url="https://developer.odpt.org/terms/data_basic_license.html",
        updated_on=manifest.published_on if manifest else None,
        retrieved_at=manifest.retrieved_at if manifest else None,
        attribution="公共交通オープンデータセンター / 京都市交通局",
        notices=ODPT_NOTICES,
    )


def _feed_entry(loaded: LoadedFeed, today: date) -> SourceEntry:
    manifest = loaded.manifest
    return SourceEntry(
        source=feed_source(loaded),
        feed=FeedStatus(
            version=manifest.version if manifest else None,
            valid_from=manifest.valid_from if manifest else None,
            valid_to=manifest.valid_to if manifest else None,
            usable_until=loaded.config.usable_until,
        ),
        integration="local_feed" if loaded.usable_on(today) else "unavailable_feed",
        limitations=["Timetable data; delays and cancellations are not included."],
    )


def source_catalog(
    toilets: SourceMetadata,
    transit: TransitData,
    today: date,
    places: Iterable[SourceMetadata] = (),
    live: Iterable[SourceMetadata] = (),
) -> SourcesResponse:
    return SourcesResponse(
        data=[
            SourceEntry(
                source=toilets,
                integration="snapshot",
                limitations=[
                    "Published snapshot; current opening and availability unknown.",
                    "Baby support does not establish diaper-changing equipment.",
                ],
            ),
            *(_feed_entry(loaded, today) for loaded in transit.feeds),
            *(
                SourceEntry(
                    source=source,
                    integration="place_snapshot",
                    limitations=[
                        "Published snapshot; current opening and availability unknown.",
                        "A feature that is not listed is unknown, not absent.",
                    ],
                )
                for source in places
                if source.id != toilets.id
            ),
            *(
                SourceEntry(
                    source=source,
                    integration="live_file",
                    limitations=["Withheld when it is too old; see its status."],
                )
                for source in live
            ),
            SourceEntry(
                source=SourceMetadata(
                    id="kyoto-luggage-guidance",
                    title="HANDS FREE KYOTO / Kyoto Station Smart Navi",
                    publisher="京都市 / 京都市観光協会",
                    url="https://hands-free.kyoto.travel/?lang=ja",
                    attribution="Official link only; no facility records copied.",
                ),
                integration="reference_only",
                limitations=[
                    "Third-party API access and reuse permission not established.",
                    "Occupancy, prices, dimensions, and opening hours not imported.",
                ],
            ),
            SourceEntry(
                source=SourceMetadata(
                    id="kyoto-comfort-forecast",
                    title="京都観光快適度マップ",
                    publisher="京都市観光協会",
                    url="https://ja.kyoto.travel/comfort/kyoto/",
                    attribution="Official link only; no forecast records imported.",
                ),
                integration="application_required",
                limitations=[
                    "CSV access requires an application; no records are imported.",
                    "Reuse terms and CSV schema remain unverified.",
                ],
            ),
        ]
    )
