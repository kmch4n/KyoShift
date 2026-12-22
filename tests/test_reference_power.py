"""Break one rule of the judge at a time; generated networks must notice.

A generator that cannot tell a broken judge from a correct one cannot tell a
broken product search from a correct one either.
"""

import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest
from reference import search
from reference.generate import generate
from reference.search import Values, solve

SEEDS = 2_000  # Compare the product search on the same networks.
ENOUGH = 5
SOURCE = Path(search.__file__).read_text(encoding="utf-8")
FAULTS = {
    "change of 1 minute": ("CHANGE = 120", "CHANGE = 60"),
    "change of 3 minutes": ("CHANGE = 120", "CHANGE = 180"),
    "change walk up to 1,000 m": ("CHANGE_WALK_M = 400", "CHANGE_WALK_M = 1000"),
    "2 rides": ("MAX_RIDES = 3", "MAX_RIDES = 2"),
    "4 rides": ("MAX_RIDES = 3", "MAX_RIDES = 4"),
    "place walk up to 1,200 m": ("PLACE_WALK_M = 1_000", "PLACE_WALK_M = 1_200"),
    "exact change refused": (
        "if departs < arrives + self.change",
        "if departs <= arrives + self.change",
    ),
    "exact boarding refused": (
        "if departs < max(ready.clock, floor)",
        "if departs <= max(ready.clock, floor)",
    ),
    "change ignores walking": ("max(walk + CHANGE,", "max(CHANGE,"),
    "visit ignores change time": ("max(ready.clock, floor)", "ready.clock"),
    "visit change ignores walking": (
        "ready.alighted.time + self.change_seconds(\n"
        "                    ready.alighted.stop, stop\n                )",
        "ready.alighted.time + CHANGE",
    ),
    "type 3 applies across a visit": (
        "if departs < max(ready.clock, floor):",
        "if departs < max(ready.clock, floor) or (\n"
        "                    (ready.alighted.stop, stop) in self.network.forbidden\n"
        "                ):",
    ),
    "alighting forgotten after a walked segment": (
        "self.arrive(at + 1, self.walked(state, distance))",
        "last = state.alighted and Alighted(state.alighted.stop, 0)\n"
        "            _, _, *rest = self._rest(state)\n"
        "            state = State(state.clock, state.departure, last, *rest)\n"
        "            self.arrive(at + 1, self.walked(state, distance))",
    ),
    "type 3 ignored": ("if (a, b) in self.network.forbidden", "if False"),
    "type 3 reversed": ("if (a, b) in self", "if (b, a) in self"),
    "feed minimum ignored": ("min_change.get((a, b), 0)", "min_change.get((), 0)"),
    "feed minimum reversed": ("get((a, b), 0)", "get((b, a), 0)"),
    "station ignored": (
        "self.points = {",
        "self.stops = {k: Stop(k, s.lat, s.lon) for k, s in self.stops.items()}\n"
        "        self.points = {",
    ),
    "leaves before the window": ("if leaves < self.start", "if leaves < 0"),
    "rides left out of dominance": ("and a.rides <= b.rides", ""),
    "walking left out of dominance": ("and a.walking_m <= b.walking_m", ""),
    "earliest departure first": (
        "v.arrival, -v.departure, v.rides",
        "v.arrival, v.departure, v.rides",
    ),
    "walking before rides": (
        "v.arrival, -v.departure, v.rides, v.walking_m",
        "v.arrival, -v.departure, v.walking_m, v.rides",
    ),
    "next service day ignored": ("for day in trip.days", "for day in trip.days & {1}"),
    "boarding ban ignored": ("if call.board and", "if"),
    "alighting ban ignored": ("not call.alight or", ""),
}


@pytest.fixture(scope="module")
def answers() -> list[list[Values]]:
    return [solve(*generate(seed)) for seed in range(SEEDS)]


@pytest.fixture
def broken(request: pytest.FixtureRequest) -> Iterator[ModuleType]:
    old, new = FAULTS[request.param]
    assert SOURCE.count(old) == 1
    module = ModuleType("broken_search")
    sys.modules["broken_search"] = module  # Dataclasses look their module up.
    exec(SOURCE.replace(old, new), module.__dict__)
    yield module
    del sys.modules["broken_search"]


@pytest.mark.parametrize("broken", FAULTS, indirect=True)
def test_broken_rule_changes_answers(
    broken: ModuleType, answers: list[list[Values]]
) -> None:
    changed = 0
    for seed, expected in enumerate(answers):
        changed += broken.solve(*generate(seed)) != expected
        if changed >= ENOUGH:
            return
    pytest.fail(f"only {changed} of {SEEDS} answers changed")


def test_generated_journeys_vary(answers: list[list[Values]]) -> None:
    visits = Counter(
        len(generate(seed)[1].visit_minutes)
        for seed, options in enumerate(answers)
        if any(option.rides for option in options)
    )
    assert all(visits[count] >= 10 for count in range(4)), visits


def test_generated_trips_overtake(answers: list[list[Values]]) -> None:
    count = 0
    for seed, options in enumerate(answers):
        trips = generate(seed)[0].trips
        count += bool(options) and any(
            a.days & b.days
            and [c.stop for c in a.calls] == [c.stop for c in b.calls]
            and a.calls[0].departure < b.calls[0].departure
            and a.calls[-1].arrival > b.calls[-1].arrival
            for a in trips
            for b in trips
        )
    assert count >= 50


def test_generated_trips_never_run_backwards() -> None:
    for seed in range(SEEDS):
        for trip in generate(seed)[0].trips:
            times = [t for call in trip.calls for t in (call.arrival, call.departure)]
            assert times == sorted(times), (seed, trip.id)
