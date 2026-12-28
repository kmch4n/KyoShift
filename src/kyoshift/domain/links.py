"""Records of the same place in different sources, tied by name and position."""

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import combinations
from typing import Literal

from kyoshift.domain.geo import straight_line_m
from kyoshift.domain.places import Category, Place, folded

Relation = Literal["same_place", "part", "facility", "belongs_to"]

SAME_M = 300
WIDEST_M = 500  # A castle or a large temple has records at several of its gates.
PART_M = 500
PLACES: frozenset[Category] = frozenset(
    ("sight", "culture", "park", "historic_place", "heritage", "library", "shop")
)
PARTS: frozenset[Category] = frozenset(("heritage", "art_treasure"))
FACILITIES: frozenset[Category] = frozenset(
    ("toilet", "baby_care", "wifi", "shelter", "aed", "drinking_water")
)
# Checked by hand: the usual name of a place whose official one differs.
ALSO = {"元離宮二条城": "二条城"}
# Also by hand: districts, whose name many buildings of others begin with.
DISTRICTS = frozenset(("kyoto-pref-sights:0000003714",))  # 祇園


def names(text: str) -> set[str]:
    """`教王護国寺（東寺）` goes by three names."""
    whole = folded(text)
    found = {whole}
    if both := re.fullmatch(r"([^()]+)\(([^()]+)\)", whole):
        found |= {part for part in both.groups() if len(part) > 1}
    return found | {ALSO[name] for name in found if name in ALSO}


def apart(one: Place, other: Place) -> float:
    a, b = one.coordinates, other.coordinates
    assert a is not None and b is not None
    return straight_line_m(a.latitude, a.longitude, b.latitude, b.longitude)


@dataclass(eq=False)
class Group:
    members: list[Place]
    parts: list[Place] = field(default_factory=list)
    facilities: list[Place] = field(default_factory=list)

    @property
    def clear(self) -> bool:
        """One record per list, and all of them in one spot."""
        kinds = {(place.source_id, place.category) for place in self.members}
        return len(kinds) == len(self.members) and all(
            apart(a, b) <= WIDEST_M for a, b in combinations(self.members, 2)
        )


def _grouped(places: list[Place]) -> list[Group]:
    by_name: dict[str, list[Place]] = defaultdict(list)
    for place in places:
        for name in names(place.name or ""):
            by_name[name].append(place)
    group_of = {place.id: Group([place]) for place in places}
    for equal in by_name.values():
        for a, b in combinations(equal, 2):
            one, other = group_of[a.id], group_of[b.id]
            if one is other or a.source_id == b.source_id or apart(a, b) > SAME_M:
                continue
            one.members += other.members
            for place in other.members:
                group_of[place.id] = one
    return list(dict.fromkeys(group_of.values()))


class Links:
    """Immutable after loading."""

    def __init__(self, places: Iterable[Place], left_out: Iterable[str] = ()) -> None:
        """Sources whose license reaches what is joined to them are left out."""
        closed = set(left_out)
        usable = [
            place
            for place in places
            if place.name
            and place.coordinates
            and place.source_id not in closed
            and place.id not in DISTRICTS
        ]
        groups = _grouped([place for place in usable if place.category in PLACES])
        self._named: dict[str, list[Group]] = defaultdict(list)
        for group in groups:
            for name in set().union(*(names(one.name or "") for one in group.members)):
                self._named[name].append(group)
        self._group: dict[str, Group] = {}
        for group in groups:
            if len(group.members) > 1:
                for place in group.members:
                    self._group[place.id] = group
        # A cultural property is a part of a place, unless it is the place itself.
        for place in usable:
            if place.category in PARTS and place.id not in self._group:
                self._add_part(place, folded(place.name or ""))
        for group in groups:
            for place in group.members:
                self._group.setdefault(place.id, group)
        for place in usable:
            if place.category in FACILITIES:
                self._add_facility(place, folded(place.name or ""))

    def _near(self, place: Place, name: str, reach: float) -> list[Group]:
        return [
            group
            for group in self._named.get(name, [])
            if min(apart(place, member) for member in group.members) <= reach
        ]

    def _add_facility(self, place: Place, whole: str) -> None:
        found = [
            group
            for group in self._near(place, whole, SAME_M)
            if self._group[group.members[0].id] is group
        ]
        if len(found) == 1 and found[0].clear:
            found[0].facilities.append(place)
            self._group[place.id] = found[0]

    def _add_part(self, place: Place, whole: str) -> None:
        for length in range(len(whole) - 1, 1, -1):
            found = [
                group
                for group in self._near(place, whole[:length], PART_M)
                if any(one.category not in PARTS for one in group.members)
                and place not in group.members
            ]
            if found:  # Unclear at the longest name: a shorter one would be a guess.
                if len(found) == 1 and found[0].clear:
                    found[0].parts.append(place)
                    self._group[place.id] = found[0]
                return

    def of(self, place: Place) -> list[tuple[Relation, float, Place]]:
        """Everything tied to a place: the same one first, then nearest first."""
        group = self._group.get(place.id)
        if group is None or not group.clear:
            return []
        lists: list[tuple[Relation, list[Place]]]
        if place in group.members:
            lists = [
                ("same_place", [one for one in group.members if one != place]),
                ("part", group.parts),
                ("facility", group.facilities),
            ]
        else:
            lists = [("belongs_to", group.members)]
        return [
            (relation, distance, one)
            for relation, places in lists
            for distance, _, one in sorted(
                (apart(place, one), one.id, one) for one in places
            )
        ]
