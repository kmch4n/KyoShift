"""What was at a place before."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query

from kyoshift.api.places import EMPTY_NOTICE, CategoryAround
from kyoshift.domain.heian import BlockSnapshot, HeianAddress, heian_address
from kyoshift.domain.models import (
    Coordinates,
    Latitude,
    Longitude,
    Record,
    SourceMetadata,
)
from kyoshift.domain.places import CATEGORIES, Category, Match, PlaceIndex

HISTORY_CATEGORIES: tuple[Category, ...] = (
    "excavation",
    "historic_place",
    "heritage",
    "art_treasure",
    "monument",
)


class HistoryResponse(Record):
    coordinates: Coordinates
    radius_m: float
    distance_kind: Literal["straight_line"] = "straight_line"
    heian_block: HeianAddress
    records: list[CategoryAround]
    notices: list[str]
    sources: list[SourceMetadata]


def build_history_router(index: PlaceIndex, plan: BlockSnapshot) -> APIRouter:
    router = APIRouter(prefix="/v1")

    @router.get("/history", response_model=HistoryResponse)
    def history(
        lat: Latitude,
        lon: Longitude,
        radius_m: Annotated[float, Query(gt=0, le=2000, allow_inf_nan=False)] = 300,
        each: Annotated[int, Query(ge=1, le=10)] = 5,
    ) -> HistoryResponse:
        origin = Coordinates(latitude=lat, longitude=lon)
        found = index.search(
            categories=HISTORY_CATEGORIES, origin=origin, radius_m=radius_m
        )
        groups: dict[Category, list[Match]] = {key: [] for key in HISTORY_CATEGORIES}
        for match in found:
            groups[match.place.category].append(match)
        return HistoryResponse(
            coordinates=origin,
            radius_m=radius_m,
            heian_block=heian_address(plan, origin),
            records=[
                CategoryAround(
                    id=category,
                    name=CATEGORIES[category],
                    total=len(group),
                    nearest=[match.record() for match in group[:each]],
                )
                for category, group in groups.items()
            ],
            notices=[EMPTY_NOTICE],
            sources=[plan.source, *index.sources_of(match.place for match in found)],
        )

    return router
