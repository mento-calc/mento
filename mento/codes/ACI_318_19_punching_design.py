"""Preliminary two-way shear design for cruciform arrays, ACI 318-19 and CIRSOC 201-25."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import TYPE_CHECKING, cast

from mento._geometry.edges import refuse_strip
from mento.codes.ACI_318_19_punching import _section_check
from mento.codes.aci_318_19.equations import punching_reinforcement as eq
from mento.codes.registry import design_code
from mento.codes.aci_318_19.punching_rules import PunchingRules
from mento.codes.aci_318_19.punching_sections import opening_clearances
from mento.punching_perimeter import PerimeterFloats, build_critical_perimeter
from mento.punching_results import (
    PunchingCheck,
    PunchingComparison,
    PunchingDesign,
    PunchingLayout,
    compare_methods,
    envelope_punching,
    identify_checks,
)
from mento.units import MPa, psi, inch, mm, Quantity

if TYPE_CHECKING:
    from pint.facets.plain import PlainUnit
    from mento.material import Concrete_ACI_318_19
    from mento.punching import PunchingNode


def _positive(value: Quantity, unit: PlainUnit, name: str) -> float:
    if not isinstance(value, Quantity) or not value.is_compatible_with(unit):
        raise ValueError(f"{name} must be a quantity compatible with {unit}.")
    x = float(value.to(unit).magnitude)
    if not math.isfinite(x) or x <= 0:
        raise ValueError(f"{name} must be positive and finite.")
    return x


def _count(value: int, minimum: int, name: str) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}.")
    return value


def _schedule_length(limit: float) -> float:
    """Adopt hundredths of the active length unit without exceeding the limit."""
    return math.floor(limit * 100) / 100


def _stud_product(
    studs: bool, db: float, ab: float, head: Quantity | None, rail_width: Quantity | None, unit: PlainUnit
) -> tuple[float | None, float | None]:
    """Declared sizes of the head and the rail, refused where they cannot belong to such a stud."""
    if not studs and (head is not None or rail_width is not None):
        raise ValueError("head and rail_width describe headed studs.")
    wide = None if head is None else _positive(head, unit, "head")
    rail = None if rail_width is None else _positive(rail_width, unit, "rail_width")
    # A square of the larger side holds any head, so its area is never below that of the head.
    if wide is not None and wide**2 < eq.MIN_HEAD_AREA_RATIO * ab:
        raise ValueError("The head must have at least 10 times the area of the shank (20.4.1, ASTM A1044).")
    if rail is not None and rail < db:
        raise ValueError("rail_width must be at least the diameter of the stud.")
    return wide, rail


def _edge_fit(
    room: float, db: float, cover: float, studs: bool, head: float | None, rail: float | None
) -> tuple[str | None, tuple[str, ...]]:
    """The issue of the legs closest to a free edge, and the data missing to move them in or to accept them.

    ``room`` goes from the edge to their axis. 20.5.1.3.6 asks for the cover of
    the slab over the heads and the rails. An undeclared head is taken as a round
    one of the least area, only to refuse what cannot fit.
    """
    missing = tuple(name for name, size in (("head", head), ("rail_width", rail)) if size is None) if studs else ()
    if room < db / 2:
        return "shaft_outside_slab", missing
    widest = db
    if studs:
        widest = max(head or math.sqrt(eq.MIN_HEAD_AREA_RATIO) * db, rail or 0.0)
    if room < (widest / 2 + cover) * (1 - 1e-9):
        return "edge_cover", missing
    return None, missing


def _spans(
    half: tuple[float, float], gaps: dict[str, float], clear: float
) -> tuple[tuple[float, float], tuple[float, float]]:
    """First and last leg on the faces normal to x and to y, in from any free edge closer than ``clear``.

    Only the ends by the edge move, so the section past the reinforcement is the
    same: there it runs straight to the edge.
    """

    def along(axis: int) -> tuple[float, float]:
        side, name = half[axis], "xy"[axis]
        low = -min(side, side + gaps.get(f"-{name}", math.inf) - clear)
        high = min(side, side + gaps.get(f"+{name}", math.inf) - clear)
        return (low, high) if low < high else (-side, side)

    return along(1), along(0)


def _outer_sections(
    node: PunchingNode, offset: float, unit: str, inner: tuple[str, ...], short: tuple[str, ...]
) -> list[PerimeterFloats]:
    """The shortest polygon past the reinforcement that fits on the slab, and any other as long.

    It runs to the edges the inner section reaches, where there is no
    reinforcement, and to those that stop some lines short. Whether it runs to
    another one depends on how far that edge is.
    """
    column = node.loaded_column
    trim = eq.outer_chamfer(offset, float(node.slab.d_avg.to(unit).magnitude))
    L = node.slab.d_avg.to(unit).units
    found = []
    for reach in node.free_edge_subsets():
        if len(reach) == 4 or not {*inner, *short} <= set(reach):
            continue
        section = build_critical_perimeter(
            column.b, column.h, offset * L, corners="straight", edges=node.edges, reach=reach, chamfer=trim * L
        ).floats(unit)
        if section.fits:
            found.append(section)
    if not found:
        raise ValueError("No section past the reinforcement fits on the slab.")
    least = min(section.length for section in found)
    found = [section for section in found if math.isclose(section.length, least, rel_tol=1e-12)]
    for section in found:
        refuse_strip(section.edges_reached)
    return found


def _clear_of_openings(node: PunchingNode, sections: list[PerimeterFloats], unit: str) -> None:
    """Refuse an opening that weakens a section or lies inside it, and pass over the rest."""
    if not node.openings:
        return
    x, y = (float(size.to(unit).magnitude) / 2 for size in (node.loaded_column.b, node.loaded_column.h))
    farthest = max(
        (math.hypot(max(abs(a) - x, 0.0), max(abs(b) - y, 0.0)) for section in sections for a, b in section.vertices),
        default=0.0,
    )
    nearest = min(opening_clearances(node, unit))
    if nearest < 4 * float(node.slab.h.to(unit).magnitude) or nearest <= farthest:
        raise NotImplementedError(
            "An opening within 4h of the column (22.6.4.3) or inside the section past the reinforcement "
            "needs a separate layout. Use check() for the slab without reinforcement."
        )


def _worse(
    runs: list[tuple[PunchingCheck, ...]],
) -> tuple[tuple[PunchingCheck, ...], PunchingComparison | None]:
    """The worse method of each combination, and both side by side where there are two."""
    checks = tuple(max(pair, key=lambda check: check.DCR) for pair in zip(*runs, strict=True))
    return checks, compare_methods(*runs) if len(runs) == 2 else None


def design_punching_ACI_318_19(
    node: PunchingNode,
    *,
    system: str,
    diameter: Quantity,
    f_yt: Quantity,
    legs_x: int | None,
    legs_y: int | None,
    first: Quantity | None,
    spacing: Quantity | None,
    lines: int | None,
    max_lines: int,
    bar_area: Quantity | None,
    steel_grade: str | None = None,
    head: Quantity | None = None,
    rail_width: Quantity | None = None,
    edge_cover: Quantity | None = None,
) -> PunchingDesign:
    """One common layout for all combinations, without changing the bare check snapshot.

    At a corner without a method it is one for both methods too. They share the
    sections and the strength, so the worse stress of each section covers both.
    """
    if node.loaded_column.shape != "rectangular":
        raise NotImplementedError("Reinforcement design requires a rectangular column. Use check() for other supports.")
    if node.capital is not None:
        raise NotImplementedError(
            "Use check() for capitals. Reinforcement layout across a step needs separate verification."
        )
    if system not in ("studs", "stirrups"):
        raise ValueError("Use studs or stirrups.")
    studs = system == "studs"
    imper = node.slab.unit_system == "imperial"
    L, S = (inch, psi) if imper else (mm, MPa)
    unit = "inch" if imper else "mm"
    db = _positive(diameter, L, "diameter")
    rules: PunchingRules = design_code(node.slab.concrete).requires("punching_rules")(imper)
    fy, grade, notices = rules.steel(studs, _positive(f_yt, S, "f_yt"), db, steel_grade)
    ab = math.pi * db**2 / 4 if bar_area is None else _positive(bar_area, L**2, "bar_area")
    if ab > 1.05 * math.pi * db**2 / 4:
        raise ValueError("Bar area inconsistent with nominal diameter (over 5% above circular area).")
    wide, rail = _stud_product(studs, db, ab, head, rail_width, L)
    if edge_cover is not None:
        _positive(edge_cover, L, "edge_cover")
    _count(max_lines, 1, "max_lines")
    if lines is not None:
        _count(lines, 1, "lines")
    nodes = node._by_corner_method() if node._undecided_corner else (node,)
    bare_checks, corner_bare = _worse([one._shear_checks() for one in nodes])
    bare = envelope_punching(bare_checks)
    section = bare.section
    assert section is not None
    d = float(bare.d.to(L).magnitude)
    b0 = float(bare.b_0.to(L).magnitude)
    vu = float(bare.v_u.to(S).magnitude)
    concrete = cast("Concrete_ACI_318_19", node.slab.concrete)
    fc = float(concrete.f_c.to(S).magnitude)
    phi = concrete.phi_v
    vc, exterior = eq.concrete_with_reinforcement(
        fc, section.beta, section.alpha_s, d, b0, concrete.lambda_factor, studs=studs, is_imperial=imper
    )
    limit = eq.maximum_demand(fc, phi, studs=studs, is_imperial=imper)
    detail = eq.peripheral_spacing(d, vu, fc, phi, studs=studs, is_imperial=imper)
    demand, minimum = eq.steel_per_spacing(vu, phi, vc, fc, b0, fy, studs=studs, is_imperial=imper)
    need = max(demand, minimum)
    s0 = _schedule_length(d / 2) if first is None else _positive(first, L, "first")
    target = detail if spacing is None else _positive(spacing, L, "spacing")
    b, h = (float(size.to(L).magnitude) for size in (node.loaded_column.b, node.loaded_column.h))
    nx = math.ceil(h / (2 * d)) + 1 if legs_x is None else _count(legs_x, 2, "legs_x")
    ny = math.ceil(b / (2 * d)) + 1 if legs_y is None else _count(legs_y, 2, "legs_y")
    if bare.DCR <= 1 and lines is None:
        return PunchingDesign("not_required", bare, corner_bare=corner_bare)
    _clear_of_openings(node, [], unit)
    if sum(math.isclose(float(p.to(L).magnitude), b0, rel_tol=1e-12) for p in section.candidate_lengths) != 1:
        raise NotImplementedError("Cruciform design needs a unique inner perimeter.")
    faces_x = 2 - sum(e.endswith("x") for e in section.edges)
    faces_y = 2 - sum(e.endswith("y") for e in section.edges)
    # Automatic counts for stirrups allow pairing. Fixed counts may represent multiple-leg stirrups.
    step = 1 if studs else 2
    if legs_x is None:
        nx += (-nx) % step
    if legs_y is None:
        ny += (-ny) % step
    count = nx * faces_x + ny * faces_y
    # Fill missing leg counts proportionally to the face widths at the target pitch.
    extra = max(0.0, need * target / ab - count)
    free_width = (faces_x * h if legs_x is None else 0.0) + (faces_y * b if legs_y is None else 0.0)
    if legs_x is None:
        nx += step * math.ceil(extra * h / (step * free_width))
    if legs_y is None:
        ny += step * math.ceil(extra * b / (step * free_width))
    count = nx * faces_x + ny * faces_y
    provided = count * ab
    # By a free edge the outer legs move in until the steel has its cover. Without the product nothing says how far.
    gaps = {side: float(gap.to(L).magnitude) for side, gap in node.edges.items()}
    cover = float((node.slab.c_c if edge_cover is None else edge_cover).to(L).magnitude)
    body = max(db, wide or 0.0)
    known = not studs or (wide is not None and rail is not None)
    clear = max(body, rail or 0.0) / 2 + cover if known else -math.inf
    spans = _spans((b / 2, h / 2), gaps, clear)
    pitch_x, pitch_y = ((high - low) / (n - 1) for (low, high), n in zip(spans, (nx, ny)))
    smax = min(detail, provided / need) if need else detail
    # Adopt a pitch representable in the schedule BEFORE checking both sections.
    # Fixed layouts retain the supplied pitch, including finer precision.
    s = _schedule_length(smax) if spacing is None else target
    if s <= 0:
        return PunchingDesign("rejected", bare, ("shaft_interference",), s_max=smax * L, corner_bare=corner_bare)
    vs = provided * fy / (b0 * s)
    ratio = vu / min(limit, phi * (vc + vs))
    # ACI 421.1R-20 §4.3.2 discusses close first stirrups. For studs flag for review only.
    advisories: tuple[str, ...] = ("review_short_first_offset",) if s0 < 0.35 * d else ()
    advisories += notices
    if not studs and (nx % 2 or ny % 2):
        advisories += ("review_stirrup_pairing",)
    issues: list[str] = []
    if not studs and d < max(6.0 if imper else 150.0, 16 * db):
        issues.append("stirrup_depth")
    if vu > limit:
        issues.append("stress_ceiling")
    if s0 > d / 2:
        issues.append("first_line")
    if s > detail:
        issues.append("radial_spacing")
    if s > (provided / demand if demand else math.inf) or vu > phi * (vc + vs):
        issues.append("insufficient_strength")
    if s > (provided / minimum if minimum else math.inf):
        issues.append("stud_minimum")
    if pitch_x > 2 * d or pitch_y > 2 * d:
        issues.append("transverse_spacing")
    crowded = min(pitch_x, pitch_y) <= max(body, rail or 0.0) or min(s, s0 * math.sqrt(2)) <= body
    if crowded or s0 <= body / 2:
        issues.append("shaft_interference")
    # Even an inadmissible fixed layout gets an outer check for diagnosis.
    if issues and lines is None:
        return PunchingDesign(
            "rejected",
            bare,
            tuple(issues),
            advisories=advisories,
            vu_limit=limit * S,
            s_max=smax * L,
            s_detail=detail * L,
            inner_DCR=ratio,
            A_v_strength=demand * s * L**2,
            A_v_min=minimum * s * L**2,
            A_v_required=need * s * L**2,
            A_v_provided=provided * L**2,
            corner_bare=corner_bare,
        )
    # The lines that fit before each free edge the inner section does not reach.
    least_body = db if not studs else max(wide or math.sqrt(eq.MIN_HEAD_AREA_RATIO) * db, rail or 0.0)
    room_for = {
        side: max(0, math.floor((gap - cover - least_body / 2 - s0) / s + 1 + 1e-9))
        for side, gap in gaps.items()
        if side not in section.edges
    }
    history: list[tuple[int, str, float]] = []
    for n in [lines] if lines is not None else range(1, max_lines + 1):
        short = {side: fit for side, fit in room_for.items() if fit < n}
        polygons = _outer_sections(node, eq.outer_offset(s0 + (n - 1) * s, d), unit, section.edges, tuple(short))
        runs = [
            identify_checks(
                tuple(
                    max(
                        (
                            _section_check(
                                one, f, p, (p.length,), outer_capacity=phi * exterior, outer_row="e" if studs else "a"
                            )
                            for p in polygons
                        ),
                        key=lambda check: check.DCR,
                    )
                    for f in node.forces
                )
            )
            for one in nodes
        ]
        checks, corner_outer = _worse(runs)
        outer = envelope_punching(checks)
        history.append((n, outer.combination, outer.DCR))
        if outer.DCR <= 1:
            break
    if outer.DCR > 1:
        issues.append("outer_strength" if lines is not None else "search_limit")
    poly = polygons[0]
    _clear_of_openings(node, polygons, unit)
    # A crack at 45 degrees from the column crosses the lines within d of it, on every side.
    if any(fit < sum(s0 + k * s <= d * (1 + 1e-9) for k in range(n)) for fit in short.values()):
        issues.append("edge_lines")
    layout = PunchingLayout(
        system,
        db * L,
        fy * S,
        ab * L**2,
        nx,
        ny,
        count,
        s0 * L,
        s * L,
        n,
        grade,
        (b / 2 * L, h / 2 * L),
        section.edges,
        cut_short=tuple(short.items()),
    )
    if spans != ((-h / 2, h / 2), (-b / 2, b / 2)):
        (low_x, high_x), (low_y, high_y) = spans
        layout = replace(layout, spans=((low_x * L, high_x * L), (low_y * L, high_y * L)))
    # Keep numerical trials for diagnosis even if the steel cannot fit.
    missing: tuple[str, ...] = ()
    room = layout.edge_distance(node.edges)
    if room is not None:
        space = float(room.to(L).magnitude)
        # Heads and rails closer than a pitch would touch each other, so farther than this they always fit.
        if known or space < max(s, pitch_x, pitch_y) / 2 + cover:
            misfit, missing = _edge_fit(space, db, cover, studs, wide, rail)
        else:
            misfit = None
        if misfit is not None:
            issues.append(misfit)
    return PunchingDesign(
        "rejected" if issues else "incomplete" if missing else "sized",
        bare,
        tuple(issues),
        layout=layout,
        advisories=advisories,
        missing=missing,
        A_v_strength=demand * s * L**2,
        A_v_min=minimum * s * L**2,
        A_v_required=need * s * L**2,
        A_v_provided=provided * L**2,
        s_max=smax * L,
        s_detail=detail * L,
        phi_vc_inner=phi * vc * S,
        phi_vs=phi * vs * S,
        vu_limit=limit * S,
        inner_DCR=ratio,
        outer=outer,
        outer_checks=checks,
        corner_bare=corner_bare,
        corner_outer=corner_outer,
        trials=tuple(history),
        outer_area=poly.enclosed_area * L**2,
        pressure_centroid=(poly.enclosed_centroid[0] * L, poly.enclosed_centroid[1] * L),
    )
