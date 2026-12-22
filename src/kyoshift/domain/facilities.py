"""Deterministic snapshot searches using straight-line distance only."""

import math

from kyoshift.domain.models import (
    Coordinates,
    FacilityResponse,
    FacilityResult,
    FacilitySnapshot,
)


def distance_m(start: Coordinates, end: Coordinates) -> float:
    lat1, lat2 = map(math.radians, (start.latitude, end.latitude))
    delta_lat = lat2 - lat1
    delta_lon = math.radians(end.longitude - start.longitude)
    value = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    )
    return 6_371_000 * 2 * math.asin(math.sqrt(min(1.0, max(0.0, value))))


def search_facilities(
    snapshot: FacilitySnapshot,
    *,
    query: str | None = None,
    origin: Coordinates | None = None,
    radius_m: float = 1000,
    wheelchair: bool | None = None,
    ostomate: bool | None = None,
    baby_support: bool | None = None,
    limit: int = 20,
    offset: int = 0,
) -> FacilityResponse:
    matches: list[FacilityResult] = []
    for facility in snapshot.facilities:
        if (
            query
            and query.casefold()
            not in (
                f"{facility.name} {facility.name_reading or ''} "
                f"{facility.address or ''}"
            ).casefold()
        ):
            continue
        filters = (
            (wheelchair, facility.equipment.wheelchair),
            (ostomate, facility.equipment.ostomate),
            (baby_support, facility.equipment.baby_support),
        )
        if any(
            expected is not None and actual is not expected
            for expected, actual in filters
        ):
            continue
        distance = None
        if origin is not None:
            if facility.coordinates is None:
                continue
            distance = distance_m(origin, facility.coordinates)
            if distance > radius_m:
                continue
        matches.append(FacilityResult(**facility.model_dump(), distance_m=distance))
    matches.sort(key=lambda item: (item.distance_m or 0, item.id))
    return FacilityResponse(
        data=matches[offset : offset + limit],
        total=len(matches),
        offset=offset,
        limit=limit,
        distance_kind="straight_line" if origin else None,
        source=snapshot.source,
    )
