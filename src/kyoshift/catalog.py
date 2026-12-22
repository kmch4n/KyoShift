"""Integration status is distinct from source reachability and availability."""

from kyoshift.adapters.kcb import KCB_SOURCE
from kyoshift.domain.models import SourceEntry, SourceMetadata, SourcesResponse


def source_catalog(toilets: SourceMetadata, *, kcb_configured: bool) -> SourcesResponse:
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
            SourceEntry(
                source=KCB_SOURCE,
                integration="configured_api" if kcb_configured else "unconfigured_api",
                limitations=[
                    "An upstream key is required; configuration is not a health check.",
                    "GTFS publication date is not exposed by stop search.",
                ],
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
                    "CSV access requires an application; none has been submitted.",
                    "Reuse terms and CSV schema remain unverified.",
                ],
            ),
        ]
    )
