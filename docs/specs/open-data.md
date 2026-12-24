# Open Data Hub

Status: direction accepted by the user on 2026-12-23. KyoShift becomes a base that gathers open data useful for sightseeing and getting around Kyoto behind one API. Route planning is one part of it, not the product. No screen has to use a source for it to be included.

## What belongs

- Included: anything a visitor could use on the day, or that describes a place worth visiting. Examples: sights, toilets, baby care, bins, water, Wi-Fi, AEDs, shelters, shared bicycles, weather.
- Left out: information for residents only, such as household waste collection, schools, childcare places, housing and statistics.
- A source needs written terms that permit reuse, and its file must have been opened. A catalogue title is not enough: the pedestrian network named "Kyoto" covers only part of Uji in 2011.
- Publishing on the public site was approved by the user on 2026-12-24. A timer runs `scripts/update_live.py` [outside the API's service](hosting.md#shape).

## Places

One record type for everything with a location. Values are copied from the source and never guessed.

| Field | Meaning |
| --- | --- |
| `id`, `source_id`, `category` | The ID is `<source_id>:<key>`. The key is the publisher's ID, or a digest of the record when there is none; such an ID changes when the record does. City toilets keep the IDs of `/v1/facilities`. |
| `name`, `name_reading`, `name_en`, `address`, `coordinates`, `url` | `null` when the source has none. Many benches have no name. |
| `hours_text`, `closed_text`, `fee_text`, `access_text`, `note`, `description` | The publisher's own words, without mail addresses. Hours that cannot be read, such as damaged spreadsheet values or unexplained day codes, are left out. There is no open-now judgement. |
| `features` | Only what the source states, as `true` or `false`. A missing key means unknown, not "no". |
| `recorded_on` | When the publisher last changed this record, if stated. |

The same real place may appear once per source. Records are not merged, because a wrong merge would invent facts and because OpenStreetMap's license applies to databases mixed with it. Each snapshot stays in its own file with its own license.

| Source | Categories | License |
| --- | --- | --- |
| Kyoto Prefecture tourist facilities (2015–2021 records) | `sight` | CC BY 4.0 |
| Kyoto City stone monuments | `monument` | CC BY 4.0 |
| Kyoto City public facilities, selected categories | `culture`, `park`, `library`, `parking`, `smoking_area` | CC BY 4.0 |
| Kyoto City toilets | `toilet` | CC BY 4.0 |
| Kyoto City diaper-changing and nursing rooms | `baby_care` | CC BY 4.0 |
| Kyoto City street bins | `waste_bin` | CC BY 4.0 |
| Kyoto City water refill points | `drinking_water` | CC BY 4.0 |
| Kyoto City bicycle parking (June 2020) | `bicycle_parking` | CC BY 4.0 |
| Kyoto City designated shelters | `shelter` | CC BY 4.0 |
| Kyoto City public Wi-Fi | `wifi` | CC BY 4.0 |
| Kyoto Prefecture AEDs | `aed` | CC BY 4.0 |
| Kyoto Prefecture child-friendly shops, visitor categories | `shop` | CC BY 4.0 |
| OpenStreetMap, without private, customer-only and closed facilities | `toilet`, `drinking_water`, `bench`, `rest_shelter`, `luggage_locker`, `viewpoint` | ODbL 1.0 |

Water refill points have no coordinates in the source. A point gets them only when its name equals exactly one facility in the city's facility list; the others stay `null`.

## Live data

- Shared bicycles: docomo bike share and HELLO CYCLING, through the center's public GBFS (CC BY 4.0).
- Weather: the Japan Meteorological Agency's forecast for southern Kyoto Prefecture, under the Public Data License 1.0. Its values are passed on with the issuing office and time. KyoShift makes no forecast or warning of its own.
- `scripts/update_live.py` fetches both and writes files. **The API only reads those files**: the public service has no outgoing network, and a slow provider must not slow an answer.
- Values of a day that only the weekly forecast has are named in `from_weekly`, with their time in `weekly_issued_at`. If either part is too old, the whole forecast is withheld.
- One provider failing keeps the others up to date. A failed fetch keeps the previous file, whose own time then shows its age.
- Bicycle counts older than 15 minutes, or more than 2 minutes in the future, are withheld: `status` is `stale` and counts are `null`. A forecast issued more than 24 hours ago is withheld the same way. With no file the `status` is `unavailable`. Neither is ever reported as zero.
- A port that does not rent reports `renting: false`, whatever its count.

## Endpoints

| Endpoint | Contract |
| --- | --- |
| `GET /v1/categories` | Each category with its Japanese name, number of records and sources |
| `GET /v1/places` | Filter by `category` and `feature` (both repeatable), `source`, `q`, and `lat`/`lon` with `radius_m`. `category` values are alternatives; every `feature` must be `true`. Paging, distance and errors as for `/v1/facilities`. |
| `GET /v1/places/{id}` | One place, or 404 `place_not_found` |
| `GET /v1/bicycles` | Ports within `radius_m` of `lat`/`lon`, nearest first, with counts and `observed_at` |
| `GET /v1/weather` | The forecast by day, without days and periods that are over |
| `GET /v1/around` | Everything near one point in one answer: per category the total and the nearest few, bicycle ports, stops, weather |

Every answer names the sources of all records it counted. Only the records on the page are built, because one client must not slow down the others. `/v1/facilities`, `/v1/stops`, `/v1/journeys` do not change.

An empty category near a point means that no source lists one, not that none exists; `/v1/around` therefore lists such categories with `total: 0` and a notice says so.

## Updating

`scripts/update_places.py` downloads the published files, converts them and writes one JSON file per source to `src/kyoshift/data/places/`. A source is replaced only when all its rows can be read, IDs are unique, and it did not shrink by more than 30% (`--allow-shrink` overrides). Coordinates outside 34.6–35.9 N, 134.8–136.1 E are treated as unknown, and their number is printed. The API never downloads anything.

## Acceptance

- Tests use small invented files for every parser, including missing values, changed headers and bad coordinates. CI uses no network.
- The packaged snapshots load, have unique IDs, and carry license and attribution.
- Unknown features and stale, missing or future live data follow the rules above, at their exact limits.
- With the real data, answers near Kiyomizu-dera and Kyoto Station agree with an independent count of the snapshot files.

## Not included yet

Wikidata (CC0; about 800 sights with English names): its robot policy asks automated clients to name a contact, which is the user's to give. The code is ready but not included.

Crowd forecast (needs an application), locker occupancy, subway station stairs (made by volunteers, terms unclear), heat index, weather warnings, PLATEAU models, events.
