# Connected Data

Status: accepted by the user on 2026-12-28. The API is the core of KyoShift, and joining the gathered data is worth more than adding more of it. Extends the [open data hub](open-data.md). Publishing needs its own approval.

## Records of the same place

`GET /v1/places/{id}` also returns `related`: other records tied to this one, each as a whole record with a `relation` and `distance_m`. Links are computed when the application starts. No file is merged or changed, and every record keeps its source and license.

| `relation` | Rule |
| --- | --- |
| `same_place` | Equal names in different sources within 300 m of each other; the whole group is at most 500 m wide. Kinds: `sight`, `culture`, `park`, `historic_place`, `heritage`, `library`, `shop`. |
| `part` | A `heritage` or `art_treasure` record whose name begins with the place's name, within 500 m of it. |
| `facility` | A toilet, AED, Wi-Fi, shelter, nursing room or water point with the place's exact name, within 300 m. |
| `belongs_to` | The way back from a part or a facility to the place. |

- Names are compared without width, case and spaces. `教王護国寺（東寺）` is also `教王護国寺` and `東寺`. A name given by hand is a pair in the code, reviewed like code: only `元離宮二条城` = `二条城`.
- When a group would hold two records of one source and category, or two points too far apart, none of it is linked. A missing link is better than a wrong one. A part joins the longest name that fits. Records of a whole district, now only 祇園, are listed by hand and never linked.
- OpenStreetMap (ODbL) and the excavations and blocks (CC BY-SA) are never linked.
- A notice says that links are made from names and positions and can miss some.

## Along a way

`GET /v1/along?point=34.9949,135.7850&point=35.0037,135.7786` finds places beside a line.

- `point` is `lat,lon`, 2 to 20 times, in walking order. The whole line is at most 10 km.
- `within_m` is the distance from the line: 100 by default, at most 500. `category`, `feature`, `open_at`, `limit` and `offset` work as in `/v1/places`.
- Each record has `along_m`, how far along the line it is, and `distance_m`, how far from it. Order is `along_m`, then `distance_m`, then ID. `categories` counts everything found per category.
- The line is straight between points. It is not a walking route: a notice says that streets, rivers and stairs are not considered.

## Published opening times

`schedule` on a place is the machine-readable form of `hours_text` and `closed_text`; it is `null` unless **both texts are understood completely**. The texts stay as they are.

| Field | Meaning |
| --- | --- |
| `opens`, `closes`, `closes_next_day` | `HH:MM`. All day is 00:00 to 00:00 the next day. |
| `last_entry` | When stated; a last order counts as one |
| `closed_weekdays` | Weekday, weeks of the month if stated, and `on_holiday`: `closed`, `open`, `next_day` or `next_weekday` (open on the holiday, closed after it) |
| `closed_on_holidays`, `closed_dates` | National holidays; yearly dates such as `12-29` to `01-03` |
| `undated` | `year_end` or `obon`, when a break is named without dates |
| `closing_days_stated` | `false` when the source has no such field: city toilets, bicycle parking, OpenStreetMap |

- Not understood, so `null`: "about", irregular holidays, seasons, two shifts, times that differ by day, several facilities in one text, `拝観自由`, a closing time before the opening time without a word such as `翌` unless it is 2:00 or earlier, a place whose name says that it is shut, and an empty closing-day field in a source that has one. AEDs are never read.
- `open_at=2026-12-29T17:00`, Kyoto time without an offset, on `/v1/places` and `/v1/along` keeps places that let a visitor in at that moment according to those texts. `opening` counts `open`, `closed` and `unknown` among the matches before this filter. Unknown ones are never returned as open.
- Unknown days: undated breaks from 25 December to 7 January and from 10 to 18 August; a holiday rule in a year that the holiday list does not cover; and, when the day after a shifted holiday is a holiday itself, every day up to and including the first working day.
- Holidays come from the Cabinet Office's list (Public Data License 1.0), 1955–2027.
- This changes the earlier rule of making no opening judgement. It stays a statement about published texts, some from 2015; a notice says so.

## Seasons

- `GET /v1/seasons`: 31 yearly signs of the seasons observed in Kyoto since 1953 by the Japan Meteorological Agency (Public Data License 1.0): cherry blossoms, red leaves, the first firefly. Each has its normal, earliest and latest day as `MM-DD`, the number of years, the last year and the last ten records. Observation of animals and many plants ended in 2020; `last_year` shows it.
- `on=2027-04-01` with `within_days` (15 by default, at most 60) keeps signs whose normal day is that near, across New Year too, nearest first, with `days_from_normal`.
- One tree or place in the city stands for all of it. These are records, not a forecast.
- Category `cherry_tree`: 302 trees along the Kamo from Shijo to Demachiyanagi (CC0, March 2022), with type, size and the author's rating.
- Not included: the 1,200-year blossom series, because its publisher names no license.

## One toilet search

`/v1/facilities` is removed. `/v1/places?category=toilet&source=kyoto-city-toilets` returns the same records. In `POST /v1/journeys`, `facility_id` becomes `place_id` and accepts any place with coordinates. The page of this site is the only client and changes with it.

## Description page

- `GET /docs` explains the API in Japanese: what it returns, every endpoint and parameter, examples, and limits. `GET /openapi.json` is the same as a schema. Both are served by the application, without scripts or third-party files.
- Both need a key: HTTP Basic authentication, any user name, the key as password. The key is `KYOSHIFT_DOCS_KEY`, at least 20 characters, never in the repository. It is not given to anybody yet. Without a key set, both answer 404. `KYOSHIFT_API_DOCS=true` opens them without a key for local work.
- Requests to both count against the ordinary limit. The data endpoints themselves do not change.

## Watching the sources

- `scripts/check_updates.py` compares the date of every packaged file with its publisher's page, and lists what has a newer one. It downloads no data and changes nothing. Sources without a date, and the season and holiday lists, are reported when the copy is older than 180 days.
- It also reports timetables and holiday lists that end within 30 days, from what the public site says.
- A GitHub workflow runs it twice a week. A failed run is mailed by GitHub, like the hourly check. A publisher that cannot be reached is reported once per run, not retried.

## Acceptance

- Each rule above has a test with invented data, including its exact limits.
- With the packaged data: Kiyomizu-dera, Nijo Castle and To-ji return their parts and each other's records; no group holds two records of one source and category; no link includes an excluded source.
- A sample of the read opening times is compared by hand with the texts, and the reader refuses every text it does not fully know.
- Answers stay under 0.3 s for the largest allowed request on the server.
