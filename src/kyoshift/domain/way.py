"""A line of straight pieces, and where a point lies beside it."""

import math
from collections.abc import Sequence

from kyoshift.domain.geo import EARTH_RADIUS_M
from kyoshift.domain.models import Coordinates

METRES = math.radians(1) * EARTH_RADIUS_M


class Way:
    def __init__(self, points: Sequence[Coordinates]) -> None:
        """At least two points. Within 10 km a flat map is exact enough."""
        self._middle = points[0]
        self._east = METRES * math.cos(math.radians(points[0].latitude))
        flat = [self._flat(point) for point in points]
        self._pieces: list[tuple[float, float, float, float, float]] = []
        self.length_m = 0.0
        for (x, y), (next_x, next_y) in zip(flat, flat[1:], strict=False):
            self._pieces.append((x, y, next_x - x, next_y - y, self.length_m))
            self.length_m += math.hypot(next_x - x, next_y - y)
        latitudes = [point.latitude for point in points]
        self.latitudes = (min(latitudes), max(latitudes))

    def _flat(self, point: Coordinates) -> tuple[float, float]:
        return (
            (point.longitude - self._middle.longitude) * self._east,
            (point.latitude - self._middle.latitude) * METRES,
        )

    def locate(self, point: Coordinates) -> tuple[float, float]:
        """How far from the line, and how far along it; the first of equal places."""
        px, py = self._flat(point)
        best = (math.inf, 0.0)
        for x, y, dx, dy, before in self._pieces:
            length = dx * dx + dy * dy
            part = ((px - x) * dx + (py - y) * dy) / length if length else 0.0
            part = min(1.0, max(0.0, part))
            away = math.hypot(px - x - part * dx, py - y - part * dy)
            if away < best[0]:
                best = (away, before + part * math.sqrt(length))
        return best
