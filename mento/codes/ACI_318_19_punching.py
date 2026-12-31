"""Two-way shear check of a slab-column connection to ACI 318-19 / CIRSOC 201-25.

The checker of ADR-0002 for punching: it converts the node's pint quantities
once, calls the float equations in
:mod:`mento.codes.aci_318_19.equations.punching`, and returns a
:class:`~mento.punching_results.PunchingCheck`. It writes nothing back onto the
node and builds no tables.

Nonprestressed slabs, normalweight concrete, ordinary shear. The two
standards share the section and demand calculation. Material limits and
the coefficients of Table 22.6.5.2 are supplied by the registry. The
reinforced exterior uses Table 22.6.6.1 instead.
"""

from __future__ import annotations

import math
from dataclasses import replace
from mento.codes.aci_318_19.punching_sections import SectionGeometry, special_sections
from typing import TYPE_CHECKING, cast

from mento.codes.registry import design_code
from mento.codes.aci_318_19.punching_rules import PunchingRules
from mento.punching_results import PunchingCheck, PunchingSection, rotated
from mento.codes.aci_318_19.equations import punching as eq
from mento.units import mm, inch, N, lbf, MPa, psi

if TYPE_CHECKING:
    from mento.punching_perimeter import PerimeterFloats
    from mento.material import Concrete_ACI_318_19
    from mento.punching import PunchingForces, PunchingNode


def punching_load(force: "PunchingForces") -> "PunchingForces":
    """The design punching load, refused if the combination carries none.

    ``V_z`` is ``V_u`` in ACI 318-19 / CIRSOC 201-25 §22.6.1.4 — two-way shear
    is resisted by a section of depth d on the critical perimeter b_o of §22.6.4
    — and ``V_Ed`` in EN 1992-1-1 §6.4. It is the vertical force transferred at
    the connection; the unbalanced moment adds to it through §8.4.4.2.1 in both
    codes, where v_u combines v_uv with the stress produced by gamma_v*M_sc.

    A combination that carries only moments would otherwise be checked at zero
    load and report a DCR of 0.00, which reads as a pass.
    """
    if force.V_z.magnitude == 0:
        raise ValueError(
            f"Combination '{force.label}' carries no vertical load, so there is nothing to punch the slab. "
            "The punching load is V_z — Vu under ACI 318-19, VEd under EN 1992-1-1 — "
            "see docs/source/user_guide/local_axes.rst."
        )
    return force


def supported_geometry(node: "PunchingNode") -> "PunchingNode":
    """Guard codes that have not implemented openings and thickness changes.

    A capital and an opening both change the critical section rather than only
    the numbers on it, so ignoring one would not be conservative — it would be
    wrong in the unsafe direction for the opening and the safe one for the
    capital, with nothing on the result to say so.

    Both rules are the same in ACI 318-19 and CIRSOC 201-25:

    * §22.6.4.1(b) — b_o need not be closer than d/2 to a change in slab or
      footing thickness, such as the edge of a capital, drop panel or shear cap,
      so a capital adds critical sections instead of moving one.
    * §22.6.4.3 — for an opening closer than 4h to the periphery of the column,
      the portion of b_o enclosed by the lines projected from the column
      centroid tangent to the opening is ineffective.
    """
    if node.capital is not None:
        raise NotImplementedError("This design code has no implementation of a capital.")
    if node.openings:
        raise NotImplementedError("This design code has no implementation of opening reductions.")
    return node


def check_punching(node: "PunchingNode", force: "PunchingForces") -> PunchingCheck:
    """Unreinforced two-way shear only. Check the minimum fitting gross
    perimeter at d/2 (§22.6.4.1). For equal minima retain the highest DCR.
    """
    return check_punching_many(node, [force])[0]


def check_punching_many(node: "PunchingNode", forces: list["PunchingForces"]) -> tuple[PunchingCheck, ...]:
    """Prepare the fixed sections once per run. Nothing survives a geometry edit."""
    for force in forces:
        punching_load(force)
        if force.V_z.magnitude < 0:
            raise NotImplementedError("Reversed punching is not supported.")
    unit = "inch" if node.slab.unit_system == "imperial" else "mm"
    h = float(node.slab.h.to(unit).magnitude)
    for depth in (node.slab.d_x, node.slab.d_y):
        if not (math.isfinite(h) and 0 < float(depth.to(unit).magnitude) < h):
            raise ValueError("Effective depth in each direction must lie between zero and slab thickness.")
    if node.loaded_column.shape == "rectangular" and node.column_model is not None:
        raise ValueError("Rebuild the node for the new rectangular column without a column_model.")
    sections = special_sections(node, unit)
    # Nothing to compare by section around a rectangular column in a plain slab.
    plain = node.loaded_column.shape == "rectangular" and not node.openings and node.capital is None
    results = []
    for force in forces:
        cases: tuple[PunchingCheck, ...] = ()
        for readings in sections:
            # The code asks for the shadow between tangents. A reading that gives up a whole side
            # instead stands where it is the less unfavourable of the two. Sections tied in it all count.
            solved = [
                tuple(_section_check(node, force, g.perimeter, g.lengths, geometry=g) for g in r) for r in readings
            ]
            cases += min(solved, key=lambda tied: max(r.DCR for r in tied))
        worst = max(cases, key=lambda r: (r.DCR, -r.v_c.magnitude))
        results.append(worst if plain else replace(worst, section_checks=cases))
    return tuple(results)


