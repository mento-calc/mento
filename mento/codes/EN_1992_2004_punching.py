"""Punching shear check of a slab-column connection to EN 1992-1-1:2004 §6.4.

The EN counterpart of :mod:`mento.codes.ACI_318_19_punching`, and the same
contract: convert once, call the float equations of
:mod:`mento.codes.en_1992_2004.equations.punching`, return a
:class:`~mento.punching_results.PunchingCheck`.

Every combination is checked at the face of the support, against crushing, and
at the basic control perimeter 2d away; with a capital, around both; with shear
reinforcement, also past its last row. The contours are those of
:class:`~mento.punching_placement.NodeGeometry`, with round corners.

Where the clause leaves room, the check reads it like this:

* β comes from u_1 and serves every perimeter, as in Eqs. (6.38) and (6.53).
* An opening takes its shadow out and also moves the centroid of what is left.
  The eccentricity is measured from there. EN 1992-1-1 only has the first.
* Eq. (6.39) takes the moment about the centroid of the perimeter. At a free
  edge that centroid is far inside the slab, so a load that leans toward the
  outside gets a much larger β than one that leans inward, which §6.4.3(4)
  solves with the reduced perimeter. No moment square to the edge counts as
  inward.
* Under a pressure ``q_u``, the one of the soil on a base, the perimeters closer
  than 2d are looked at too, with the resistance of Eq. (6.50) and β of Eq.
  (6.51), and the worst one is the one given.
* A long support counts from its corners only, by the rule of Jiménez Montoya
  in :func:`~mento.codes.en_1992_2004.equations.punching.corner_stretches`, and
  so do the end and the corner of a wall.

The precondition EN has and ACI does not is ρ: ``v_Rd,c`` reads the flexural
reinforcement ratio, so a slab whose reinforcement was never declared cannot be
checked to this code.
"""

from __future__ import annotations

import math
from copy import copy
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Literal, Mapping, Optional, Sequence, Tuple, cast

from shapely.geometry import LineString, Point, Polygon

from mento.codes.en_1992_2004.equations import punching as eq
from mento.column import Column, WallSupport
from mento.punching_geometry import NodeSection, clip_segments, first_moment, longest_visible
from mento.punching_placement import idle_bands
from mento.punching_rebar import PunchingLayout, StirrupGrid
from mento.punching_results import (
    PunchingCheck,
    PunchingFactor,
    PunchingPoint,
    PunchingRequirement,
    PunchingSectionCheck,
)
from mento.units import MPa, N, dimensionless, mm

if TYPE_CHECKING:
    from mento.material import Concrete_EN_1992_2004
    from mento.punching import PunchingForces, PunchingNode

XY = Tuple[float, float]

#: An eccentricity under this, in mm, is rounding.
_TINY = 1e-6

#: Steps from the face to the basic perimeter when the closer ones are looked at.
_CLOSER = 16


def declared_reinforcement(node: "PunchingNode") -> "PunchingNode":
    """Refuse a slab with no ρ, which EN needs and ACI does not.

    ``v_Rd,c`` scales with ``(100·ρ_l·f_ck)^(1/3)``, so an undeclared ρ read as
    zero would drop the resistance to ``v_min`` — a quiet under-report, in a
    check whose whole output is one ratio.
    """
    if not node.slab.has_rebar:
        raise ValueError(
            "EN 1992-1-1 §6.4.4 computes v_Rd,c from the flexural reinforcement ratio, and this slab has "
            "none declared in both directions. Declare it with set_rebar_x() and set_rebar_y()."
        )
    return node


@dataclass(frozen=True)
class _Actions:
    """One combination at the axis of the column, in N and mm."""

    label: str
    V: float
    M_x: float
    M_y: float
    q: float

    @property
    def concentric(self) -> bool:
        return self.M_x == 0 and self.M_y == 0


def _actions(node: "PunchingNode", force: "PunchingForces") -> _Actions:
    """The combination as floats, refused where there is nothing to check or no rule to check it by."""
    V, q = float(force.V_z.to(N).magnitude), float(force.q_u.to(MPa).magnitude)
    if V == 0:
        raise ValueError(
            f"Combination '{force.label}' carries no vertical load, so there is nothing to punch the slab. "
            "The punching load is V_z, the VEd of EN 1992-1-1; see docs/source/user_guide/local_axes.rst."
        )
    if V < 0:
        raise NotImplementedError("Reversed punching is not supported.")
    found = _Actions(force.label, V, float(force.M_x.to(N * mm).magnitude), float(force.M_y.to(N * mm).magnitude), q)
    if isinstance(node.column, WallSupport) and not (found.concentric and q == 0):
        raise NotImplementedError(
            "The end and the corner of a wall take the punching load alone: β covers its eccentricity. "
            "Leave M_x, M_y and q_u out."
        )
    return found


