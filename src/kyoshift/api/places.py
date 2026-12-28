"""Everything with a location, and what is going on there now."""

from collections.abc import Callable
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query

from kyoshift.adapters.live_feeds import LIVE_SOURCES, WEATHER, LiveFiles
from kyoshift.api.opening import OPENING_NOTICE, OpenAt, OpeningCounts, opened
from kyoshift.api.routes import search_origin, stop_record
from kyoshift.catalog import feed_source
from kyoshift.domain.geo import straight_line_m
from kyoshift.domain.hours import Holidays
from kyoshift.domain.links import Links, Relation
from kyoshift.domain.live import (
    BicycleResponse,
    OperatorStatus,
    PortResult,
    WeatherResponse,
    nearest_ports,
    operator_status,
    still_ahead,
)
from kyoshift.domain.models import (
    Coordinates,
    Latitude,
    Longitude,
    Record,
    SourceMetadata,
    StopGroupRecord,
)
from kyoshift.domain.places import (
    CATEGORIES,
    Category,
    Feature,
    FoundPlace,
    Match,
    Place,
    PlaceIndex,
)
from kyoshift.transit import TransitData, TransitUnavailable

EMPTY_NOTICE = (
    "0件は、収録データに載っていないという意味です。"
    "現地に無いことを示すものではありません。"
)
LINK_NOTICE = (
    "relatedは、名称と位置から機械的に結んだ記録です。漏れがある場合があります。"
)
UNKNOWN_NOTICE = "featuresに無い項目は不明です。「無い」という意味ではありません。"


class CategoryCount(Record):
    id: Category
    name: str
    total: int
    by_source: dict[str, int]


class CategoriesResponse(Record):
    data: list[CategoryCount]
    sources: list[SourceMetadata]


class PlacesResponse(Record):
    data: list[FoundPlace]
    total: int
    offset: int
    limit: int
    distance_kind: Literal["straight_line"] | None = None
    # Only with open_at: how the matches were judged before that filter.
    opening: OpeningCounts | None = None
    notices: list[str]
    sources: list[SourceMetadata]


class RelatedPlace(Record):
    relation: Relation
    distance_m: float
    place: Place


class PlaceResponse(Record):
    data: Place
    related: list[RelatedPlace]
    notices: list[str]
    sources: list[SourceMetadata]


class CategoryAround(Record):
    id: Category
    name: str
    total: int
    nearest: list[FoundPlace]


class BicyclesAround(Record):
    total: int
    operators: list[OperatorStatus]
    nearest: list[PortResult]


class StopAround(StopGroupRecord):
    distance_m: float


class StopsAround(Record):
    status: Literal["available", "unavailable"]
    total: int
    nearest: list[StopAround]


class AroundResponse(Record):
    coordinates: Coordinates
    radius_m: float
    distance_kind: Literal["straight_line"] = "straight_line"
    places: list[CategoryAround]
    bicycles: BicyclesAround
    stops: StopsAround
    weather: WeatherResponse
    notices: list[str]
    sources: list[SourceMetadata]


Radius = Annotated[float, Query(gt=0, le=10000, allow_inf_nan=False)]


