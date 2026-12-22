# MVP Implementation Plan

**Goal:** Build M0–M2 of the [product spec](../specs/product.md): the harness, local transit data, and journey search with its API. M3 and M4 get their own specs first.

**Method:** One session implements the tasks in order, one branch and PR each, following the cycle in the [harness spec](../specs/harness.md). Tests come first. The specs hold the behavior; this page holds only the decisions needed to split the work.

**Constraints:** Python 3.14, no new runtime dependency without a stated reason, no real feed data or secrets in Git, `check.py` within 60 seconds, development on a branch in the main checkout (the hook verifies that checkout).

## Structure

| Path | Responsibility |
| --- | --- |
| `scripts/stop_hook.py`, `.claude/settings.json` | Return gate failures to the session |
| `scripts/accept.py` | Real-data preconditions and checks |
| `tests/reference/` | Reference search and network generator, independent of `src/` |
| `src/kyoshift/adapters/gtfs.py` | Read and validate a feed archive |
| `src/kyoshift/domain/timetable.py` | Services per date, stops, groups; no file access |
| `src/kyoshift/domain/journeys.py` | Search over a prepared timetable |
| `src/kyoshift/transit.py` | Load configured feeds, hold their state |
| `scripts/update_gtfs.py` | Download, validate, replace |

## Tasks

- [x] **M0.1 Stop hook and acceptance preconditions.** Hook decisions for: passing, failing, documentation-only, already-passed content, parked task, third failure, broken hook environment. `accept.py` exits nonzero for missing, unreadable, expired feeds, and while no checks are registered.
- [x] **M0.2 Reference search.** `solve(network, request) -> list[Values]`, where `Values` is departure, arrival, rides, walking metres. Hand-calculated cases for every timing and ordering rule, plus a seeded generator. It enumerates every journey, so it suits small networks only; M2.3 adds a faster independent scan for real feeds and checks it against this one.
- [x] **M1.1 Feed reader.** `read_feed(path, feed_id) -> Feed`, raising `FeedError` with the file, row and reason. One test per validation rule, including archive limits.
- [x] **M1.2 Services and stops.** `active_services(feed, date)`, multi-day windows, stop groups with a 300 m cap on every pair.
- [x] **M1.3 Update command.** Atomic replacement and token redaction on success, HTTP error and timeout.
<<<<<<< HEAD
- [ ] **M1.4 Delivery.** Local `/v1/stops`, feed state in `/v1/sources`, error codes; then remove the KCB adapter and settings. Needs real feeds for acceptance.
- [ ] **M2.1 Search core.** Equal to the reference on the 2,000 generated networks that `tests/test_reference_power.py` shows can expose a broken rule.
=======
- [x] **M1.4 Delivery.** Local `/v1/stops`, feed state in `/v1/sources`, error codes; then remove the KCB adapter and settings. Needs real feeds for acceptance.
- [ ] **M2.1 Search core.** Equal to the reference on 500 generated networks.
>>>>>>> c8afa61 ([✨] Serve stops and stations from local feeds)
- [ ] **M2.2 Visits and `arrive_by`.** Departure as late as the whole chain allows.
- [ ] **M2.3 Journey API.** Contract, warnings, coverage errors, real-data and speed acceptance.

Both feeds are downloaded with the center's token, so real-data acceptance can run from M1.3 on.

## Inputs likely to surprise us

Each is pinned by a test in the task named.

- A feed file with a UTF-8 BOM, CRLF line endings or extra columns still loads (M1.1).
- One trip visiting the same stop twice, as loop routes do, boards and alights at the right visit (M2.1).
- Origin and destination in the same group, or overlapping groups, give a zero-minute journey, not an error (M2.1).
- A feed replaced on disk while the server runs changes nothing until restart (M1.4).
- Full-width and half-width characters or surrounding spaces in a stop query match the same stop (M1.4).
