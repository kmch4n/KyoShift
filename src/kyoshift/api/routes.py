"""HTTP validation and source delivery; domain search remains reusable."""

from typing import Annotated, cast

from fastapi import APIRouter, HTTPException, Query, Request

from kyoshift.adapters.kcb import KcbClient, UpstreamError
from kyoshift.catalog import source_catalog
from kyoshift.domain.facilities import search_facilities
from kyoshift.domain.models import (
    Coordinates,
    FacilityResponse,
    FacilitySnapshot,
    Latitude,
    Longitude,
    SourcesResponse,
    StopResponse,
)


def build_router(snapshot: FacilitySnapshot) -> APIRouter:
    router = APIRouter(prefix="/v1")

    @router.get("/sources", response_model=SourcesResponse)
    def sources(request: Request) -> SourcesResponse:
        return source_catalog(
            snapshot.source,
            kcb_configured=(getattr(request.app.state, "kcb_client", None) is not None),
        )

    @router.get("/facilities", response_model=FacilityResponse)
    def facilities(
        q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
        lat: Annotated[Latitude | None, Query()] = None,
        lon: Annotated[Longitude | None, Query()] = None,
        radius_m: Annotated[
            float | None, Query(gt=0, le=10000, allow_inf_nan=False)
        ] = None,
        wheelchair: bool | None = None,
        ostomate: bool | None = None,
        baby_support: bool | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> FacilityResponse:
        if q is not None and not q.strip():
            raise HTTPException(422, detail="q must not be blank")
        if (lat is None) != (lon is None):
            raise HTTPException(422, detail="lat and lon must be provided together")
        if radius_m is not None and lat is None:
            raise HTTPException(422, detail="radius_m requires lat and lon")
        origin = (
            Coordinates(latitude=lat, longitude=lon)
            if lat is not None and lon is not None
            else None
        )
        return search_facilities(
            snapshot,
            query=q.strip() if q else None,
            origin=origin,
            radius_m=radius_m if radius_m is not None else 1000,
            wheelchair=wheelchair,
            ostomate=ostomate,
            baby_support=baby_support,
            limit=limit,
            offset=offset,
        )

    @router.get("/stops", response_model=StopResponse)
    async def stops(
        request: Request,
        q: Annotated[str, Query(min_length=1, max_length=100)],
        limit: Annotated[int, Query(ge=1, le=50)] = 10,
    ) -> StopResponse:
        if not q.strip():
            raise HTTPException(422, detail="q must not be blank")
        cl = cast(KcbClient | None, getattr(request.app.state, "kcb_client", None))
        if cl is None:
            raise HTTPException(503, detail={"code": "source_not_configured"})
        try:
            return await cl.search_stops(q.strip(), limit)
        except UpstreamError as error:
            raise HTTPException(
                error.status_code, detail={"code": error.code}
            ) from None

    return router
