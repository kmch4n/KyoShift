"""Load the packaged snapshots."""

from functools import cache
from importlib.resources import files

from kyoshift.adapters.history_sources import HEIAN_BLOCKS, HISTORY_SOURCES
from kyoshift.adapters.place_sources import SOURCES
from kyoshift.domain.heian import BlockSnapshot
from kyoshift.domain.places import PlaceSnapshot

PLACE_SOURCES = (*SOURCES, *HISTORY_SOURCES)
FOLDER = files("kyoshift").joinpath("data/places")


@cache
def load_places() -> tuple[PlaceSnapshot, ...]:
    return tuple(
        PlaceSnapshot.model_validate_json(
            FOLDER.joinpath(f"{one.id}.json").read_bytes()
        )
        for one in PLACE_SOURCES
    )


@cache
def load_blocks() -> BlockSnapshot:
    return BlockSnapshot.model_validate_json(
        FOLDER.joinpath(f"{HEIAN_BLOCKS.id}.json").read_bytes()
    )
