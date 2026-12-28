"""Records are tied only when name and position leave no doubt."""

from collections import Counter

import pytest

from kyoshift.adapters.kyoto_toilets import load_snapshot
from kyoshift.adapters.place_files import NEVER_LINKED, load_places
from kyoshift.adapters.place_sources import toilets
from kyoshift.domain.links import Links, names
from kyoshift.domain.models import Coordinates
from kyoshift.domain.places import Category, Place

METRE = 1 / 111_195


def place(key: str, category: Category, name: str | None, metres: float = 0) -> Place:
    """The part of the key before the dash names the source."""
    return Place(
        id=key,
        source_id=key.partition("-")[0],
        category=category,
        name=name,
        coordinates=Coordinates(latitude=35 + metres * METRE, longitude=135),
    )


TEMPLE = place("a-1", "sight", "教王護国寺（東寺）")


def tied(*others: Place, to: Place = TEMPLE) -> list[tuple[str, str]]:
    links = Links([TEMPLE, *others], ["closed"])
    return [(relation, one.id) for relation, _, one in links.of(to)]


def test_names() -> None:
    assert names("教王護国寺（東寺）") == {"教王護国寺(東寺)", "教王護国寺", "東寺"}
    assert names("塔（北）") == {"塔(北)"}
    assert "二条城" in names("元離宮二条城")


def test_the_same_place() -> None:
    assert tied(place("b-1", "historic_place", "東 寺", 299)) == [
        ("same_place", "b-1"),
    ]
    assert tied(place("b-1", "historic_place", "東寺", 301)) == []
    assert tied(place("a-2", "historic_place", "東寺")) == []
    assert tied(place("b-1", "monument", "東寺")) == []
    assert tied(place("closed-1", "historic_place", "東寺")) == []


def test_a_chain_of_records_stays_narrow() -> None:
    near = place("b-1", "historic_place", "東寺", 290)
    assert len(tied(near, place("c-1", "culture", "東寺", 490))) == 2
    assert tied(near, place("c-1", "culture", "東寺", 510)) == []


def test_two_records_of_one_list_tie_nothing() -> None:
    first = place("b-1", "historic_place", "東寺")
    twin = place("b-2", "historic_place", "東寺", 50)
    part = place("c-1", "heritage", "東寺五重塔")
    assert tied(first, twin, part) == []
    assert tied(first, twin, part, to=part) == []


def test_parts_begin_with_the_name() -> None:
    tower = place("b-1", "heritage", "教王護国寺五重塔", 499)
    assert tied(tower) == [("part", "b-1")]
    assert tied(tower, to=tower) == [("belongs_to", "a-1")]
    assert tied(place("b-1", "heritage", "教王護国寺五重塔", 501)) == []
    assert tied(place("b-1", "art_treasure", "東寺文書")) == [("part", "b-1")]
    assert tied(place("b-1", "heritage", "旧東寺文書")) == []


def test_the_longest_name_wins() -> None:
    hall = place("b-1", "historic_place", "東寺観智院", 100)
    part = place("c-1", "heritage", "東寺観智院客殿")
    assert tied(hall, part, to=part) == [("belongs_to", "b-1")]
    assert tied(hall, part) == []


def test_facilities_need_the_exact_name() -> None:
    assert tied(place("b-1", "aed", "東寺", 300)) == [("facility", "b-1")]
    assert tied(place("b-1", "aed", "東寺", 302)) == []
    assert tied(place("b-1", "aed", "東寺幼稚園")) == []
    assert tied(place("b-1", "bench", "東寺")) == []


def test_a_property_that_is_the_place_itself_is_not_a_part() -> None:
    whole = place("b-1", "heritage", "東寺観智院", 100)
    same = place("c-1", "culture", "東寺観智院", 100)
    assert tied(whole, same) == []
    assert tied(whole, same, to=whole) == [("same_place", "c-1")]
    # Alone it is a part, and a facility with its name is not tied to a part.
    aed = place("d-1", "aed", "東寺観智院", 100)
    assert tied(whole, aed) == [("part", "b-1")]
    assert tied(whole, aed, to=aed) == []


def test_order_is_by_relation_then_distance() -> None:
    found = tied(
        place("b-9", "aed", "東寺"),
        place("b-3", "heritage", "東寺講堂", 40),
        place("b-2", "heritage", "東寺金堂", 60),
        place("c-1", "historic_place", "東寺", 90),
    )
    assert [key for _, key in found] == ["c-1", "b-3", "b-2", "b-9"]


@pytest.fixture(scope="module")
def packaged() -> list[Place]:
    snapshots = [toilets(load_snapshot()), *load_places()]
    return [place for snapshot in snapshots for place in snapshot.places]


def test_packaged_places(packaged: list[Place]) -> None:
    links = Links(packaged, NEVER_LINKED)
    by_id = {place.id: place for place in packaged}
    for number, least in (("3469", 16), ("3459", 25), ("3461", 10)):
        found = links.of(by_id[f"kyoto-pref-sights:000000{number}"])
        relations = Counter(relation for relation, _, _ in found)
        assert relations["same_place"] and relations["part"] >= least
    assert links.of(by_id["kyoto-pref-sights:0000003714"]) == []  # A district.
    for place in packaged:
        found = links.of(place)
        if place.source_id in NEVER_LINKED:
            assert not found
        kinds = [
            (one.source_id, one.category)
            for relation, _, one in found
            if relation == "same_place"
        ]
        assert len(kinds) == len(set(kinds))
        assert not {one.source_id for *_, one in found} & set(NEVER_LINKED)
        for relation, _, one in found:
            back = {(kind, other.id) for kind, _, other in links.of(one)}
            expected = {
                "same_place": {"same_place"},
                "belongs_to": {"part", "facility"},
            }.get(relation, {"belongs_to"})
            assert any((kind, place.id) in back for kind in expected)
