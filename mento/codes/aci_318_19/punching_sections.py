"""Locate critical sections, then deduct shadows. ACI 318-19 §§8.2.4–5 and 22.6.4."""

from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import combinations
import math
from typing import TYPE_CHECKING, Sequence

from mento._geometry.contours import rectangle_offset
from mento._geometry.edges import SIDES, FreeEdge, refuse_strip
from mento._geometry.lines import Segment, XY, vertices, line_properties, width
from mento._geometry.notches import shortest_exits
from mento._geometry.openings import Void, subtract_shadows, void_integrals
from mento.punching_perimeter import PerimeterFloats
from mento.punching_results import rotated
from mento.units import Quantity

if TYPE_CHECKING:
    from mento.punching import PunchingNode


@dataclass(frozen=True)
class SectionGeometry:
    name: str
    d: float
    sides: XY
    perimeter: PerimeterFloats
    lengths: tuple[float, ...]
    gross: tuple[Segment, ...]
    active: tuple[int, ...]
    # Sides given up to openings in place of their tangents, and the openings behind them.
    given_up: tuple[str, ...] = ()
    as_edge: tuple[int, ...] = ()
    # The openings of as_edge that the section around the column does not touch.
    beyond: tuple[int, ...] = ()


def _length(value: Quantity | None, unit: str, *, positive: bool = True) -> float:
    if not isinstance(value, Quantity) or not value.check("[length]"):
        raise ValueError("Give a length with units for each opening or thickening dimension and required span.")
    x = float(value.to(unit).magnitude)
    if not math.isfinite(x) or (positive and x <= 0):
        raise ValueError("Dimensions must be positive and coordinates finite.")
    return x


def _clearance(node: PunchingNode, v: Void, b: float, h: float) -> float:
    if node.loaded_column.shape == "circular":
        return v.gap(0.0, 0.0) - b / 2
    return v.gap(b, h)


def _box(x: float, y: float, a: float, b: float, angle: float) -> Void:
    """A rectangular opening. A whole number of quarter turns leaves it parallel to the axes."""
    turns = angle / (math.pi / 2)
    if math.isclose(turns, round(turns), abs_tol=1e-12):
        return Void(x, y, b, a) if round(turns) % 2 else Void(x, y, a, b)
    return Void(x, y, a, b, angle=angle)


def _holes(node: PunchingNode, unit: str, b: float, h: float, limits: dict[str, float]) -> list[Void]:
    """The openings in the axes of the column, where the section is built."""
    holes = []
    turn = node.turn()
    for op in node.openings:
        x, y = _length(op.x, unit, positive=False), _length(op.y, unit, positive=False)
        if turn:
            x, y = rotated(x, y, -turn)
        if op.shape == "rectangular":
            angle = float(op.rotation.to("radian").magnitude) - turn
            v = _box(x, y, _length(op.b, unit) / 2, _length(op.h, unit) / 2, angle)
        elif op.shape == "circular":
            r = _length(op.diameter, unit) / 2
            v = Void(x, y, r, r, True)
        else:
            raise ValueError("Unknown opening shape.")
        # An opening may touch the column. The margin is for sizes typed in different units.
        if _clearance(node, v, b * (1 - 1e-9), h * (1 - 1e-9)) <= 0:
            raise ValueError("An opening cannot overlap the column.")
        if any(_near(v, side) >= bound for side, bound in limits.items()):
            raise ValueError("An opening lies past a free edge, out of the slab.")
        if len(_cut_edges(v, limits)) > 1:
            raise NotImplementedError("An opening over the corner of two free edges needs a separate model.")
        holes.append(v)
    return holes


def opening_clearances(node: PunchingNode, unit: str) -> list[float]:
    """From the faces of a rectangular column to each opening."""
    column = node.loaded_column
    b, h = _length(column.b, unit), _length(column.h, unit)
    face = column.face_distances(unit)
    limits = {side: face[side] + _length(g, unit, positive=False) for side, g in node.edges.items()}
    return [_clearance(node, void, b, h) for void in _holes(node, unit, b, h, limits)]


def _near(v: Void, side: str) -> float:
    """From O to the line parallel to ``side`` that leaves the whole opening behind it."""
    a, b = v.reach()
    centre, half = (v.x, a) if side[1] == "x" else (v.y, b)
    return (centre if side[0] == "+" else -centre) - half


def _cut_edges(v: Void, limits: dict[str, float]) -> tuple[str, ...]:
    """The free edges an opening reaches, and so makes a notch in."""
    a, b = v.reach()
    return tuple(s for s, bound in limits.items() if _near(v, s) + 2 * (a if s[1] == "x" else b) >= bound)