# ---------------------------------------------------------------------------
# The perimeters and what they resist, the same for every combination
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Place:
    """The perimeters around the support or around its capital, and v_Rd,c there."""

    around: Literal["support", "capital"]
    d: float
    face: NodeSection
    #: The basic control perimeter, ``None`` around a support where it leaves the capital.
    basic: Optional[NodeSection]
    k: float
    rho_l: float
    v_Rd_c: float
    #: The perimeters closer than the basic one, where there is a pressure against the load.
    closer: Tuple[NodeSection, ...] = ()


@dataclass(frozen=True)
class _Steel:
    """The declared reinforcement: what it resists at u_1 and the section past it."""

    s: float
    A_sw: float
    v_Rd_cs: float
    f_ywd_ef: float
    outer: NodeSection
    #: The place again, with the ρ of the bars that reach the section past the reinforcement.
    past: _Place


def _with_wall_stretch(node: "PunchingNode") -> "PunchingNode":
    """The node with the stretch of wall that takes part, where the user left it to the code."""
    wall = node.column
    if not isinstance(wall, WallSupport) or wall.l is not None:
        return node
    d, b = float(node.slab.d_avg.to(mm).magnitude), float(wall.b.to(mm).magnitude)
    known = copy(node)
    known.column = replace(wall, l=eq.corner_stretches(math.inf, b, d)[0] * mm)
    return known


def _corner_reach(node: "PunchingNode", sides: XY, d: float) -> XY:
    """How much of each side counts from its corners, along x and y."""
    if isinstance(node.column, WallSupport):
        if node.column.kind == "corner":
            return sides
        return sides[0], eq.corner_stretches(math.inf, sides[1], d)[1]
    a_1, b_1 = eq.corner_stretches(max(sides), min(sides), d)
    return (a_1, b_1) if sides[0] >= sides[1] else (b_1, a_1)


def _places(node: "PunchingNode", *, pressure: bool) -> Tuple[_Place, ...]:
    """The perimeters around the support and around its capital, if it has one.

    With a ``pressure`` against the load, also those closer than 2d, §6.4.2(2).
    """
    h = float(node.slab.h.to(mm).magnitude)
    depths = [float(depth.to(mm).magnitude) for depth in (node.slab.d_x, node.slab.d_y)]
    if not all(depth < h for depth in depths):
        raise ValueError("Effective depth in each direction must be less than the slab thickness.")
    d = eq.mean_effective_depth(*depths)

    def reach(sides: XY, depth: float) -> XY:
        return _corner_reach(node, sides, depth)

    # An opening counts by its distance to the loaded area, against the depth of the slab it is in.
    near = eq.opening_reach(d) * mm
    within = _checked_within_capital(node)

    def at(share: float) -> dict[str, NodeSection]:
        """The perimeters at a share of the distance to the basic one."""
        return {
            section.around: section
            for section in node.critical_sections(
                lambda depth: share * eq.control_perimeter_offset(depth),
                corner_style="round",
                opening_reach=near,
                corner_reach=reach,
                past_capital=within,
            )
        }

    basic = at(1.0)
    closer = [at(k / _CLOSER) for k in range(1, _CLOSER)] if pressure else []
    faces = node.critical_sections(
        lambda depth: 0.0, corner_style="round", opening_reach=near, corner_reach=reach, past_capital=within
    )
    places = []
    for face in faces:
        around = cast("Literal['support', 'capital']", face.around)
        inside = tuple(found[around] for found in closer if around in found)
        bare = _Place(around, face.d, face, basic.get(around), 0.0, 0.0, 0.0, inside)
        places.append(_with_concrete(node, bare, eq.control_perimeter_offset(face.d)))
    return tuple(places)


def _checked_within_capital(node: "PunchingNode") -> bool:
    """Whether the capital reaches out far enough for a check at its own depth, §6.4.2(9).

    From twice its thickness on. The corrigendum of 2010 has 2(d + h_H) under
    Fig. 6.18 and leaves what is in between with no rule: it is checked too.
    """
    if node.capital is None:
        return False
    capital, column = node._loaded_bounds("capital"), node._loaded_bounds("support")
    reach = max(abs(far - near) for far, near in zip(capital, column, strict=True))
    return reach > 2 * float(node.capital.thickness.to(mm).magnitude)


