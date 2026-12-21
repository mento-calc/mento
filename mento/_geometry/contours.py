"""The contour at a distance around a rectangle, open where it runs to free edges.

This is the shape of a critical section around a rectangular column: each
face moved out by the offset, with straight or round corners, and cut open
where legs run on to free edges of the slab. The offset, the corner style and
which edges the legs reach are the caller's choice; this module only builds
the shape and never picks among candidates.

Same conventions as :mod:`mento._geometry.lines`: plain floats in one length
unit, origin at the column centroid, x and y along the column faces.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite, pi, sin
from typing import Collection, Dict, List, Sequence, Set, Tuple

from mento._geometry.edges import SIDES, FreeEdge
from mento._geometry.lines import XY, Segment, vertices

#: The outward normal of each side of the rectangle.
_OUTWARD: Dict[str, XY] = {"+x": (1.0, 0.0), "-x": (-1.0, 0.0), "+y": (0.0, 1.0), "-y": (0.0, -1.0)}

#: The corners of the rectangle counter-clockwise, from the (+x, −y) one, each
#: as the side before it and the side after it.
_CORNERS = (("-y", "+x"), ("+x", "+y"), ("+y", "-x"), ("-x", "-y"))


@dataclass(frozen=True)
class OffsetContour:
    """A contour around a rectangle, as built; plain floats.

    Attributes:
        segments: The contour, piece after piece, each running counter-clockwise
            around the rectangle.
        vertices: Its distinct vertices, the ends of the legs included.
        pieces: How many separate pieces it has: 2 when it runs to two
            opposite edges and no third, 1 otherwise (a ring, a U, an L, or
            the one side left between three edges).
        reached: The sides whose free edges its legs run to, in ``SIDES``
            order; empty for the closed ring.
        fits: ``False`` when part of it lies past a declared free edge it
            does not run to, that is, off the slab. A point on the edge line
            counts as on the slab.
        region: The boundary of the region it encloses, counter-clockwise: the
            inside of the ring, or the region between the contour and the
            edges it runs to.
    """

    segments: Tuple[Segment, ...]
    vertices: Tuple[XY, ...]
    pieces: int
    reached: Tuple[str, ...]
    fits: bool
    region: Tuple[XY, ...]


def rectangle_offset(
    c_x: float,
    c_y: float,
    offset: float,
    *,
    corners: str,
    chords: int = 32,
    edges: Sequence[FreeEdge] = (),
    reach: Collection[str] = (),
    chamfer: float = 0.0,
) -> OffsetContour:
    """The contour ``offset`` away from a ``c_x × c_y`` rectangle centred at the origin.

    Each side of the rectangle moves out by ``offset``. With ``"straight"``
    corners the moved sides meet at right angles; with ``"round"`` ones, quarter
    circles of radius ``offset`` around the rectangle's corners join them, each
    drawn as ``chords`` chords with their ends on the arc.

    A side that faces a reached free edge is left out, and the two sides next
    to it run on straight, as legs, until they meet the edge line. A round
    corner next to a reached edge goes with it, so the legs leave the face of
    the rectangle straight and meet the edge at right angles: EN 1992-1-1:2004
    Fig. 6.15 (p. 99). With straight corners it is ACI 318-19 §22.6.4.1, the
    minimum b_o, whose commentary R22.6.4 says the critical perimeter near an
    edge or a corner "may extend to the edge of the slab" (SI printed p. 412);
    Fig. R22.6.4.3 draws it (printed p. 415).

    Args:
        c_x: Side of the rectangle along x, ``> 0``.
        c_y: Side along y, ``> 0``.
        offset: Distance from the rectangle to the contour, ``≥ 0``.
        corners: ``"straight"`` or ``"round"``.
        chords: Chords per quarter circle, ``≥ 1``, for round corners.
        edges: Every declared free edge, at most one per side. Those not
            reached decide whether the contour fits.
        reach: The sides of the edges the legs run to.
        chamfer: Trim along both legs at each unreached straight corner.

    Raises:
        ValueError: On a size that is not finite and positive, an unknown
            corner style or side, a reached side with no declared edge, two
            edges on one side, an edge through the rectangle, or all four
            sides reached, which leaves no contour.
        TypeError: On an edge that is not a :class:`FreeEdge`.
    """
    if not all(isfinite(size) and size > 0 for size in (c_x, c_y)):
        raise ValueError(f"The rectangle sides must be finite and > 0, got c_x={c_x}, c_y={c_y}.")
    if not (isfinite(offset) and offset >= 0):
        raise ValueError(f"The offset must be finite and >= 0, got {offset}.")
    if corners not in ("straight", "round"):
        raise ValueError(f"Corners are 'straight' or 'round', got {corners!r}.")
    if isinstance(chords, bool) or not isinstance(chords, int) or chords < 1:
        raise ValueError(f"The chords per quarter circle must be an integer >= 1, got {chords!r}.")

    if not (0 <= chamfer <= offset) or (chamfer and corners != "straight"):
        raise ValueError("Chamfer needs straight corners and a trim between zero and the offset.")
    tol = 1e-9 * max(c_x, c_y, offset)
    half = {"+x": c_x / 2, "-x": c_x / 2, "+y": c_y / 2, "-y": c_y / 2}
    by_side = _edges_by_side(edges, half, tol)
    reached = _reached_sides(reach, by_side)

    # How far each side of the contour lies from the centroid: on the edge
    # line where it is reached, at the offset elsewhere.
    far = {side: by_side[side].origin_distance if side in reached else half[side] + offset for side in SIDES}

    # The boundary of the enclosed region, counter-clockwise, and for each of
    # its points whether the stretch that leaves it lies on a reached edge.
    ring: List[XY] = []
    on_edge: List[bool] = []
    for before, after in _CORNERS:
        if chamfer and not reached & {before, after}:
            ring.append(_point(before, far[before], after, far[after] - chamfer))
            ring.append(_point(before, far[before] - chamfer, after, far[after]))
            on_edge.extend((False, False))
        elif corners == "round" and offset > 0 and not reached & {before, after}:
            for k in range(chords + 1):
                # sin on both sides, so the ends of the arc are exact
                ring.append(
                    _point(
                        before,
                        half[before] + offset * sin((chords - k) * pi / (2 * chords)),
                        after,
                        half[after] + offset * sin(k * pi / (2 * chords)),
                    )
                )
                on_edge.append(False)
        else:
            ring.append(_point(before, far[before], after, far[after]))
            on_edge.append(after in reached)

    runs = _runs(ring, on_edge)
    segments = tuple(segment for run in runs for segment in run)
    points = vertices(segments)
    fits = all(edge.beyond(point) <= tol for side, edge in by_side.items() if side not in reached for point in points)
    return OffsetContour(
        segments=segments,
        vertices=points,
        pieces=len(runs),
        reached=tuple(side for side in SIDES if side in reached),
        fits=fits,
        region=tuple(ring),
    )


def _point(side_a: str, far_a: float, side_b: str, far_b: float) -> XY:
    """The point ``far_a`` out along the outward normal of ``side_a`` and ``far_b`` along that of ``side_b``."""
    (a_x, a_y), (b_x, b_y) = _OUTWARD[side_a], _OUTWARD[side_b]
    return (far_a * a_x + far_b * b_x, far_a * a_y + far_b * b_y)


def _edges_by_side(edges: Sequence[FreeEdge], half: Dict[str, float], tol: float) -> Dict[str, FreeEdge]:
    by_side: Dict[str, FreeEdge] = {}
    for edge in edges:
        if not isinstance(edge, FreeEdge):
            raise TypeError(f"Free edges must be FreeEdge, got {edge!r}.")
        if edge.side in by_side:
            raise ValueError(f"Two free edges declared on side {edge.side!r}; declare one per side.")
        if edge.origin_distance < half[edge.side] - tol:
            raise ValueError(
                f"The {edge.side} free edge passes through the rectangle: it lies {edge.origin_distance} "
                f"from the centroid, inside the face at {half[edge.side]}."
            )
        by_side[edge.side] = edge
    return by_side


def _reached_sides(reach: Collection[str], by_side: Dict[str, FreeEdge]) -> Set[str]:
    if isinstance(reach, str):
        raise ValueError(f"reach is a collection of sides, such as ('+x',), got the string {reach!r}.")
    reached = set(reach)
    for side in reached:
        if side not in SIDES:
            raise ValueError(f"Unknown side {side!r} to reach: a free edge faces one of {', '.join(SIDES)}.")
        if side not in by_side:
            raise ValueError(f"The contour is asked to reach side {side!r}, but no free edge is declared there.")
    if len(reached) == len(SIDES):
        raise ValueError("Running to free edges on all four sides leaves no contour.")
    return reached


def _runs(ring: List[XY], on_edge: List[bool]) -> List[Tuple[Segment, ...]]:
    """The stretches of the closed ``ring`` that do not lie on a reached edge, each as a run of segments."""
    count = len(ring)
    # Start right after a stretch on an edge, so that no run wraps around.
    start = on_edge.index(True) + 1 if True in on_edge else 0
    runs: List[Tuple[Segment, ...]] = []
    current: List[Segment] = []
    for step in range(count):
        i = (start + step) % count
        if on_edge[i]:
            if current:
                runs.append(tuple(current))
            current = []
        else:
            current.append((ring[i], ring[(i + 1) % count]))
    if current:
        runs.append(tuple(current))
    return runs
