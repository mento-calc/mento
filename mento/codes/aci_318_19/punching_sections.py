"""Locate straight sections, then deduct shadows. ACI 318-19 §§8.2.4–5 and 22.6.4."""

from __future__ import annotations

from dataclasses import dataclass, replace
import math
from typing import TYPE_CHECKING

from mento._geometry.contours import rectangle_offset
from mento._geometry.edges import FreeEdge
from mento._geometry.lines import Segment, XY, vertices, line_properties, width
from mento._geometry.openings import Void, subtract_shadows, void_integrals
from mento.punching_perimeter import PerimeterFloats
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


def _length(value: Quantity | None, unit: str, *, positive: bool = True) -> float:
    if not isinstance(value, Quantity) or not value.check("[length]"):
        raise ValueError("Give a length with units for each opening or thickening dimension and required span.")
    x = float(value.to(unit).magnitude)
    if not math.isfinite(x) or (positive and x <= 0):
        raise ValueError("Dimensions must be positive and coordinates finite.")
    return x


def _holes(node: PunchingNode, unit: str, b: float, h: float, limits: dict[str, float]) -> list[Void]:
    holes = []
    for op in node.openings:
        x, y = _length(op.x, unit, positive=False), _length(op.y, unit, positive=False)
        if op.shape == "rectangular":
            v = Void(x, y, _length(op.b, unit) / 2, _length(op.h, unit) / 2)
        elif op.shape == "circular":
            r = _length(op.diameter, unit) / 2
            v = Void(x, y, r, r, True)
        else:
            raise ValueError("Unknown opening shape.")
        if v.gap(b, h) <= 0:
            raise ValueError("An opening touching or intersecting the column needs a separate model.")
        ext = {"+x": x + v.a, "-x": -x + v.a, "+y": y + v.b, "-y": -y + v.b}
        if any(ext[k] >= bound for k, bound in limits.items()):
            raise ValueError("Opening touches or crosses a free edge. A notch needs a separate model.")
        holes.append(v)
    return holes


def _effective(p: PerimeterFloats, holes: list[Void], active: tuple[int, ...]) -> PerimeterFloats:
    """Project from O. Only the physical void footprint is unloaded."""
    if not holes:
        return p
    kept = subtract_shadows(p.segments, [holes[i - 1] for i in active])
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
    node: PunchingNode, unit: str, sides: XY, shift: XY, limits: dict[str, float], depth: float
) -> list[PerimeterFloats]:
    """Build around the actual loaded rectangle and express all points back in column axes."""
    b, h = sides
    cx, cy = shift
    offsets = {"+x": cx + b / 2, "-x": -cx + b / 2, "+y": cy + h / 2, "-y": -cy + h / 2}
    edges = [FreeEdge.from_face(k, max(0.0, value - offsets[k]), b, h) for k, value in limits.items()]

    def move(pt: XY) -> XY:
        return pt[0] + cx, pt[1] + cy

    options = []
    for reach in node.free_edge_subsets():
        c = rectangle_offset(b, h, depth / 2, corners="straight", edges=edges, reach=reach)
        if not c.fits:
            continue
        shifted = replace(
            c,
            segments=tuple((move(a), move(z)) for a, z in c.segments),
            vertices=tuple(map(move, c.vertices)),
            region=tuple(map(move, c.region)),
        )
        options.append(PerimeterFloats.of(shifted, unit))
    if not options:
        raise ValueError("No fitting critical perimeter.")
    return options


def special_sections(node: PunchingNode, unit: str) -> list[SectionGeometry]:
    """Check every thickness level. Locate the minimum gross perimeter before applying §22.6.4.3."""
    if node.column.shape != "rectangular":
        raise NotImplementedError("Only rectangular supports are implemented.")
    b, h = _length(node.column.b, unit), _length(node.column.h, unit)
    d, thickness = _length(node.slab.d_avg, unit), _length(node.slab.h, unit)
    limits = {
        side: (b if side.endswith("x") else h) / 2 + _length(g, unit, positive=False) for side, g in node.edges.items()
    }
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
    levels.insert(0, ("column", (b, h), (0.0, 0.0), d + t, thickness + t))
    result = []
    for name, sides, shift, depth, h_local in levels:
        options = _candidates(node, unit, sides, shift, limits, depth)
        lengths = tuple(o.length for o in options)
        # Model at a step: check clearance to the local loaded area as well
        # as the column. Keep tangent rays and all loads at the original O.
        active = tuple(
            i
            for i, v in enumerate(holes, 1)
            if min(v.gap(b, h), replace(v, x=v.x - shift[0], y=v.y - shift[1]).gap(*sides)) < 4 * h_local
        )
        for p in options:
            if not math.isclose(p.length, min(lengths), rel_tol=1e-12):
                continue
            if cap is not None and name == "column":
                if any(abs(x) > cb / 2 + 1e-10 * b or abs(y) > ch / 2 + 1e-10 * h for x, y in p.vertices):
                    raise NotImplementedError(
                        "Inner perimeter crosses a thickness step. Variable depth needs a separate model."
                    )
            result.append(
                SectionGeometry(name, depth, sides, _effective(p, holes, active), lengths, p.segments, active)
            )
    return result