def _with_concrete(node: "PunchingNode", place: _Place, distance: float) -> _Place:
    """v_Rd,c of a place, on a perimeter at a ``distance`` from the loaded area."""
    concrete = cast("Concrete_EN_1992_2004", node.slab.concrete)
    k, rho_l = eq.size_effect_factor(place.d), eq.reinforcement_ratio(*_ratios(node, place.face, distance))
    f_ck = float(concrete.f_ck.to(MPa).magnitude)
    v_Rd_c = eq.concrete_shear_stress(k, rho_l, f_ck, gamma_c=concrete.gamma_c)
    return replace(place, k=k, rho_l=rho_l, v_Rd_c=v_Rd_c)


def _ratios(node: "PunchingNode", face: NodeSection, distance: float) -> XY:
    """ρ in x and y at the depth of a place, with the top bars of the stirrups.

    §6.4.4(1) averages them over the loaded area and 3d on each side. A bar of
    the stirrups counts where it is anchored past the perimeter being checked.
    """
    slab = node.slab
    extra = face.d - float(slab.d_avg.to(mm).magnitude)
    found = []
    layout = None if node.reinforcement is None else node.reinforcement_layout()
    for axis, (A_s, depth) in enumerate(((slab.A_s_x, slab.d_x), (slab.A_s_y, slab.d_y))):
        assert A_s is not None  # declared_reinforcement() asked for it
        d = float(depth.to(mm).magnitude) + extra
        area = float(A_s.to(mm**2 / mm).magnitude)
        if layout is not None and layout.bars:
            area += _stirrup_bars(node, layout, face, axis, distance)
        found.append(area / d)
    return found[0], found[1]


def _stirrup_bars(node: "PunchingNode", layout: PunchingLayout, face: NodeSection, axis: int, distance: float) -> float:
    """Top bars of the stirrups along an axis, per mm of the width §6.4.4(1) looks at."""
    slab, name = node.slab, "xy"[axis]
    concrete = cast("Concrete_EN_1992_2004", slab.concrete)
    limits = node._limits()
    cover, h = float(slab.c_c.to(mm).magnitude), float(slab.h.to(mm).magnitude)
    f_yd = float(slab.steel_bar.f_y.to(MPa).magnitude) / slab.steel_bar.gamma_s
    f_ctm = float(concrete._f_ctm.to(MPa).magnitude)
    anchored = eq.anchorage_length(layout.bars[0].d_b, f_yd, f_ctm, h, concrete.gamma_c)

    def reaching(along: int, out: float, short_of_edge: float) -> XY:
        low, high = face.bounds[along] - out, face.bounds[along + 2] + out
        side = "xy"[along]
        return (
            max(low, short_of_edge - limits.get(f"-{side}", math.inf)),
            min(high, limits.get(f"+{side}", math.inf) - short_of_edge),
        )

    width = reaching(1 - axis, 3 * face.d, 0.0)
    past = reaching(axis, distance + anchored, cover)
    direction = cast("Literal['x', 'y']", name)
    return layout.top_bars_area(direction, width, past) / (width[1] - width[0])


def _steel_strength(node: "PunchingNode") -> float:
    """f_yk of the shear reinforcement, that of the slab's bars where it declares none."""
    assert node.reinforcement is not None
    f_y = node.reinforcement.f_y or node.slab.steel_bar.f_y
    return float(f_y.to(MPa).magnitude)


def rows_inside(s_0: float, s: float, rows: int, d: float) -> int:
    """How many rows of legs are within the basic control perimeter."""
    return sum(s_0 + k * s <= eq.control_perimeter_offset(d) + 1e-6 for k in range(rows))


def _idle_bands(node: "PunchingNode", d: float) -> list[Polygon]:
    """The slab in front of the middle of a long column, which takes no part in u_1."""
    if not isinstance(node.column, Column) or node.column.shape == "circular":
        return []
    basic = node.critical_sections(
        eq.control_perimeter_offset, corner_style="round", opening_reach=eq.opening_reach(d) * mm
    )
    return idle_bands(
        node._loaded_bounds("support"), _corner_reach(node, node._loaded_sides("support"), d), basic[0].edges
    )


def least_row_area(node: "PunchingNode", layout: PunchingLayout, rows: int) -> float:
    """A_sw, mm²: the least steel of the first ``rows``, without the legs in front of what does not count."""
    d = float(node.slab.d_avg.to(mm).magnitude)
    idle = _idle_bands(node, d)
    leg = math.pi * layout.d_b**2 / 4
    return min(
        leg * sum(not any(band.contains(Point(at)) for band in idle) for at in row) for row in layout.effective[:rows]
    )


