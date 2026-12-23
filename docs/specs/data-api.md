# Initial Data API Contract

Status: accepted implementation scope following the API-first direction and [source assessment](data-sources.md).

## Common representation

- Source metadata includes publisher, source/license links, source update date when known, retrieval time when known, attribution/notices, and transformation description. Retrieval time never substitutes for source freshness.
- Coordinates use WGS84 latitude/longitude with finite range validation. Equipment is `true`, `false`, or `null`; unknown values are not converted to false.
- Facility records preserve Japanese names, source map IDs, addresses, raw opening text, and baby/ostomate/wheelchair flags. IDs are namespaced from the official map ID; renumbering by the publisher can change them.
- Current facility category is `toilet`. Availability is always `unknown`; facility records do not claim to be open now or physically accessible. Baby support is not a diaper-changing guarantee.

## Endpoints

| Endpoint | Contract |
| --- | --- |
| `GET /v1/sources` | Source descriptions and integration state, including conditional and reference-only sources. No credential values or implied live availability. |
| `GET /v1/facilities` | Paginated toilet snapshot search: optional name/address `q`, equipment booleans, and paired `lat`/`lon`. Optional `radius_m` requires coordinates; default radius with coordinates is 1000 m, maximum 10000 m. `limit` 1–100 (default 20), `offset` >= 0. |
| `GET /v1/stops?q=京都&limit=10` | Stop and station name search in the local feeds; `q` must be nonblank and <= 100 characters, `limit` 1–50. Width, case and spaces are ignored, and a subway station also matches with a trailing `駅`. Exact names come first, then prefixes, then other matches. Returns group ID, name, mode, coordinates and platforms, plus the sources of both feeds. See [transit data](transit-data.md). |
| `POST /v1/journeys` | Timetable journeys between two places with up to three visits, leaving after or arriving by a time. See [journey planning](journey-planning.md). |

Places of every kind, shared bicycles, weather and the combined answer for one point are described in [open data hub](open-data.md).

Facility results include total matches before pagination. Without coordinates, order by namespaced ID and return null distance. With coordinates, exclude missing coordinates, filter using unrounded Haversine distance, sort by distance then ID, and label distance `straight_line`. The facility search does not estimate walking time.

Failures: invalid query combinations/values return 422 with the location and reason, never the value or unknown field name sent; unusable transit data returns 503 with code `transit_data_unavailable`. Errors contain no file paths or credential values. Every endpoint may also answer with the [limits of a public installation](hosting.md#limits); documentation pages are off by default.

Examples: `GET /v1/facilities?q=清水&wheelchair=true`, `GET /v1/facilities?lat=34.9858&lon=135.7588&radius_m=1000`, and `GET /v1/stops?q=京都駅` are independent reusable searches. Their IDs can be used as places in `POST /v1/journeys`.

## Import and verification

- Import a locally downloaded official XLSX explicitly; do not scrape or refresh it at application startup. Validate the named current sheet and required headers, reject duplicate/missing IDs and invalid coordinates, skip empty rows, preserve missing equipment as null, and fail before replacing the output on invalid data.
- Supply source retrieval time explicitly using `--retrieved-at` with a timezone, or leave it unknown. Re-import time is not retrieval time. Reject boolean coordinates even though Python considers booleans numeric.
- Include only the normalized public snapshot in the package. Keep original downloads under ignored `.run/`. Serialize generated JSON as UTF-8 with four-space indentation and literal Japanese characters.
- Tests cover workbook normalization and schema drift, unsupported flags, missing coordinates, invalid coordinates/IDs, source attribution, deterministic filters/pagination, coordinate pairs and bounds, and straight-line distance boundaries.
- Normal CI uses packaged snapshot data and synthetic feeds only. The shared verification command, independent audit, and current-head PR CI must pass before merging.
