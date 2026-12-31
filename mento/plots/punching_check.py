"""Plan and developed signed stress along a checked perimeter. No design equations."""

from __future__ import annotations

from mento.reports.punching_messages import diagnostics

from copy import copy
import math
from typing import TYPE_CHECKING, Any

import numpy as np
from matplotlib.figure import Figure
from matplotlib.patches import Circle, Rectangle, Polygon
from matplotlib.ticker import FuncFormatter, MaxNLocator

if TYPE_CHECKING:
    from mento.punching import PunchingNode
    from mento.punching_results import PunchingCheck, PunchingDesign

INK = "#16364f"
TEAL = "#00796f"
BLUE = "#365fa8"
RUST = "#b33e17"
PALE = "#ecf3f6"
MUTED = "#486376"


def _number(x: float, _: Any = None) -> str:
    return f"{x:.5g}".replace(".", ",").replace("-", "−")


def _xy(point: Any, unit: str) -> tuple[float, float]:
    x, y = point
    return float(x.to(unit).magnitude), float(y.to(unit).magnitude)


def _paths(result: PunchingCheck) -> list[tuple[Any, Any, Any]]:
    """Ordered, unwrapped runs. Arc station is R times angle, never a chord approximation."""
    p = result.section
    if p is None:
        raise ValueError("A checked perimeter is required.")
    unit = "inch" if result.b_0.units == result.b_0.to("inch").units else "mm"
    total = float(result.b_0.to(unit).magnitude)
    runs = []
    for start, end in p.resisting_segments:
        first, last = _xy(start, unit), _xy(end, unit)
        runs.append((np.asarray([first, last]), math.dist(first, last)))
    for radius, a, b in p.arcs:
        r = float(radius.to(unit).magnitude)
        angles = np.linspace(a, b, 121)
        # Insert the analytical stationary points returned by the checker.
        for x, y, _v in p.vertex_stresses:
            u, v = _xy((x, y), unit)
            theta = math.atan2(v, u) % math.tau
            if a < theta < b and math.isclose(math.hypot(u, v), r, rel_tol=1e-10):
                angles = np.append(angles, theta)
        angles = np.unique(angles)
        runs.append((np.column_stack((np.cos(angles), np.sin(angles))) * r, r * (b - a)))
    if not runs or not math.isclose(sum(length for _, length in runs), total, rel_tol=1e-8):
        raise ValueError("Resisting length differs from the check.")
    tol = total * 1e-10
    paths = []
    cumulative = 0.0
    while runs:
        start_index = next(
            (
                (i, j)
                for i, (run, _) in enumerate(runs)
                for j in (0, -1)
                if not any(
                    np.linalg.norm(run[j] - other[k]) <= tol
                    for h, (other, _) in enumerate(runs)
                    if h != i
                    for k in (0, -1)
                )
            ),
            (0, 0),
        )
        i, j = start_index
        while True:
            run, length = runs.pop(i)
            if j:
                run = run[::-1]
            if len(run) > 2:
                steps = np.abs(np.diff(np.unwrap(np.arctan2(run[:, 1], run[:, 0]))))
                distances = np.r_[0, np.cumsum(steps)] * (length / steps.sum())
            else:
                distances = np.array([0, length])
            paths.append((run[:, 0], run[:, 1], distances + cumulative))
            cumulative += length
            nxt = next(
                (
                    (h, k)
                    for h, (other, _) in enumerate(runs)
                    for k in (0, -1)
                    if np.linalg.norm(other[k] - run[-1]) <= tol
                ),
                None,
            )
            if nxt is None:
                break
            i, j = nxt
    return paths


def _signed(result: PunchingCheck, parts: list[tuple[Any, Any, Any]]) -> list[Any]:
    """Sample the engine's signed field. Independently check its vertices and peak."""
    p = result.section
    if p is None or p.stress_gradient is None:
        raise ValueError("A checked section with a stress gradient is required.")
    origin = np.array([v.magnitude for v in p.centroid])
    slopes = np.array([v.magnitude for v in p.stress_gradient])
    points = np.array([(x.magnitude, y.magnitude, v.magnitude) for x, y, v in p.vertex_stresses], dtype=float)
    direct = p.direct.magnitude
    if not np.allclose((points[:, :2] - origin) @ slopes + direct, points[:, 2], rtol=1e-9, atol=1e-9):
        raise ValueError("Reported signed stresses disagree with the checked field.")
    values = [(np.column_stack((x, y)) - origin) @ slopes + direct for x, y, _s in parts]
    if not math.isclose(
        max(float(abs(a).max()) for a in values), float(result.v_u.magnitude), rel_tol=1e-8, abs_tol=1e-9
    ):
        raise ValueError("Peak on drawing differs from the checked demand.")
    return values


