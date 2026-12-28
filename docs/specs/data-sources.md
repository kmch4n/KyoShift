# Initial Data Sources

Checked: 2026-12-22. These decisions concern data access and integration, not guarantees about current facility availability.

| Source | Decision | Verified access and fields | Limits / next action |
| --- | --- | --- | --- |
| [Kyoto City Bus and Subway GTFS](transit-data.md) | Available: local feeds | Bus 20261217 and subway 20260703 downloaded and validated on 2026-12-22 with the center's token. Active trips match an independent count of the raw files on six sample dates per feed. | Not redistributable; never committed. Subway use ends 2027-03-12. |
| [KCB API](https://github.com/kmch4n/kcb_api) | Replaced | Used for stop names until local feeds arrived. | Its feed expired on 2026-03-31. The service itself is untouched. |
| [Kyoto City toilets, dataset 00307](https://data.city.kyoto.lg.jp/dataset/00307/) | Available: import and serve a snapshot | [Resource 20314](https://data.city.kyoto.lg.jp/resource/?id=20314), updated 2026-09-04, CC BY 4.0, publisher Kyoto City. Downloaded the official XLSX through its download form. Current sheet `公衆・観光トイレ`: 136 named records, unique map IDs, valid numeric coordinates, opening text, and baby/ostomate/wheelchair flags. | Ignore the legacy sheet `公衆トイレ（前）` and the empty final row. Preserve raw opening text. Baby support does not establish a diaper-changing table. Include attribution, modification notice, update date, retrieval time, and original-file digest. |
| [HANDS FREE KYOTO](https://hands-free.kyoto.travel/?lang=ja) / [Kyoto Station Smart Navi](https://www.kyokanko.or.jp/news/20250926/) | Unverified: official links only | Official guidance lists storage/delivery services. The station-map announcement describes locker locations/occupancy and storage counters. | No documented third-party API or redistribution permission established in the checked pages. Do not scrape embedded map endpoints or copy a facility directory. Priority follow-up: request approved export/API access, field coverage, fees/sizes/hours, occupancy timestamps, and redistribution terms. |
| [Kyoto tourism comfort forecast](https://ja.kyoto.travel/comfort/kyoto/) | Conditional: application required | Official page describes time-specific forecasts and links to a [CSV application form](https://docs.google.com/forms/d/e/1FAIpQLSeM_7mYEBtGMFYqS3O8vvQVvmlIla0rscO9t2rlcbgjnxcwqw/viewform). Read-only inspection confirmed required name, email, affiliation/industry, and intended use. | No form submitted or personal information sent. Confirm reuse conditions and inspect supplied CSV before modeling scores, forecast dates, weather conditions, locations, or refresh frequency. Forecasts are distinct from observations and vehicle crowding. |

The place lists, shared bicycles and weather added on 2026-12-23 are listed with their licenses in [open data hub](open-data.md).

## Access and attribution

- Kyoto City [portal terms](https://data.city.kyoto.lg.jp/contents.php?category=0) defer to each dataset's license and request acknowledgement of Kyoto City Open Data. The toilet resource explicitly specifies [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- The converted toilet snapshot is derived data: headers/IDs/flags are normalized, selected fields are retained, and unsupported flag values remain unknown. The source title, Kyoto City credit, links, and change description travel with API responses.
- Do not treat a missing source, unknown equipment, old dataset, or missing occupancy feed as a negative observation or an availability guarantee.

## Current implementation boundary

The source catalog, real toilet facility search, local transit feeds, and stop search are implemented. Whether a place is open is judged only from [published texts](connected-data.md#published-opening-times). Locker availability and crowd comparison remain outside the current API until their data and semantics are verified. Luggage remains the priority acquisition task; the reusable foundation can advance while access is unresolved.
