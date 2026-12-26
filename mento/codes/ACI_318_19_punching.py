"""Two-way shear check of a slab-column connection to ACI 318-19 / CIRSOC 201-25.

The checker of ADR-0002 for punching: it converts the node's pint quantities
once, calls the float equations in
:mod:`mento.codes.aci_318_19.equations.punching`, and returns a
:class:`~mento.punching_results.PunchingCheck`. It writes nothing back onto the
node and builds no tables.

**Phase 2 is not finished.** Everything around the equations is here: which
sections are checked, with which depth, the moments at their centroid, the
stress asked for at every vertex and the result. The equations themselves still
raise, so ``check()`` does too.

CIRSOC 201-25 shares this checker, and every clause cited in this module carries
the same number in both codes. Two things do not match, though.

First, the cap on fyt: §22.6.3.2 sends it to ACI 318-19 §20.2.2.4 and to
CIRSOC 201-25 §20.2.1.3 — the same split as §22.5.3.3 for one-way shear, and
the same 420 MPa in practice (ACI Table 20.2.2.4(a) prints it; CIRSOC C 22.6.3.2
explains it). A reference difference, not a numeric one.

Second, and this one is numeric, Table 22.6.5.2:

* ACI 318-19 (SI) Table 22.6.5.2 prints ``(0.17 + 0.33/beta)*lambda_s*lambda*
  sqrt(f'c)`` for (b) and ``(0.17 + 0.083*alpha_s*d/b_o)*lambda_s*lambda*
  sqrt(f'c)`` for (c).
* CIRSOC 201-25 Table 22.6.5.2 prints ``0.17*(1 + 2/beta)*...`` for (b), which
  expands to ``0.17 + 0.34/beta``, and ``0.083*(2 + alpha_s*d/b_o)*...`` for
  (c), which expands to ``0.166 + 0.083*alpha_s*d/b_o``.
* ACI 318-19 (in-lb) Table 22.6.5.2 prints ``(2 + 4/beta)`` and
  ``(2 + alpha_s*d/b_o)``.

Row (a), ``0.33*lambda_s*lambda*sqrt(f'c)``, is identical, and so is the whole
of Table 22.6.6.1 — where ACI 318-19 SI itself writes rows (c) and (d) in the
same factored form CIRSOC uses in Table 22.6.5.2. The gap is below 2.5 percent,
but it is real: when Phase 2 lands, the Table 22.6.5.2 coefficients have to
reach the equations as a per-code registry datum, on the pattern of
``stirrup_spacing_caps``, and never as a ``design_code`` string comparison. No
other punching clause needs a hook, Table 22.6.6.1 least of all.

Everything else in §22.6 was read side by side and matches: §22.6.1.2
(``vn = vc``), §22.6.1.3 (``vn = vc + vs``), the 8.3 MPa ceiling on
``sqrt(f'c)`` in §22.6.3.1, the critical sections of §22.6.4, the
alpha_s of §22.6.5.3 (40 interior, 30 edge, 20 corner) and the strength
condition of §8.5.1.1(d).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, List, cast

from mento.codes.aci_318_19.equations import punching as punching_eq
from mento.codes.check_state import _scaled_to_display
from mento.column import WallSupport
from mento.precompute import CANONICAL
from mento.punching_results import PunchingCheck, PunchingFactor, PunchingPoint, PunchingSectionCheck
from mento.units import cm, inch, mm, ureg

if TYPE_CHECKING:
    from mento.forces import Forces
    from mento.material import Concrete_ACI_318_19
    from mento.punching import PunchingNode
    from mento.punching_geometry import NodeSection

#: An opening farther than this many slab thicknesses from the support does not
#: count: ACI 318-19 / CIRSOC 201-25 §22.6.4.3 (10h until ACI 318-14).
OPENING_REACH_IN_THICKNESSES = 4

#: The column's place as §22.6.5.3 means it, by how many free edges the critical
#: section runs to: slab on four, three or two sides (R22.6.5.3).
_LOCATION = ("interior", "edge", "corner")

#: J_xy under this share of √(J_x·J_y) is the roundoff of a symmetric section.
_SYMMETRIC = 1e-6


def punching_load(force: "Forces") -> "Forces":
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
            f"Forces '{force.label}' carries no vertical load, so there is nothing to punch the slab. "
            "The punching load is V_z — Vu under ACI 318-19, VEd under EN 1992-1-1 — "
            "see docs/source/user_guide/local_axes.rst."
        )
    if force.V_z.magnitude < 0:
        raise ValueError(
            f"Forces '{force.label}' has a negative V_z. The punching load is a positive magnitude, and the "
            "signs of M_x and M_y say which side of the column they load; "
            "see docs/source/user_guide/local_axes.rst."
        )
    return force


def without_reinforcement(node: "PunchingNode") -> "PunchingNode":
    """Refuse a declared shear reinforcement: the checks do not read it yet.

    The result would be the one of the concrete alone, with nothing to say so.
    """
    if node.reinforcement is not None:
        raise NotImplementedError(
            "The check with punching reinforcement is not implemented yet: Phase 4 of "
            "docs/architecture/punching-roadmap.md. PunchingNode.reinforcement_layout() places its legs."
        )
    return node


def column_support(node: "PunchingNode") -> "PunchingNode":
    """Refuse the end and the corner of a wall, whose rule neither code prints.

    Neither §22.6 says how much of a long wall the load concentrates on; see
    ``docs/architecture/punching-roadmap.md``.
    """
    if isinstance(node.column, WallSupport):
        raise NotImplementedError(
            "The check at the end or the corner of a wall is not implemented yet; see "
            "docs/architecture/punching-roadmap.md. Its section is: PunchingNode.critical_section()."
        )
    return node


def supported_geometry(node: "PunchingNode") -> "PunchingNode":
    """Refuse the geometry whose perimeter rules are not written yet, for EN 1992-1-1.

    A capital and an opening both change the critical section rather than only
    the numbers on it, so ignoring one would not be conservative — it would be
    wrong in the unsafe direction for the opening and the safe one for the
    capital, with nothing on the result to say so.

    The ACI checker takes both already: its sections come from
    :meth:`~mento.punching.PunchingNode.critical_sections`.
    """
    column_support(node)
    if node.capital is not None:
        raise NotImplementedError(
            "A capital changes which critical perimeters have to be checked; that arrives in Phase 5 "
            "of docs/architecture/punching-roadmap.md."
        )
    if node.openings:
        raise NotImplementedError(
            "An opening near the column removes part of the critical perimeter; that arrives in Phase 5 "
            "of docs/architecture/punching-roadmap.md."
        )
    return node


def _q(value: float, kind: str, imperial: bool) -> Any:
    """A canonical float as the quantity the result carries."""
    return _scaled_to_display(value, kind, imperial)


def _inertia(value: float, imperial: bool) -> Any:
    """J in cm⁴ or in⁴, from the mm⁴ or in⁴ of the equations."""
    return ureg.Quantity(value, inch**4) if imperial else ureg.Quantity(value * 1e-4, cm**4)


def _check_section(
    concrete: "Concrete_ACI_318_19", section: "NodeSection", V_u: float, M_x: float, M_y: float
) -> PunchingSectionCheck:
    """One critical section under one combination, in the units of the equations.

    ``M_x`` and ``M_y`` come at the axis of the column and are carried here to
    the centroid of the section, which is where §8.4.4.2.2 applies γ_v.
    """
    imperial = concrete.is_imperial
    shape, d = section.properties, section.d
    if abs(shape.J_xy) > _SYMMETRIC * (shape.J_x * shape.J_y) ** 0.5:
        raise NotImplementedError(
            "This critical section has no axis of symmetry -- a corner column, or an opening on one side -- and the "
            "stress of §8.4.4.2.3 for it needs J_xy, which the equations do not read yet; see "
            "docs/architecture/punching-roadmap.md."
        )

    beta = max(section.loaded) / min(section.loaded)
    alpha_s = punching_eq.location_factor(_LOCATION[section.free_edges])
    lambda_s = punching_eq.size_effect_factor(d, imperial)
    v_c = punching_eq.concrete_shear_stress(
        float(concrete.f_c.to(CANONICAL[imperial]["stress"]).magnitude),
        beta,
        alpha_s,
        d,
        shape.b_0,
        lambda_s,
        concrete.lambda_factor,
        imperial,
    )
    phi_v_c = concrete.phi_v * v_c

    # b_1 runs the way the moment spans: x for M_y, y for M_x.
    width_x, width_y = section.widths
    gamma_v_x = punching_eq.moment_fraction_by_shear(punching_eq.moment_fraction_by_flexure(width_y, width_x))
    gamma_v_y = punching_eq.moment_fraction_by_shear(punching_eq.moment_fraction_by_flexure(width_x, width_y))
    M_sc_x, M_sc_y = shape.moments_at_centroid(V_u, M_x, M_y)

    contour: List[tuple[PunchingPoint, ...]] = []
    v_u = 0.0
    for line in shape.lines:
        points = []
        for x, y in line:
            arm_x, arm_y = shape.arms((x, y))
            # Each moment goes with its own arm: M_x bends the section across y, M_y across x.
            v = punching_eq.shear_stress(
                V_u,
                shape.b_0,
                d,
                gamma_v_x,
                M_sc_x,
                arm_y,
                shape.J_x,
                gamma_v_y,
                M_sc_y,
                arm_x,
                shape.J_y,
            )
            v_u = max(v_u, abs(v))
            points.append(
                PunchingPoint(x=_q(x, "length", imperial), y=_q(y, "length", imperial), v=_q(v, "stress", imperial))
            )
        contour.append(tuple(points))

    return PunchingSectionCheck(
        around=section.around,
        offset=_q(section.offset, "length", imperial),
        d=_q(d, "length", imperial),
        b_0=_q(shape.b_0, "length", imperial),
        b_x=_q(width_x, "length", imperial),
        b_y=_q(width_y, "length", imperial),
        free_edges=section.free_edges,
        x_g=_q(shape.x_g, "length", imperial),
        y_g=_q(shape.y_g, "length", imperial),
        J_x=_inertia(shape.J_x, imperial),
        J_y=_inertia(shape.J_y, imperial),
        J_xy=_inertia(shape.J_xy, imperial),
        V=_q(V_u, "force", imperial),
        M_x=_q(M_sc_x, "moment", imperial),
        M_y=_q(M_sc_y, "moment", imperial),
        v_u=_q(v_u, "stress", imperial),
        v_c=_q(phi_v_c, "stress", imperial),
        DCR=v_u / phi_v_c,
        contour=tuple(contour),
        factors=(
            PunchingFactor("beta", "Long to short side of the loaded area", "β", beta, "Table 22.6.5.2"),
            PunchingFactor("alpha_s", "Location of the column", "αs", alpha_s, "§22.6.5.3"),
            PunchingFactor("lambda_s", "Size effect factor", "λs", lambda_s, "§22.5.5.1.3"),
            PunchingFactor("v_c", "Concrete shear stress", "vc", _q(v_c, "stress", imperial), "Table 22.6.5.2"),
            PunchingFactor("gamma_v_x", "Share of Mx carried by shear", "γv,x", gamma_v_x, "§8.4.4.2.2"),
            PunchingFactor("gamma_v_y", "Share of My carried by shear", "γv,y", gamma_v_y, "§8.4.4.2.2"),
        ),
    )


def check_punching_ACI_318_19(node: "PunchingNode", force: "Forces") -> PunchingCheck:
    """Two-way shear at the connection, for one load combination.

    ACI 318-19 / CIRSOC 201-25 §22.6 for the resistance — §22.6.4 for the
    critical perimeter, §22.6.5.2 with Table 22.6.5.2 for v_c without shear
    reinforcement, §22.6.6 with Table 22.6.6.1 for v_c with it, §22.6.1.2 and
    §22.6.1.3 for ``v_n``, and §22.6.3.1 for the 8.3 MPa (100 psi) ceiling on
    ``sqrt(f'c)`` — and §8.4.4.2 for the share of the unbalanced moment that
    reaches the critical section as shear (§8.4.4.2.2 for gamma_v, §8.4.4.2.3
    for the linear variation). What has to hold is §8.5.1.1(d) in both:
    ``phi*v_n >= v_u`` at the critical sections of §8.4.4.1.

    Table 22.6.5.2 is the one place where the two codes print different
    coefficients; see the module docstring. Everything else cited here is
    word-for-word the same clause in both, which is why one checker serves them.

    A capital adds a critical section instead of moving one: §22.6.4.1(b) puts
    b_o no closer than d/2 to a change in thickness, such as the edge of a
    capital or a shear cap. Both sections are checked, each with its own depth,
    and the worst governs. An opening closer than 4h takes out the part of b_o
    between its tangents from the centroid of the column, §22.6.4.3.
    """
    column_support(node)
    without_reinforcement(node)
    punching_load(force)
    concrete = cast("Concrete_ACI_318_19", node.slab.concrete)
    imperial = concrete.is_imperial
    units = CANONICAL[imperial]

    # The node speaks in mm; the equations of the in-lb edition in inches.
    length = float((1 * mm).to(units["length"]).magnitude)

    sections = node.critical_sections(
        lambda d: punching_eq.critical_section_offset(d * length) / length,
        corner_style="sharp",
        opening_reach=OPENING_REACH_IN_THICKNESSES * node.slab.h,
    )
    V_u = float(force.V_z.to(units["force"]).magnitude)
    M_x = float(force.M_x.to(units["moment"]).magnitude)
    M_y = float(force.M_y.to(units["moment"]).magnitude)
    return PunchingCheck.from_sections(
        label=force.label,
        sections=[_check_section(concrete, section.scaled(length), V_u, M_x, M_y) for section in sections],
    )
