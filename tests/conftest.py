"""Synthetic source data for isolated contract and search tests."""

from datetime import UTC, datetime

import pytest

from kyoshift.adapters.kyoto_toilets import SOURCE
from kyoshift.domain.models import (
    Coordinates,
    Equipment,
    Facility,
    FacilitySnapshot,
)


@pytest.fixture
def snapshot() -> FacilitySnapshot:
    return FacilitySnapshot(
        source=SOURCE.model_copy(
            update={"retrieved_at": datetime(2026, 12, 22, tzinfo=UTC)}
        ),
        original_sha256="0" * 64,
        facilities=[
            Facility(
                id="fixture:B",
                source_record_id="B",
                name="近くのトイレ",
                address="京都市内",
                coordinates=Coordinates(latitude=35.001, longitude=135),
                equipment=Equipment(wheelchair=True, ostomate=False),
                opening_hours_text="午前9時から午後5時まで",
            ),
            Facility(
                id="fixture:A",
                source_record_id="A",
                name="基準点トイレ",
                coordinates=Coordinates(latitude=35, longitude=135),
                equipment=Equipment(wheelchair=False, baby_support=True),
            ),
            Facility(
                id="fixture:C",
                source_record_id="C",
                name="座標不明トイレ",
                equipment=Equipment(),
            ),
        ],
    )