def _reinforcement(ax: Any, design: PunchingDesign, unit: str) -> None:
    layout = design.layout
    assert layout and design.bare.section
    radius = float(layout.diameter.to(unit).magnitude) / 2
    for line in range(layout.lines):
        for center in layout.centers(line):
            ax.add_patch(Circle(_xy(center, unit), radius, fc=BLUE, ec=INK, lw=0.45, zorder=4))
    for start, end in design.bare.section.resisting_segments:
        ax.plot(*zip(_xy(start, unit), _xy(end, unit)), ls=":", lw=1.2, color=BLUE, zorder=3)


def _corner_labels(parts: list[tuple[Any, Any, Any]]) -> dict[tuple[float, float], str]:
    """Use a single order for vertices in the plan, stress chart and Word table."""
    if len(parts) != 2 or any(len(x) != 2 for x, _, _ in parts):
        return {}
    first, second = parts
    if not np.allclose([first[0][-1], first[1][-1]], [second[0][0], second[1][0]], rtol=1e-10, atol=1e-10):
        return {}
    return {(first[0][0], first[1][0]): "A", (first[0][-1], first[1][-1]): "B", (second[0][-1], second[1][-1]): "C"}


def _comparable(a: PunchingCheck, b: PunchingCheck) -> bool:
    p, q = a.section, b.section
    return bool(
        p
        and q
        and p.method == "slab_axes_v11"
        and q.method == "principal_axes_421_20"
        and p.reference == q.reference
        and p.resisting_segments == q.resisting_segments
        and p.arcs == q.arcs
        and a.b_0.units == b.b_0.units
        and a.v_c == b.v_c
        and a.v_c.units == b.v_c.units
    )