def _section_check(
    node: "PunchingNode",
    force: "PunchingForces",
    p: "PerimeterFloats",
    lengths: tuple[float, ...],
    *,
    outer_capacity: float | None = None,
    outer_row: str | None = None,
    geometry: SectionGeometry | None = None,
) -> PunchingCheck:
    imperial = p.unit == "inch"
    L, F, S = (inch, lbf, psi) if imperial else (mm, N, MPa)
    concrete = cast("Concrete_ACI_318_19", node.slab.concrete)
    fc = float(concrete.f_c.to(S).magnitude)
    d = geometry.d if geometry else float(node.slab.d_avg.to(L).magnitude)
    if not (math.isfinite(fc) and fc > 0 and (geometry is not None or p.pieces == 1) and p.length > 0):
        raise ValueError("Check needs positive concrete strength and one continuous perimeter.")
    beta = (
        eq.side_ratio(*geometry.sides)
        if geometry
        else eq.side_ratio(float(node.loaded_column.b.to(L).magnitude), float(node.loaded_column.h.to(L).magnitude))
    )
    alpha = eq.location_factor(4 - len(p.edges_reached) - len(geometry.given_up if geometry else ()))
    rules: PunchingRules = design_code(concrete).requires("punching_rules")(imperial)
    if fc < rules.minimum_fc:
        raise ValueError(f"{rules.edition} Table 19.2.1.1 requires at least {rules.minimum_fc:g} {S} for general use.")
    fc_vc = eq.max_concrete_strength_for_two_way_shear(fc, is_imperial=imperial)
    size = eq.size_effect_factor(d, is_imperial=imperial)
    strengths: tuple[tuple[str, float], ...]
    if outer_capacity is None:
        nominal = eq.concrete_shear_limits(
            fc_vc, beta, alpha, d, p.length, size, concrete.lambda_factor, rules.coefficients
        )
        strengths = tuple((row, concrete.phi_v * value) for row, value in zip("abc", nominal, strict=True))
        table = "22.6.5.2"
    else:
        if outer_row not in ("a", "e"):
            raise ValueError("An exterior check requires the reinforcement system's row.")
        strengths = ((outer_row, outer_capacity),)
        table = "22.6.6.1"
    capacity = min(value for _, value in strengths)
    # A turned column is solved in its own axes, where the section and the shares of moment are
    # defined, and reported in those of the slab. (M_y, M_x) turns with the axes as (x, y) does.
    turn = node.turn()
    m_y, m_x = rotated(float(force.M_y.to(F * L).magnitude), float(force.M_x.to(F * L).magnitude), -turn)
    V, mx, my = eq.net_section_actions(
        float(force.V_z.to(F).magnitude),
        m_x,
        m_y,
        float(force.q_u.to(S).magnitude),
        p.enclosed_area,
        (p.x_G, p.y_G),
        p.enclosed_centroid,
    )
    if not (V > 0 and capacity > 0 and all(math.isfinite(t) for t in (V, mx, my, capacity))):
        raise ValueError("Need finite section actions, positive net shear and positive strength.")
    direct = eq.direct_shear_stress(V, p.length, d)
    is_corner = len(p.edges_reached) == 2
    if is_corner and node.corner_method is None:
        raise ValueError("Choose corner_method explicitly: slab_axes_v11 or principal_axes_421_20.")
    method = node.corner_method if is_corner else "slab_axes_v11"
    assert method is not None
    jxy = 0.0
    product = d * p.I_xy
    if method == "principal_axes_421_20":
        widths = p.vertices
        if p.arcs:
            # Project the curved part as well as its end points on the two principal axes.
            theta = 0.5 * math.atan2(-2 * p.I_xy, p.I_x - p.I_y)
            a, b = math.cos(theta), math.sin(theta)
            widths += p.arcs.extrema((a, b)) + p.arcs.extrema((-b, a))
        angle, jx, jy, gx, gy = eq.corner_axes_421(*eq.polar_moments_plan(d, p.I_x, p.I_y, p.I_xy), widths)
    else:
        angle = 0.0
        if outer_capacity is not None:
            # CRSI (5.16) and v11 for polygonal sections.
            jx, jy, _ = eq.polar_moments_plan(d, p.I_x, p.I_y, p.I_xy)
        else:
            jx, jy, product = eq.polar_moments_tensor(d, p.I_x, p.I_y, p.I_xy, p.Q_xx, p.Q_yy, p.Q_xy)
            # Opening-induced asymmetry on closed/U sections. Keep the slab-axis
            # fractions, solve the full tensor. Explicit corner choices remain unchanged.
            if not is_corner and geometry is not None and geometry.active and abs(product) > 1e-12 * math.sqrt(jx * jy):
                method = "coupled_tensor"
                jxy = product
        gx = eq.moment_fraction_by_shear(eq.moment_fraction_by_flexure(p.width_y, p.width_x))
        gy = eq.moment_fraction_by_shear(eq.moment_fraction_by_flexure(p.width_x, p.width_y))
    c, s = math.cos(angle), math.sin(angle)
    # Each moment goes with its arm: (M_y, M_x) turns with the axes as (x, y) does.
    first, second = mx * c - my * s, mx * s + my * c

    def gradient(dx: float, dy: float) -> float:
        return eq.shear_stress_coupled(0.0, gx, first, gy, second, jx, jy, jxy, c * dx + s * dy, -s * dx + c * dy)

    # In slab coordinates, including for checks performed in principal axes.
    slopes = (gradient(1.0, 0.0), gradient(0.0, 1.0))
    points = p.vertices
    if p.arcs:
        points += p.arcs.extrema(slopes)
    stresses = []
    for x, y in points:
        dx, dy = x - p.x_G, y - p.y_G
        stresses.append(
            eq.shear_stress_coupled(direct, gx, first, gy, second, jx, jy, jxy, c * dx + s * dy, -s * dx + c * dy)
        )
    if not all(math.isfinite(v) for v in stresses):
        raise ValueError("Non-finite shear stress.")
    peak = eq.governing_shear_stress(stresses)
    x, y = points[stresses.index(peak)]
    section = PunchingSection(
        method=method,
        edition=rules.edition,
        strength_table=table,
        strength_rows=tuple((row, value * S) for row, value in strengths),
        governing_rows=tuple(row for row, value in strengths if math.isclose(value, capacity, rel_tol=1e-12)),
        lambda_s=size,
        fc_for_vc=fc_vc * S,
        phi_v=concrete.phi_v,
        column_model=node.column_model or "rectangular",
        equivalent_side=geometry.sides[0] * L
        if geometry and geometry.name == "column" and node.column_model == "equivalent_square"
        else None,
        arcs=tuple((p.arcs.radius * L, i * math.pi / 2, (i + 1) * math.pi / 2) for i in p.arcs.indices)
        if p.arcs
        else (),
        reference=geometry.name if geometry else ("reinforcement" if outer_capacity is not None else "column"),
        gross_length=p.located_length * L,
        active_openings=geometry.active if geometry else (),
        openings_as_edge=geometry.as_edge if geometry else (),
        openings_beyond=geometry.beyond if geometry else (),
        gross_segments=tuple(
            ((a * L, b * L), (x1 * L, y1 * L)) for (a, b), (x1, y1) in (geometry.gross if geometry else p.segments)
        ),
        resisting_segments=tuple(((a * L, b * L), (x1 * L, y1 * L)) for (a, b), (x1, y1) in p.segments),
        pressure_area=p.enclosed_area * L**2,
        pressure_centroid=(p.enclosed_centroid[0] * L, p.enclosed_centroid[1] * L),
        J_xy_slab=product * L**4,
        J_xy=jxy * L**4,
        edges=p.edges_reached,
        centroid=(p.x_G * L, p.y_G * L),
        vertex=(x * L, y * L),
        signed_stress=peak * S,
        V_net=V * F,
        M_x_G=mx * F * L,
        M_y_G=my * F * L,
        angle=angle,
        gamma_v=(gx, gy),
        J=(jx * L**4, jy * L**4),
        alpha_s=alpha,
        beta=beta,
        direct=direct * S,
        stress_gradient=(slopes[0] * S / L, slopes[1] * S / L),
        candidate_lengths=tuple(length * L for length in lengths),
        vertex_stresses=tuple((a * L, b * L, value * S) for (a, b), value in zip(points, stresses)),
    )
    return PunchingCheck(
        label=force.label,
        combination=force.label,
        b_0=p.length * L,
        d=d * L,
        v_u=abs(peak) * S,
        v_c=capacity * S,
        DCR=abs(peak) / capacity,
        section=section.turned(turn) if turn else section,
    )


# Keep the previous import paths. The registered material selects the edition
# even when the caller uses one of the historical function names.
check_punching_ACI_318_19 = check_punching
check_punching_CIRSOC_201_25 = check_punching
