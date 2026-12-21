"""Integrals over a region in plan, by Green's theorem.

The region is a simple polygon, such as the slab inside a critical section.
Same conventions as :mod:`mento._geometry.lines`: plain floats in one length
unit that the caller picks.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Sequence

from mento._geometry.lines import XY


@dataclass(frozen=True)
class RegionProperties:
    """Area and centroid of a closed region in plan, such as the slab inside a critical section."""

    area: float
    x_c: float
    y_c: float


def region_properties(vertices: Sequence[XY]) -> RegionProperties:
    """Area and centroid of a simple polygon, by Green's theorem.

    Args:
        vertices: The boundary, in order, without repeating the first vertex.
            Either orientation; the area comes back positive.
    """
    if len(vertices) < 3:
        raise ValueError("A region needs at least three vertices.")
    if not all(isfinite(x) and isfinite(y) for x, y in vertices):
        raise ValueError("Region coordinates must be finite.")
    # Keep products at the scale of the polygon even far from the origin.
    x_0, y_0 = vertices[0]
    local = [(x - x_0, y - y_0) for x, y in vertices]
    twice_area = c_x = c_y = 0.0
    for (x_1, y_1), (x_2, y_2) in zip(local, local[1:] + local[:1]):
        cross = x_1 * y_2 - x_2 * y_1
        twice_area += cross
        c_x += (x_1 + x_2) * cross
        c_y += (y_1 + y_2) * cross
    if twice_area == 0.0:
        raise ValueError("The region encloses no area.")
    return RegionProperties(abs(twice_area) / 2, x_0 + c_x / (3 * twice_area), y_0 + c_y / (3 * twice_area))