def plot_check(
    node: PunchingNode,
    result: PunchingCheck,
    *,
    other: PunchingCheck | None = None,
    design: PunchingDesign | None = None,
) -> Figure:
    """A figure owned by its caller. The optional second field must share the same perimeter."""
    p = result.section
    if p is None:
        raise ValueError("Cannot draw a check without section data.")
    imperial = node.slab.unit_system == "imperial"
    unit, short, stress = ("inch", "in", "psi") if imperial else ("mm", "mm", "MPa")
    parts = _paths(result)
    values = _signed(result, parts)
    if other and not _comparable(result, other):
        raise ValueError("Draw different governing sections separately.")
    fig = Figure(figsize=(10.6, 4.7), facecolor="white")
    if design is not None:
        from textwrap import wrap

        state = "RECHAZADO" if design.issues else "INCOMPLETO" if design.missing else "PREDIMENSIONADO"
        heading = f"{state} · Exterior · {result.combination or 'Sin etiqueta'}"
        notes = diagnostics((*design.issues, *design.missing, *design.advisories))
        rows = wrap(heading, 88) + wrap(notes, 100)
        extra = 0.19 * len(rows)
        fig.set_figheight(4.7 + extra)
        fig.text(
            0.075,
            0.99,
            "\n".join(rows),
            va="top",
            fontsize=9,
            color=RUST if design.issues or design.missing else INK,
            fontweight="bold",
            parse_math=False,
        )
    plan = fig.add_axes((0.075, 0.214, 0.31, 0.684))
    graph = fig.add_axes((0.495, 0.214, 0.478, 0.684))
    if design is not None:
        scale_height = 4.7 / fig.get_figheight()
        for ax in (plan, graph):
            x0, y0, w, h = ax.get_position().bounds
            ax.set_position((x0, y0 * scale_height, w, h * scale_height))
    col = node.loaded_column
    face = col.face_distances(unit)
    span = max(face.values())
    stops = {k: face[k] + float(v.to(unit).magnitude) for k, v in node.edges.items()}
    bounds = [(float(a), float(b)) for x, y, _ in parts for a, b in zip(x, y)]
    bounds.extend([(-face["-x"], -face["-y"]), (face["+x"], face["+y"])])
    holes = []
    for hole in node.openings:
        x, y = _xy((hole.x, hole.y), unit)
        w, h = _xy((hole.b, hole.h), unit) if hole.shape == "rectangular" else _xy((hole.diameter, hole.diameter), unit)
        turn = float(hole.rotation.to("radian").magnitude) if hole.shape == "rectangular" else 0.0
        holes.append((x, y, w, h, hole.shape, math.degrees(turn)))
        c, s = abs(math.cos(turn)), abs(math.sin(turn))
        a, b = (w * c + h * s) / 2, (w * s + h * c) / 2
        bounds.extend([(x - a, y - b), (x + a, y + b)])
    if node.capital:
        w, h = _xy((node.capital.b, node.capital.h), unit)
        bounds.extend(
            [
                (-min(w / 2, stops.get("-x", w)), -min(h / 2, stops.get("-y", h))),
                (min(w / 2, stops.get("+x", w)), min(h / 2, stops.get("+y", h))),
            ]
        )
    xs, ys = zip(*bounds)
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    limit = 0.635 * max(max(xs) - min(xs), max(ys) - min(ys), span)
    left, right = max(cx - limit, -stops.get("-x", math.inf)), min(cx + limit, stops.get("+x", math.inf))
    bottom, top = max(cy - limit, -stops.get("-y", math.inf)), min(cy + limit, stops.get("+y", math.inf))
    plan.add_patch(Rectangle((left, bottom), right - left, top - bottom, fc=PALE, ec="none"))
    if node.capital:
        w, h = _xy((node.capital.b, node.capital.h), unit)
        cap_left, cap_right = max(left, -w / 2), min(right, w / 2)
        lo, hi = max(bottom, -h / 2), min(top, h / 2)
        plan.add_patch(
            Rectangle((cap_left, lo), cap_right - cap_left, hi - lo, fc="#dce9ee", ec=MUTED, ls="--", lw=0.9)
        )
    if col.shape == "rectangular":
        patch: Any = Rectangle(
            (-face["-x"], -face["-y"]),
            2 * face["+x"],
            2 * face["+y"],
            angle=math.degrees(node.turn()),
            rotation_point="center",
        )
    elif col.shape == "regular_polygon":
        patch = Polygon(col.polygon_vertices(unit))
    else:
        patch = Circle((0, 0), face["+x"])
    patch.set(facecolor="#bbcfdb", edgecolor="#647f92", lw=1.1)
    plan.add_patch(patch)
    if p.equivalent_side is not None:
        a = float(p.equivalent_side.to(unit).magnitude)
        plan.add_patch(Rectangle((-a / 2, -a / 2), a, a, fc="none", ec=INK, ls="--"))
    for k, v in stops.items():
        z = v if k[0] == "+" else -v
        if k[1] == "x":
            plan.plot([z, z], [bottom, top], lw=2.6, color=INK)
        else:
            plan.plot([left, right], [z, z], lw=2.6, color=INK)
    for x, y, w, h, shape, degrees in holes:
        opening: Any = (
            Circle((x, y), w / 2)
            if shape == "circular"
            else Rectangle((x - w / 2, y - h / 2), w, h, angle=degrees, rotation_point="center")
        )
        opening.set(fc="white", ec=MUTED, lw=1.2)
        plan.add_patch(opening)
    if p.active_openings:
        for start, end in p.gross_segments:
            plan.plot(*zip(_xy(start, unit), _xy(end, unit)), color=RUST, ls="--", lw=1.7)
    if design is not None:
        _reinforcement(plan, design, unit)
    for x, y, _station in parts:
        plan.plot(x, y, color=TEAL, lw=3.1, solid_capstyle="round", zorder=5)
    gx, gy = _xy(p.centroid, unit)

    def mark(x: float, y: float, label: str, style: str, color: str, offset: tuple[int, int]) -> None:
        plan.plot(x, y, style, ms=7, mec="white", mew=1.1, color=color, zorder=7)
        plan.annotate(
            label,
            (x, y),
            xytext=offset,
            textcoords="offset points",
            fontsize=11,
            fontweight="bold",
            color=color,
            ha="center",
            va="center",
            zorder=9,
            bbox=dict(fc="white", ec="none", alpha=0.88, pad=0.55),
        )

    if math.hypot(gx, gy) < limit * 0.06:
        mark(gx, gy, "O = G" if math.hypot(gx, gy) < limit * 1e-9 else "G", "D", INK, (0, 13))
    else:
        mark(0, 0, "O", "o", MUTED, (-11, 9))
        mark(gx, gy, "G", "D", INK, (11, 9))
    labels = _corner_labels(parts)
    simple = bool(labels)
    for (xx, yy), label in labels.items():
        mark(xx, yy, label, "o", TEAL, (10 if xx > cx else -10, 10 if yy > cy else -10))
    sx, sy = _xy(p.vertex, unit)
    variable = bool(np.ptp(np.concatenate(values)) > 1e-8)
    if variable:
        plan.plot(sx, sy, "o", ms=8.5, mec="white", mew=1.3, color=RUST, zorder=8)
    plan.set(xlim=(cx - limit, cx + limit), ylim=(cy - limit, cy + limit), aspect="equal")
    plan.set_xlabel(f"x ({short})")
    plan.set_ylabel(f"y ({short})", labelpad=1)
    plan.set_title("Planta de la sección", loc="left", pad=12)
    capacity = float(result.v_c.magnitude)
    graph.axhline(0, color="#849bab", lw=0.95)
    for sign in (1, -1):
        graph.axhline(sign * capacity, color=RUST, ls=(0, (5, 3)), lw=1.5, label="± límite" if sign == 1 else None)
    variants = [(result, values, TEAL, "-")]
    if other:
        variants.append((other, _signed(other, parts), BLUE, "--"))
    for check, series, color, ls in variants:
        assert check.section
        label = ("Ejes de losa" if check.section.method == "slab_axes_v11" else "Principales") if other else "Tensión"
        for i, ((_x, _y, station), field) in enumerate(zip(parts, series, strict=True)):
            graph.plot(station, field, color=color, lw=2.5, ls=ls, label=label if i == 0 else None, zorder=4)
            if not other:
                graph.fill_between(station, field, 0, color=color, alpha=0.09)
        if variable:
            px, py = _xy(check.section.vertex, unit)
            abscissa = min((math.hypot(xx - px, yy - py), ss) for x, y, s in parts for xx, yy, ss in zip(x, y, s))[1]
            graph.plot(
                abscissa, check.section.signed_stress.magnitude, "o", ms=7, color=color, mec="white", mew=1.1, zorder=6
            )
    extent = max([capacity] + [float(ch.v_u.magnitude) for ch, _, _, _ in variants])
    graph.set_xlim(-0.025 * result.b_0.magnitude, 1.025 * result.b_0.magnitude)
    graph.set_ylim(-extent * 1.21, extent * 1.21)
    if simple:
        graph.set_xticks([0, parts[0][2][-1], result.b_0.magnitude])
    graph.set_title(f"Tensión de corte con signo ({stress})", loc="left", pad=12)
    graph.set_xlabel(f"Longitud resistente acumulada ({short})")
    for ax in (plan, graph):
        ax.set_axisbelow(True)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
        if ax is plan or not simple:
            ax.xaxis.set_major_locator(MaxNLocator(nbins=5))
        for axis in (ax.xaxis, ax.yaxis):
            axis.set_major_formatter(FuncFormatter(_number))
            axis.label.set(color=MUTED, fontsize=11)
        ax.tick_params(length=0, pad=5, colors=MUTED, labelsize=11)
        ax.spines[:].set_visible(False)
        ax.grid(axis="both", color="#d6e1e7", lw=0.65)
        ax.set_title(ax.get_title(loc="left"), loc="left", color=INK, fontsize=13, fontweight="bold", pad=11)
    if simple:
        graph.set_xticks(
            [0, parts[0][2][-1], result.b_0.magnitude],
            [f"{k}  {_number(t)}" for k, t in zip("ABC", (0, parts[0][2][-1], result.b_0.magnitude))],
        )
    if extent <= 1.75 * capacity and capacity > 0:
        graph.set_yticks(np.linspace(-capacity, capacity, 5))
        graph.yaxis.set_major_formatter(FuncFormatter(lambda val, _: _number(float(f"{val:.4g}"))))
    graph.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, -0.195),
        ncol=3,
        frameon=False,
        fontsize=10.4,
        handlelength=1.8,
        handletextpad=0.55,
        columnspacing=1.1,
        labelcolor=INK,
    )
    return fig


def plot_results(node: PunchingNode, *, compare: bool = False, design_options: dict[str, Any] | None = None) -> Figure:
    """Always recalculate a copy to avoid rendering stale check data."""
    local = copy(node)
    if compare and design_options is not None:
        raise ValueError("Select a corner comparison or a reinforcement layout.")
    if compare:
        pair = local.compare_corner_methods()
        return plot_check(local, pair.slab_axes, other=pair.principal_axes)
    if design_options is not None:
        design = local.design(**design_options)
        if design.outer is None or design.layout is None:
            raise ValueError("An outer diagram needs a calculated layout. Supply fixed lines to inspect a trial.")
        return plot_check(local, design.outer, design=design)
    result = local.check()
    shear, both = result.shear, result.comparison
    assert shear is not None
    if both is not None and _comparable(both.slab_axes, both.principal_axes):
        return plot_check(local, both.slab_axes, other=both.principal_axes)
    return plot_check(local, shear)
