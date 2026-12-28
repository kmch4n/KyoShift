# Connected Data Plan

**Goal:** Build [connected data](../specs/connected-data.md) in two pull requests, each audited, then ask the user before publishing.

**Constraints:** values are copied or left out, never guessed; one gate, `scripts/check.py`; no network in tests or in the running API; licenses stay separate.

## Structure

| Path | Responsibility |
| --- | --- |
| `domain/links.py` | Groups of records of the same place |
| `domain/hours.py` | Read published times; say open, closed or unknown for a moment |
| `domain/way.py` | Distance from a line and along it |
| `domain/seasons.py`, `adapters/calendar_files.py` | Signs of the seasons, holidays, and their packaged files |
| `api/along.py`, `api/seasons.py`, `api/docs.py` | The new endpoints and the description page |
| `scripts/update_calendar.py`, `scripts/check_updates.py` | Import both lists; compare every source with its publisher |

## Tasks

- [x] **1.1 Opening times.** Reader, judgement, holidays, `schedule`, `open_at`.
- [x] **1.2 Links.** Groups, `related` on one place.
- [x] **1.3 Along a way.**
- [x] **1.4 Seasons and cherry trees.**
- [x] **2.1 One toilet search.** API, journeys, web page, specs.
- [x] **2.2 Description page with a key.**
- [x] **2.3 Watching the sources.**
- [x] **2.4 README** built around the API; import procedures move to `docs/data-updates.md`.
- [ ] **Publish**, after the user's approval: put a key in `/srv/kyoshift/site.env`, follow [the procedure](../hosting/install.md).

## Inputs likely to surprise us

- A closing time after midnight: 00:30 belongs to the day before (1.1).
- A weekly holiday on a national holiday, and the day after it (1.1).
- Two temples with one name in one city (1.2).
- A line that crosses itself or has two equal points (1.3).
- A sign whose latest day is in January (1.4).
