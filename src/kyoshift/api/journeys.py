"""Turn a journey request into a search, and its options into the contract."""

import math
from collections.abc import Iterable, Iterator
from datetime import date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from kyoshift.api.journey_models import (
    FeedVersion,
    JourneyRequest,
    JourneyResponse,
    JourneyStop,
    LegRecord,
    OptionRecord,
    PlaceInput,
    RideLegRecord,
    VisitLegRecord,
    WaitLegRecord,
    WalkLegRecord,
)
from kyoshift.catalog import feed_source
from kyoshift.domain.journeys import (
    Option,
    Request,
    RideLeg,
    SearchTooLarge,
    VisitLeg,
    WaitLeg,
    WalkLeg,
    search,
)
from kyoshift.domain.models import Coordinates, SourceMetadata
from kyoshift.domain.network import Place, Platform
from kyoshift.domain.places import PlaceIndex
from kyoshift.transit import TransitData

TOKYO = ZoneInfo("Asia/Tokyo")
WINDOW = timedelta(hours=24)


class Places:
    """Look up the points of a place by the identifiers other endpoints return."""

    def __init__(self, transit: TransitData, index: PlaceIndex) -> None:
        self._groups = transit.groups
        self._index = index

    def sources_of(self, inputs: Iterable[PlaceInput]) -> list[SourceMetadata]:
        used = (self._index.get(one.place_id) for one in inputs if one.place_id)
        return self._index.sources_of(place for place in used if place is not None)

    def find(self, place: PlaceInput, name: str) -> Place:
        if place.lat is not None and place.lon is not None:
            return frozenset({(place.lat, place.lon)})
        if place.stop_group_id is not None:
            if group := self._groups.get(place.stop_group_id):
                return frozenset((s.latitude, s.longitude) for s in group.platforms)
        elif place.place_id and (known := self._index.get(place.place_id)):
            if point := known.coordinates:
                return frozenset({(point.latitude, point.longitude)})
            raise problem(422, "place_without_coordinates", place=name)
        raise problem(404, "place_not_found", place=name)


def problem(status: int, code: str, **details: str) -> HTTPException:
    detail: dict[str, Any] = {"code": code, **details}
    return HTTPException(status, detail=detail)


def plan(
    wanted: JourneyRequest, transit: TransitData, places: Places
) -> JourneyResponse:
    inputs = [
        (wanted.origin, "origin"),
        *((visit.place, f"visits.{i}") for i, visit in enumerate(wanted.visits)),
        (wanted.destination, "destination"),
    ]
    points = tuple(places.find(place, name) for place, name in inputs)
    asked = wanted.time.depart_after or wanted.time.arrive_by
    assert asked is not None
    start, end = window(asked, wanted.time.arrive_by is not None, transit)

    try:
        options = search(
            transit.timetable,
            Request(
                places=points,
                time=asked,
                visit_minutes=tuple(visit.minutes for visit in wanted.visits),
                arrive_by=wanted.time.arrive_by is not None,
                pace=wanted.pace,
                limit=wanted.limit,
            ),
        )
    except SearchTooLarge:
        raise problem(422, "search_too_large") from None
    days = transit.service_days(start, end)
    incomplete = any(feed_days.uncovered for feed_days in days)
    if incomplete and not options:
        raise not_covered(transit)
    # Tonight's service may belong to yesterday's date until its last call.
    first_day = min(day for d in days for day in (*d.covered, *d.uncovered))
    sources = [feed_source(loaded) for loaded in transit.feeds]
    sources += places.sources_of(place for place, _ in inputs)
    return JourneyResponse(
        options=[
            option_record(option, wanted, None if wanted.time.arrive_by else first_day)
            for option in options
        ],
        warnings=["adjacent_service_day_not_covered"] if incomplete else [],
        feeds=[
            FeedVersion(
                feed_id=feed.id,
                version=feed.version,
                valid_from=feed.valid_from,
                valid_to=feed.valid_to,
            )
            for feed in transit.timetable.feeds
        ],
        sources=sources,
    )


def window(
    asked: datetime, arrive_by: bool, transit: TransitData
) -> tuple[datetime, datetime]:
    """The searched day in local time, once every feed is known to cover the date."""
    try:
        local = asked.astimezone(TOKYO)
        edges = (local - WINDOW, local) if arrive_by else (local, local + WINDOW)
    except OverflowError:
        raise not_covered(transit) from None
    first, last = coverage(transit)
    if not first <= local.date() <= last:
        raise not_covered(transit)
    return edges


def coverage(transit: TransitData) -> tuple[date, date]:
    feeds = transit.timetable.feeds
    return max(f.valid_from for f in feeds), min(f.valid_to for f in feeds)


def not_covered(transit: TransitData) -> HTTPException:
    first, last = coverage(transit)
    return problem(
        422,
        "service_date_not_covered",
        valid_from=first.isoformat(),
        valid_to=last.isoformat(),
    )


def option_record(
    option: Option, wanted: JourneyRequest, first_day: date | None
) -> OptionRecord:
    ride = next((leg for leg in option.legs if isinstance(leg, RideLeg)), None)
    later = ride and first_day and ride.service_day > first_day
    warnings: list[Literal["next_service_day"]] = ["next_service_day"] if later else []
    return OptionRecord(
        departure=option.departure,
        arrival=option.arrival,
        total_minutes=minutes(option.departure, option.arrival),
        rides=option.rides,
        walking_m=option.walking_m,
        warnings=warnings,
        legs=list(leg_records(option, wanted)),
    )


def leg_records(option: Option, wanted: JourneyRequest) -> Iterator[LegRecord]:
    for leg in option.legs:
        start, end = leg.departure, leg.arrival
        match leg:
            case RideLeg():
                yield RideLegRecord(
                    departure=start,
                    arrival=end,
                    feed_id=leg.feed_id,
                    service_date=leg.service_day,
                    route_name=leg.route_name,
                    headsign=leg.headsign,
                    board=stop_record(leg.board),
                    alight=stop_record(leg.alight),
                )
            case WalkLeg():
                yield WalkLegRecord(
                    departure=start,
                    arrival=end,
                    distance_m=leg.metres,
                    minutes=minutes(start, end),
                    start=stop_record(leg.start) if leg.start else None,
                    end=stop_record(leg.end) if leg.end else None,
                )
            case WaitLeg():
                yield WaitLegRecord(departure=start, arrival=end)
            case VisitLeg():
                visit = wanted.visits[leg.visit]
                yield VisitLegRecord(
                    departure=start,
                    arrival=end,
                    visit=leg.visit,
                    label=visit.label,
                    minutes=visit.minutes,
                )


def stop_record(platform: Platform) -> JourneyStop:
    stop = platform.stop
    return JourneyStop(
        id=stop.id,
        label=stop.platform,
        coordinates=Coordinates(latitude=stop.latitude, longitude=stop.longitude),
        feed_id=platform.feed_id,
        name=stop.name,
    )


def minutes(start: datetime, end: datetime) -> int:
    return math.ceil((end - start).total_seconds() / 60)