def _steel(node: "PunchingNode", place: _Place) -> Optional[_Steel]:
    """The declared reinforcement against Eq. (6.52), or ``None`` without one."""
    rebar = node.reinforcement
    if rebar is None:
        return None
    assert place.basic is not None  # a node with reinforcement has no capital
    near = eq.opening_reach(place.d) * mm
    layout = node.reinforcement_layout(opening_reach=near)
    s_0, s = (float(length.to(mm).magnitude) for length in (rebar.s_0, rebar.s))
    # The rows Eq. (6.52) looks at are those inside u_1. The poorest one counts.
    A_sw = least_row_area(node, layout, max(rows_inside(s_0, s, len(layout.rows), place.d), 1))
    f_ywd = _steel_strength(node) / node.slab.steel_bar.gamma_s
    f_ywd_ef = eq.effective_steel_stress(place.d, f_ywd)
    outer = node.outer_section(
        eq.outer_offset,
        corner_style="round",
        opening_reach=near,
        gap=eq.outer_gap(place.d),
        corner_reach=lambda sides, depth: _corner_reach(node, sides, depth),
    )
    v_Rd_cs = eq.reinforced_shear_stress(place.v_Rd_c, A_sw, s, f_ywd_ef, place.basic.properties.b_0)
    reached = s_0 + (len(layout.rows) - 1) * s + eq.outer_offset(place.d)
    return _Steel(s, A_sw, v_Rd_cs, f_ywd_ef, outer, _with_concrete(node, place, reached))


# ---------------------------------------------------------------------------
# β, for one combination
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Beta:
    """β and what it was worked out from, along x and y.

    ``e`` is the eccentricity from the centroid of the perimeter, with the
    openings out of it or whole, whichever is larger. ``terms`` has
    the k and the W_1 of each axis whose eccentricity went into β.
    """

    value: float
    e: XY = (0.0, 0.0)
    terms: Mapping[int, XY] = field(default_factory=dict)
    u_red: Optional[float] = None
    approximate: bool = False


def _beta(node: "PunchingNode", section: NodeSection, actions: _Actions, V: float) -> _Beta:
    """β of the basic control perimeter, §6.4.3(3) to (6)."""
    if isinstance(node.column, WallSupport):
        return _Beta(eq.approximate_eccentricity_factor(f"wall_{node.column.kind}"), approximate=True)
    centroid = (section.properties.x_g, section.properties.y_g)
    given = (actions.M_y / V, actions.M_x / V)
    # The openings move the centroid, and the code does not say to count with it: the larger of the two counts.
    e_x, e_y = (
        max((at - middle[axis] for middle in (centroid, section.whole_centroid)), key=abs)
        for axis, at in enumerate(given)
    )
    e = (e_x, e_y)
    square_to = {"xy".index(side[1]): 1 if side[0] == "+" else -1 for side in section.edges}
    # The centroid of an open perimeter is far inside the slab, and §6.4.3(4) counts with it: whether the load
    # leans toward the edge is told from the column, less what the openings move that centroid.
    moved = [centroid[axis] - section.whole_centroid[axis] for axis in (0, 1)]
    outward = any(sign * (given[axis] - moved[axis]) > _TINY for axis, sign in square_to.items())
    if not square_to:
        found = _uneven(section, e)
    else:
        found = _reduced(section, e, square_to)
        if outward:
            uneven = _uneven(section, e)
            found = max(found, uneven, key=lambda beta: beta.value)
    if actions.concentric:
        simple = eq.approximate_eccentricity_factor(_position(section))
        if simple >= found.value:
            return _Beta(simple, e, approximate=True)
    return found


def _sides(section: NodeSection) -> XY:
    """The sides of the loaded area along x and y."""
    xmin, ymin, xmax, ymax = section.bounds
    return xmax - xmin, ymax - ymin


def _term(section: NodeSection, axis: int, k: float, e: XY) -> Tuple[float, float]:
    """What the eccentricity along an axis adds to β, and W_1 for it."""
    p = section.properties
    W = first_moment(p.segments, axis, (p.x_g, p.y_g)[axis])
    return eq.eccentricity_term(k, e[axis], p.b_0, W), W


def _uneven(section: NodeSection, e: XY) -> _Beta:
    """β of Eq. (6.39), about the centroid of the perimeter."""
    c = _sides(section)
    added, terms = [], {}
    for axis in (0, 1):
        if abs(e[axis]) > _TINY:
            k = eq.moment_share(c[axis] / c[1 - axis])
            term, W = _term(section, axis, k, e)
            added.append(term)
            terms[axis] = (k, W)
    return _Beta(eq.eccentricity_factor(*added), e, terms)