def _opposite(sides: set[str]) -> bool:
    return any({"+" + axis, "-" + axis} <= sides for axis in "xy")


def _cuts(holes: list[Void], active: tuple[int, ...], faces: dict[str, float]) -> list[dict[str, float]]:
    """The straight lines that can stand for openings, by side and distance from O.

    The first choice has none and leaves every opening to its tangents.
    """
    lines = {s: sorted({z for i in active if (z := _near(holes[i - 1], s)) >= faces[s] * (1 - 1e-9)}) for s in SIDES}
    single = [{s: z} for s in SIDES for z in lines[s]]

    def behind(cut: dict[str, float]) -> set[int]:
        return {i for i in active for s, z in cut.items() if _near(holes[i - 1], s) >= z}

    # A second line is of use only for an opening that the first one leaves out.
    pairs = [
        {**one, **two}
        for one, two in combinations(single, 2)
        if not _opposite({*one, *two}) and {*one} != {*two} and behind(one) - behind(two) and behind(two) - behind(one)
    ]
    return [{}, *single, *pairs]


def _effective(p: PerimeterFloats, holes: list[Void], shading: list[Void]) -> PerimeterFloats:
    """Project from O. Only the physical void footprint is unloaded."""
    if not holes:
        return p
    kept = subtract_shadows(p.segments, shading)
    xs, ys = zip(*p.vertices)
    area, sx, sy = void_integrals(holes, (min(xs), max(xs), min(ys), max(ys)))
    if area < 0 or area >= p.enclosed_area:
        raise ValueError("Invalid remaining loaded area.")
    if kept == p.segments and not area:
        return p
    lines = line_properties(kept)
    if (lines.I_x * lines.I_y - lines.I_xy**2) <= 1e-12 * max(lines.I_x, lines.I_y) ** 2:
        raise ValueError("Degenerate resisting perimeter after opening deductions.")
    remaining = p.enclosed_area - area
    centroid = tuple((c * p.enclosed_area - m) / remaining for c, m in zip(p.enclosed_centroid, (sx, sy), strict=True))
    pieces = sum(1 for i, seg in enumerate(kept) if seg[0] != kept[i - 1][1])
    return replace(
        p,
        segments=kept,
        vertices=vertices(kept),
        pieces=max(1, pieces),
        length=lines.length,
        x_G=lines.x_g,
        y_G=lines.y_g,
        I_x=lines.I_x,
        I_y=lines.I_y,
        I_xy=lines.I_xy,
        Q_xx=lines.Q_xx,
        Q_yy=lines.Q_yy,
        Q_xy=lines.Q_xy,
        proj_x=lines.proj_x,
        proj_y=lines.proj_y,
        width_x=width(kept, (1.0, 0.0)),
        width_y=width(kept, (0.0, 1.0)),
        enclosed_area=remaining,
        enclosed_centroid=(centroid[0], centroid[1]),
    )


def _candidates(
    unit: str,
    sides: XY,
    shift: XY,
    limits: dict[str, float],
    depth: float,
    cut: dict[str, float],
    voids: Sequence[Void] = (),
) -> list[tuple[float, PerimeterFloats]]:
    """Build around the actual loaded rectangle and express all points back in column axes.

    The section always runs to a line of ``cut``. Of the free edges it reaches any subset where it fits.
    Among ``voids``, one that makes a notch in an edge gives the section another way out of the slab.
    Each section comes with the length to choose it by, less what the notches take.
    """
    notches = {s: found for s in limits if s not in cut and (found := [v for v in voids if s in _cut_edges(v, limits)])}
    limits = {**limits, **cut}
    b, h = sides
    cx, cy = shift
    offsets = {"+x": cx + b / 2, "-x": -cx + b / 2, "+y": cy + h / 2, "-y": -cy + h / 2}
    edges = [FreeEdge.from_face(k, max(0.0, value - offsets[k]), b, h) for k, value in limits.items()]

    def move(pt: XY) -> XY:
        return pt[0] + cx, pt[1] + cy

    options: list[tuple[tuple[str, ...], float, PerimeterFloats]] = []
    opened: set[str] = set()
    for reach in (chosen for size in range(len(limits) + 1) for chosen in combinations(limits, size)):
        if len(reach) == 4 or not {*cut} <= {*reach}:
            continue
        c = rectangle_offset(b, h, depth / 2, corners="straight", edges=edges, reach=reach)
        if not c.fits:
            continue
        shifted = replace(
            c,
            segments=tuple((move(a), move(z)) for a, z in c.segments),
            vertices=tuple(map(move, c.vertices)),
            region=tuple(map(move, c.region)),
        )
        ways = {s: shortest_exits(shifted, s, offsets[s] + depth / 2, notches[s]) for s in reach if s in notches}
        turned = [way for way in ways.values() if way is not None]
        if len(turned) > 1:
            raise NotImplementedError("Notches in two free edges next to the column need a separate model.")
        p = PerimeterFloats.of(turned[0] if turned else shifted, unit)
        opened |= {s for s, way in ways.items() if way is not None}
        shading = [v for found in notches.values() for v in found]
        lit = line_properties(subtract_shadows(p.segments, shading)).length if shading else p.length
        options.append((reach, lit, p))
    # A notch that opens the front leaves no closed front there: its two stretches are ways out already.
    options = [option for option in options if opened <= {*option[0]}]
    if not options:
        raise ValueError("No fitting critical perimeter.")
    return [(lit, p) for _, lit, p in options]


