# Product and MVP

Status: accepted by the user on 2026-12-22; not yet implemented. Checked against sources on 2026-12-22.

Direction since 2026-12-23: the product is broader than route planning. The foundation is the [open data hub](open-data.md); the journeys below are one part of it.

## Intent

A visitor arriving in Kyoto with a suitcase rarely asks "how do I get to Kiyomizu?" They ask "if I drop my bags first, when do I actually get there?" Route planners answer only the first question. KyoShift plans the trip **including the errands on the way**: the detour, the time spent there, and the next service that can really be caught afterwards.

KyoShift is the user's own application, entered in the Public Transportation Open Data Challenge 2026 (submission deadline 2027-01-11 23:59 JST). The API is the foundation for that application. Offering the API to other people is a much later stage and is not an MVP goal.

## Representative journeys

| ID | Journey | Needs |
| --- | --- | --- |
| J1 | Arrive at Kyoto Station, leave bags at a place I name, then go to a destination. Show what the drop-off costs compared with going directly. | Transit data, user-entered place and minutes |
| J2 | Stop at a public toilet on the way, then continue. | Transit data, toilet snapshot |
| J3 | Be somewhere by a given time, errands included. When must I leave? | Transit data |
| J4 | Compare visit times using the crowd forecast. | Deferred: forecast CSV terms and contents |
| J5 | Choose a storage counter or locker from a list. | Deferred: provider permission |

## MVP scope

- Kyoto City Bus and Kyoto City Subway, timetable-based.
- J1, J2 and J3 through one journey API and a mobile-first Japanese Web UI that shows each option as a timeline.
- For luggage, the user picks the nearest stop or station, may name the place, and enters the total minutes away from that stop, **including the walk to the counter and back**. This needs no map or address search.
- For toilets, the user chooses one from a nearby list that shows the published opening text. KyoShift does not pick one or judge whether it is open.
- The UI links to official guidance once link permission is confirmed, and never lists, ranks, or implies the availability of storage.
- Required notices, contact address, data retrieval time and timetable validity are visible in the UI.

Order of additions if time remains: English UI, Kyoto Bus, map view, J4. J4 and J5 enter only through a spec update after a provider answers.

## Contest conditions

From the [entry page](https://challenge2026.odpt.org/ja/entry.html) and [outline](https://challenge2026.odpt.org/ja/outline.html), read 2026-12-22:

- A web entry must be **publicly usable by anyone, free of charge**, for the contest period, which ends 2027-03-12. Submission is by publishing the site and registering it through the developer site before the deadline. A local demo is not enough.
- It must use the center's public transport data and show a contact address for the app.
- Provided data must not be passed to third parties, so the public site exposes the application, not a data API: requests from other origins are refused, rate limits apply, and API documentation pages are off in production.
- Judging weighs social impact, impact of open-data use, technical completeness, and UI/UX. The UI therefore gets at least a third of the remaining time.
- Data from Project LINKS, PLATEAU or the pedestrian navigation project is strongly recommended but not required. It is not in the MVP; whether usable Kyoto data exists has not been checked.

## Not in the MVP

Realtime positions or delays, fares, vehicle crowding, locker occupancy, open-now decisions, accounts, stored personal data, public API access, native mobile apps, and MCP.

It is a failure, even if everything runs, when the product shows a service that does not operate that day, presents an estimate as a fact, or reports "no service" when the data is merely missing.

## Milestones

Each milestone is usable and verified on its own; a later one never starts by breaking an earlier one.

| Milestone | Result | Spec |
| --- | --- | --- |
| M0 | Harness: checks, reference search, repair rules | [Harness](harness.md) |
| M1 | Feed import, validation, local stop search | [Transit data](transit-data.md) |
| M2 | Journey search and API for J1–J3 | [Journey planning](journey-planning.md) |
| M3 | Web UI for J1–J3 | A UI spec, approved before M3 starts |
| M4 | Public hosting, demo, submission material, final data refresh | A hosting spec, approved before deployment |

Feature freeze is 2027-01-08. After it, only fixes and submission work. If M3 is at risk, drop J2 from the UI first, then J3; J1 is the entry.

## User decisions still ahead

- By 2026-12-29: whether to enter with buses only if subway data is still unavailable. Until then both feeds are required.
- Where the public entry is hosted, by 2026-12-29, and approval of the deployment itself. Aim for a first public version by 2027-01-06.
- Visual direction and the UI spec. Prepared during M1 so that M3 does not wait for approval.
- Contact address shown to users, before anything is public.
- Contest submission itself.