def _reduced(section: NodeSection, e: XY, square_to: Mapping[int, int]) -> _Beta:
    """β of Eqs. (6.44) and (6.46), from the reduced perimeter u_1*."""
    c, kept = _sides(section), section.properties.segments
    added, terms = 0.0, {}
    for axis in (0, 1):
        sign = square_to.get(axis)
        if sign is not None:
            inner = section.bounds[axis if sign > 0 else axis + 2]
            kept = clip_segments(kept, axis, inner + sign * eq.reduced_side_length(c[axis], section.d), sign)
        elif abs(e[axis]) > _TINY:
            k = eq.edge_moment_share(*c)
            added, W = _term(section, axis, k, e)
            terms[axis] = (k, W)
    u_red = sum(math.dist(a, b) for a, b in kept)
    if u_red <= 0:
        raise ValueError("The openings leave no reduced perimeter u1* around this support.")
    return _Beta(eq.reduced_perimeter_factor(section.properties.b_0, u_red, added), e, terms, u_red)


def _position(section: NodeSection) -> str:
    return ("interior", "edge", "corner")[section.free_edges]


# ---------------------------------------------------------------------------
# The checks
# ---------------------------------------------------------------------------


def _face_length(node: "PunchingNode", place: _Place, basic: NodeSection) -> float:
    """u_0 of Eq. (6.53), less what the openings hide of it and the middle of a long side."""
    face = place.face
    if isinstance(node.column, WallSupport) or not basic.free_edges:
        return face.properties.b_0
    c = _sides(face)
    position, square = _position(basic), "xy".index(basic.edges[0][1]) if basic.free_edges == 1 else 0
    if place.around == "support" and node.column.shape == "circular":
        # The rules of an edge are for rectangles. The square of the same perimeter stands for the circle.
        side = math.pi * c[0] / 4
        return eq.column_perimeter(position, 4 * side, side, side, place.d) - (face.whole_length - face.properties.b_0)
    # What counts is 1.5d from the inner corners, so only what is lost there comes off.
    counted, left = [0.0, 0.0], face.properties.segments
    for edge in basic.edges:
        axis, sign = "xy".index(edge[1]), 1 if edge[0] == "+" else -1
        counted[axis] = eq.reduced_side_length(2 * c[axis], place.d)
        inner = face.bounds[axis if sign > 0 else axis + 2]
        # Short of the face by the edge, which is not in.
        left = clip_segments(left, axis, inner + sign * (min(counted[axis], c[axis]) - _TINY), sign)
    stretch = counted[0] + counted[1] if position == "corner" else c[1 - square] + 2 * counted[square]
    lost = stretch - sum(math.dist(a, b) for a, b in left)
    return eq.column_perimeter(position, 2 * (c[0] + c[1]), c[square], c[1 - square], place.d) - lost


def _case(
    actions: _Actions,
    section: NodeSection,
    *,
    V: float,
    beta: _Beta,
    u: float,
    resistance: float,
    symbols: dict[str, str],
    factors: Sequence[PunchingFactor],
) -> PunchingCheck:
    """One perimeter under one combination, Eq. (6.38) against its resistance."""
    if u <= 0:
        raise ValueError("The openings leave nothing of the perimeter at the face of the column.")
    v_Ed = eq.design_shear_stress(V, beta.value, u, section.d)
    p, stress = section.properties, v_Ed * MPa
    details = PunchingSectionCheck(
        around=section.around,
        offset=section.offset * mm,
        d=section.d * mm,
        b_0=u * mm,
        b_x=section.widths[0] * mm,
        b_y=section.widths[1] * mm,
        free_edges=section.free_edges,
        x_g=p.x_g * mm,
        y_g=p.y_g * mm,
        J_x=None,
        J_y=None,
        J_xy=None,
        V=V * N,
        M_x=V * beta.e[1] * N * mm,
        M_y=V * beta.e[0] * N * mm,
        v_u=stress,
        v_c=resistance * MPa,
        DCR=v_Ed / resistance,
        contour=tuple(tuple(PunchingPoint(x * mm, y * mm, stress) for x, y in line) for line in p.lines),
        factors=tuple(factors),
        symbols=symbols,
    )
    return PunchingCheck(
        label=actions.label,
        combination=actions.label,
        b_0=details.b_0,
        d=details.d,
        v_u=details.v_u,
        v_c=details.v_c,
        DCR=details.DCR,
        details=details,
    )


