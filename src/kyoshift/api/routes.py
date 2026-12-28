"""HTTP validation and source delivery; domain search remains reusable."""

from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import date
from threading import BoundedSemaphore
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from kyoshift.adapters.live_feeds import LIVE_SOURCES
from kyoshift.api.journey_models import JourneyRequest, JourneyResponse
from kyoshift.api.journeys import Places, plan
from kyoshift.catalog import feed_source, source_catalog
from kyoshift.domain.facilities import search_facilities
from kyoshift.domain.models import (
    Coordinates,
    FacilityResponse,
    FacilitySnapshot,
    Latitude,
    Longitude,
    Platform,
    SourceMetadata,
    SourcesResponse,
    StopGroupRecord,
    StopResponse,
)
from kyoshift.domain.places import PlaceIndex
from kyoshift.domain.stops import StopGroup
from kyoshift.transit import TransitData, TransitUnavailable

MAX_SEARCHES = 2
MAX_WAITING = 8
SEARCH_WAIT_SECONDS = 5.0


def build_router(
    snapshot: FacilitySnapshot,
    transit: TransitData,
    today: Callable[[], date],
    index: PlaceIndex,
    beside: Sequence[SourceMetadata],
) -> APIRouter:
    router = APIRouter(prefix="/v1")
    places = Places(transit, snapshot)
    # Waiting takes a worker thread, which the other endpoints need too.
    admitted = BoundedSemaphore(MAX_SEARCHES + MAX_WAITING)
    searching = BoundedSemaphore(MAX_SEARCHES)

    @router.get("/sources", response_model=SourcesResponse)
    def sources() -> SourcesResponse:
        return source_catalog(
            snapshot.source,
            transit,
            today(),
            [*index.sources, *beside],
            LIVE_SOURCES.values(),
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
        origin = search_origin(q, lat, lon, radius_m)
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
    def stops(
        q: Annotated[str, Query(min_length=1, max_length=100)],
        limit: Annotated[int, Query(ge=1, le=50)] = 10,
    ) -> StopResponse:
        if not q.strip():
            raise HTTPException(422, detail="q must not be blank")
        require_transit(transit, today())
        found = transit.search_stops(q)
        return StopResponse(
            data=[stop_record(group) for group in found[:limit]],
            total=len(found),
            sources=[feed_source(loaded) for loaded in transit.feeds],
        )

    @router.post("/journeys", response_model=JourneyResponse)
    def journeys(wanted: JourneyRequest) -> JourneyResponse:
        require_transit(transit, today())
        with turn(admitted, 0), turn(searching, SEARCH_WAIT_SECONDS):
            return plan(wanted, transit, places)

    return router


def search_origin(
    q: str | None, lat: float | None, lon: float | None, radius_m: float | None
) -> Coordinates | None:
    """Check the parts of a search that depend on each other."""
    if q is not None and not q.strip():
        raise HTTPException(422, detail="q must not be blank")
    if (lat is None) != (lon is None):
        raise HTTPException(422, detail="lat and lon must be provided together")
    if radius_m is not None and lat is None:
        raise HTTPException(422, detail="radius_m requires lat and lon")
    if lat is None or lon is None:
        return None
    return Coordinates(latitude=lat, longitude=lon)


@contextmanager
def turn(places: BoundedSemaphore, seconds: float) -> Iterator[None]:
    if not places.acquire(timeout=seconds):
        raise HTTPException(503, detail={"code": "busy"}, headers={"Retry-After": "5"})
    try:
        yield
    finally:
        places.release()


def require_transit(transit: TransitData, today: date) -> None:
    try:
        transit.require(today)
    except TransitUnavailable:
        raise HTTPException(503, detail={"code": "transit_data_unavailable"}) from None


def stop_record(group: StopGroup) -> StopGroupRecord:
    return StopGroupRecord(
        id=group.id,
        name=group.name,
        mode=group.mode,
        coordinates=Coordinates(latitude=group.latitude, longitude=group.longitude),
        platforms=[
            Platform(
                id=stop.id,
                label=stop.platform,
                coordinates=Coordinates(
                    latitude=stop.latitude, longitude=stop.longitude
                ),
            )
            for stop in group.platforms
        ],
    )
