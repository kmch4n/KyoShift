"""Straight-line distances and the coordinates they are measured between."""

import math

import pytest
from pydantic import ValidationError

from kyoshift.domain.geo import straight_line_m
from kyoshift.domain.models import Coordinates


def test_distance_handles_antipodes_and_longitude_wrap() -> None:
    assert straight_line_m(0, 0, 0, 0) == 0
    assert straight_line_m(0, 0, 0, 180) == pytest.approx(math.pi * 6_371_000)
    assert straight_line_m(0, 179.999, 0, -179.999) == pytest.approx(222.3899, abs=0.01)


@pytest.mark.parametrize("latitude,longitude", [(91, 0), (0, 181), (math.nan, 0)])
def test_coordinates_reject_invalid_values(latitude: float, longitude: float) -> None:
    with pytest.raises(ValidationError):
        Coordinates(latitude=latitude, longitude=longitude)
