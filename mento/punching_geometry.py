"""Geometric properties of punching shear critical sections.

All lengths must use the same unit. Inputs and outputs are plain floats.
The caller defines the perimeter and supplies the effective depth.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import asin, atan2, copysign, cos, hypot, inf, isclose, isfinite, pi, sin, ulp
from typing import List, Literal, Sequence, Tuple
from shapely import line_merge
from shapely.affinity import rotate, translate
from shapely.geometry import LineString, MultiLineString, MultiPoint, MultiPolygon, Point, Polygon, box
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

XY = Tuple[float, float]
Segment = Tuple[XY, XY]
Shape = Literal["rectangular", "circular"]


@dataclass(frozen=True)
class PunchingPerimeterCandidate:
    """A candidate contour and its reached free slab edges.

    perimeter is the contour before reductions due to openings.
    reached_edges stores the slab edge segments where the contour ends,
    using the same coordinates and length unit as the perimeter.
    """

    perimeter: LineString | MultiLineString
    reached_edges: Tuple[Segment, ...] = ()


@dataclass(frozen=True)
class PunchingSectionProperties:
    """Properties of a punching shear critical section.

    J_x and J_y include in-plane and through-depth contributions.
    J_xy has no through-depth contribution.
    """

    b_0: float
    A_c: float
    x_g: float
    y_g: float
    J_x_plan: float
    J_y_plan: float
    dJ_x: float
    dJ_y: float
    J_x: float
    J_y: float
    J_xy: float
    vertices: Tuple[XY, ...]
    segments: Tuple[Segment, ...]
    parts: int

    def arms(self, point: XY) -> XY:
        """Signed distances from the section centroid."""
        return (point[0] - self.x_g, point[1] - self.y_g)

    @property
    def extents(self) -> XY:
        """Overall widths along x and y."""
        xs = [p[0] for p in self.vertices]
        ys = [p[1] for p in self.vertices]
        return (max(xs) - min(xs), max(ys) - min(ys))

    def scaled(self, factor: float) -> "PunchingSectionProperties":
        """The same section with every length multiplied by ``factor``."""

        def xy(point: XY) -> XY:
            return (point[0] * factor, point[1] * factor)

        return PunchingSectionProperties(
            b_0=self.b_0 * factor,
            A_c=self.A_c * factor**2,
            x_g=self.x_g * factor,
            y_g=self.y_g * factor,
            J_x_plan=self.J_x_plan * factor**4,
            J_y_plan=self.J_y_plan * factor**4,
            dJ_x=self.dJ_x * factor**4,
            dJ_y=self.dJ_y * factor**4,
            J_x=self.J_x * factor**4,
            J_y=self.J_y * factor**4,
            J_xy=self.J_xy * factor**4,
            vertices=tuple(xy(point) for point in self.vertices),
            segments=tuple((xy(a), xy(b)) for a, b in self.segments),
            parts=self.parts,
        )

    @property
    def lines(self) -> Tuple[Tuple[XY, ...], ...]:
        """The contour as polylines, one for each part the openings leave."""
        found: List[List[XY]] = []
        for a, b in self.segments:
            if found and found[-1][-1] == a:
                found[-1].append(b)
            else:
                found.append([a, b])
        return tuple(tuple(line) for line in found)


@dataclass(frozen=True)
class NodeSection:
    """One critical section of a node, with what a design code asks about it.

    Plain floats in the units of ``properties``: ``PunchingNode`` gives mm.
    ``offset`` is measured from what the section goes around: the support, its
    capital, or the outermost legs of the shear reinforcement.

    ``widths`` are the overall widths of the contour along x and y before the
    openings take their shadow out: an opening makes a stretch ineffective, it
    does not make the section narrower. ``loaded`` are the sides along x and y
    of the area the slab sits on, the column or the capital cut at the free
    edges; a circle gives its diameter twice. ``free_edges`` counts the free
    edges the contour runs to: 0 when the slab goes on all around it, 1 or 2
    when it ends at them, whatever the ``position`` declared for the column.

    ``edges`` names those free edges by side and ``bounds`` is the loaded area
    as ``(xmin, ymin, xmax, ymax)``. ``whole_length`` and ``whole_centroid`` are
    those of the contour with no opening, so what differs from ``properties`` is
    what the openings take. ``enclosed`` is the slab area inside the contour, up
    to the free edges.
    """

    around: Literal["support", "capital", "reinforcement"]
    offset: float
    d: float
    properties: PunchingSectionProperties
    widths: XY
    loaded: XY
    free_edges: int
    edges: Tuple[str, ...]
    bounds: Tuple[float, float, float, float]
    whole_length: float
    whole_centroid: XY
    enclosed: float

    def scaled(self, factor: float) -> "NodeSection":
        """The same section with every length multiplied by ``factor``."""
        return replace(
            self,
            offset=self.offset * factor,
            d=self.d * factor,
            properties=self.properties.scaled(factor),
            widths=(self.widths[0] * factor, self.widths[1] * factor),
            loaded=(self.loaded[0] * factor, self.loaded[1] * factor),
            bounds=(
                self.bounds[0] * factor,
                self.bounds[1] * factor,
                self.bounds[2] * factor,
                self.bounds[3] * factor,
            ),
            whole_length=self.whole_length * factor,
            whole_centroid=(self.whole_centroid[0] * factor, self.whole_centroid[1] * factor),
            enclosed=self.enclosed * factor**2,
        )


def clip_segments(segments: Sequence[Segment], axis: int, limit: float, side: int) -> Tuple[Segment, ...]:
    """The stretches of ``segments`` on one side of a line square to an axis.

    ``axis`` is 0 for the line x = ``limit`` and 1 for y = ``limit``. With
    ``side`` 1 what is left lies at or below the limit, with -1 at or above it.
    """
    left: List[Segment] = []
    for a, b in segments:
        inside_a, inside_b = (side * (point[axis] - limit) <= 0 for point in (a, b))
        if not inside_a and not inside_b:
            continue
        if inside_a and inside_b:
            left.append((a, b))
            continue
        t = (limit - a[axis]) / (b[axis] - a[axis])
        cut = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        left.append((a, cut) if inside_a else (cut, b))
    return tuple(left)


def first_moment(segments: Sequence[Segment], axis: int, at: float) -> float:
    """Length times distance to a line, added up without sign along straight segments.

    The line is x = ``at`` for ``axis`` 0 and y = ``at`` for 1. A segment that
    crosses the line counts on both sides of it.
    """
    total = 0.0
    for a, b in segments:
        first, second = a[axis] - at, b[axis] - at
        length = hypot(b[0] - a[0], b[1] - a[1])
        if first * second >= 0:
            total += length * abs(first + second) / 2
        else:
            total += length * (first**2 + second**2) / (2 * (abs(first) + abs(second)))
    return total


def section_properties(segments: Sequence[Segment], d: float, parts: int = 1) -> PunchingSectionProperties:
    """Calculate properties by integrating along straight segments.

    Lengths use the input unit, A_c its square, and J its fourth power.
    Through-depth terms retain the projection rule of the local development:
    dJ_x = (d**3 / 12) * sum(abs(delta_y)), and likewise for dJ_y.
    """
    segments = tuple(segments)
    if not segments:
        raise ValueError("A critical section needs at least one segment.")
    if not isfinite(d) or d <= 0:
        raise ValueError("Effective depth must be finite and greater than zero.")

    # 1. Perimeter length and centroid.
    length = sx = sy = 0.0
    for (x1, y1), (x2, y2) in segments:
        if not all(isfinite(value) for value in (x1, y1, x2, y2)):
            raise ValueError("Segment coordinates must be finite.")
        ell = hypot(x2 - x1, y2 - y1)
        length += ell
        sx += ell * (x1 + x2) / 2
        sy += ell * (y1 + y2) / 2

    if length <= 0:
        raise ValueError("The critical perimeter must have positive length.")

    x_g, y_g = sx / length, sy / length

    # 2. In-plane integrals about the section centroid.
    j_x = j_y = j_xy = proj_y = proj_x = 0.0
    for (x1, y1), (x2, y2) in segments:
        ell = hypot(x2 - x1, y2 - y1)
        u1, v1 = x1 - x_g, y1 - y_g
        u2, v2 = x2 - x_g, y2 - y_g

        j_x += ell / 3 * (v1 * v1 + v1 * v2 + v2 * v2)
        j_y += ell / 3 * (u1 * u1 + u1 * u2 + u2 * u2)
        j_xy += ell / 6 * (2 * u1 * v1 + u1 * v2 + u2 * v1 + 2 * u2 * v2)
        proj_y += abs(y2 - y1)
        proj_x += abs(x2 - x1)

    j_x, j_y, j_xy = d * j_x, d * j_y, d * j_xy

    # 3. Through-depth contributions, kept separate for review.
    dj_x = d**3 / 12 * proj_y
    dj_y = d**3 / 12 * proj_x

    # 4. Unique vertices for subsequent stress evaluations.
    vertices: List[XY] = []
    for a, b in segments:
        for point in (a, b):
            rounded = (round(point[0], 9), round(point[1], 9))
            if rounded not in vertices:
                vertices.append(rounded)

    return PunchingSectionProperties(
        b_0=length,
        A_c=length * d,
        x_g=x_g,
        y_g=y_g,
        J_x_plan=j_x,
        J_y_plan=j_y,
        dJ_x=dj_x,
        dJ_y=dj_y,
        J_x=j_x + dj_x,
        J_y=j_y + dj_y,
        J_xy=j_xy,
        vertices=tuple(vertices),
        segments=segments,
        parts=parts,
    )


def _check_column(c_x: float, c_y: float, column_shape: Shape) -> None:
    """Refuse plan dimensions that describe no column."""
    if not all(isfinite(value) and value > 0 for value in (c_x, c_y)):
        raise ValueError("Column dimensions must be finite and positive.")
    if column_shape not in ("rectangular", "circular"):
        raise ValueError("Column shape must be 'rectangular' or 'circular'.")
    if column_shape == "circular" and c_x != c_y:
        raise ValueError("A circular column has one diameter: c_x and c_y must be equal.")


def _circle(radius: float, quad_segs: int) -> LineString:
    """A closed polygonal circle whose four axis points are exact.

    A contour that reaches a free edge is opened at those points, so they
    cannot carry the roundoff of a sine.
    """
    coords: List[XY] = []
    for quadrant, (c, s) in enumerate(((1, 0), (0, 1), (-1, 0), (0, -1))):
        coords.append((radius * c, radius * s))
        for i in range(1, quad_segs):
            angle = (quadrant + i / quad_segs) * pi / 2
            coords.append((radius * cos(angle), radius * sin(angle)))
    return LineString([*coords, coords[0]])


def column_offset_perimeter(
    c_x: float,
    c_y: float,
    offset: float,
    *,
    corner_style: Literal["sharp", "round"] = "sharp",
    quad_segs: int = 32,
    column_shape: Shape = "rectangular",
) -> LineString:
    """Offset a column centered at the origin.

    All lengths use the same unit. The result is a closed contour,
    without cuts for slab edges or openings.
    Rounded corners use quad_segs straight segments per quarter circle.
    A circular column takes its diameter as c_x and c_y; its contour is a
    circle whatever the corner style.
    """
    _check_column(c_x, c_y, column_shape)

    if not isfinite(offset) or offset < 0:
        raise ValueError("Offset must be finite and nonnegative.")

    if corner_style not in ("sharp", "round"):
        raise ValueError("Corner style must be 'sharp' or 'round'.")

    if isinstance(quad_segs, bool) or not isinstance(quad_segs, int) or quad_segs < 1:
        raise ValueError("quad_segs must be a positive integer.")

    if column_shape == "circular":
        return _circle(c_x / 2 + offset, quad_segs)

    column = box(-c_x / 2, -c_y / 2, c_x / 2, c_y / 2)

    expanded = column.buffer(
        offset,
        join_style="mitre" if corner_style == "sharp" else "round",
        quad_segs=quad_segs,
    )

    return LineString(expanded.exterior.coords)


def segments_of(perimeter: LineString | MultiLineString) -> List[Segment]:
    """Extract 2D segments without closing or joining separate lines."""
    lines: Sequence[LineString]

    if isinstance(perimeter, LineString):
        lines = [perimeter]
    elif isinstance(perimeter, MultiLineString):
        lines = list(perimeter.geoms)
    else:
        raise TypeError("Expected a LineString or MultiLineString.")

    segments: List[Segment] = []

    for line in lines:
        coords = list(line.coords)

        if any(len(point) != 2 for point in coords):
            raise ValueError("Perimeter coordinates must be two-dimensional.")

        for p1, p2 in zip(coords, coords[1:]):
            a = (float(p1[0]), float(p1[1]))
            b = (float(p2[0]), float(p2[1]))

            if a != b:
                segments.append((a, b))

    return segments


def clip_perimeter_to_slab(
    perimeter: LineString | MultiLineString,
    slab_outline: Polygon,
) -> LineString | MultiLineString:
    """Keep perimeter lines inside a slab with free exterior edges.

    Both geometries must be 2D and use the same origin and length unit.
    The slab polygon must have no holes; openings are handled separately.
    This only clips: it does not extend lines or select critical candidates.
    """
    if not isinstance(perimeter, (LineString, MultiLineString)):
        raise TypeError("Perimeter must be a LineString or MultiLineString.")

    if not isinstance(slab_outline, Polygon):
        raise TypeError("Slab outline must be a Polygon.")

    if slab_outline.is_empty or not slab_outline.is_valid:
        raise ValueError("Slab outline must be a nonempty valid polygon.")

    if len(slab_outline.interiors) > 0:
        raise ValueError("Define openings separately from the slab outline.")

    if any(g.has_z or g.has_m for g in (perimeter, slab_outline)):
        raise ValueError("Both geometries must be two-dimensional.")

    if not perimeter.is_valid:
        raise ValueError("Perimeter geometry must be valid.")

    clipped = perimeter.intersection(slab_outline)
    clipped = clipped.difference(slab_outline.boundary)
    merged = line_merge(clipped)

    return LineString() if merged.is_empty else merged


def candidate_fits_length_limit(
    c_x: float,
    c_y: float,
    offset: float,
    *,
    max_length: float | None = None,
    face_gap_x: float | None = None,
    face_gap_y: float | None = None,
    corner_style: Literal["sharp", "round"] = "sharp",
    quad_segs: int = 32,
    column_shape: Shape = "rectangular",
) -> bool:
    """Check a candidate's length before building its contour.

    Selected edges are parallel to the column faces, at most one per axis.
    Gaps are measured from column faces; None means no edge on that axis
    is selected for this candidate. Round corners use polygonal arcs.
    No length limit is applied when max_length is None. This does not
    check whether a candidate fits the slab or is admissible under a code.
    """
    _check_column(c_x, c_y, column_shape)

    if not isfinite(offset) or offset < 0:
        raise ValueError("Offset must be finite and nonnegative.")

    for gap in (face_gap_x, face_gap_y):
        if gap is not None and (not isfinite(gap) or gap < 0):
            raise ValueError("Face gaps must be finite and nonnegative.")

    if max_length is not None and (not isfinite(max_length) or max_length < 0):
        raise ValueError("Maximum length must be finite and nonnegative.")

    if corner_style not in ("sharp", "round"):
        raise ValueError("Corner style must be 'sharp' or 'round'.")

    if isinstance(quad_segs, bool) or not isinstance(quad_segs, int) or quad_segs < 1:
        raise ValueError("quad_segs must be a positive integer.")

    if column_shape == "circular":
        # A circle is a point offset by its radius: one rule serves both shapes.
        radius = c_x / 2
        c_x = c_y = 0.0
        offset += radius
        face_gap_x = None if face_gap_x is None else face_gap_x + radius
        face_gap_y = None if face_gap_y is None else face_gap_y + radius
        corner_style = "round"

    corner_length = 2 * offset
    if corner_style == "round":
        corner_length = offset * (2 * quad_segs * sin(pi / (4 * quad_segs)))

    if face_gap_x is not None and face_gap_y is not None:
        length = c_x + c_y + face_gap_x + face_gap_y + corner_length
    elif face_gap_x is not None:
        length = 2 * c_x + c_y + 2 * face_gap_x + 2 * corner_length
    elif face_gap_y is not None:
        length = c_x + 2 * c_y + 2 * face_gap_y + 2 * corner_length
    else:
        length = 2 * (c_x + c_y) + 4 * corner_length

    if not isfinite(length):
        raise ValueError("Candidate length exceeds the finite numeric range.")

    return max_length is None or length <= max_length or isclose(length, max_length, rel_tol=1e-12, abs_tol=0.0)


def edge_perimeter_candidate(
    c_x: float,
    c_y: float,
    offset: float,
    edge: Segment,
    *,
    corner_style: Literal["sharp", "round"] = "sharp",
    quad_segs: int = 32,
    column_shape: Shape = "rectangular",
) -> PunchingPerimeterCandidate:
    """Build an open contour reaching one free slab edge.

    The column is centered at the origin. The edge must be horizontal or
    vertical, outside or on a column face, and long enough to contain both
    contour endpoints. All coordinates use the same unit. The two legs run
    square to the edge: from the column face, or from the axis of a
    circular column, where the arc is already square to it.
    Other slab edges, openings and candidate selection are handled later.
    """
    closed = column_offset_perimeter(
        c_x, c_y, offset, corner_style=corner_style, quad_segs=quad_segs, column_shape=column_shape
    )

    if len(edge) != 2 or any(len(point) != 2 for point in edge):
        raise ValueError("An edge needs two 2D endpoints.")
    if not all(isfinite(value) for point in edge for value in point):
        raise ValueError("Edge coordinates must be finite.")

    (x1, y1), (x2, y2) = edge
    if x1 == x2 and y1 != y2:
        axis = 0
    elif y1 == y2 and x1 != x2:
        axis = 1
    else:
        raise ValueError("The edge must be nonzero and axis-aligned.")

    edge_coordinate = edge[0][axis]
    half_size = (c_x, c_y)[axis] / 2
    if abs(edge_coordinate) < half_size:
        raise ValueError("The edge cannot cross the column interior.")

    # Open the closed offset where its straight legs start, not at the edge.
    start = 0.0 if column_shape == "circular" else half_size
    sign = 1 if edge_coordinate > 0 else -1
    xmin, ymin, xmax, ymax = closed.bounds
    margin = max(c_x, c_y, offset)
    limits = [xmin - margin, ymin - margin, xmax + margin, ymax + margin]
    limits[axis + 2 if sign > 0 else axis] = sign * start
    if not all(isfinite(value) for value in limits):
        raise ValueError("Geometry exceeds the finite numeric range.")

    opened = clip_perimeter_to_slab(closed, box(*limits))
    if not isinstance(opened, LineString) or opened.is_empty or opened.is_closed:
        raise ValueError("Could not construct a single open contour.")

    # Extend the two terminal straight legs from the face to the free edge.
    coords = [list(point) for point in opened.coords]
    low, high = sorted((edge[0][1 - axis], edge[1][1 - axis]))
    for point in (coords[0], coords[-1]):
        if not low <= point[1 - axis] <= high:
            raise ValueError("The edge must contain both contour endpoints.")
        point[axis] = edge_coordinate

    return PunchingPerimeterCandidate(
        perimeter=LineString(coords),
        reached_edges=(edge,),
    )


def corner_perimeter_candidate(
    c_x: float,
    c_y: float,
    offset: float,
    vertical_edge: Segment,
    horizontal_edge: Segment,
    *,
    corner_style: Literal["sharp", "round"] = "sharp",
    quad_segs: int = 32,
    column_shape: Shape = "rectangular",
) -> PunchingPerimeterCandidate:
    """Build an open contour reaching two adjacent free slab edges.

    The column is centered at the origin. The edges must share a corner
    endpoint and lie outside or on the column faces.
    Each edge must contain its contour endpoint. All lengths use the
    same unit. Other boundaries, openings and selection are not handled.
    """
    closed = column_offset_perimeter(
        c_x, c_y, offset, corner_style=corner_style, quad_segs=quad_segs, column_shape=column_shape
    )
    edges = (vertical_edge, horizontal_edge)
    faces = []

    for axis, edge in enumerate(edges):
        if len(edge) != 2 or any(len(point) != 2 for point in edge):
            raise ValueError("Each edge needs two 2D endpoints.")
        if not all(isfinite(value) for point in edge for value in point):
            raise ValueError("Edge coordinates must be finite.")
        if edge[0][axis] != edge[1][axis] or edge[0][1 - axis] == edge[1][1 - axis]:
            raise ValueError("Provide a nonzero vertical edge and a horizontal edge.")

        coordinate = edge[0][axis]
        half_size = (c_x, c_y)[axis] / 2
        if abs(coordinate) < half_size:
            raise ValueError("Edges cannot cross the column interior.")
        start = 0.0 if column_shape == "circular" else half_size
        faces.append((start if coordinate > 0 else -start, coordinate > 0))

    corner = (vertical_edge[0][0], horizontal_edge[0][1])
    if corner not in vertical_edge or corner not in horizontal_edge:
        raise ValueError("The edges must share their corner endpoint.")

    # Open the offset where both straight legs start, before extending them.
    xmin, ymin, xmax, ymax = closed.bounds
    margin = max(c_x, c_y, offset)
    limits = [xmin - margin, ymin - margin, xmax + margin, ymax + margin]
    for axis, (face, positive) in enumerate(faces):
        limits[axis + 2 if positive else axis] = face
    if not all(isfinite(value) for value in limits):
        raise ValueError("Geometry exceeds the finite numeric range.")

    opened = clip_perimeter_to_slab(closed, box(*limits))
    if not isinstance(opened, LineString) or opened.is_empty or opened.is_closed:
        raise ValueError("Could not construct a single open contour.")

    # Each end reaches a different edge; preserve the opposite corner.
    coords = [list(point) for point in opened.coords]
    for axis, edge in enumerate(edges):
        ends = [i for i in (0, -1) if coords[i][axis] == faces[axis][0]]
        if len(ends) != 1:
            raise ValueError("Could not identify the end facing each edge.")
        point = coords[ends[0]]
        low, high = sorted((edge[0][1 - axis], edge[1][1 - axis]))
        if not low <= point[1 - axis] <= high:
            raise ValueError("Each edge must contain its contour endpoint.")
        point[axis] = edge[0][axis]

    return PunchingPerimeterCandidate(
        perimeter=LineString(coords),
        reached_edges=edges,
    )


def candidate_fits_slab(
    candidate: PunchingPerimeterCandidate,
    slab_outline: Polygon,
) -> bool:
    """Check whether a complete candidate fits the actual slab.

    The contour must remain inside, with no length along a free edge.
    Recorded reached edges must belong to the slab boundary.
    All exterior slab edges are assumed free; openings are separate.
    This is a geometric check, not a design-code admissibility check.
    """
    perimeter = candidate.perimeter
    clipped = clip_perimeter_to_slab(perimeter, slab_outline)

    if perimeter.is_empty or not perimeter.equals(clipped):
        return False

    return all(slab_outline.boundary.covers(LineString(edge)) for edge in candidate.reached_edges)


def rectangular_slab_perimeter_candidates(
    c_x: float,
    c_y: float,
    offset: float,
    slab_outline: Polygon,
    *,
    corner_style: Literal["sharp", "round"] = "sharp",
    quad_segs: int = 32,
    max_length: float | None = None,
    column_shape: Shape = "rectangular",
) -> List[PunchingPerimeterCandidate]:
    """Generate closed, one-edge and adjacent-edge punching candidates.

    The slab is an axis-aligned rectangle and so is the column, unless it is
    circular; the column is centered at the origin and fully inside/on the
    slab. All slab edges are free, with no holes. Lengths use one common unit.
    No length limit is inferred. This does not select a governing section.
    Opposite-edge and three/four-edge configurations are not generated.
    An empty list means no supported candidate passed, not a safe design.
    """
    closed = column_offset_perimeter(
        c_x, c_y, offset, corner_style=corner_style, quad_segs=quad_segs, column_shape=column_shape
    )
    interior = PunchingPerimeterCandidate(perimeter=closed)
    interior_fits = candidate_fits_slab(interior, slab_outline)

    xmin, ymin, xmax, ymax = slab_outline.bounds
    if not slab_outline.equals(box(xmin, ymin, xmax, ymax)):
        raise ValueError("This generator requires an axis-aligned rectangular slab.")
    if not slab_outline.covers(box(-c_x / 2, -c_y / 2, c_x / 2, c_y / 2)):
        raise ValueError("The slab must contain the complete column footprint.")

    left: Segment = ((xmin, ymin), (xmin, ymax))
    right: Segment = ((xmax, ymin), (xmax, ymax))
    bottom: Segment = ((xmin, ymin), (xmax, ymin))
    top: Segment = ((xmin, ymax), (xmax, ymax))

    combinations: List[Tuple[Segment | None, Segment | None]] = [(None, None)]
    combinations.extend((edge, None) for edge in (left, right))
    combinations.extend((None, edge) for edge in (bottom, top))
    combinations.extend((v, h) for v in (left, right) for h in (bottom, top))

    candidates: List[PunchingPerimeterCandidate] = []
    for vertical, horizontal in combinations:
        gap_x = None if vertical is None else abs(vertical[0][0]) - c_x / 2
        gap_y = None if horizontal is None else abs(horizontal[0][1]) - c_y / 2
        if not candidate_fits_length_limit(
            c_x,
            c_y,
            offset,
            max_length=max_length,
            face_gap_x=gap_x,
            face_gap_y=gap_y,
            corner_style=corner_style,
            quad_segs=quad_segs,
            column_shape=column_shape,
        ):
            continue

        # Check expected bounds before building: finite edges must reach the ends.
        bounds = list(closed.bounds)
        for axis, edge in enumerate((vertical, horizontal)):
            if edge is not None:
                coordinate = edge[0][axis]
                bounds[axis + 2 if coordinate > 0 else axis] = coordinate
        if bounds[0] < xmin or bounds[1] < ymin or bounds[2] > xmax or bounds[3] > ymax:
            continue

        if vertical is None and horizontal is None:
            if interior_fits:
                candidates.append(interior)
            continue
        elif vertical is not None and horizontal is not None:
            candidate = corner_perimeter_candidate(
                c_x,
                c_y,
                offset,
                vertical,
                horizontal,
                corner_style=corner_style,
                quad_segs=quad_segs,
                column_shape=column_shape,
            )
        else:
            edge = vertical if vertical is not None else horizontal
            assert edge is not None
            candidate = edge_perimeter_candidate(
                c_x,
                c_y,
                offset,
                edge,
                corner_style=corner_style,
                quad_segs=quad_segs,
                column_shape=column_shape,
            )

        if candidate_fits_slab(candidate, slab_outline):
            candidates.append(candidate)

    return candidates


def rectangular_opening_shadow_angles(
    x: float,
    y: float,
    b: float,
    h: float,
    *,
    rotation: float = 0.0,
) -> Tuple[float, float]:
    """Return the tangent angular interval of a rectangular opening.

    The center (x, y) is measured from the column center in global axes.
    Dimensions b and h follow the opening's local axes. All lengths must
    use the same unit. Rotation is in radians, counterclockwise about
    the opening center; zero keeps its sides aligned with the global axes.

    Return (start, end) in global radians, counterclockwise from +x,
    with 0 < end - start < pi. Angles may lie outside [-pi, pi].
    Containment or contact with the origin, including numerically
    indistinguishable contact, is rejected. This does not check overlap
    with the column footprint or design-code proximity limits.
    """
    if not all(isfinite(value) for value in (x, y, b, h, rotation)):
        raise ValueError("Opening coordinates, dimensions and rotation must be finite.")
    if b <= 0 or h <= 0:
        raise ValueError("Opening dimensions must be positive.")

    # Express the opening center in its local axes, keeping the origin
    # at the column center. The rectangle is axis-aligned in this frame.
    c, s = cos(rotation), sin(rotation)
    local_x = x * c + y * s
    local_y = -x * s + y * c
    xmin, xmax = local_x - b / 2, local_x + b / 2
    ymin, ymax = local_y - h / 2, local_y + h / 2

    if not all(isfinite(value) for value in (xmin, xmax, ymin, ymax)) or not xmin < xmax or not ymin < ymax:
        raise ValueError("Opening bounds cannot be represented at this numeric scale.")

    # Allow for floating-point roundoff when testing contact with the origin.
    tolerance = 8 * ulp(max(abs(x), abs(y), b, h))
    if abs(local_x) <= b / 2 + tolerance and abs(local_y) <= h / 2 + tolerance:
        raise ValueError("The opening contains or touches the column center within numeric precision.")

    local_reference = atan2(local_y, local_x)
    relative_angles = [
        (atan2(py, px) - local_reference + pi) % (2 * pi) - pi for px in (xmin, xmax) for py in (ymin, ymax)
    ]
    global_reference = atan2(y, x)
    start = global_reference + min(relative_angles)
    end = global_reference + max(relative_angles)
    if not 0 < end - start < pi:
        raise ValueError("Opening tangents cannot be resolved at this numeric scale.")
    return start, end


def circular_opening_shadow_angles(
    x: float,
    y: float,
    radius: float,
) -> Tuple[float, float]:
    """Return the tangent angular interval of a circular opening.

    The center (x, y) is measured from the column center in global axes.
    All lengths must use the same unit. Return (start, end) in radians,
    counterclockwise from +x, with 0 < end - start < pi. Angles may lie
    outside [-pi, pi]. Rotation does not affect a circular opening.

    Containment or contact with the origin, including numerically
    indistinguishable contact, is rejected. This does not check overlap
    with the column footprint or design-code proximity limits.
    """
    if not all(isfinite(value) for value in (x, y, radius)):
        raise ValueError("Opening coordinates and radius must be finite.")
    if radius <= 0:
        raise ValueError("Opening radius must be positive.")

    distance = hypot(x, y)
    if not isfinite(distance):
        raise ValueError("Opening distance cannot be represented at this numeric scale.")

    tolerance = 8 * ulp(max(distance, radius))
    if distance - radius <= tolerance:
        raise ValueError("The opening contains or touches the column center within numeric precision.")

    center_angle = atan2(y, x)
    half_angle = asin(radius / distance)
    start = center_angle - half_angle
    end = center_angle + half_angle
    if not 0 < end - start < pi:
        raise ValueError("Opening tangents cannot be resolved at this numeric scale.")
    return start, end


def subtract_opening_shadow(
    perimeter: LineString | MultiLineString,
    start: float,
    end: float,
) -> LineString | MultiLineString:
    """Remove the angular shadow of an opening from a perimeter.

    The shadow starts at the column center (0, 0). Angles are in radians,
    measured counterclockwise from global +x, with 0 < end - start < pi.
    They may lie outside [-pi, pi]. The input geometry must be valid and 2D.

    Return a new linear geometry, possibly disconnected or empty. Do not
    close the remaining paths or alter the original perimeter. Opening
    proximity limits and design-code applicability are checked elsewhere.
    """
    if not isinstance(perimeter, (LineString, MultiLineString)):
        raise TypeError("Perimeter must be a LineString or MultiLineString.")
    if perimeter.has_z or perimeter.has_m:
        raise ValueError("Perimeter coordinates must be two-dimensional.")
    if not perimeter.is_valid:
        raise ValueError("Perimeter geometry must be valid.")
    if not all(isfinite(angle) for angle in (start, end)):
        raise ValueError("Shadow angles must be finite.")

    width = end - start
    if not 0 < width < pi:
        raise ValueError("The shadow must have an angular width between zero and pi.")
    if perimeter.is_empty:
        return LineString()

    # Enclose the entire perimeter within a circle centered at the origin.
    xmin, ymin, xmax, ymax = perimeter.bounds
    radius = hypot(max(abs(xmin), abs(xmax)), max(abs(ymin), abs(ymax)))
    reach = 2 * radius
    if not isfinite(reach) or reach <= 0:
        raise ValueError("Shadow extent cannot be represented at this numeric scale.")

    # The middle point keeps both outer chords beyond the enclosing circle,
    # even when the angular width approaches pi.
    middle = start + width / 2
    shadow = Polygon(
        [
            (0.0, 0.0),
            (reach * cos(start), reach * sin(start)),
            (reach * cos(middle), reach * sin(middle)),
            (reach * cos(end), reach * sin(end)),
        ]
    )
    if not shadow.is_valid:
        raise ValueError("The shadow polygon could not be constructed.")

    reduced = perimeter.difference(shadow)
    merged = line_merge(reduced)
    return LineString() if merged.is_empty else merged


def _slab_up_to(far: float, edge_x: float | None, edge_y: float | None) -> Polygon:
    """The slab from its free edges, at signed coordinates, to ``far`` on the other sides."""
    x = (-far, far) if edge_x is None else (-far, edge_x) if edge_x > 0 else (edge_x, far)
    y = (-far, far) if edge_y is None else (-far, edge_y) if edge_y > 0 else (edge_y, far)
    return box(x[0], y[0], x[1], y[1])


def perimeter_candidates_near_edges(
    c_x: float,
    c_y: float,
    offset: float,
    *,
    edge_x: float | None = None,
    edge_y: float | None = None,
    corner_style: Literal["sharp", "round"] = "sharp",
    quad_segs: int = 32,
    column_shape: Shape = "rectangular",
) -> List[PunchingPerimeterCandidate]:
    """Generate the contours of a column with at most one free edge along each axis.

    edge_x and edge_y are the signed coordinates of those edges, negative on the
    -x and -y sides, None where the slab goes on. The column is centered at the origin; lengths use one unit.
    The slab is closed far away only so the generator has an outline to work
    in, and no contour reaching those sides is returned.
    """
    _check_column(c_x, c_y, column_shape)
    if not isfinite(offset) or offset < 0:
        raise ValueError("Offset must be finite and nonnegative.")
    # Two lengths typed in different units can miss each other by a few ulps, and a
    # column flush with its edge would then stick out of the slab.
    if edge_x is not None and isclose(abs(edge_x), c_x / 2, rel_tol=1e-9):
        edge_x = copysign(c_x / 2, edge_x)
    if edge_y is not None and isclose(abs(edge_y), c_y / 2, rel_tol=1e-9):
        edge_y = copysign(c_y / 2, edge_y)

    far = 10 * (c_x + c_y + offset)
    slab = _slab_up_to(far, edge_x, edge_y)
    candidates = rectangular_slab_perimeter_candidates(
        c_x,
        c_y,
        offset,
        slab,
        corner_style=corner_style,
        quad_segs=quad_segs,
        column_shape=column_shape,
    )

    def is_free(edge: Segment) -> bool:
        (x1, y1), (x2, y2) = edge
        return (edge_x is not None and x1 == x2 == edge_x) or (edge_y is not None and y1 == y2 == edge_y)

    return [candidate for candidate in candidates if all(is_free(edge) for edge in candidate.reached_edges)]


def _drawn_out(shape: Polygon, dx: float, dy: float) -> Polygon:
    """The shape and the way it sweeps along a vector."""
    return unary_union([shape, translate(shape, dx, dy)]).convex_hull


def _bare_stretches(points: Sequence[XY], steel: Polygon, offset: float, gap: float) -> Polygon | MultiPolygon:
    """What a contour at ``offset`` from ``steel`` loses for running more than half a gap from any leg.

    ``steel`` is the hull of the legs and the support, and the distance to a leg
    is measured along its outline. A corner of it with no leg takes its arc out.
    """
    corners = list(orient(steel).exterior.coords)[:-1]
    tie = 1e-6 * offset
    out, near = [], []
    for a, b in zip(corners, [*corners[1:], corners[0]]):
        length = hypot(b[0] - a[0], b[1] - a[1])
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        side = [((x - a[0]) * ux + (y - a[1]) * uy, (y - a[1]) * ux - (x - a[0]) * uy) for x, y in points]
        at = sorted(along for along, off in side if abs(off) <= tie and -tie <= along <= length + tie)
        near.append((at[0], length - at[-1]) if at else (inf, inf))
        ends = [-gap / 2, *at, length + gap / 2]
        for first, last in zip(ends, ends[1:]):
            low, high = first + gap / 2, last - gap / 2
            if high - low > tie:
                # Counterclockwise, the outside is to the right.
                deep = 2 * offset
                out.append(
                    Polygon(
                        [
                            (a[0] + ux * t + uy * w, a[1] + uy * t - ux * w)
                            for t, w in ((low, 0.0), (high, 0.0), (high, deep), (low, deep))
                        ]
                    )
                )
    for k, corner in enumerate(corners):
        if min(near[k][0], near[k - 1][1]) > gap / 2 + tie:
            out.append(Point(corner).buffer(offset * (1 + 1e-6)))
    return unary_union(out)


def enclosing_perimeter_candidates(
    points: Sequence[XY],
    support: Polygon,
    offset: float,
    *,
    edge_x: float | None = None,
    edge_y: float | None = None,
    corner_style: Literal["straight", "round"] = "straight",
    quad_segs: int = 32,
    gap: float | None = None,
) -> List[PunchingPerimeterCandidate]:
    """Generate the contours at a distance from a set of legs and the support they surround.

    The section past the last row of a shear reinforcement. ``"straight"`` is
    the polygon around the points ``offset`` from each leg along x and along y:
    sides ``offset`` past the outermost legs, joined by diagonals that pass the
    legs at the corners closer than that. ``"round"`` keeps the whole contour
    ``offset`` away, with arcs, and is longer.

    With a ``gap``, the round contour breaks where two neighbouring outermost
    legs are farther apart: it goes on half a gap past each of them.

    Closed where it fits before the free edges, given by their signed
    coordinates, and open towards them, square to the edge.
    """
    if not isfinite(offset) or offset <= 0:
        raise ValueError("Offset must be finite and greater than zero.")
    if corner_style not in ("straight", "round"):
        raise ValueError(f"corner_style must be 'straight' or 'round', got {corner_style!r}")
    if gap is not None and corner_style != "round":
        raise ValueError("gap goes with the round contour.")
    inside = [*points, *((x, y) for x, y in support.exterior.coords)]
    if corner_style == "straight":
        moves = ((offset, 0.0), (-offset, 0.0), (0.0, offset), (0.0, -offset))
        around = MultiPoint([(x + dx, y + dy) for x, y in inside for dx, dy in moves]).convex_hull
    else:
        around = MultiPoint(inside).convex_hull.buffer(offset, quad_segs=quad_segs)
    core = MultiPoint(inside).convex_hull
    xmin, ymin, xmax, ymax = around.bounds
    far = 10 * max(xmax - xmin, ymax - ymin)
    slab_inside = _slab_up_to(far, edge_x, edge_y)

    candidates = []
    for to_x in (False,) if edge_x is None else (False, True):
        for to_y in (False,) if edge_y is None else (False, True):
            opened, steel, reached = around, core, []
            if edge_x is not None:
                if to_x:
                    opened, steel = (_drawn_out(shape, copysign(2 * far, edge_x), 0) for shape in (opened, steel))
                    reached.append(((edge_x, -far), (edge_x, far)))
                elif (xmax if edge_x > 0 else -xmin) > abs(edge_x):
                    continue
            if edge_y is not None:
                if to_y:
                    opened, steel = (_drawn_out(shape, 0, copysign(2 * far, edge_y)) for shape in (opened, steel))
                    reached.append(((-far, edge_y), (far, edge_y)))
                elif (ymax if edge_y > 0 else -ymin) > abs(edge_y):
                    continue
            contour = LineString(opened.exterior.coords)
            if reached:
                contour = line_merge(contour.intersection(slab_inside))
            if gap is not None:
                contour = line_merge(contour.difference(_bare_stretches(points, steel, offset, gap)))
            candidates.append(PunchingPerimeterCandidate(perimeter=contour, reached_edges=tuple(reached)))
    return candidates


def wall_end_perimeter(
    thickness: float,
    length: float,
    offset: float,
    *,
    corner_style: Literal["sharp", "round"] = "sharp",
    quad_segs: int = 32,
) -> LineString:
    """Build the open contour around the end of a long wall.

    The wall runs towards -x. length is the stretch of wall that takes part,
    measured from its end; the contour covers that stretch of both faces and
    turns around the end. The origin is the center of the loaded rectangle,
    length by thickness. How long that stretch is belongs to the design rule,
    not to this function.
    """
    reach = thickness + offset
    back_face: Segment = ((-length / 2, -reach), (-length / 2, reach))
    return edge_perimeter_candidate(
        length, thickness, offset, back_face, corner_style=corner_style, quad_segs=quad_segs
    ).perimeter


def wall_corner_perimeter(
    length: float,
    offset: float,
    *,
    corner_style: Literal["sharp", "round"] = "sharp",
    quad_segs: int = 32,
) -> LineString:
    """Build the open contour around the outer corner of two long walls.

    The walls run towards -x and -y from their outer vertex. length is the
    stretch of each outer face that takes part, measured from the vertex.
    The origin is the center of the length by length square whose +x, +y
    corner is that vertex. The wall thickness does not enter.
    """
    inner, reach = -length / 2, length + offset
    return corner_perimeter_candidate(
        length,
        length,
        offset,
        ((inner, inner), (inner, reach)),
        ((inner, inner), (reach, inner)),
        corner_style=corner_style,
        quad_segs=quad_segs,
    ).perimeter


def plan_outline(
    shape: Shape,
    x: float,
    y: float,
    b: float,
    h: float,
    *,
    rotation: float = 0.0,
) -> Polygon:
    """Return the area a column, a capital or an opening covers in plan.

    (x, y) is its center and rotation is in radians, counterclockwise. A
    circle takes its diameter as b. Lengths use one common unit.
    """
    if shape == "circular":
        return Point(x, y).buffer(b / 2, quad_segs=64)
    return rotate(box(x - b / 2, y - h / 2, x + b / 2, y + h / 2), rotation, use_radians=True)


def longest_visible(line: LineString, hidden: Sequence[XY], bands: Sequence[Polygon] = ()) -> float:
    """The longest stretch of a line with no shadow of an opening and no band over it.

    ``hidden`` are the (start, end) angles of the shadows seen from the origin.
    """
    left: LineString | MultiLineString = line
    for start, end in hidden:
        left = subtract_opening_shadow(left, start, end)
    for band in bands:
        left = left.difference(band)
    return float(max((piece.length for piece in getattr(left, "geoms", [left])), default=0.0))


def shortest_perimeter(
    candidates: Sequence[PunchingPerimeterCandidate],
    shadows: Sequence[XY] = (),
) -> Tuple[PunchingPerimeterCandidate, LineString | MultiLineString]:
    """The shortest candidate once the opening shadows are taken out, and what is left of it.

    shadows are (start, end) angles seen from the origin. Between contours
    of equal length the one that reaches more free edges is returned: its
    centroid is the farthest from the column.
    """
    if not candidates:
        raise ValueError("No contour fits the slab around this support.")
    best, left, best_length = candidates[0], LineString(), inf
    for candidate in candidates:
        perimeter = candidate.perimeter
        for start, end in shadows:
            perimeter = subtract_opening_shadow(perimeter, start, end)
        same = isclose(perimeter.length, best_length, rel_tol=1e-9)
        more_edges = len(candidate.reached_edges) > len(best.reached_edges)
        if more_edges if same else perimeter.length < best_length:
            best, left, best_length = candidate, perimeter, perimeter.length
    if left.is_empty:
        raise ValueError("The openings leave no critical perimeter around this support.")
    return best, left
