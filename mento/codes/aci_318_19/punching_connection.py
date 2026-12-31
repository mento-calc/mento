"""Local strip checks for nonprestressed slabs, ACI 318-19 and CIRSOC 201-25."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Literal, cast

from mento.codes.aci_318_19.equations import flexure, punching
from mento.punching_results import PunchingCheck, PunchingRequirement, PunchingSection, RequirementStatus
from mento.units import MPa, Quantity, inch, kNm, kip, mm, psi

if TYPE_CHECKING:
    from pint import Unit

    from mento.material import Concrete_ACI_318_19
    from mento.punching import PunchingNode

Axis = Literal["x", "y"]


def _bottom_required(section: PunchingSection, axis: Axis, demand: float) -> bool:
    """A moment that loads the side of a reached edge means sagging there.

    At an interior support the sign alone does not determine reversal at
    opposite faces. Check the declared top strip for gravity punching there.
    """
    side = "y" if axis == "x" else "x"
    return ("+" + side in section.edges and demand > 0) or ("-" + side in section.edges and demand < 0)


def _minimum(
    clause: str, bars: Axis, index: int | None, required: Quantity | None, provided: Quantity | None
) -> PunchingRequirement:
    status: RequirementStatus
    ratio = None
    if required is None:
        status = "not_applicable"
    elif provided is None:
        status = "incomplete"
    else:
        ratio = float(required / provided)
        status = "fail" if ratio > 1 else "pass"
    return PunchingRequirement(
        "minimum_steel",
        clause,
        status,
        reason="missing_top_steel" if required is not None and provided is None else None,
        demand=required,
        capacity=provided,
        DCR=ratio,
        load_index=index,
        direction=bars,
    )


def _strip_dimensions(node: PunchingNode, axis: Axis, L: Unit) -> tuple[float, float, float | None]:
    """Return transverse width, gross area and usable depth along the bars.

    A strip extending beyond a thickening has a known gross area but no
    single rectangular compression block. Do not credit full depth there.
    """
    slab, column, cap = node.slab, node.loaded_column, node.capital
    width = column.b if axis == "x" or column.shape == "circular" else column.h
    b = float(width.to(L).magnitude)
    h = float(slab.h.to(L).magnitude)
    t = float(cap.thickness.to(L).magnitude) if cap else 0.0
    projection = (float((cap.b if axis == "x" else cap.h).to(L).magnitude) - b) / 2 if cap else 0.0
    gaps = [
        float(node.edges[key].to(L).magnitude) if key in node.edges else math.inf for key in ("-" + axis, "+" + axis)
    ]
    strip = punching.effective_strip_width(b, h, gaps[0], gaps[1], extra_depth=t, projection=projection)
    depth = float((slab.d_y if axis == "x" else slab.d_x).to(L).magnitude)
    if cap is None:
        return strip, strip * h, depth
    thick_width = b + sum(min(projection, gap) for gap in gaps)
    gross = strip * h + min(strip, thick_width) * t
    if strip > thick_width:
        return strip, gross, None
    if cap.kind == "drop_panel":
        # §8.5.2.2 limits the depth credited for moment strength along the span.
        support = column.b if axis == "y" or column.shape == "circular" else column.h
        span_width = cap.b if axis == "y" else cap.h
        t = min(t, float((span_width - support).to(L).magnitude) / 8)
    return strip, gross, depth + t


def _strip_checks(
    node: PunchingNode, check: PunchingCheck, section: PunchingSection, axis: Axis, moment: Quantity
) -> tuple[PunchingRequirement, ...]:
    """Moment about x uses y bars over a width along x, and conversely."""
    slab = node.slab
    concrete = cast("Concrete_ACI_318_19", slab.concrete)
    imperial = slab.unit_system == "imperial"
    L, S = (inch, psi) if imperial else (mm, MPa)
    bars: Axis = "y" if axis == "x" else "x"
    steel = slab.A_s_y if bars == "y" else slab.A_s_x
    strip, gross, depth = _strip_dimensions(node, axis, L)
    area: Quantity | None = (steel * strip * L).to(L**2) if steel is not None else None
    fc = float(concrete.f_c.to(S).magnitude)
    fy = float(slab.steel_bar.f_y.to(S).magnitude)
    if not math.isfinite(fy) or fy <= 0:
        raise ValueError("Strip reinforcement needs finite positive yield strength.")
    index = check.load_index
    general = flexure.shrinkage_and_temperature_ratio() * gross
    assert section.lambda_s is not None
    special = punching.minimum_strip_steel(
        float(section.direct.to(S).magnitude),
        strip,
        float(check.b_0.to(L).magnitude),
        concrete.phi_v,
        section.alpha_s,
        fy,
        section.lambda_s,
        concrete.lambda_factor,
        fc,
        is_imperial=imperial,
    )
    minima = (
        _minimum("8.6.1.1", bars, index, general * L**2, area),
        _minimum("8.6.1.2", bars, index, special * L**2 if special is not None else None, area),
    )
    # Reinforcement is a distributed top mat over the strip. A local bottom
    # demand cannot be checked by borrowing the opposite face's bars.
    demand = moment.to(kip * inch if imperial else kNm)
    reason = None
    if _bottom_required(section, axis, float(demand.magnitude)):
        reason = "missing_bottom_steel"
    elif area is None:
        reason = "missing_top_steel"
    elif depth is None:
        reason = "variable_strip_depth"
    if reason is not None:
        flex = PunchingRequirement(
            "moment_flexure", "8.5.1.1(b)", "incomplete", reason, demand=demand, direction=axis, load_index=index
        )
    else:
        assert area is not None and depth is not None
        # §8.3.3.1 requires tension control even without any redistribution.
        rho_max = flexure.max_reinforcement_ratio(fc, fy, concrete.beta_1, 0.003, float(slab.steel_bar.epsilon_y))
        if area.magnitude > rho_max * strip * depth:
            flex = PunchingRequirement(
                "moment_flexure",
                "8.3.3.1",
                "fail",
                "not_tension_controlled",
                demand=demand,
                direction=axis,
                load_index=index,
            )
        else:
            nominal = flexure.nominal_moment_singly_reinforced(float(area.magnitude), fy, fc, strip, depth)
            capacity: Quantity = (concrete.phi_y * nominal * S * L**3).to(demand.units)
            ratio = float(abs(demand) / capacity)
            flex = PunchingRequirement(
                "moment_flexure",
                "8.5.1.1(b)",
                "fail" if ratio > 1 else "pass",
                demand=demand,
                capacity=capacity,
                DCR=ratio,
                direction=axis,
                load_index=index,
            )
    return (flex, *minima)


def punching_requirements(node: PunchingNode, checks: tuple[PunchingCheck, ...]) -> tuple[PunchingRequirement, ...]:
    """Keep each combination's own centroid, moment vector and direct stress."""
    result = [PunchingRequirement.for_shear(check, "8.5.1.1(d)") for check in checks]
    for check in checks:
        for case in check.section_checks or (check,):
            section = case.section
            assert section is not None
            # The top-mat API has no description of bars interrupted by a
            # hole, local steel at a thickness step, or a polygonal strip.
            if section.reference != "column":
                result.append(
                    PunchingRequirement(
                        "minimum_steel", "8.6.1", "incomplete", "step_reinforcement", load_index=case.load_index
                    )
                )
                continue
            mx, my = section.flexural_moments
            turned = node.turn() != 0
            if section.active_openings or turned or node.loaded_column.shape == "regular_polygon":
                reason = "rotated_strip" if turned else "polygon_strip"
                if section.active_openings:
                    reason = "opening_reinforcement"
                direction: Axis
                for direction, moment in (("x", mx), ("y", my)):
                    result.append(
                        PunchingRequirement(
                            "moment_flexure",
                            "8.5.1.1(b)",
                            "incomplete",
                            reason,
                            demand=moment,
                            direction=direction,
                            load_index=case.load_index,
                        )
                    )
                    result.append(
                        PunchingRequirement(
                            "minimum_steel",
                            "8.6.1",
                            "incomplete",
                            reason,
                            direction=direction,
                            load_index=case.load_index,
                        )
                    )
                continue
            result.extend(_strip_checks(node, case, section, "x", mx))
            result.extend(_strip_checks(node, case, section, "y", my))
    return tuple(result)