def _beta_factors(beta: _Beta) -> list[PunchingFactor]:
    clause = "Fig. 6.21N" if beta.approximate else "§6.4.3"
    found = [PunchingFactor("beta", "Factor for the eccentricity of the load", "β", beta.value, clause)]
    if beta.u_red is not None:
        found.append(PunchingFactor("u_red", "Reduced perimeter", "u1*", beta.u_red * mm, "Fig. 6.20"))
    for axis, (k, W) in beta.terms.items():
        moment = "yx"[axis]
        found += [
            PunchingFactor(f"k_{moment}", f"Share of M{moment} carried by shear", f"k,{moment}", k, "Table 6.1"),
            PunchingFactor(
                f"W_{moment}",
                f"Modulus of the perimeter for M{moment}",
                f"W1,{moment}",
                W * mm**2,
                "Eq. (6.40)",
            ),
        ]
    return found


def _concrete_factors(place: _Place, f_ck: float) -> list[PunchingFactor]:
    return [
        PunchingFactor("k", "Size effect factor", "k", place.k, "§6.4.4"),
        PunchingFactor("rho_l", "Longitudinal reinforcement ratio", "ρl", place.rho_l, "§6.4.4"),
        PunchingFactor(
            "v_min", "Least concrete shear stress", "vmin", eq.min_shear_stress(place.k, f_ck) * MPa, "§6.4.4"
        ),
    ]


@dataclass(frozen=True)
class _Perimeter:
    """A control perimeter under one combination: the load past it, β and Eq. (6.50)."""

    section: NodeSection
    V: float
    beta: _Beta
    #: What the resistance grows with the perimeter closer than 2d; 1 at the basic one.
    closeness: float

    def ratio(self, v_Rd_c: float) -> float:
        v_Ed = eq.design_shear_stress(self.V, self.beta.value, self.section.properties.b_0, self.section.d)
        return v_Ed / (v_Rd_c * self.closeness)


def _governing_perimeter(node: "PunchingNode", place: _Place, actions: _Actions) -> Optional[_Perimeter]:
    """The control perimeter that governs: the basic one, or a closer one under a pressure.

    ``None`` where the pressure takes the whole load.
    """
    found = []
    assert place.basic is not None
    for section in (place.basic, *place.closer):
        V = actions.V - actions.q * section.enclosed
        if V > 0:
            closeness = eq.closer_perimeter_factor(section.offset, section.d)
            found.append(_Perimeter(section, V, _beta(node, section, actions, V), closeness))
    return max(found, key=lambda one: one.ratio(place.v_Rd_c), default=None)


def check_punching_many_EN_1992_2004(
    node: "PunchingNode", forces: Sequence["PunchingForces"]
) -> Tuple[PunchingCheck, ...]:
    """Every combination at the connection. The perimeters are worked out once."""
    if node.column_model is not None:
        raise ValueError("EN 1992-1-1 takes a circular column as it is: leave column_model out.")
    declared_reinforcement(node)
    combinations = [_actions(node, force) for force in forces]
    node = _with_wall_stretch(node)
    places = _places(node, pressure=any(actions.q for actions in combinations))
    steel = _steel(node, places[0])
    results = []
    for actions in combinations:
        cases = _cases(node, actions, places, steel)
        worst = max(cases, key=lambda case: case.DCR)
        results.append(replace(worst, section_checks=tuple(cases)))
    return tuple(results)


def _cases(
    node: "PunchingNode", actions: _Actions, places: Sequence[_Place], steel: Optional[_Steel]
) -> list[PunchingCheck]:
    """Every perimeter under one combination, from the support outward."""
    concrete = cast("Concrete_EN_1992_2004", node.slab.concrete)
    f_ck = float(concrete.f_ck.to(MPa).magnitude)
    v_Rd_max = eq.max_shear_stress(f_ck, concrete.gamma_c)
    cases = []
    for place in places:
        # Next to a small capital the perimeter at 2d is past it, and its β is the only one there is.
        control = _governing_perimeter(node, place if place.basic else places[-1], actions)
        if control is None:
            raise ValueError(f"Combination '{actions.label}': the pressure q_u takes the whole punching load.")
        shared = _beta_factors(control.beta)
        cases.append(
            _case(
                actions,
                place.face,
                V=actions.V,
                beta=control.beta,
                u=_face_length(node, place, control.section),
                resistance=v_Rd_max,
                symbols={"perimeter": "u0", "capacity": "vRd,max"},
                factors=shared[:1],
            )
        )
        if place.basic is None:
            continue
        factors = shared + _concrete_factors(place, f_ck)
        symbols, resistance = {}, place.v_Rd_c * control.closeness
        if control.closeness > 1:
            symbols = {"perimeter": "u", "capacity": "vRd"}
            factors.append(PunchingFactor("closeness", "Closer than 2d", "2d/a", control.closeness, "Eq. (6.50)"))
        if steel is not None:
            if control.closeness > 1:
                raise NotImplementedError(
                    f"Combination '{actions.label}': with this q_u a perimeter closer than 2d governs, §6.4.4(2), and "
                    "EN 1992-1-1 gives no resistance with shear reinforcement there. Deepen the base instead."
                )
            symbols, resistance = {"capacity": "vRd,cs"}, steel.v_Rd_cs
            factors += _steel_factors(place, steel, control)
        cases.append(
            _case(
                actions,
                control.section,
                V=control.V,
                beta=control.beta,
                u=control.section.properties.b_0,
                resistance=resistance,
                symbols=symbols,
                factors=factors,
            )
        )
        if steel is not None:
            cases.append(_outer_case(actions, steel, control.beta, f_ck))
    return cases


