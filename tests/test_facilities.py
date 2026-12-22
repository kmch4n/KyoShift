"""Verify filters and distance semantics independently of HTTP delivery."""

import math

import pytest
from pydantic import ValidationError

from kyoshift.domain.facilities import distance_m, search_facilities
from kyoshift.domain.models import Coordinates, FacilitySnapshot


def test_pagination_is_stable_and_total_precedes_pagination(
    snapshot: FacilitySnapshot,
) -> None:
    result = search_facilities(snapshot, limit=1, offset=1)
    assert result.total == 3
    assert [row.id for row in result.data] == ["fixture:B"]
    assert result.distance_kind is None
    assert result.data[0].distance_m is None
    assert search_facilities(snapshot, offset=100).data == []


def test_explicit_no_does_not_match_unknown(snapshot: FacilitySnapshot) -> None:
    result = search_facilities(snapshot, wheelchair=False)
    assert [row.id for row in result.data] == ["fixture:A"]
    assert [row.id for row in search_facilities(snapshot, wheelchair=True).data] == [
        "fixture:B"
    ]


def test_name_address_and_equipment_filters(snapshot: FacilitySnapshot) -> None:
    result = search_facilities(
        snapshot, query="京都市", wheelchair=True, ostomate=False
    )
    assert [row.id for row in result.data] == ["fixture:B"]
    assert search_facilities(snapshot, query="存在しない施設").total == 0
    assert search_facilities(snapshot, baby_support=True).total == 1


def test_radius_uses_unrounded_distance_and_excludes_unknown_coordinates(
    snapshot: FacilitySnapshot,
) -> None:
    origin = Coordinates(latitude=35, longitude=135)
    boundary = distance_m(origin, Coordinates(latitude=35.001, longitude=135))
    result = search_facilities(snapshot, origin=origin, radius_m=boundary)
    assert [row.id for row in result.data] == ["fixture:A", "fixture:B"]
    assert result.distance_kind == "straight_line"
    assert result.data[1].distance_m == pytest.approx(111.1949, abs=0.01)
    assert (
        search_facilities(snapshot, origin=origin, radius_m=boundary - 0.001).total == 1
    )


def test_distance_handles_antipodes_and_longitude_wrap() -> None:
    origin = Coordinates(latitude=0, longitude=0)
    assert distance_m(origin, origin) == 0
    assert distance_m(origin, Coordinates(latitude=0, longitude=180)) == pytest.approx(
        math.pi * 6_371_000
    )
    assert distance_m(
        Coordinates(latitude=0, longitude=179.999),
        Coordinates(latitude=0, longitude=-179.999),
    ) == pytest.approx(222.3899, abs=0.01)


@pytest.mark.parametrize("latitude,longitude", [(91, 0), (0, 181), (math.nan, 0)])
def test_coordinates_reject_invalid_values(latitude: float, longitude: float) -> None:
    with pytest.raises(ValidationError):
        Coordinates(latitude=latitude, longitude=longitude)
