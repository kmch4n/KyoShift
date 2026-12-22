"""Which services run on a date, and which service days a window needs."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from kyoshift.domain.timetable import Feed, Service

DAY = timedelta(days=1)


def runs_on(service: Service, day: date) -> bool:
    if day in service.added:
        return True
    if day in service.removed:
        return False
    return service.start <= day <= service.end and service.weekdays[day.weekday()]


def active_services(feed: Feed, day: date) -> frozenset[str]:
    return frozenset(
        service_id
        for service_id, service in feed.services.items()
        if runs_on(service, day)
    )


def covers(feed: Feed, day: date) -> bool:
    return feed.valid_from <= day <= feed.valid_to


@dataclass(frozen=True, slots=True)
class ServiceDays:
    covered: tuple[date, ...]
    uncovered: tuple[date, ...]


def last_call_seconds(feed: Feed) -> int:
    """How far past its own midnight a service day can reach."""
    return max(
        (trip.calls[-1].departure for trip in feed.trips.values() if trip.calls),
        default=0,
    )


def service_days(
    feed: Feed, start: datetime, end: datetime, last_call: int
) -> ServiceDays:
    """Return the service days whose trips can fall inside [start, end].

    The times must be local to the feed. Days outside its validity are listed
    separately: their services are unknown, which differs from having none.
    """
    midnight = datetime(end.year, end.month, end.day, tzinfo=end.tzinfo)
    needed: list[date] = []
    while midnight + timedelta(seconds=last_call) >= start:
        needed.append(midnight.date())
        midnight -= DAY
    needed.reverse()
    return ServiceDays(
        covered=tuple(day for day in needed if covers(feed, day)),
        uncovered=tuple(day for day in needed if not covers(feed, day)),
    )
