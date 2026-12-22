# Journey Planning

Status: accepted by the user on 2026-12-22; implemented in M2. Depends on [transit data](transit-data.md).

## Contract

`POST /v1/journeys`

```json
{
    "origin": {"stop_group_id": "kyoto-city-bus:..."},
    "visits": [
        {"place": {"stop_group_id": "kyoto-city-bus:..."}, "label": "荷物預かり", "minutes": 30}
    ],
    "destination": {"stop_group_id": "kyoto-city-bus:..."},
    "time": {"depart_after": "2026-12-23T10:00:00+09:00"},
    "pace": "normal",
    "limit": 3
}
```

- A place is exactly one of `stop_group_id`, `facility_id`, or `lat`/`lon`. A visit may have a `label` of up to 50 characters, returned unchanged and never stored or logged.
- `visits` holds 0–3 entries in the order given, each 1–240 minutes. KyoShift does not reorder them.
- `time` is exactly one of `depart_after` or `arrive_by`, with a UTC offset.
- `limit` is 1–5. `pace` is `normal` (4 km/h) or `slow` (3 km/h), for people moving with luggage.

Each option contains the departure and arrival time, total minutes, ride count, and an ordered list of legs:

- `ride`: feed, route name, headsign, platforms, scheduled times.
- `walk`: straight-line distance, estimated minutes, `basis: "straight_line_estimate"`.
- `wait`, and `visit` with the label and minutes supplied by the user.

The response also carries source notices, feed versions, `timing_basis: "timetable"`, and warnings. An empty `options` list means valid data was searched and nothing was found within the limits below.

J1's comparison is two calls, with and without the visit, using the first option of each. For `depart_after` the cost is the difference in arrival times; for `arrive_by` it is the difference in departure times. If either call has no option, no cost is shown.

## Timing rules

- The window is 24 hours: from `depart_after` forward, or from `arrive_by` back. The whole journey, including any wait before departure, must fit inside it.
- When the first ride belongs to a later service day than the first service day still running at `depart_after`, the option carries warning `next_service_day`, so the UI can say that tonight's service has ended.
- A service departing exactly when the traveller is ready can be boarded.
- **Changing services** needs 2 minutes within the same `stop_id` or the same subway `parent_station`. Any other pair needs the walking time plus 2 minutes, even inside one stop group. A longer `min_transfer_time` in `transfers.txt` wins, and transfer type 3 forbids the change.
- The first boarding of the journey needs no extra time. After a visit, the traveller boards from the stop reached once the visit's minutes have passed; when that is shorter than the change time between the two platforms, the change time applies instead. Transfer type 3 does not apply across a visit.
- In other words, two consecutive rides are always at least one change time apart, even with visits or walked segments between them.
- Walking minutes are straight-line distance × 1.3 ÷ pace, rounded up to a whole minute. This is **a deliberate change** from the current rule of never estimating walking time: without it no errand can be timed. The value is always labelled an estimate, and it cannot see rivers, stairs, crossings or station interiors.
- Walking is limited to 1,000 m to or from a place and 400 m between services. A segment may be walked entirely when its ends are within 1,000 m.
- Each segment between places uses at most 3 rides. Ride and walking limits start again after a visit.

## Choosing options

Each option has four values: departure, arrival, rides, and total walking distance. Each walk counts as whole metres, rounded up.

- `depart_after` orders options by earliest arrival, then latest departure, fewest rides, least walking.
- `arrive_by` orders them by latest departure, then earliest arrival, fewest rides, least walking.
- An option is dropped when another is at least as good in all four values and better in one. An option with less walking therefore survives next to a slightly faster one.
- One option is kept per identical set of values, chosen by the smallest sequence of trip and stop IDs. The first `limit` options in order are returned, so the same request against the same data gives the same answer.
- Departure is as late as the whole chain allows, not only the first segment: if a 10:05 and a 10:20 bus both make the same onward service after the visit, the answer is 10:20.
- A journey with no rides appears once: leaving at `depart_after`, or arriving at `arrive_by`.

## Errors

Invalid shape, coordinates, times without an offset, or both time fields: 422. Unknown stop group or facility: 404 `place_not_found`. A facility without published coordinates: 422 `place_without_coordinates`. Both name the `place` as `origin`, `visits.0` and so on, or `destination`. A search that would take too much work gets 422 `search_too_large` instead of an incomplete list. The limit counts work, not time: up to about four seconds of CPU on the development server. It is rare, mostly with two or more visits on journeys that run overnight, and a smaller `limit` may succeed. At most two searches run at once and eight wait; a request beyond those, or one that waits over 5 seconds, gets 503 `busy`. Data errors follow [transit data](transit-data.md). Errors contain no file paths, tokens or stack traces.

## Structure

The search takes a prepared timetable plus a request and returns options. It knows nothing about HTTP, files or KyoShift settings. A round-based search over trips grouped by stop pattern met the speed target in a trial; trips that overtake each other within a pattern must be split into separate patterns.

## Acceptance

- **Correctness:** on at least 500 generated small networks, the ordered option values equal those of a separate, deliberately simple reference search. Legs are checked against the rules rather than compared, since different legs can have equal values. Generated cases include overtaking, midnight, exceptions, forbidden transfers and exact-minute connections.
- **Named cases:** hand-written tests for each timing rule and tie-break, both sides of every boundary, late-night and first/last-date windows, and J1–J3.
- **Real data:** for 200 sampled requests, every ride exists in the raw files on that date with those times, every connection obeys the rules, and the first option's arrival (or departure, for `arrive_by`) equals the reference search. Later options are compared with a reference on generated networks only.
- **Speed:** 95% of those requests finish within 500 ms, and none exceeds 2 seconds, in one process on the development server.
