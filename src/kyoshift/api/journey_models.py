"""The journey contract; see docs/specs/journey-planning.md."""

from datetime import date
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BeforeValidator,
    Field,
    StringConstraints,
    model_validator,
)

from kyoshift.domain.models import Name, Platform, Record, SourceMetadata


def _written_out(value: object) -> object:
    """Refuse the bare numbers that would otherwise pass as Unix timestamps."""
    if isinstance(value, str) and "T" not in value.upper():
        raise ValueError("time must be an ISO 8601 date and time with a UTC offset")
    if isinstance(value, int | float):
        raise ValueError("time must be text")
    return value


Moment = Annotated[AwareDatetime, BeforeValidator(_written_out)]
Identifier = Annotated[str, StringConstraints(min_length=1, max_length=200)]


class PlaceInput(Record):
    stop_group_id: Identifier | None = None
    facility_id: Identifier | None = None
    lat: Annotated[float, Field(ge=-90, le=90, strict=True)] | None = None
    lon: Annotated[float, Field(ge=-180, le=180, strict=True)] | None = None

    @model_validator(mode="after")
    def exactly_one(self) -> Self:
        if (self.lat is None) != (self.lon is None):
            raise ValueError("lat and lon must be given together")
        given = (self.stop_group_id, self.facility_id, self.lat)
        if sum(value is not None for value in given) != 1:
            raise ValueError("give one of stop_group_id, facility_id, or lat and lon")
        return self


class VisitInput(Record):
    place: PlaceInput
    minutes: Annotated[int, Field(ge=1, le=240, strict=True)]
    label: Annotated[str, StringConstraints(max_length=50)] | None = None


class TimeInput(Record):
    depart_after: Moment | None = None
    arrive_by: Moment | None = None

    @model_validator(mode="after")
    def exactly_one(self) -> Self:
        if (self.depart_after is None) == (self.arrive_by is None):
            raise ValueError("give one of depart_after or arrive_by")
        return self


class JourneyRequest(Record):
    origin: PlaceInput
    visits: Annotated[list[VisitInput], Field(max_length=3)] = []
    destination: PlaceInput
    time: TimeInput
    pace: Literal["normal", "slow"] = "normal"
    limit: Annotated[int, Field(ge=1, le=5, strict=True)] = 3


class JourneyStop(Platform):
    feed_id: Name
    name: Name


class Leg(Record):
    departure: AwareDatetime
    arrival: AwareDatetime


class RideLegRecord(Leg):
    type: Literal["ride"] = "ride"
    feed_id: Name
    service_date: date
    route_name: Name
    headsign: str | None
    board: JourneyStop
    alight: JourneyStop


class WalkLegRecord(Leg):
    """`start` or `end` is null where the leg meets a requested place."""

    type: Literal["walk"] = "walk"
    distance_m: int
    minutes: int
    basis: Literal["straight_line_estimate"] = "straight_line_estimate"
    start: JourneyStop | None
    end: JourneyStop | None


class WaitLegRecord(Leg):
    type: Literal["wait"] = "wait"


class VisitLegRecord(Leg):
    type: Literal["visit"] = "visit"
    visit: int
    label: str | None
    minutes: int


LegRecord = Annotated[
    RideLegRecord | WalkLegRecord | WaitLegRecord | VisitLegRecord,
    Field(discriminator="type"),
]


class OptionRecord(Record):
    departure: AwareDatetime
    arrival: AwareDatetime
    total_minutes: int
    rides: int
    walking_m: int
    warnings: list[Literal["next_service_day"]]
    legs: list[LegRecord]


class FeedVersion(Record):
    feed_id: Name
    version: str | None
    valid_from: date
    valid_to: date


class JourneyResponse(Record):
    options: list[OptionRecord]
    timing_basis: Literal["timetable"] = "timetable"
    warnings: list[Literal["adjacent_service_day_not_covered"]]
    feeds: list[FeedVersion]
    sources: list[SourceMetadata]
