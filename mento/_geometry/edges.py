"""Free edges of the slab, as lines in plan.

A free edge is a line: a point on it and the unit normal that points into the
slab. That is what a slab outline will hand over when one exists, skewed and
finite edges included, so the constructions already read edges this way. For
now only lines parallel to the faces of the column are accepted, on one of its
four sides; anything else is refused by name.

Same conventions as :mod:`mento._geometry.lines`: plain floats in one length
unit, origin at the column centroid, axes parallel to the column faces.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import hypot, isfinite
from typing import Collection, Dict

from mento._geometry.lines import XY

#: The normal into the slab for an edge on each side of the column: the slab
#: lies back towards the column.
_INWARD: Dict[str, XY] = {"+x": (-1.0, 0.0), "-x": (1.0, 0.0), "+y": (0.0, -1.0), "-y": (0.0, 1.0)}

#: The sides a free edge may face, in the order results report them.
SIDES = tuple(_INWARD)


def _check_side(side: str) -> None:
    if side not in _INWARD:
        raise ValueError(f"Unknown side {side!r}: a free edge faces one of {', '.join(SIDES)}.")


@dataclass(frozen=True)
class FreeEdge:
    """A free edge of the slab, as a line.

    Attributes:
        point: Any point on the edge line.
        inward: The unit normal to the line, pointing into the slab.
        side: The side of the column the edge faces, ``"+x"``, ``"-x"``,
            ``"+y"`` or ``"-y"``; it must agree with ``inward``.
    """

    point: XY
    inward: XY
    side: str

    def __post_init__(self) -> None:
        if not all(isfinite(value) for value in (*self.point, *self.inward)):
            raise ValueError(f"A free edge needs finite coordinates, got point={self.point}, inward={self.inward}.")
        _check_side(self.side)
        if abs(hypot(*self.inward) - 1.0) > 1e-12:
            raise ValueError(f"The inward normal of a free edge must be a unit vector, got {self.inward}.")
        if self.inward not in _INWARD.values():
            raise NotImplementedError(
                f"Free edges that are not parallel to the column faces are not supported yet: "
                f"inward normal {self.inward}."
            )
        if self.inward != _INWARD[self.side]:
            raise ValueError(
                f"An edge on side {self.side!r} has the slab towards the column, inward normal "
                f"{_INWARD[self.side]}, got {self.inward}."
            )

    @classmethod
    def from_face(cls, side: str, distance: float, c_x: float, c_y: float) -> FreeEdge:
        """The edge ``distance`` beyond one face of a ``c_x × c_y`` column centred at the origin.

        ``"+x"`` at ``distance = e`` is the line ``x = c_x/2 + e``, with the slab
        on its −x side. ``distance = 0`` is an edge flush with the face.

        Args:
            side: ``"+x"``, ``"-x"``, ``"+y"`` or ``"-y"``.
            distance: From the column face to the edge, ``≥ 0``.
            c_x: Column side along x, ``> 0``.
            c_y: Column side along y, ``> 0``.
        """
        _check_side(side)
        if not (isfinite(distance) and distance >= 0):
            raise ValueError(f"The distance from the face to the {side} edge must be finite and >= 0, got {distance}.")
        if not all(isfinite(size) and size > 0 for size in (c_x, c_y)):
            raise ValueError(f"The column sides must be finite and > 0, got c_x={c_x}, c_y={c_y}.")
        n_x, n_y = _INWARD[side]
        level = (c_x if n_x else c_y) / 2 + distance
        # + 0.0 turns the -0.0 of the zero coordinate into 0.0
        return cls((-n_x * level + 0.0, -n_y * level + 0.0), (n_x, n_y), side)

    @property
    def origin_distance(self) -> float:
        """How far the edge line lies from the origin, positive when the origin is inside the slab."""
        return -(self.inward[0] * self.point[0] + self.inward[1] * self.point[1])

    def beyond(self, point: XY) -> float:
        """How far ``point`` lies past the edge, out of the slab; negative inside it."""
        return -(self.inward[0] * (point[0] - self.point[0]) + self.inward[1] * (point[1] - self.point[1]))


def refuse_strip(reached: Collection[str]) -> None:
    """Refuse a governing contour that runs to two opposite free edges.

    Between them the slab is a strip, or the tip of one, and fails in one-way
    shear across its width. A punching ratio would say nothing about that.
    """
    if any(f"+{axis}" in reached and f"-{axis}" in reached for axis in "xy"):
        raise NotImplementedError(
            "The critical section runs to two opposite free edges: there the slab works as a strip, not in "
            "two-way shear. Check one-way shear across it; no punching ratio is given."
        )
