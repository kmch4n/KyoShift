# Project State and Remaining Work

> **Superseded for transit:** KyoShift no longer uses KCB API. It reads the official feeds itself; see [transit data](../specs/transit-data.md) and the [plan](../plans/mvp.md). KCB statements below are history, and the KCB service must still be left unchanged.

Snapshot: 2026-12-22, implementation `a0e9cd5`. Verify Git/CI before relying on this state. No open PRs or unfinished tracked changes remained at handoff; completed local/remote branches were removed, leaving `main`.

## Goal and submission constraints

KyoShift combines Kyoto transport and other data into a reusable mobility API, then a usable application. Follow the [accepted direction](../specs/api-foundation.md); API-first does not mean the API phase is finished.

- Submission deadline: **2027-01-11 23:59 JST**, checked 2026-12-22 against the [official outline](https://challenge2026.odpt.org/ja/outline.html).
- The outline requires use of public-transport data from ODPT/GTFS Data Repository. A toilets-only application is insufficient.
- The [FAQ](https://challenge2026.odpt.org/ja/faq.html) confirms the free-public-access condition can be met through ordinary internet access within Japan, and says submitted descriptions cannot be edited. Public demo, hosting, costs, final submission materials, and submission itself are not yet arranged. Recheck current conditions/developer portal before submission; deployment/submission still need explicit authorization.

## Implemented and verified

| Area | Canonical location / status |
| --- | --- |
| Setup and checks | [README](../../README.md), [pyproject](../../pyproject.toml), [check runner](../../scripts/check.py); Python 3.14.4, uv 0.9.26, locked dependencies. Ruff, strict mypy with Pydantic plugin, pytest. |
| HTTP construction | [Application factory](../../src/kyoshift/api/app.py), [routes](../../src/kyoshift/api/routes.py). No upstream requests or source downloads at startup. |
| Data/domain | [Models](../../src/kyoshift/domain/models.py), facility search (since replaced by the [place search](../../src/kyoshift/domain/places.py)); source provenance, tri-state equipment, explicit unknown availability. |
| Public facilities | 136 real Kyoto City toilet records, CC BY 4.0, source updated 2026-09-04. Importer and licensed snapshot are packaged with the application. |
| Endpoints | `/health`, `/v1/sources`, `/v1/facilities` (removed on 2026-12-28), `/v1/stops`, `/docs`, `/openapi.json`. Detailed parameters/errors: [data API contract](../specs/data-api.md). |
| Transit | KCB stop-name adapter only. Dedicated upstream key required; missing key returns 503. Mock tests passed; protected live stop search has not been exercised. |
| Verification evidence | 60 tests passed; clean checkout without `.env`/`.run` passed; wheel included all records; loopback smoke passed. Code/data audits independently completed; timestamp and boolean-coordinate findings fixed/reviewed. [PR CI](https://github.com/kmch4n/KyoShift/actions/runs/51007808089) and [merged-main CI](https://github.com/kmch4n/KyoShift/actions/runs/51007992874) succeeded. |

The smoke-test server was stopped. No KyoShift production service was deployed. A future process must not be assumed to be running from these historical checks.

Public HTTP routes currently have no client authentication or rate limiting. The KCB key authenticates KyoShift to its upstream; it is not authentication for KyoShift users. Public exposure needs a separate access/cost decision and deployment authorization.

## External access gaps

- **KCB:** request configuration of a dedicated KyoShift upstream key; do not read/copy sibling production credentials. Use `.env.example` names, preserve any existing `.env`, and keep credentials out of Git/logs. The existing unprefixed ODPT development token is not a KCB key and is not consumed by current code; its value has not been exported.
- **Luggage:** official directory/map references exist, but third-party API/export access and reuse rights are unverified. No locker/counter directory, price, size, hours, or occupancy feed was copied. Next acquisition questions: permitted API/export, field coverage, redistribution, update timestamps, and access conditions. Do not reverse-engineer the embedded map as a shortcut.
- **Crowd forecasts:** the linked CSV application asks for personal information and intended use. It was read but never submitted. Obtain user authorization/information before submission, then verify supplied terms/schema. No forecast data or inferred scores are present.
- Source links, license evidence, exact checked limitations, and application link: [source assessment](../specs/data-sources.md). Complete independently available work while access is pending.

## Not implemented / not decided

- KCB nearby stops, timetable, direct/transfer journey, or trip-position adapters; date-aware journey contracts; walking routes/times; facility-stop planning; public-client authentication/rate limits; persistence, refresh scheduling, public deployment, Web/mobile UI, and MCP.
- Automated Claude task queue, hooks, retry/resume supervisor, systemd/timer execution, and notifications. The check script and CI are verification, not an autonomous-development controller. A host running 24/7 does not make development continue after a session ends.
- No SDD framework has been selected or installed. Small specs under `docs/specs/` are the current workflow.

## Suggested next work, not newly approved scope

1. Resolve/source-plan luggage and forecast access in parallel with extending transit contracts; preserve unresolved fields instead of inventing data.
2. Define and test the next reusable KCB capability, preferably nearby-stop and date-aware journey/timetable support. Inspect the actual KCB implementation first; its timetable interface differs from its date-aware route-search interface. Do not assume all endpoints honor an explicit date.
3. Establish a small Claude-only unattended workflow if required: durable task state, deterministic validation, bounded repair, usage-limit waiting, and restart testing. Do not promise default automatic recovery or add model API billing.
4. Implement verified source combinations before the Web UI, then allocate time for the public experience and contest materials. Do not exhaust the schedule building an orchestration framework.
