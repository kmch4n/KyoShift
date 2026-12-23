"""Validated shared records; unknown information remains explicit."""

from datetime import date
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]


class Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class Coordinates(Record):
    latitude: Latitude
    longitude: Longitude


class SourceMetadata(Record):
    id: Name
    title: Name
    publisher: Name
    url: str
    license_name: str | None = None
    license_url: str | None = None
    updated_on: date | None = None
    retrieved_at: AwareDatetime | None = None
    attribution: str
    changes: str | None = None
    notices: list[str] = Field(default_factory=list)


class FeedStatus(Record):
    """Unknown when the feed could not be loaded."""

    version: str | None = None
    valid_from: date | None = None
    valid_to: date | None = None
    usable_until: date | None = None


class SourceEntry(Record):
    source: SourceMetadata
    feed: FeedStatus | None = None
    integration: Literal[
        "snapshot",
        "place_snapshot",
        "live_file",
        "local_feed",
        "unavailable_feed",
        "reference_only",
        "application_required",
    ]
    limitations: list[str]


class Equipment(Record):
    baby_support: bool | None = None
    ostomate: bool | None = None
    wheelchair: bool | None = None


class Facility(Record):
    id: Name
    source_record_id: Name
    category: Literal["toilet"] = "toilet"
    name: Name
    name_reading: str | None = None
    address: str | None = None
    coordinates: Coordinates | None = None
    opening_hours_text: str | None = None
    equipment: Equipment
    availability: Literal["unknown"] = "unknown"


class FacilitySnapshot(Record):
    source: SourceMetadata
    original_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    facilities: list[Facility]


class FacilityResult(Facility):
    distance_m: float | None = None


class FacilityResponse(Record):
    data: list[FacilityResult]
    total: int
    offset: int
    limit: int
    distance_kind: Literal["straight_line"] | None = None
    source: SourceMetadata


class Platform(Record):
    id: Name
    label: str | None = None
    coordinates: Coordinates


class StopGroupRecord(Record):
    id: Name
    name: Name
    mode: Literal["bus", "subway", "other"]
    coordinates: Coordinates
    platforms: list[Platform] = Field(min_length=1)


class StopResponse(Record):
    data: list[StopGroupRecord]
    total: int
    sources: list[SourceMetadata]


class SourcesResponse(Record):
    data: list[SourceEntry]
