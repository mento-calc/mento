"""Where a critical section leaves the slab when a notch cuts the free edge it runs to.

Same conventions as :mod:`mento._geometry.lines`: plain floats in one length unit, origin at the
column centroid.
"""

from __future__ import annotations

from math import dist
from typing import Sequence

from mento._geometry.contours import OffsetContour
from mento._geometry.lines import XY, Segment, vertices
from mento._geometry.openings import Void, shaded, subtract_shadows

_NORMALS: dict[str, XY] = {"+x": (1.0, 0.0), "+y": (0.0, 1.0), "-x": (-1.0, 0.0), "-y": (0.0, -1.0)}


def _lit(segment: Segment, notches: Sequence[Void]) -> float:
    """The length of ``segment`` out of the shadow of the notches."""
    try:
        return sum(dist(a, b) for a, b in subtract_shadows([segment], notches))
    except ValueError:
        return 0.0


def shortest_exits(contour: OffsetContour, side: str, front: float, notches: Sequence[Void]) -> OffsetContour | None:
    """End each leg of ``contour`` at the edge on ``side`` or at a notch in it, whichever is shorter.

    ``contour`` has straight corners and runs to the free edge on ``side``. Instead of going on to
    the edge, a leg can turn at the corner and follow the front of the section, ``front`` from the
    origin, up to the shadow of the first notch. Each leg chooses by itself, so one may end at a
    notch and the other at the edge.

    Returns:
        The contour with its shortest legs, or ``None`` when no notch opens the front, which leaves
        the closed front as a section of its own.
    """
    n = _NORMALS[side]
    t = (-n[1], n[0])

    def plan(along: float, across: float) -> XY:
        return along * n[0] + across * t[0], along * n[1] + across * t[1]

    out = [x * n[0] + y * n[1] for x, y in contour.region]
    aside = [x * t[0] + y * t[1] for x, y in contour.region]
    back, edge, low, high = min(out), max(out), min(aside), max(aside)
    if front >= edge:
        return None
    # The first shadow met on the front from each of its ends, as a share of its length.
    gaps = [
        [(lo, v) for v in notches if (lo := (s := shaded(plan(front, a), plan(front, b), v.tangents()))[0]) < s[1]]
        for a, b in ((low, high), (high, low))
    ]
    if not gaps[0]:
        return None

    normals = {name: normal for name, normal in _NORMALS.items() if name in contour.reached}
    has_leg = [(-t[0], -t[1]) not in normals.values(), t not in normals.values()]
    ends: list[float | None] = []
    steps = []
    for k, (corner, sense) in enumerate(((low, 1), (high, -1))):
        share, notch = min(gaps[k], key=lambda gap: gap[0])
        stub = share * (high - low)
        to_edge = _lit((plan(front, corner), plan(edge, corner)), notches)
        ends.append(corner + sense * stub if has_leg[k] and stub < to_edge else None)
        # Past the front the region of a turned leg starts at its side of the notch.
        centre, half = notch.x * t[0] + notch.y * t[1], notch.reach()[0 if t[0] else 1]
        steps.append(min(max(centre - sense * half, low), high))

    def leg(corner: float, end: float | None) -> list[XY]:
        return [plan(edge, corner)] if end is None else [plan(front, end), plan(front, corner)]

    lower, upper = leg(low, ends[0]), leg(high, ends[1])
    line = (upper if has_leg[1] else []) + [plan(back, high), plan(back, low)] + (lower[::-1] if has_leg[0] else [])
    segments = tuple((a, b) for a, b in zip(line, line[1:]) if a != b)

    turned = [end is not None for end in ends]
    inner = [plan(back, high), plan(back, low)]
    if turned[0] and (turned[1] or not has_leg[1]) or turned[1] and not has_leg[0]:
        # No leg gets to the edge, so nothing past the front counts as loaded inside.
        region = [*inner, plan(front, low), plan(front, high)]
    elif turned[0]:
        region = [*inner, plan(front, low), plan(front, steps[0]), plan(edge, steps[0]), plan(edge, high)]
    elif turned[1]:
        region = [*inner, plan(edge, low), plan(edge, steps[1]), plan(front, steps[1]), plan(front, high)]
    else:
        region = list(contour.region)
    return OffsetContour(segments, vertices(segments), 1, contour.reached, contour.fits, tuple(region))