def _round_sections(
    node: PunchingNode, unit: str, diameter: float, d: float, limits: dict[str, float]
) -> list[SectionGeometry]:
    """Research model with perpendicular end legs. No shadow or step on a curved section."""
    if node.capital is not None or node.openings:
        raise NotImplementedError("Use equivalent_square for circular columns with openings or capitals.")
    if len({side[1] for side in limits}) != len(limits):
        raise NotImplementedError("Opposite free edges need column_model equivalent_square on a circular column.")
    radius = (diameter + d) / 2
    options = [
        PerimeterFloats.round_section(radius, {k: limits[k] for k in reach}, unit)
        for reach in node.free_edge_subsets()
        if all(k in reach or bound >= radius for k, bound in limits.items())
    ]
    lengths = tuple(p.length for p in options)
    return [
        SectionGeometry("column", d, (diameter, diameter), p, lengths, p.segments, ())
        for p in options
        if math.isclose(p.length, min(lengths), rel_tol=1e-12)
    ]


def _given_up(p: PerimeterFloats, cut: dict[str, float], limits: dict[str, float], located: float) -> PerimeterFloats:
    """Report the free edges of the slab apart from the sides left to openings."""
    if not cut:
        return p
    return replace(p, edges_reached=tuple(s for s in p.edges_reached if s in limits), located_length=located)


def _level(
    name: str,
    unit: str,
    sides: XY,
    shift: XY,
    limits: dict[str, float],
    depth: float,
    holes: list[Void],
    active: tuple[int, ...],
) -> list[tuple[SectionGeometry, ...]]:
    """The readings of §22.6.4.3 for the section around one loaded area, any of which may be used.

    The first deducts the shadow of every opening between its tangents. Each other one gives a side
    of the section up to the openings on it. Where they reach the section that is the free edge of
    Fig. R22.6.4.3. Where they do not, losing the side is less than an edge there would take, and it
    keeps the result from jumping when an opening moves away.
    """
    (b, h), (cx, cy) = sides, shift
    faces = {"+x": cx + b / 2, "-x": -cx + b / 2, "+y": cy + h / 2, "-y": -cy + h / 2}
    readings: list[tuple[SectionGeometry, ...]] = []
    refused = None
    gross: tuple[Segment, ...] = ()
    located = 0.0
    for cut in _cuts(holes, active, faces):
        behind = {i: [s for s, z in cut.items() if _near(holes[i - 1], s) >= z] for i in active}
        shading = [holes[i - 1] for i in active if not behind[i]]
        try:
            stops = {side: min(z, faces[side] + depth / 2) for side, z in cut.items()}
            options = _candidates(unit, sides, shift, limits, depth, stops, shading)
        except ValueError:
            if not cut:
                raise
            continue
        lengths = tuple(lit for lit, _ in options)
        shortest = [p for lit, p in options if math.isclose(lit, min(lengths), rel_tol=1e-12)]
        if not cut:
            for p in shortest:
                refuse_strip(p.edges_reached)
            gross, located = shortest[0].segments, shortest[0].length
        elif any(_opposite({*p.edges_reached}) for p in shortest):
            continue
        as_edge = tuple(i for i in active if behind[i])
        beyond = tuple(i for i in as_edge if all(cut[s] > faces[s] + depth / 2 for s in behind[i]))
        try:
            reading = tuple(
                SectionGeometry(
                    name,
                    depth,
                    sides,
                    _effective(_given_up(p, cut, limits, located), holes, shading),
                    lengths,
                    gross if cut else p.segments,
                    active,
                    tuple(s for s in cut if s not in limits),
                    as_edge,
                    beyond,
                )
                for p in shortest
            )
        except ValueError as error:
            refused = refused or error
            continue
        readings.append(reading)
    if not readings:
        assert refused is not None
        raise refused
    return readings


