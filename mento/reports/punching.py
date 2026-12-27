"""Notebook views of a punching shear node.

The punching counterpart to :mod:`mento.reports.views` and
:mod:`mento.reports.walls`: turning what a user typed into something they can
read back. ``PunchingSlab.data`` and ``PunchingNode.data`` delegate here so the
elements never import IPython (ADR-0004).

The check view displays the governing combination and the signed peak.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from IPython.display import Markdown, display
from mento.column import WallSupport
from mento.punching_rebar import PunchingReinforcement, StirrupStrips, StudRails
from mento.units import Quantity

if TYPE_CHECKING:
    from mento.punching import PunchingNode, PunchingSlab
    from mento.punching_results import PunchingCheck, PunchingComparison, PunchingDesign


def _show(markdown: str) -> None:
    """Render Markdown in a notebook; IPython ships no type information."""
    display(Markdown(markdown))  # type: ignore[no-untyped-call]


def _length(value: Quantity, imperial: bool) -> str:
    """A length in the units of its unit system, at drawing precision."""
    return f"{value.to('inch'):~P.2f}" if imperial else f"{value.to('cm'):~P.1f}"


def _diameter(value: Quantity, imperial: bool) -> str:
    """Bare bar size, as a drawing writes it — the ``Ø`` already says what it is."""
    if imperial:
        return f"{value.to('inch').magnitude:.3f}"
    return f"{value.to('mm').magnitude:.0f}"


def _area_per_width(value: Quantity, imperial: bool) -> str:
    return f"{value.to('inch**2/ft'):~P.2f}" if imperial else f"{value.to('cm**2/m'):~P.2f}"


def _rebar_label(slab: "PunchingSlab", direction: str) -> str:
    """The bars of one direction, base mat first: ``Ø12/15 cm ++ Ø16/15 cm``."""
    imperial = slab.unit_system == "imperial"
    parts = []
    for d_b, s_b in slab._bar_sets(direction):
        if d_b.magnitude <= 0:
            continue
        parts.append(f"Ø{_diameter(d_b, imperial)}/{_length(s_b, imperial)}")
    if not parts:
        return "not declared"
    return " ++ ".join(parts)


def _rho_label(rho: Optional[float]) -> str:
    return "—" if rho is None else f"{rho:.4f}"


def slab_data(self: "PunchingSlab") -> None:
    """Slab thickness, cover, derived depths, derived ratios and materials."""
    imperial = self.unit_system == "imperial"
    inner = "y" if self.outer_direction == "x" else "x"

    lines = [
        f"Punching slab, $h$={_length(self.h, imperial)}, "
        f"$c_{{c}}$={_length(self.c_c, imperial)}, "
        f"Concrete {self.concrete.name}, Rebar {self.steel_bar.name}.",
        "",
        f"Top rebar x: {_rebar_label(self, 'x')}, "
        f"$d_{{x}}$={_length(self.d_x, imperial)}, "
        f"$\\rho_{{x}}$={_rho_label(self.rho_x)}",
        "",
        f"Top rebar y: {_rebar_label(self, 'y')}, "
        f"$d_{{y}}$={_length(self.d_y, imperial)}, "
        f"$\\rho_{{y}}$={_rho_label(self.rho_y)}",
        "",
        f"$d_{{avg}}$={_length(self.d_avg, imperial)}, "
        f"$\\rho_{{l}}$={_rho_label(self.rho_l)} "
        f"({self.outer_direction} outside {inner}).",
    ]

    A_s_x, A_s_y = self.A_s_x, self.A_s_y
    if A_s_x is not None or A_s_y is not None:
        as_x = "—" if A_s_x is None else _area_per_width(A_s_x, imperial)
        as_y = "—" if A_s_y is None else _area_per_width(A_s_y, imperial)
        lines += ["", f"$A_{{s,x}}$={as_x}, $A_{{s,y}}$={as_y}."]
    else:
        lines += [
            "",
            "No reinforcement declared — the effective depths assume a two-mat "
            "estimate and ρ is unknown. Declare it with `set_rebar_x()` / `set_rebar_y()`.",
        ]

    markdown_content = "\n".join(lines)
    self._md_data = markdown_content
    _show(markdown_content)
    return None


def _forces_label(self: "PunchingNode") -> str:
    """One line per load combination: the vertical force and both moments.

    The node's actions are what the columns apply to the slab at the joint:
    ``V_z`` signed and positive up, ``M_x`` / ``M_y`` by the right-hand rule
    about the slab's axes (:class:`~mento.punching.PunchingForces`). They keep the
    units they were given, so the view converts them to the slab's system.
    """
    imperial = self.slab.unit_system == "imperial"
    force_unit, moment_unit = ("kip", "kip*ft") if imperial else ("kN", "kN*m")
    rows = []
    for force in self.forces:
        parts = [f"$V$={force.V_z.to(force_unit):~P.1f}"]
        if force.M_x.magnitude != 0:
            parts.append(f"$M_{{x}}$={force.M_x.to(moment_unit):~P.1f}")
        if force.M_y.magnitude != 0:
            parts.append(f"$M_{{y}}$={force.M_y.to(moment_unit):~P.1f}")
        if force.q_u.magnitude != 0:
            pressure = "lbf/ft**2" if imperial else "kN/m**2"
            parts.append(f"$q_u$={force.q_u.to(pressure):~P.3f}")
        rows.append(f"- {force.label or 'unlabelled'}: " + ", ".join(parts))
    return "\n".join(rows) if rows else "- no forces"


def _reinforcement_label(rebar: PunchingReinforcement, imperial: bool) -> str:
    """The shear reinforcement as declared: kind, rows, spacing and longitudinal bars."""
    bar = f"Ø{_diameter(rebar.d_b, imperial)}"
    if isinstance(rebar, StudRails):
        kind = f"studs {bar} on rails, {rebar.rails_x} at each face along x and {rebar.rails_y} along y"
    elif isinstance(rebar, StirrupStrips):
        kind = f"stirrups {bar} in strips, {rebar.legs_x} legs per row along x and {rebar.legs_y} along y"
    else:
        kind = f"stirrups {bar} in a square grid"
    label = (
        f"Punching reinforcement: {kind}; {rebar.n} rows every {_length(rebar.s, imperial)}, "
        f"the first at {_length(rebar.s_0, imperial)}."
    )
    if not isinstance(rebar, StudRails) and rebar.d_b_long is not None and rebar.l_long is not None:
        label += (
            f" Longitudinal bars Ø{_diameter(rebar.d_b_long, imperial)}, the top ones "
            f"{_length(rebar.l_long, imperial)} past the column."
        )
    return label


def node_data(self: "PunchingNode") -> None:
    """The slab, the column it sits on, and the forces at the node.

    The view a user reaches for at the REPL: a slab on its own does not know
    its column, and checking the geometry you just typed means seeing both.
    """
    imperial = self.slab.unit_system == "imperial"
    column = self.column

    if isinstance(column, WallSupport):
        header = (
            f"**Punching node {self.id}** — {column.kind} of a long wall, $b$={_length(column.b, imperial)}, "
            f"$l$={_length(column.l, imperial)} of each face."
        )
    else:
        if column.shape == "rectangular":
            dims = f"$b$={_length(column.b, imperial)}, $h$={_length(column.h, imperial)}"
        else:
            dims = f"$D$={_length(column.b, imperial)}"
        if column.shape == "regular_polygon":
            dims += f", {column.sides} sides, first vertex on +x"
        if self.column_model:
            dims += f", model `{self.column_model}`"
        header = f"**Punching node {self.id}** — {column.shape} column, {dims}."

    if self.edges:
        edges = [f"{side} {_length(distance, imperial)}" for side, distance in self.edges.items()]
        header += " Distance from the column face to each free edge: " + ", ".join(edges) + "."

    if self.capital is not None:
        cap = self.capital
        header += (
            f" Capital {_length(cap.b, imperial)} × {_length(cap.h, imperial)}, "
            f"thickness {_length(cap.thickness, imperial)}."
        )
    if self.openings:
        header += f" {len(self.openings)} opening(s)."

    _show(header)
    slab_data(self.slab)
    if self.reinforcement is not None:
        _show(_reinforcement_label(self.reinforcement, imperial))
    _show("Forces:\n\n" + _forces_label(self))
    return None


def show_check(result: "PunchingCheck") -> None:
    """Display the signed peak separately from the absolute demand."""
    p = result.section
    if p is None:
        raise ValueError("The check has no section details.")
    x, y = p.vertex
    location = ", ".join(p.edges) or "closed"
    status = "above limit" if result.DCR > 1 else "within shear limit"
    if p.strength_rows:
        rows_text = " · ".join(f"({k}) {v:~P.5f}" for k, v in p.strength_rows)
        _show(
            f"**{p.edition} · Table {p.strength_table}** · Governing {', '.join(p.governing_rows)}\n\n"
            f"Design stresses including φ · {rows_text} · λs = {p.lambda_s:.5f}"
        )
    if p.column_model == "circular_arc":
        _show("**Research only.** Round contour with tangent legs. Moment transfer on arcs needs independent review.")
    elif p.equivalent_side is not None:
        _show(f"Equivalent square side {p.equivalent_side:~P.3f}. Free edges remain in their physical positions.")
    if result.section_checks:
        rows = ["| Reference | Gross | Effective | d | DCR |", "|---|---:|---:|---:|---:|"]
        for r in result.section_checks:
            if r.section:
                rows.append(
                    f"| {r.section.reference} | {r.section.gross_length:~P.2f} | {r.b_0:~P.2f} | {r.d:~P.2f} | {r.DCR:.5f} |"
                )
        _show("\n".join(rows))
    _show(
        f"**{result.combination or 'unlabelled'}** · `{p.column_model}` · `{p.method}` · {location} · {p.reference}\n\n"
        f"Perimeter {result.b_0:~P.2f}, effective depth {result.d:~P.2f}, "
        f"net shear {p.V_net:~P.2f}. Signed peak {p.signed_stress:~P.4f} at ({x:~P.2f}, {y:~P.2f}).\n\n"
        f"**DCR {result.DCR:.5f}** ({status}). Design shear strength {result.v_c:~P.4f}. "
        "Check without shear reinforcement. Flexure and detailing require separate verification."
    )


def show_comparison(pair: "PunchingComparison") -> None:
    """Show both critical combinations, even when their labels differ."""
    show_check(pair.slab_axes)
    show_check(pair.principal_axes)
    if pair.different_outcome:
        _show("**Review required. Only one envelope exceeds the shear limit.**")
    if pair.crossings:
        _show("Combinations with differing outcomes: " + ", ".join(k or "unlabelled" for k in pair.crossings))


def show_design(result: "PunchingDesign") -> None:
    """Notebook summary with distinct status, inner and outer limits."""
    parts = [
        f"**Preliminary punching design · {result.status}**",
        f"Bare DCR {result.bare.DCR:.5f} ({result.bare.combination}).",
    ]
    if result.bare.section and result.bare.section.edition:
        parts.append(
            f"{result.bare.section.edition} · Bare table {result.bare.section.strength_table}, "
            f"row {', '.join(result.bare.section.governing_rows)}. Reinforced table 22.6.6.1."
        )
    if result.issues:
        parts.append("**Review** " + ", ".join(result.issues))
    if result.advisories:
        parts.append("Advisories " + ", ".join(result.advisories))
    if result.layout is not None:
        p = result.layout
        if p.steel_grade:
            parts.append(f"{p.steel_grade} · fyt {p.f_yt:~P.2f}.")
        parts.append(
            f"{p.system}, {p.lines} lines of {p.legs_per_line}, diameter {p.diameter:~P.3f}. "
            f"First {p.first:~P.3f}, pitch {p.spacing:~P.4f}, maximum {result.s_max:~P.4f}."
        )
    if result.inner_DCR is not None:
        parts.append(
            f"Inner DCR {result.inner_DCR:.6f}. Required per line {result.A_v_required:~P.6f}, "
            f"provided {result.A_v_provided:~P.6f}."
        )
    if result.outer is not None:
        p_out = result.outer
        parts.append(f"Outer DCR {p_out.DCR:.6f} ({p_out.combination}), perimeter {p_out.b_0:~P.3f}.")
    parts.append("Check anchorage, actual fit, cover, flexure and integrity separately.")
    _show("\n\n".join(parts))
