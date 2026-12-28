"""Sizing of the punching reinforcement to EN 1992-1-1:2004 §6.4.5 and §9.4.3.

It looks for the widest spacing and the fewest legs that carry the shear at
``u_1`` and then for the rows it takes to reach the perimeter that needs none.
Every candidate is judged by the check of a declared reinforcement
(:mod:`mento.codes.EN_1992_2004_punching`), so what is sized here is what
``check()`` accepts.
"""

from __future__ import annotations

import math
from copy import copy
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional, Sequence, Tuple, cast

from mento.codes.EN_1992_2004_punching import first_row_distance, least_row_area, rows_inside
from mento.codes.en_1992_2004.equations import punching as eq
from mento.punching_rebar import PunchingReinforcement, StirrupGrid, StirrupStrips, StudRails
from mento.punching_results import PunchingCheck, PunchingDesign, envelope_punching, identify_checks
from mento.units import MPa, Quantity, mm

if TYPE_CHECKING:
    from mento.column import Column
    from mento.punching import PunchingNode

#: Spacings are whole centimetres, and two legs are no closer than this, in mm.
_STEP = 10.0
_CLOSEST = 50.0


def _length(value: Quantity, name: str) -> float:
    if not isinstance(value, Quantity) or not value.check("[length]"):
        raise TypeError(f"{name} must be a length Quantity.")
    return float(value.to(mm).magnitude)


def _whole(value: float) -> float:
    return math.floor(value / _STEP + 1e-9) * _STEP


def _sections(checks: Sequence[PunchingCheck], kind: str) -> list[PunchingCheck]:
    """The cases of every combination at the face, at u_1 or past the reinforcement."""

    def is_kind(case: PunchingCheck) -> bool:
        details = case.details
        assert details is not None
        if details.around == "reinforcement":
            return kind == "outer"
        return kind == ("face" if details.offset.magnitude == 0 else "basic")

    return [case for check in checks for case in check.section_checks if is_kind(case)]


def _leg_counts(side: float, d: float, given: Optional[int], step: int) -> list[int]:
    """Legs across a strip, from the fewest the spacing rule allows to the most that fit."""
    if given is not None:
        if isinstance(given, bool) or not isinstance(given, int) or given < 2 or given % step:
            raise ValueError("legs_x and legs_y must be integers of 2 or more, and even for stirrups.")
        return [given]
    fewest = math.ceil(side / eq.max_tangential_spacing(d, inside=True) - 1e-9) + 1
    fewest += fewest % step
    most = max(math.floor(side / _CLOSEST) + 1, fewest)
    return list(range(fewest, most + 1, step))


@dataclass(frozen=True)
class _Request:
    """What the user asked for, in mm where it is a float."""

    system: str
    diameter: Quantity
    f_yt: Quantity
    legs: Tuple[Optional[int], Optional[int]]

    def rebar(self, s_0: float, s: float, rows: int, legs: Tuple[int, int]) -> PunchingReinforcement:
        first, pitch = s_0 * mm, s * mm
        if self.system == "stirrup_grid":
            return StirrupGrid(self.diameter, first, pitch, rows, f_y=self.f_yt)
        if self.system == "studs":
            return StudRails(self.diameter, first, pitch, rows, *legs, f_y=self.f_yt)
        return StirrupStrips(self.diameter, first, pitch, rows, *legs, f_y=self.f_yt)

    def leg_choices(self, sides: Tuple[float, float], d: float) -> list[Tuple[int, int]]:
        """Legs in the strips at ±x and at ±y, growing together. A grid has none to choose."""
        if self.system == "stirrup_grid":
            return [(0, 0)]
        step = 1 if self.system == "studs" else 2
        # The strips past the faces at ±x spread along y, and the other way round.
        x, y = (_leg_counts(sides[1 - axis], d, self.legs[axis], step) for axis in (0, 1))
        return [(x[min(k, len(x) - 1)], y[min(k, len(y) - 1)]) for k in range(max(len(x), len(y)))]


def _with(node: "PunchingNode", rebar: PunchingReinforcement) -> "PunchingNode":
    other = copy(node)
    other.reinforcement = rebar
    return other


