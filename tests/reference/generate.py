"""Seeded small networks that favour close timings and boundary cases."""

import random

from reference.planted import METRE, MINUTE, planted, stop_at
from reference.search import DAY, Call, Network, Place, Request, Stop, Trip


def place(*stops: Stop) -> Place:
    return frozenset((stop.lat, stop.lon) for stop in stops)


def generate(seed: int) -> tuple[Network, Request]:
    """Mostly planted journeys; every fourth network is plain random trips."""
    rng = random.Random(seed)
    return planted(rng) if seed % 4 else _scattered(rng)


def generate_lines(seed: int) -> tuple[Network, Request]:
    """Lines of several stops, each served by a few trips at varying speeds."""
    rng = random.Random(seed)
    stops = [
        stop_at(f"{cluster}{index}", cluster * 5000 + index * 200)
        for cluster in range(5)
        for index in range(rng.randint(1, 2))
    ]
    trips = []
    for line in range(rng.randint(2, 3)):
        route = rng.sample(stops, rng.randint(3, min(5, len(stops))))
        blocked = rng.choice((None, None, *range(len(route))))
        start = 480 + rng.randint(0, 10)
        for number in range(rng.randint(2, 4)):
            clock, calls = start, []
            for n, stop in enumerate(route):
                free = n != blocked
                time = clock * MINUTE + rng.choice((0, 0, 1))
                calls.append(Call(stop.id, time, time, free, free))
                clock += rng.randint(2, 6)
            trips.append(Trip(f"l{line}t{number}", frozenset({1}), tuple(calls)))
            start += rng.randint(1, 8)
    count = rng.choice((2, 2, 3))
    late = rng.random() < 0.5
    return Network(tuple(stops), tuple(trips)), Request(
        tuple(place(stop) for stop in rng.sample(stops, count)),
        tuple(rng.choice((1, 5)) for _ in range(count - 2)),
        "arrive_by" if late else "depart_after",
        (480 + (rng.randint(20, 60) if late else rng.randint(0, 5))) * MINUTE + DAY,
        "normal",
        rng.randint(1, 5),
    )


def generate_shuttles(seed: int) -> tuple[Network, Request]:
    """Stops from which one may walk to the destination or ride on to it."""
    rng = random.Random(seed)
    origin, end = stop_at("o", -9000), stop_at("d", 0)
    stops = [origin, end]
    trips: list[Trip] = []

    def run(*calls: tuple[Stop, int]) -> None:
        trips.append(
            Trip(
                f"t{len(trips)}",
                frozenset({1}),
                tuple(Call(stop.id, at * MINUTE, at * MINUTE) for stop, at in calls),
            )
        )

    for n in range(rng.randint(2, 4)):
        near = stop_at(f"n{n}", rng.choice((-1, 1)) * rng.randint(300, 990))
        stops.append(near)
        reached = 600 + rng.randint(5, 40)
        run((origin, 600), (near, reached))
        if rng.random() < 0.6:
            leaves = reached + rng.randint(2, 6)
            run((near, leaves), (end, leaves + rng.randint(1, 8)))
    if rng.random() < 0.7:
        run((origin, 600), (end, 600 + rng.randint(5, 45)))
    return Network(tuple(stops), tuple(trips)), Request(
        (place(origin), place(end)),
        (),
        "arrive_by",
        720 * MINUTE + DAY,
        "normal",
        rng.randint(1, 5),
    )


def _scattered(rng: random.Random) -> tuple[Network, Request]:
    # Clusters 5 km apart; stops inside one are within or just beyond a change.
    stops: list[Stop] = []
    for cluster in range(3):
        offset = 0
        for index in range(rng.randint(1, 2)):
            station = f"S{cluster}" if rng.random() < 0.3 else None
            stops.append(stop_at(f"{cluster}{index}", cluster * 5000 + offset, station))
            offset += rng.choice((30, 200, 399, 401, 700))

    base = rng.choice((8 * 60, 23 * 60 + 30, 0))
    trips = [_trip(rng, f"t{n}", stops, base) for n in range(rng.randint(3, 6))]
    first, second = trips[0].calls[:2]
    if second.arrival - first.departure >= 2 * MINUTE:
        trips.append(_overtaker(trips[0]))

    pairs = [(a.id, b.id) for a in stops for b in stops]
    network = Network(
        tuple(stops),
        tuple(trips),
        {pair: rng.choice((60, 240, 420)) for pair in rng.sample(pairs, 2)},
        frozenset(rng.sample(pairs, 2)),
    )
    count = 3 if rng.random() < 0.35 else 2
    chosen = [rng.choice(stops) for _ in range(count)]
    mode = rng.choice(("depart_after", "arrive_by"))
    shift = 0 if mode == "depart_after" else rng.randint(10, 60)
    return network, Request(
        tuple(_place(rng, stop, stops) for stop in chosen),
        tuple(rng.choice((1, 5, 15)) for _ in range(count - 2)),
        "depart_after" if mode == "depart_after" else "arrive_by",
        (base + shift + rng.randint(-3, 3)) * MINUTE + DAY,
        rng.choice(("normal", "slow")),
        rng.randint(1, 5),
    )


def _place(rng: random.Random, stop: Stop, stops: list[Stop]) -> Place:
    """A platform, its whole cluster, or a point a short walk away."""
    kind = rng.random()
    if kind < 0.5:
        return place(stop)
    if kind < 0.75:
        return place(*(s for s in stops if s.id[0] == stop.id[0]))
    away = rng.choice((50, 500, 999, 1001)) * METRE
    return frozenset({(stop.lat + away, stop.lon)})


def _trip(rng: random.Random, name: str, stops: list[Stop], base: int) -> Trip:
    clock = base + rng.randint(0, 25)
    calls = []
    for stop in rng.choices(stops, k=rng.randint(2, 4)):
        wait = rng.choice((0, 0, 1))
        calls.append(
            Call(
                stop.id,
                clock * MINUTE,
                (clock + wait) * MINUTE,
                rng.random() > 0.1,
                rng.random() > 0.1,
            )
        )
        clock += wait + rng.randint(1, 8)
    # Day 1 is the requested day; the others appear only through the window.
    days = frozenset(day for day in range(3) if rng.random() < 0.7)
    return Trip(name, days, tuple(calls))


def _overtaker(trip: Trip) -> Trip:
    """Same stops, leaves a minute later and arrives a minute earlier."""
    calls = tuple(
        Call(c.stop, c.arrival + shift, c.departure + shift, c.board, c.alight)
        for c, shift in zip(
            trip.calls,
            [MINUTE] + [-MINUTE] * (len(trip.calls) - 1),
            strict=True,
        )
    )
    return Trip(f"{trip.id}-fast", trip.days, calls)