def _outer_case(actions: _Actions, steel: _Steel, beta: _Beta, f_ck: float) -> PunchingCheck:
    """The section past the reinforcement, where the concrete is enough, §6.4.5(4)."""
    # A pressure can take the whole load before it gets there.
    V = max(actions.V - actions.q * steel.outer.enclosed, 0.0)
    enough = eq.outer_perimeter(V, beta.value, steel.past.v_Rd_c, steel.past.d)
    return _case(
        actions,
        steel.outer,
        V=V,
        beta=beta,
        u=steel.outer.properties.b_0,
        resistance=steel.past.v_Rd_c,
        symbols={"perimeter": "uout"},
        factors=[
            *_beta_factors(beta)[:1],
            *_concrete_factors(steel.past, f_ck),
            PunchingFactor("u_out", "Perimeter that is enough", "uout", enough * mm, "Eq. (6.54)"),
        ],
    )


def _steel_factors(place: _Place, steel: _Steel, control: _Perimeter) -> list[PunchingFactor]:
    u_1 = control.section.properties.b_0
    v_Ed = eq.design_shear_stress(control.V, control.beta.value, u_1, place.d)
    needed = eq.required_steel_area(v_Ed, place.v_Rd_c, steel.s, steel.f_ywd_ef, u_1)
    return [
        PunchingFactor("v_Rd_c", "Concrete shear stress", "vRd,c", place.v_Rd_c * MPa, "Eq. (6.47)"),
        PunchingFactor("A_sw", "Steel of one row", "Asw", steel.A_sw * mm**2, "§6.4.5"),
        PunchingFactor("A_sw_req", "Steel one row needs", "Asw", needed * mm**2, "Eq. (6.52)"),
        PunchingFactor(
            "f_ywd_ef", "Effective strength of the reinforcement", "fywd,ef", steel.f_ywd_ef * MPa, "§6.4.5"
        ),
    ]


def check_punching_EN_1992_2004(node: "PunchingNode", force: "PunchingForces") -> PunchingCheck:
    """Punching at the connection, for one load combination.

    EN 1992-1-1 §6.4: ``v_Rd,max`` at the face of the support, ``v_Rd,c`` from
    Eq. (6.47) at the basic control perimeter, 2d away, and β for the
    eccentricity of the transfer from §6.4.3. With shear reinforcement,
    ``v_Rd,cs`` from Eq. (6.52) and ``v_Rd,c`` again past its last row.
    """
    return check_punching_many_EN_1992_2004(node, [force])[0]


# ---------------------------------------------------------------------------
# What the connection has to meet
# ---------------------------------------------------------------------------


def _limit(
    name: str, clause: str, value: float, limit: float, *, least: bool = False, power: int = 1
) -> PunchingRequirement:
    """A rule of detailing: a ``value`` in mm, or mm², up to its ``limit``, or from it where ``least``.

    The larger of the two is always the capacity. It has no DCR: a spacing at
    its limit says nothing of how loaded the connection is.
    """
    demand, capacity = (limit, value) if least else (value, limit)
    met = demand <= capacity * (1 + 1e-9)
    return PunchingRequirement(
        name,
        clause,
        "pass" if met else "fail",
        None if met else "detailing",
        demand=demand * mm**power,
        capacity=capacity * mm**power,
    )