def design_punching_EN_1992_2004(
    node: "PunchingNode",
    *,
    system: str,
    diameter: Quantity,
    f_yt: Quantity,
    legs_x: Optional[int] = None,
    legs_y: Optional[int] = None,
    first: Optional[Quantity] = None,
    spacing: Optional[Quantity] = None,
    lines: Optional[int] = None,
    max_lines: int = 30,
    **others: object,
) -> PunchingDesign:
    """One arrangement for all the combinations: studs or stirrups in strips, or stirrups in a square grid.

    Without a ``spacing`` it takes the widest one, in whole centimetres, whose
    rows carry the shear, with the fewest legs. The strips are as wide as the
    column.
    """
    if system not in ("studs", "stirrups", "stirrup_grid"):
        raise ValueError("Use studs, stirrups or stirrup_grid.")
    unused = [name for name, value in others.items() if value is not None]
    if system == "stirrup_grid":
        unused += [name for name, value in (("legs_x", legs_x), ("legs_y", legs_y)) if value is not None]
    if unused:
        raise ValueError(f"EN 1992-1-1 has no use for {', '.join(unused)} in {system}: leave it out.")
    for name, count, least in (("lines", lines, 2 if system == "stirrup_grid" else 1), ("max_lines", max_lines, 2)):
        if count is not None and (isinstance(count, bool) or not isinstance(count, int) or count < least):
            raise ValueError(f"{name} must be an integer of {least} or more.")
    node._reinforceable()
    checks = identify_checks(node._shear_checks())
    bare = envelope_punching(checks)
    if bare.DCR <= 1 and lines is None:
        return PunchingDesign("not_required", bare)

    basic = _sections(checks, "basic")
    ceilings = {
        "stress_ceiling": max(case.DCR for case in _sections(checks, "face")),
        "reinforced_ceiling": max(case.DCR for case in basic) / eq.max_reinforced_factor(),
    }
    issues = [name for name, ratio in ceilings.items() if ratio > 1]
    d = float(basic[0].d.to(mm).magnitude)
    s_max = eq.max_radial_spacing(d)
    if issues:
        return PunchingDesign("rejected", bare, tuple(issues), s_max=s_max * mm, inner_DCR=max(ceilings.values()))

    nearest, farthest = eq.first_row_limits(d)
    starts = [_whole(farthest) - k * _STEP for k in range(int((_whole(farthest) - nearest) / _STEP) + 1)]
    if first is not None:
        starts = [_length(first, "first")]
    request = _Request(system, diameter, f_yt, (legs_x, legs_y))
    widest = max(_whole(s_max), _CLOSEST)
    spacings = (
        [widest - k * _STEP for k in range(int((widest - _CLOSEST) / _STEP) + 1)]
        if spacing is None
        else [_length(spacing, "spacing")]
    )
    f_ywd_ef = eq.effective_steel_stress(d, float(f_yt.to(MPa).magnitude) / node.slab.steel_bar.gamma_s)
    near = eq.opening_reach(d) * mm
    sides = node._column_size(cast("Column", node.column))

    # What is short of 0.75·v_Rd,c, by the length of the perimeter, for each combination.
    asked = [tuple(float(x.to(unit).magnitude) for x, unit in ((c.v_u, MPa), (c.v_c, MPa), (c.b_0, mm))) for c in basic]

    def needed(s: float) -> float:
        return max(eq.required_steel_area(v_Ed, v_Rd_c, s, f_ywd_ef, u_1) for v_Ed, v_Rd_c, u_1 in asked)

    # The rows inside u_1 have to carry the shear; how many there are does not change what each one has.
    s_0, s, legs, required, provided = starts[0], spacings[0], (0, 0), 0.0, 0.0
    for s, legs in ((s, legs) for s in spacings for legs in request.leg_choices(sides, d)):
        # Around a circle the nearest leg is farther than s_0.
        for s_0 in starts:
            rows = max(rows_inside(s_0, s, max_lines, d), 2)
            layout = _with(node, request.rebar(s_0, s, rows, legs)).reinforcement_layout(opening_reach=near)
            if first_row_distance(node, layout, s_0) <= farthest * (1 + 1e-9):
                break
        required, provided = needed(s), least_row_area(node, layout, len(layout.rows))
        if provided >= required:
            break

    trials: list[Tuple[int, str, float]] = []
    for rows in range(2, max_lines + 1) if lines is None else (lines,):
        reinforced = _with(node, request.rebar(s_0, s, rows, legs))
        outer = max(_sections(identify_checks(reinforced._shear_checks()), "outer"), key=lambda case: case.DCR)
        # Past two or three rows the strips no longer lengthen the perimeter: more of them is no use.
        stuck = bool(trials) and math.isclose(trials[-1][2], outer.DCR, rel_tol=1e-6)
        trials.append((rows, outer.combination, outer.DCR))
        if outer.DCR <= 1 or stuck:
            break
    result = reinforced.check()
    issues = sorted({item.name for item in result.requirements if item.status == "fail"} - {"shear_stress"})
    if provided < required:
        issues.append("insufficient_strength")
    if outer.DCR > 1:
        issues.append("outer_strength")
    return PunchingDesign(
        "rejected" if issues else "sized",
        bare,
        tuple(issues),
        A_v_required=required * mm**2,
        A_v_provided=provided * mm**2,
        s_max=s_max * mm,
        inner_DCR=max(case.DCR for case in _sections(reinforced.punching_checks, "basic")),
        outer=outer,
        trials=tuple(trials),
        reinforcement=reinforced.reinforcement,
        reinforced=result,
    )
