# Initial Data Sources

Checked: 2026-12-22. These decisions concern data access and integration, not guarantees about current facility availability.

| Source | Decision | Verified access and fields | Limits / next action |
| --- | --- | --- | --- |
| [KCB API](https://github.com/kmch4n/kcb_api) | Conditional: stop adapter implemented; live key required | Local checkout `928c2230b1d9c40303d89603fd8ada25f5e95220`; running `/kcb_api/info` checked. Stop search returns names and platform IDs. Nearby search, schedules, direct/transfer search, and estimated trip positions also exist. | Protected endpoints need `X-API-Key`. No KCB key is configured for KyoShift yet. Preserve the ODPT notice; software's MIT license is separate from transit-data terms. GTFS publication date is not exposed by stop search. Do not treat position estimates as realtime observations. |
| [Kyoto City toilets, dataset 00307](https://data.city.kyoto.lg.jp/dataset/00307/) | Available: import and serve a snapshot | [Resource 20314](https://data.city.kyoto.lg.jp/resource/?id=20314), updated 2026-09-04, CC BY 4.0, publisher Kyoto City. Downloaded the official XLSX through its download form. Current sheet `公衆・観光トイレ`: 136 named records, unique map IDs, valid numeric coordinates, opening text, and baby/ostomate/wheelchair flags. | Ignore the legacy sheet `公衆トイレ（前）` and the empty final row. Preserve raw opening text; no open-now inference. Baby support does not establish a diaper-changing table. Include attribution, modification notice, update date, retrieval time, and original-file digest. |
| [HANDS FREE KYOTO](https://hands-free.kyoto.travel/?lang=ja) / [Kyoto Station Smart Navi](https://www.kyokanko.or.jp/news/20250926/) | Unverified: official links only | Official guidance lists storage/delivery services. The station-map announcement describes locker locations/occupancy and storage counters. | No documented third-party API or redistribution permission established in the checked pages. Do not scrape embedded map endpoints or copy a facility directory. Priority follow-up: request approved export/API access, field coverage, fees/sizes/hours, occupancy timestamps, and redistribution terms. |
| [Kyoto tourism comfort forecast](https://ja.kyoto.travel/comfort/kyoto/) | Conditional: application required | Official page describes time-specific forecasts and links to a [CSV application form](https://docs.google.com/forms/d/e/1FAIpQLSeM_7mYEBtGMFYqS3O8vvQVvmlIla0rscO9t2rlcbgjnxcwqw/viewform). Read-only inspection confirmed required name, email, affiliation/industry, and intended use. | No form submitted or personal information sent. Confirm reuse conditions and inspect supplied CSV before modeling scores, forecast dates, weather conditions, locations, or refresh frequency. Forecasts are distinct from observations and vehicle crowding. |

## Access and attribution

- Kyoto City [portal terms](https://data.city.kyoto.lg.jp/contents.php?category=0) defer to each dataset's license and request acknowledgement of Kyoto City Open Data. The toilet resource explicitly specifies [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- The converted toilet snapshot is derived data: headers/IDs/flags are normalized, selected fields are retained, and unsupported flag values remain unknown. The source title, Kyoto City credit, links, and change description travel with API responses.
- KCB public `/info` was read without credentials; protected stop search is tested with synthetic fixtures, not copied production credentials. Follow-up live checks require the user to configure a dedicated KCB key in KyoShift's ignored `.env`.
- Do not treat a missing source, unknown equipment, old dataset, or missing occupancy feed as a negative observation or an availability guarantee.

## Current implementation boundary

The source catalog, real toilet facility search, and configurable stop-name search adapter are implemented. Travel-time arithmetic, open-now decisions, locker availability, and crowd comparison remain outside the current API until their data and semantics are verified. Luggage remains the priority acquisition task; the reusable foundation can advance while access is unresolved.
