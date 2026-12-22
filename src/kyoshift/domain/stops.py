"""Group platforms that a traveller would call one stop."""

from collections import defaultdict
from dataclasses import dataclass
from statistics import fmean
from typing import Literal

from kyoshift.domain.geo import straight_line_m
from kyoshift.domain.timetable import Feed, Stop

GROUP_SPAN_M = 300

type Mode = Literal["bus", "subway", "other"]
MODES: dict[int, Mode] = {1: "subway", 3: "bus"}


@dataclass(frozen=True, slots=True)
class StopGroup:
    id: str
    name: str
    mode: Mode
    latitude: float
    longitude: float
    platforms: tuple[Stop, ...]


def feed_mode(feed: Feed) -> Mode:
    kinds = {route.type for route in feed.routes.values()}
    return MODES.get(kinds.pop(), "other") if len(kinds) == 1 else "other"


def group_stops(feed: Feed) -> tuple[StopGroup, ...]:
    """Group subway platforms by station, and other stops by name within the span."""
    mode = feed_mode(feed)
    stations: defaultdict[str, list[Stop]] = defaultdict(list)
    named: defaultdict[str, list[list[Stop]]] = defaultdict(list)
    for stop in sorted(feed.stops.values(), key=lambda stop: stop.id):
        if stop.is_station:
            continue
        if mode == "subway" and stop.parent_station:
            stations[stop.parent_station].append(stop)
            continue
        for members in named[stop.name]:
            if all(_near(stop, member) for member in members):
                members.append(stop)
                break
        else:
            named[stop.name].append([stop])

    groups = [
        StopGroup(
            id=f"{feed.id}:{station_id}",
            name=feed.stops[station_id].name,
            mode=mode,
            latitude=feed.stops[station_id].latitude,
            longitude=feed.stops[station_id].longitude,
            platforms=tuple(members),
        )
        for station_id, members in stations.items()
    ]
    groups += [
        StopGroup(
            id=f"{feed.id}:{members[0].id}",
            name=name,
            mode=mode,
            latitude=round(fmean(stop.latitude for stop in members), 6),
            longitude=round(fmean(stop.longitude for stop in members), 6),
            platforms=tuple(members),
        )
        for name, clusters in named.items()
        for members in clusters
    ]
    return tuple(sorted(groups, key=lambda group: group.id))


def _near(a: Stop, b: Stop) -> bool:
    distance = straight_line_m(a.latitude, a.longitude, b.latitude, b.longitude)
    return distance <= GROUP_SPAN_M
