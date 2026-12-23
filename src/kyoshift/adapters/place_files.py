"""Load the packaged place snapshots."""

from functools import cache
from importlib.resources import files

from kyoshift.adapters.place_sources import SOURCES
from kyoshift.domain.places import PlaceSnapshot


@cache
def load_places() -> tuple[PlaceSnapshot, ...]:
    folder = files("kyoshift").joinpath("data/places")
    return tuple(
        PlaceSnapshot.model_validate_json(
            folder.joinpath(f"{one.id}.json").read_bytes()
        )
        for one in SOURCES
    )
