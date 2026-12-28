"""Yearly signs of the seasons, as observed in Kyoto."""

from datetime import date, timedelta

from pydantic import Field

from kyoshift.domain.models import Name, Record, SourceMetadata

MONTH_DAY = r"^\d\d-\d\d$"


class SeasonRecord(Record):
    """The day belongs to the season of this year, even when it is in January."""

    year: int
    day: str = Field(pattern=MONTH_DAY)


class SeasonSign(Record):
    id: Name
    name: Name
    normal: str = Field(pattern=MONTH_DAY)
    earliest: SeasonRecord
    latest: SeasonRecord
    years: int
    last_year: int
    records: list[SeasonRecord]


class SeasonSnapshot(Record):
    source: SourceMetadata
    original_sha256: list[str]
    signs: list[SeasonSign] = Field(min_length=1)

    def __len__(self) -> int:
        return len(self.signs)


def days_from(normal: str, day: date) -> int:
    """From the nearest normal day to this one; negative when it is still to come."""
    month, number = int(normal[:2]), int(normal[3:])
    nearest = min(
        (
            # 29 February counts as 1 March in other years.
            (date(year, month, 1) + timedelta(days=number - 1))
            for year in (day.year - 1, day.year, day.year + 1)
        ),
        key=lambda other: abs((day - other).days),
    )
    return (day - nearest).days