def special_sections(node: PunchingNode, unit: str) -> list[list[tuple[SectionGeometry, ...]]]:
    """Check every thickness level. Locate the minimum gross perimeter before applying §22.6.4.3.

    Every level governs over the others. Within one, the readings of :func:`_level` are alternatives,
    and the sections of a reading are the ones tied at its minimum perimeter.
    """
    column = node.loaded_column
    b = _length(column.b, unit)
    h = _length(column.h, unit) if column.shape == "rectangular" else b
    d, thickness = _length(node.slab.d_avg, unit), _length(node.slab.h, unit)
    face = column.face_distances(unit)
    limits = {side: face[side] + _length(g, unit, positive=False) for side, g in node.edges.items()}
    model_sides = (b, h)
    if column.shape != "rectangular":
        if node.column_model == "circular_arc" and column.shape == "circular":
            return [[(section,)] for section in _round_sections(node, unit, b, d, limits)]
        if node.column_model != "equivalent_square":
            raise ValueError("Choose column_model explicitly: equivalent_square or, for a circle, circular_arc.")
        # ACI 318-19 §22.6.4.1.2. Preserve the physical free edges and column centre.
        factor = math.pi
        if column.shape == "regular_polygon":
            if node.openings or node.capital is not None:
                raise NotImplementedError("Regular polygons with openings or capitals need separate checks.")
            n = column.sides
            assert n is not None
            factor = n * math.sin(math.tau / n) / 2
        side = b / 2 * math.sqrt(factor)
        if any(bound < side / 2 - 1e-12 * b for bound in limits.values()):
            raise NotImplementedError("The equivalent square extends beyond a free edge.")
        model_sides = (side, side)
    holes = _holes(node, unit, b, h, limits)
    cap = node.capital
    t = 0.0
    cb, ch = b, h
    levels: list[tuple[str, XY, XY, float, float]] = []
    if cap is not None:
        t = _length(cap.thickness, unit)
        cb, ch = _length(cap.b, unit), _length(cap.h, unit)
        if min(cb - b, ch - h) <= 0:
            raise ValueError("The thickening must extend beyond both column dimensions.")
        if cap.kind == "shear_cap" and min((cb - b) / 2, (ch - h) / 2) < t - 1e-12 * t:
            raise ValueError("Shear cap projection below slab exceeds horizontal extension (§8.2.5).")
        if cap.kind == "drop_panel":
            if t < thickness / 4 or cb / 2 < _length(cap.span_x, unit) / 6 or ch / 2 < _length(cap.span_y, unit) / 6:
                raise ValueError("Drop panel thickness or extent fails §8.2.4. Check shear_cap separately.")
        elif cap.kind != "shear_cap":
            raise ValueError("Unknown thickening type.")
        # A free slab boundary cuts off the nominal projection, as in the node plot.
        left, right = min(cb / 2, limits.get("-x", math.inf)), min(cb / 2, limits.get("+x", math.inf))
        down, up = min(ch / 2, limits.get("-y", math.inf)), min(ch / 2, limits.get("+y", math.inf))
        if cap.kind == "drop_panel" and (left + right < cb or down + up < ch):
            raise NotImplementedError("A clipped drop panel needs directional span checks. Check as shear_cap only.")
        levels.append((cap.kind, (left + right, down + up), ((right - left) / 2, (up - down) / 2), d, thickness))
    if column.shape != "rectangular" and max(face.values()) >= (model_sides[0] + d + t) / 2:
        raise NotImplementedError("The equivalent perimeter could cut the actual support. Review geometry separately.")
    levels.insert(0, ("column", model_sides, (0.0, 0.0), d + t, thickness + t))
    result = []
    for name, sides, shift, depth, h_local in levels:
        # Model at a step: check clearance to the local loaded area as well
        # as the column. Keep tangent rays and all loads at the original O.
        active = tuple(
            i
            for i, v in enumerate(holes, 1)
            if _clearance(node, v, b, h) < 4 * h_local
            or (name != "column" and replace(v, x=v.x - shift[0], y=v.y - shift[1]).gap(*sides) < 4 * h_local)
        )
        readings = _level(name, unit, sides, shift, limits, depth, holes, active)
        # The section at (d + t)/2 may fall past the edge of the thickening. The 45° crack it
        # stands for still has the full d + t while the projection is no shorter than t (§8.2.5).
        if cap is not None and name == "column" and min((cb - b) / 2, (ch - h) / 2) < t - 1e-12 * t:
            points = [point for section in readings[0] for segment in section.gross for point in segment]
            if any(abs(x) > cb / 2 + 1e-10 * b or abs(y) > ch / 2 + 1e-10 * h for x, y in points):
                raise NotImplementedError(
                    "The drop panel extends less than its thickness and the section around the column "
                    "crosses its edge. That depth needs a separate model."
                )
        result.append(readings)
    return result
