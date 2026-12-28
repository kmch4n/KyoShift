"""One record type for everything with a location, and its searches."""

import unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from functools import cached_property
from typing import Literal

from pydantic import Field

from kyoshift.domain.geo import straight_line_m
from kyoshift.domain.hours import Schedule
from kyoshift.domain.models import Coordinates, Name, Record, SourceMetadata
from kyoshift.domain.way import Way

Category = Literal[
    "sight",
    "monument",
    "culture",
    "park",
    "viewpoint",
    "toilet",
    "baby_care",
    "waste_bin",
    "drinking_water",
    "bench",
    "rest_shelter",
    "luggage_locker",
    "wifi",
    "shop",
    "library",
    "smoking_area",
    "parking",
    "bicycle_parking",
    "aed",
    "shelter",
    "excavation",
    "historic_place",
    "heritage",
    "art_treasure",
    "cherry_tree",
]
CATEGORIES: Mapping[Category, str] = {
    "sight": "観光地・観光施設",
    "monument": "石碑・道標",
    "culture": "文化・交流施設",
    "park": "公園・野外施設",
    "viewpoint": "展望地点",
    "toilet": "トイレ",
    "baby_care": "おむつ替え・授乳",
    "waste_bin": "街頭ごみ箱",
    "drinking_water": "給水・水飲み場",
    "bench": "ベンチ",
    "rest_shelter": "屋根のある休憩所",
    "luggage_locker": "荷物ロッカー",
    "wifi": "公衆Wi-Fi",
    "shop": "子連れにやさしい店舗",
    "library": "図書館",
    "smoking_area": "喫煙場所",
    "parking": "駐車場",
    "bicycle_parking": "駐輪場",
    "aed": "AED",
    "shelter": "指定避難所",
    "excavation": "発掘調査の記録",
    "historic_place": "歴史的な場所",
    "heritage": "国の文化財（建造物・史跡など）",
    "art_treasure": "国の文化財（美術工芸品など）",
    "cherry_tree": "桜の木",
}
Feature = Literal[
    "wheelchair",
    "wheelchair_toilet",
    "ostomate",
    "baby_support",
    "diaper_changing",
    "nursing_room",
    "customer_toilet",
    "stroller",
    "child_seat",
    "kids_space",
    "general_waste",
    "recyclable_waste",
]


class History(Record):
    """What a publisher says about the past, in its own words."""

    kinds: list[str] = Field(default_factory=list)
    period_text: str | None = None
    designated_on: date | None = None
    national_treasure_on: date | None = None
    surveyed_text: str | None = None
    surveyed_year: int | None = None
    reference: str | None = None


class Place(Record):
    id: Name
    source_id: Name
    category: Category
    name: Name | None = None
    name_reading: str | None = None
    name_en: str | None = None
    address: str | None = None
    coordinates: Coordinates | None = None
    hours_text: str | None = None
    closed_text: str | None = None
    fee_text: str | None = None
    access_text: str | None = None
    note: str | None = None
    description: str | None = None
    url: str | None = None
    # A missing feature is unknown, not absent.
    features: dict[Feature, bool] = Field(default_factory=dict)
    recorded_on: date | None = None
    history: History | None = None
    # Read from the two texts above when the application starts.
    schedule: Schedule | None = None


class PlaceSnapshot(Record):
    source: SourceMetadata
    original_sha256: list[str]
    places: list[Place] = Field(min_length=1)

    def __len__(self) -> int:
        return len(self.places)


class FoundPlace(Place):
    distance_m: float | None = None


class PlaceOnWay(FoundPlace):
    along_m: float


def folded(text: str) -> str:
    """Ignore width, case and spaces, which vary with the input method."""
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


@dataclass(frozen=True, slots=True)
class Match:
    """A found place before it is turned into an answer, which costs far more."""

    place: Place
    distance_m: float | None
    along_m: float | None = None

    def record(self) -> FoundPlace:
        return FoundPlace.model_construct(
            **dict(self.place), distance_m=self.distance_m
        )

    def on_way(self) -> PlaceOnWay:
        assert self.along_m is not None
        return PlaceOnWay.model_construct(
            **dict(self.place), distance_m=self.distance_m, along_m=self.along_m
        )