def build_place_router(
    index: PlaceIndex,
    live: LiveFiles,
    transit: TransitData,
    today: Callable[[], date],
    now: Callable[[], datetime],
    links: Links,
    holidays: Holidays,
) -> APIRouter:
    router = APIRouter(prefix="/v1")

    @router.get("/categories", response_model=CategoriesResponse)
    def categories() -> CategoriesResponse:
        return CategoriesResponse(
            data=[
                CategoryCount(
                    id=category,
                    name=CATEGORIES[category],
                    total=counts.total(),
                    by_source=dict(counts),
                )
                for category, counts in index.counts().items()
            ],
            sources=index.sources,
        )

    @router.get("/places", response_model=PlacesResponse)
    def places(
        category: Annotated[list[Category] | None, Query()] = None,
        feature: Annotated[list[Feature] | None, Query()] = None,
        source: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
        q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
        lat: Annotated[Latitude | None, Query()] = None,
        lon: Annotated[Longitude | None, Query()] = None,
        radius_m: Radius | None = None,
        open_at: OpenAt | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> PlacesResponse:
        origin = search_origin(q, lat, lon, radius_m)
        found = index.search(
            categories=category or (),
            features=feature or (),
            source=source,
            query=q,
            origin=origin,
            radius_m=radius_m if radius_m is not None else 1000,
        )
        notices = [EMPTY_NOTICE, UNKNOWN_NOTICE]
        opening = None
        if open_at is not None:
            found, opening = opened(found, open_at, holidays)
            notices.append(OPENING_NOTICE)
        page = found[offset : offset + limit]
        return PlacesResponse(
            data=[match.record() for match in page],
            total=len(found),
            offset=offset,
            limit=limit,
            distance_kind="straight_line" if origin else None,
            opening=opening,
            notices=notices,
            sources=[
                *index.sources_of(match.place for match in found),
                *([holidays.source] if opening else []),
            ],
        )

    @router.get("/places/{identifier}", response_model=PlaceResponse)
    def place(identifier: str) -> PlaceResponse:
        found = index.get(identifier)
        if found is None:
            raise HTTPException(404, detail={"code": "place_not_found"})
        related = links.of(found)
        return PlaceResponse(
            data=found,
            related=[
                RelatedPlace(relation=relation, distance_m=distance, place=other)
                for relation, distance, other in related
            ],
            notices=[UNKNOWN_NOTICE, *([LINK_NOTICE] if related else [])],
            sources=index.sources_of([found, *(other for *_, other in related)]),
        )

    def ports_near(
        origin: Coordinates, radius_m: float, moment: datetime
    ) -> tuple[list[PortResult], list[OperatorStatus]]:
        files = live.bicycles()
        ready = [file for file in files.values() if file is not None]
        return nearest_ports(ready, origin, radius_m, moment), [
            OperatorStatus(source_id=name, status=operator_status(file, moment))
            for name, file in files.items()
        ]

    @router.get("/bicycles", response_model=BicycleResponse)
    def bicycles(
        lat: Latitude,
        lon: Longitude,
        radius_m: Radius = 1000,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> BicycleResponse:
        origin = Coordinates(latitude=lat, longitude=lon)
        found, operators = ports_near(origin, radius_m, now())
        return BicycleResponse(
            data=found[:limit],
            total=len(found),
            operators=operators,
            sources=[LIVE_SOURCES[one.source_id] for one in operators],
        )

    def forecast(moment: datetime) -> WeatherResponse:
        source = LIVE_SOURCES[WEATHER]
        latest = live.forecast()
        if latest is None:
            return WeatherResponse(status="unavailable", source=source)
        ahead = still_ahead(latest, moment)
        return WeatherResponse(
            status="current" if ahead else "stale", data=ahead, source=source
        )

    @router.get("/weather", response_model=WeatherResponse)
    def weather() -> WeatherResponse:
        return forecast(now())

    def stops_near(origin: Coordinates, radius_m: float, each: int) -> StopsAround:
        try:
            transit.require(today())
        except TransitUnavailable:
            return StopsAround(status="unavailable", total=0, nearest=[])
        near = []
        for group in transit.groups.values():
            distance = min(
                straight_line_m(
                    origin.latitude, origin.longitude, stop.latitude, stop.longitude
                )
                for stop in group.platforms
            )
            if distance <= radius_m:
                near.append((distance, group.id, group))
        near.sort(key=lambda entry: entry[:2])
        return StopsAround(
            status="available",
            total=len(near),
            nearest=[
                StopAround(**dict(stop_record(group)), distance_m=distance)
                for distance, _, group in near[:each]
            ],
        )

    @router.get("/around", response_model=AroundResponse)
    def around(
        lat: Latitude,
        lon: Longitude,
        radius_m: Annotated[float, Query(gt=0, le=2000, allow_inf_nan=False)] = 500,
        each: Annotated[int, Query(ge=1, le=10)] = 3,
    ) -> AroundResponse:
        origin = Coordinates(latitude=lat, longitude=lon)
        moment = now()
        groups: dict[Category, list[Match]] = {key: [] for key in CATEGORIES}
        matches = index.search(origin=origin, radius_m=radius_m)
        for match in matches:
            groups[match.place.category].append(match)
        ports, operators = ports_near(origin, radius_m, moment)
        stops = stops_near(origin, radius_m, each)
        return AroundResponse(
            coordinates=origin,
            radius_m=radius_m,
            places=[
                CategoryAround(
                    id=category,
                    name=CATEGORIES[category],
                    total=len(group),
                    nearest=[match.record() for match in group[:each]],
                )
                for category, group in groups.items()
            ],
            bicycles=BicyclesAround(
                total=len(ports), operators=operators, nearest=ports[:each]
            ),
            stops=stops,
            weather=forecast(moment),
            notices=[EMPTY_NOTICE, UNKNOWN_NOTICE],
            sources=[
                *index.sources_of(match.place for match in matches),
                *(LIVE_SOURCES[one.source_id] for one in operators),
                *(
                    [feed_source(loaded) for loaded in transit.feeds]
                    if stops.status == "available"
                    else []
                ),
            ],
        )

    return router
