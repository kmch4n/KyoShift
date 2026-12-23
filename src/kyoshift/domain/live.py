"""Data that is only true for a while, and when it stops being shown."""

from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field

from kyoshift.domain.geo import straight_line_m
from kyoshift.domain.models import Coordinates, Name, Record, SourceMetadata

Status = Literal["current", "stale", "unavailable"]
Count = Annotated[int, Field(ge=0)]
Percent = Annotated[int, Field(ge=0, le=100)]

BICYCLES_LAST = timedelta(minutes=15)
FORECAST_LASTS = timedelta(hours=24)
CLOCKS_DIFFER = timedelta(minutes=2)


def status(observed_at: datetime, now: datetime, lasts: timedelta) -> Status:
    age = now - observed_at
    return "current" if -CLOCKS_DIFFER <= age <= lasts else "stale"


class Port(Record):
    id: Name
    name: Name
    coordinates: Coordinates
    url: str | None = None
    capacity: Count | None = None
    observed_at: AwareDatetime
    renting: bool
    returning: bool
    bicycles: Count
    free_docks: Count | None = None


class BicycleFile(Record):
    """One operator's ports as last fetched."""

    source_id: Name
    ports: list[Port] = Field(min_length=1)


class PortResult(Record):
    id: Name
    source_id: Name
    name: Name
    coordinates: Coordinates
    distance_m: float
    url: str | None
    capacity: int | None
    status: Status
    observed_at: AwareDatetime
    renting: bool | None
    returning: bool | None
    bicycles: int | None
    free_docks: int | None


class OperatorStatus(Record):
    source_id: Name
    status: Status


class BicycleResponse(Record):
    data: list[PortResult]
    total: int
    operators: list[OperatorStatus]
    distance_kind: Literal["straight_line"] = "straight_line"
    sources: list[SourceMetadata]


class RainPeriod(Record):
    start: AwareDatetime
    end: AwareDatetime
    percent: Percent


class ForecastDay(Record):
    day: date
    weather_code: str | None = None
    weather_text: str | None = None
    rain: list[RainPeriod] = Field(default_factory=list)
    rain_percent: Percent | None = None
    low_c: int | None = None
    high_c: int | None = None


class Forecast(Record):
    office: Name
    area: Name
    temperature_station: Name
    issued_at: AwareDatetime
    days: list[ForecastDay] = Field(min_length=1)


class WeatherResponse(Record):
    status: Status
    data: Forecast | None = None
    source: SourceMetadata


def nearest_ports(
    files: list[BicycleFile], origin: Coordinates, radius_m: float, now: datetime
) -> list[PortResult]:
    found = []
    for file in files:
        for port in file.ports:
            distance = straight_line_m(
                origin.latitude,
                origin.longitude,
                port.coordinates.latitude,
                port.coordinates.longitude,
            )
            if distance > radius_m:
                continue
            state = status(port.observed_at, now, BICYCLES_LAST)
            fresh = state == "current"
            found.append(
                PortResult(
                    id=port.id,
                    source_id=file.source_id,
                    name=port.name,
                    coordinates=port.coordinates,
                    distance_m=distance,
                    url=port.url,
                    capacity=port.capacity,
                    status=state,
                    observed_at=port.observed_at,
                    renting=port.renting if fresh else None,
                    returning=port.returning if fresh else None,
                    bicycles=port.bicycles if fresh else None,
                    free_docks=port.free_docks if fresh else None,
                )
            )
    return sorted(found, key=lambda port: (port.distance_m, port.id))


def operator_status(file: BicycleFile | None, now: datetime) -> Status:
    """An operator is current while its most recent report is."""
    if file is None:
        return "unavailable"
    return status(max(port.observed_at for port in file.ports), now, BICYCLES_LAST)


def still_ahead(forecast: Forecast, now: datetime) -> Forecast | None:
    """The forecast without days and periods that are over, or None when too old."""
    if status(forecast.issued_at, now, FORECAST_LASTS) != "current":
        return None
    today = now.astimezone(forecast.issued_at.tzinfo).date()
    days = [
        day.model_copy(update={"rain": [one for one in day.rain if one.end > now]})
        for day in forecast.days
        if day.day >= today
    ]
    return forecast.model_copy(update={"days": days}) if days else None