def _tangential(node: "PunchingNode", layout: PunchingLayout, inside: int, d: float) -> XY:
    """Farthest two neighbouring legs of a row are, in the first ``inside`` rows and past them.

    The first row of the strips is measured all around the column, the others in
    front of each face. What the shadow of an opening, the middle of a long
    column or a free edge takes out of the perimeter needs no legs.
    """
    rebar = node.reinforcement
    if isinstance(rebar, StirrupGrid):
        s = float(rebar.s.to(mm).magnitude)
        return s, s if len(layout.rows) > inside else 0.0
    near = eq.opening_reach(d) * mm
    shadows, idle = node._opening_shadows((0.0, 0.0), "support", near), _idle_bands(node, d)

    def gap(a: XY, b: XY) -> float:
        return longest_visible(LineString([a, b]), shadows, idle)

    xmin, ymin, xmax, ymax = node._support_outline().bounds
    widest = [0.0, 0.0]
    for number, row in enumerate(layout.rows):
        for axis, face, side in ((0, xmin, -1), (0, xmax, 1), (1, ymin, -1), (1, ymax, 1)):
            across = sorted((leg for leg in row if side * (leg[axis] - face) > 0), key=lambda leg: leg[1 - axis])
            low, high = (ymin, xmin)[axis] - _TINY, (ymax, xmax)[axis] + _TINY
            across = [leg for leg in across if low <= leg[1 - axis] <= high]
            gaps = [gap(a, b) for a, b in zip(across, across[1:])]
            widest[number >= inside] = max([widest[number >= inside], *gaps])

    basic = node.critical_sections(eq.control_perimeter_offset, corner_style="round", opening_reach=near)[0]
    open_to = [{"+x": 0.0, "+y": 0.5, "-x": 1.0, "-y": 1.5}[edge] * math.pi for edge in basic.edges]
    ring = sorted((math.atan2(leg[1], leg[0]) % (2 * math.pi), leg) for leg in layout.rows[0])
    for (start, a), (end, b) in zip(ring, [*ring[1:], ring[0]]):
        turn = (end - start) % (2 * math.pi)
        if any((way - start) % (2 * math.pi) < turn for way in open_to):
            continue
        # Two legs with half a turn or more in between have the column in the way.
        widest[0] = max(widest[0], gap(a, b) if turn < math.pi else math.hypot(*a) + math.hypot(*b))
    return widest[0], widest[1]


def first_row_distance(node: "PunchingNode", layout: PunchingLayout, s_0: float) -> float:
    """From the loaded area to the first row, mm. The rows around a circle are square: its nearest leg counts."""
    column = node.column
    if not isinstance(column, Column) or column.shape != "circular":
        return s_0
    return min(math.hypot(*leg) for leg in layout.rows[0]) - float(column.b.to(mm).magnitude) / 2


def punching_requirements_EN_1992_2004(
    node: "PunchingNode", checks: Tuple[PunchingCheck, ...]
) -> Tuple[PunchingRequirement, ...]:
    """The shear of every combination and, with reinforcement, the detailing of §9.4.3."""
    found = [PunchingRequirement.for_shear(check, "6.4.3") for check in checks]
    rebar = node.reinforcement
    if rebar is None:
        return tuple(found)
    slab = node.slab
    concrete = cast("Concrete_EN_1992_2004", slab.concrete)
    d = eq.mean_effective_depth(*(float(depth.to(mm).magnitude) for depth in (slab.d_x, slab.d_y)))
    s_0, s = (float(length.to(mm).magnitude) for length in (rebar.s_0, rebar.s))
    layout = node.reinforcement_layout(opening_reach=eq.opening_reach(d) * mm)
    nearest, farthest = eq.first_row_limits(d)
    within, past = _tangential(node, layout, rows_inside(s_0, s, len(layout.rows), d), d)
    start = first_row_distance(node, layout, s_0)
    wide, wider = (eq.max_tangential_spacing(d, inside=inside) for inside in (True, False))
    f_ck, f_yk = float(concrete.f_ck.to(MPa).magnitude), _steel_strength(node)
    least = eq.min_leg_area(s, max(within, past), f_ck, f_yk)
    enough = len(layout.rows) >= 2
    found += [
        _limit("slab_depth", "9.3.2(1)", float(slab.h.to(mm).magnitude), eq.min_slab_depth(), least=True),
        _limit("first_row_near", "9.4.3(4)", start, nearest, least=True),
        _limit("first_row_far", "9.4.3(4)", start, farthest),
        PunchingRequirement(
            "rows",
            "9.4.3(1)",
            "pass" if enough else "fail",
            None if enough else "one_row",
            demand=2 * dimensionless,
            capacity=len(layout.rows) * dimensionless,
        ),
        _limit("radial_spacing", "9.4.3(1)", s, eq.max_radial_spacing(d)),
        _limit("tangential_spacing", "9.4.3(1)", within, wide),
        *([_limit("tangential_spacing_outside", "9.4.3(1)", past, wider)] if past else []),
        _limit("leg_area", "9.4.3(2)", math.pi * layout.d_b**2 / 4, least, least=True, power=2),
    ]
    return tuple(found)
