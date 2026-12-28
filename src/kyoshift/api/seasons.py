"""What usually flowers, sings or changes colour, and when."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import AfterValidator, StringConstraints

from kyoshift.domain.models import Record, SourceMetadata
from kyoshift.domain.seasons import SeasonSign, SeasonSnapshot, days_from


def _day(text: str) -> str:
    found = date.fromisoformat(text)
    if not 1900 <= found.year <= 2200:
        raise ValueError("the year is out of range")
    return text


Day = Annotated[
    str, StringConstraints(pattern=r"^\d{4}-\d\d-\d\d$"), AfterValidator(_day)
]


class SeasonResult(SeasonSign):
    # Only with `on`: negative when the normal day is still ahead.
    days_from_normal: int | None = None


class SeasonsResponse(Record):
    data: list[SeasonResult]
    total: int
    source: SourceMetadata


def build_season_router(snapshot: SeasonSnapshot) -> APIRouter:
    router = APIRouter(prefix="/v1")

    @router.get("/seasons", response_model=SeasonsResponse)
    def seasons(
        on: Annotated[Day | None, Query()] = None,
        within_days: Annotated[int | None, Query(ge=0, le=60)] = None,
    ) -> SeasonsResponse:
        if within_days is not None and on is None:
            raise HTTPException(422, detail="within_days requires on")
        found = [SeasonResult(**dict(sign)) for sign in snapshot.signs]
        if on is not None:
            day = date.fromisoformat(on)
            reach = 15 if within_days is None else within_days
            dated = [
                one.model_copy(update={"days_from_normal": days_from(one.normal, day)})
                for one in found
            ]
            found = sorted(
                (one for one in dated if abs(one.days_from_normal or 0) <= reach),
                key=lambda one: (abs(one.days_from_normal or 0), one.id),
            )
        return SeasonsResponse(data=found, total=len(found), source=snapshot.source)

    return router
