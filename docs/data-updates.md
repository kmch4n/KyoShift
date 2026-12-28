# Updating the Data

The application downloads nothing itself. Each command below replaces a file only after the new one has been read completely, and keeps the old file otherwise. Afterwards run `scripts/check.py`, and restart the application.

## What needs an update

```bash
uv run --locked --no-env-file python scripts/check_updates.py https://kyoshift.kmchan.jp
```

It compares the date of every packaged file with its publisher's page, reports copies without a date after 180 days, and reports timetables and the holiday list 30 days before they end. The workflow [Sources](../.github/workflows/sources.yml) runs it on Mondays and Thursdays; a failed run means that something is listed.

## Places

```bash
uv run --locked --no-env-file python scripts/update_places.py            # every source
uv run --locked --no-env-file python scripts/update_places.py kyoto-pref-sights
```

One file per source in `src/kyoshift/data/places/`, with its license, dates and the SHA-256 of the original. A source that loses more than 30% of its records is refused unless `--allow-shrink` is given.

The city's toilets come from an XLSX that is downloaded by hand from the [official page](https://data.city.kyoto.lg.jp/dataset/00307/):

```bash
uv run --locked --no-env-file python scripts/import_kyoto_toilets.py .run/source-audit/toilets.xlsx src/kyoshift/data/kyoto-toilets.json --updated-on 2026-09-04
```

Give `--retrieved-at` with a time zone when the time of the download is known. Otherwise it stays `null`.

## Holidays and seasons

```bash
uv run --locked --no-env-file python scripts/update_calendar.py
```

The Cabinet Office adds the next year's holidays each February, and the season records grow during the year.

## Bicycles and weather

```bash
uv run --locked --no-env-file python scripts/update_live.py --every 300
```

Written to `.run/live/`. Counts older than 15 minutes and forecasts older than 24 hours are not served. The public site has [its own timer](hosting/install.md).

## Timetables

The GTFS files of the [Public Transportation Open Data Center](https://www.odpt.org/) may not be redistributed, so they are not in the repository. Set the center's token as `ODPT_AccessToken` in `.env`; the token for challenge-only data does not work here. Name the publication date shown in the catalog:

```bash
uv run --locked --no-env-file python scripts/update_gtfs.py --feed kyoto-city-bus --date 20261217
uv run --locked --no-env-file python scripts/update_gtfs.py --feed kyoto-city-subway --date 20260703
uv run --locked --no-env-file python scripts/accept.py
```

Files are kept in `.run/gtfs/`. The subway data may be used until 2027-03-12. The API stops using it the next day; then stop the API and delete `.run/gtfs/kyoto-city-subway` and its folders in `.run/gtfs/.versions/`. A public installation must show the notices in `sources` to its users.