class PlaceIndex:
    """Every loaded place; immutable after loading."""

    def __init__(self, snapshots: Iterable[PlaceSnapshot]) -> None:
        self._sources: dict[str, SourceMetadata] = {}
        self._places: dict[str, Place] = {}
        for snapshot in snapshots:
            if snapshot.source.id in self._sources:
                raise ValueError(f"Source {snapshot.source.id} is loaded twice")
            self._sources[snapshot.source.id] = snapshot.source
            for place in snapshot.places:
                if place.source_id != snapshot.source.id:
                    raise ValueError(f"{place.id} names another source")
                if place.id in self._places:
                    raise ValueError(f"Place ID {place.id} is used twice")
                self._places[place.id] = place
        self._by_id = sorted(self._places.values(), key=lambda place: place.id)
        located = [
            (place.coordinates.latitude, place)
            for place in self._by_id
            if place.coordinates
        ]
        located.sort(key=lambda entry: entry[0])
        self._latitudes = [latitude for latitude, _ in located]
        self._by_latitude = [place for _, place in located]

    @cached_property
    def _text(self) -> dict[str, str]:
        return {
            place.id: folded(
                " ".join(
                    filter(
                        None,
                        (place.name, place.name_reading, place.name_en, place.address),
                    )
                )
            )
            for place in self._places.values()
        }

    @property
    def sources(self) -> list[SourceMetadata]:
        return list(self._sources.values())

    def __iter__(self) -> Iterator[Place]:
        return iter(self._by_id)

    def get(self, identifier: str) -> Place | None:
        return self._places.get(identifier)

    def sources_of(self, places: Iterable[Place]) -> list[SourceMetadata]:
        used = {place.source_id for place in places}
        return [source for key, source in self._sources.items() if key in used]

    def counts(self) -> dict[Category, Counter[str]]:
        """How many places each source has, per category."""
        counts: dict[Category, Counter[str]] = {key: Counter() for key in CATEGORIES}
        for place in self._places.values():
            counts[place.category][place.source_id] += 1
        return counts

    def search(
        self,
        *,
        categories: Collection[Category] = (),
        features: Collection[Feature] = (),
        source: str | None = None,
        query: str | None = None,
        origin: Coordinates | None = None,
        radius_m: float = 1000,
        way: Way | None = None,
    ) -> list[Match]:
        """Nearest first from an origin, in walking order on a way, otherwise by ID.

        The radius is the greatest distance from either.
        """
        wanted = folded(query) if query else None
        found = []
        for place in self._candidates(origin, way, radius_m):
            if categories and place.category not in categories:
                continue
            if source is not None and place.source_id != source:
                continue
            if any(place.features.get(feature) is not True for feature in features):
                continue
            distance = None
            if origin is not None and place.coordinates is not None:
                distance = straight_line_m(
                    origin.latitude,
                    origin.longitude,
                    place.coordinates.latitude,
                    place.coordinates.longitude,
                )
                if distance > radius_m:
                    continue
            along = None
            if way is not None and place.coordinates is not None:
                distance, along = way.locate(place.coordinates)
                if distance > radius_m:
                    continue
            if wanted is not None and wanted not in self._text[place.id]:
                continue
            found.append(Match(place, distance, along))
        if way is not None:
            found.sort(key=lambda m: (m.along_m, m.distance_m, m.place.id))
        elif origin is not None:
            found.sort(key=lambda match: (match.distance_m, match.place.id))
        return found

    def _candidates(
        self, origin: Coordinates | None, way: Way | None, radius_m: float
    ) -> list[Place]:
        """All places by ID, or those in the band of latitude that can be near."""
        if way is not None:
            south, north = way.latitudes
        elif origin is not None:
            south = north = origin.latitude
        else:
            return self._by_id
        reach = radius_m / 111_000  # One degree of latitude is over 111 km.
        start = bisect_left(self._latitudes, south - reach)
        end = bisect_right(self._latitudes, north + reach)
        return self._by_latitude[start:end]
