# Transit Data

Status: accepted by the user on 2026-12-22; not yet implemented. Supersedes the KCB rows in [data API](data-api.md) and [sources](data-sources.md) once M1 is merged.

## Why KyoShift reads the feeds itself

Measured on 2026-12-22 against the running KCB API:

- Its GTFS feed ended on 2026-03-31. Dated searches after that return HTTP 200 with zero routes, and undated searches return services from the expired timetable.
- One transfer search took 49 seconds.
- A service departing exactly at the requested minute is omitted.

A throwaway round-based search over the same expired feed loaded one service day in about 2 seconds with 61 MB, then answered five stop pairs in 14–17 ms each. KCB covers buses only. Alternatives considered: updating and fixing KCB (changes a running service, still bus-only), or calling KCB and patching its results (keeps the expiry and speed problems).

The KCB service, its files and its data stay untouched. Its adapter and settings are removed from KyoShift once local stop search passes acceptance.

## Feeds

| Feed ID | Catalog entry | Validity | Terms |
| --- | --- | --- | --- |
| `kyoto-city-bus` | [City Bus 20261217](https://ckan.odpt.org/dataset/kyoto_municipal_transportation_kyoto_city_bus_gtfs), version `Kyoto_City_Bus_GTFS_2026_0014_01` | 2026-12-01 to 2027-03-31 | ODPT Basic License |
| `kyoto-city-subway` | [City Subway 20260703](https://ckan.odpt.org/dataset/kyoto_municipal_transportation_kyoto_city_subway_gtfs), version `20260314` | 2026-03-14 to 2027-03-31 | ODPT Basic License in the license field, but its description says it is published only during the 2026 challenge |

These values come from the catalog pages. The files have **not** been downloaded: the token in `.env` works on `api-challenge.odpt.org` but `api.odpt.org`, which serves both feeds, rejects it. M1 needs a token for that host in `KYOSHIFT_ODPT_TOKEN`.

## Terms that shape the design

From the [Basic License](https://developer.odpt.org/terms/data_basic_license.html) and [developer guideline](https://developer.odpt.org/terms/data_basic_use_guideline.html), read 2026-12-22:

- Raw data, copies, and derived data from which most of the original can be restored may not be published in a form third parties can reuse. The repository is public, so feeds, extracts and real-data test fixtures are never committed, and no endpoint exports timetables in bulk.
- Applications must show that the data comes from the Public Transportation Open Data Center, that accuracy and completeness are not guaranteed, the developer's contact, and when static data was retrieved.
- Updates must be applied within one week of the center's notice.
- When permission ends, the data must be deleted. The subway page gives no exact end date; the [Challenge License](https://developer.odpt.org/challenge_license) ends on 2027-03-12, so the subway feed conservatively carries `usable_until: 2027-03-12` and is refused afterwards unless ODPT confirms otherwise.

## Update command

`scripts/update_gtfs.py --feed <id> --date <YYYYMMDD>` downloads to a temporary directory, validates, then replaces `.run/gtfs/<id>/` atomically. It records feed version, validity, retrieval time and SHA-256. A failed download or validation leaves the previous feed in place and exits nonzero. The token is never logged, including in URLs and exception text. Startup never downloads anything.

## Validation

Reject the feed when any of these hold:

- In the files KyoShift reads, a required file or column is missing, an ID is duplicated, or a reference points nowhere. `agency.txt` is not read.
- No trip has two or more timed stops.
- Coordinates are not finite or lie outside latitude 34–36 / longitude 135–137.
- A stop time is malformed or decreases along a trip, or a trip's first or last time is blank. A blank time in between is legal: that stop is skipped for boarding and alighting, and the count is reported.
- `feed_info.txt` has no validity range.
- `transfers.txt` has a rule limited to certain routes or trips, or `frequencies.txt` has rows. Support is added only if a real feed needs it.

If a real feed is rejected, the builder reports the exact defect and asks before relaxing a rule.

Archives are untrusted: read named members only, never extract by member path, and cap member count and uncompressed size.

## Service rules

- A trip runs on a date when `calendar.txt` says so within its own range, then `calendar_dates.txt` adds or removes it. Weekday names are never used in place of a date.
- A time such as `25:10:00` belongs to the service day it is listed under, not the calendar date. A search loads **every service day whose trips can fall inside its window**, which can include the day before and the day after.
- `pickup_type` and `drop_off_type` other than 0 or blank make that stop unusable for boarding or alighting.
- All times are Asia/Tokyo.

## Missing and expired data

An empty result means "searched valid data, found nothing". Everything else is an explicit error:

| Situation | Response |
| --- | --- |
| A configured feed is absent, failed validation, or is past its `usable_until` today (checked per request, Asia/Tokyo) | 503 `transit_data_unavailable` |
| The requested date is outside any configured feed's validity | 422 `service_date_not_covered`, with the covered range |
| Only a neighbouring service day in the window is uncovered, and options exist | 200 with warning `adjacent_service_day_not_covered` |
| As above, but no option exists | 422 `service_date_not_covered`, never an empty list |

`GET /v1/sources` reports each feed's version, validity, retrieval time and state. `/health` stays a liveness check. No partial answer is given from one feed while another is unusable; dropping a feed is a configuration change. The planner therefore stops after 2027-03-12, when the contest ends, unless the subway is removed from configuration.

## Stops

`GET /v1/stops` searches the local feeds by name and returns groups: an ID, name, mode, coordinates and the platforms inside. Subway platforms group by `parent_station`; bus stops group by identical name when every pair in the group is within 300 m, so same-named stops far apart stay separate. Using a group as an origin, visit or destination means any platform in it, with no walking added; the UI says so. Group IDs are derived from feed and source stop IDs, not from list position.

## Acceptance

- Synthetic feeds cover every validation, service and error rule above, including a holiday exception, a trip past midnight, 00:10 on the first valid date, and 23:50 on the last.
- With the real feeds: import succeeds, startup takes at most 10 seconds, process memory stays under 1 GB, and every active trip on five sample dates matches an independent count from the raw files.
- A test proves the token cannot appear in output on success, HTTP error or timeout.
