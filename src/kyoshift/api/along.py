"""Places beside a line, in walking order."""

from collections import Counter
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import ValidationError

from kyoshift.api.opening import OPENING_NOTICE, OpenAt, OpeningCounts, opened
from kyoshift.api.places import EMPTY_NOTICE, UNKNOWN_NOTICE
from kyoshift.domain.hours import Holidays
from kyoshift.domain.models import Coordinates, Record, SourceMetadata
from kyoshift.domain.places import (
    CATEGORIES,
    Category,
    Feature,
    PlaceIndex,
    PlaceOnWay,
)
from kyoshift.domain.way import Way

LONGEST_M = 10_000
LINE_NOTICE = (
    "点と点を直線で結んだ線の近くを探しています。歩ける道、川、階段は考慮していません。"
)


class CategoryTotal(Record):
    id: Category
    name: str
    total: int


class AlongResponse(Record):
    length_m: float
    within_m: float
    distance_kind: Literal["straight_line"] = "straight_line"
    data: list[PlaceOnWay]
    total: int
    offset: int
    limit: int
    categories: list[CategoryTotal]
    opening: OpeningCounts | None = None
    notices: list[str]
    sources: list[SourceMetadata]


Point = Annotated[
    str, Query(pattern=r"^-?\d{1,3}(\.\d{1,20})?,-?\d{1,3}(\.\d{1,20})?$")
]


def way_through(points: list[str]) -> Way:
    try:
        corners = [
            Coordinates(latitude=float(lat), longitude=float(lon))
            for lat, _, lon in (point.partition(",") for point in points)
        ]
    except ValidationError:
        raise HTTPException(422, detail="point must be latitude,longitude") from None
    way = Way(corners)
    if way.length_m > LONGEST_M:
        raise HTTPException(422, detail={"code": "way_too_long"})
    return way


def build_along_router(index: PlaceIndex, holidays: Holidays) -> APIRouter:
    router = APIRouter(prefix="/v1")

    @router.get("/along", response_model=AlongResponse)
    def along(
        point: Annotated[list[Point], Query(min_length=2, max_length=20)],
        within_m: Annotated[float, Query(gt=0, le=500, allow_inf_nan=False)] = 100,
        category: Annotated[list[Category] | None, Query()] = None,
        feature: Annotated[list[Feature] | None, Query()] = None,
        open_at: OpenAt | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> AlongResponse:
        way = way_through(point)
        found = index.search(
            categories=category or (),
            features=feature or (),
            way=way,
            radius_m=within_m,
        )
        notices = [LINE_NOTICE, EMPTY_NOTICE, UNKNOWN_NOTICE]
        opening = None
        if open_at is not None:
            found, opening = opened(found, open_at, holidays)
            notices.append(OPENING_NOTICE)
        totals = Counter(match.place.category for match in found)
        return AlongResponse(
            length_m=round(way.length_m, 1),
            within_m=within_m,
            data=[match.on_way() for match in found[offset : offset + limit]],
            total=len(found),
            offset=offset,
            limit=limit,
            categories=[
                CategoryTotal(id=key, name=name, total=totals[key])
                for key, name in CATEGORIES.items()
                if totals[key]
            ],
            opening=opening,
            notices=notices,
            sources=[
                *index.sources_of(match.place for match in found),
                *([holidays.source] if opening else []),
            ],
        )

    return router
