"""The blocks of the Heian capital, and which one a point is in."""

import math
from typing import Literal

from pydantic import Field

from kyoshift.domain.geo import EARTH_RADIUS_M
from kyoshift.domain.models import Coordinates, Name, Record, SourceMetadata

# The middle of the widest street, Suzaku Avenue, is up to 42 m from a block.
STREET_M = 45
METRES = math.radians(1) * EARTH_RADIUS_M


class HeianBlock(Record):
    name: Name
    corners: list[Coordinates] = Field(min_length=3)


class BlockSnapshot(Record):
    source: SourceMetadata
    original_sha256: list[str]
    blocks: list[HeianBlock] = Field(min_length=1)

    def __len__(self) -> int:
        return len(self.blocks)


class HeianAddress(Record):
    status: Literal["inside", "nearest", "none"]
    name: str | None = None
    distance_m: float | None = None


Point = tuple[float, float]


def _to_edge(a: Point, b: Point) -> float:
    """From the origin to the line between two points."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    along = -(a[0] * dx + a[1] * dy) / length if length else 0
    along = min(1.0, max(0.0, along))
    return math.hypot(a[0] + along * dx, a[1] + along * dy)


def _distance(corners: list[Point]) -> float:
    """From the origin to a block, or 0 inside it."""
    inside = False
    edges = list(zip(corners, corners[1:] + corners[:1], strict=True))
    for a, b in edges:
        if (a[1] > 0) != (b[1] > 0) and a[0] - a[1] * (b[0] - a[0]) / (b[1] - a[1]) > 0:
            inside = not inside
    return 0 if inside else min(_to_edge(a, b) for a, b in edges)


def heian_address(snapshot: BlockSnapshot, origin: Coordinates) -> HeianAddress:
    """The block at a point, or the nearest one when the point is on a street."""
    # The capital is 5 km across: a flat map around the point is exact enough.
    east = METRES * math.cos(math.radians(origin.latitude))
    best: tuple[float, str] | None = None
    for block in snapshot.blocks:
        corners = [
            (
                (corner.longitude - origin.longitude) * east,
                (corner.latitude - origin.latitude) * METRES,
            )
            for corner in block.corners
        ]
        if min(abs(y) for _, y in corners) > 1000:
            continue  # Blocks are about 120 m wide.
        found = (_distance(corners), block.name)
        best = min(best, found) if best else found
    if best is None or best[0] > STREET_M:
        return HeianAddress(status="none")
    status: Literal["inside", "nearest"] = "nearest" if best[0] else "inside"
    return HeianAddress(status=status, name=best[1], distance_m=round(best[0], 1))
