"""Notebook views of a punching shear node.

The punching counterpart to :mod:`mento.reports.views` and
:mod:`mento.reports.walls`: turning what a user typed into something they can
read back. ``PunchingSlab.data`` and ``PunchingNode.data`` delegate here so the
elements never import IPython (ADR-0004). The results are read from the
:class:`~mento.punching_results.PunchingCheck` of one combination: the one that
governs, or the one asked for. Nothing here computes a stress.

The labels of the result tables are English and go through the catalog of
:mod:`mento.i18n` when printed or written; the symbols are the design code's own
(``DesignCode.punching_symbols``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

import pandas as pd
from IPython.display import Markdown, display

from mento._version import __version__ as MENTO_VERSION
from mento.codes.registry import design_code
from mento.column import Column, WallSupport
from mento.i18n import get_language, translate
from mento.precompute import shown, unit_label
from mento.punching_rebar import PunchingReinforcement, StirrupStrips, StudRails
from mento.punching_results import governing_check
from mento.results import DocumentBuilder, Formatter, TablePrinter
from mento.units import Quantity, cm, inch

if TYPE_CHECKING:
    from mento.forces import Forces
    from mento.punching import PunchingNode, PunchingSlab
    from mento.punching_results import PunchingCheck, PunchingSectionCheck

Table = Dict[str, List[Any]]
Row = Tuple[str, str, Any, str]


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
    """One line per load combination: the punching load and both moments.

    ``V_z`` is the design punching load — ``V_u`` under ACI 318-19, ``V_Ed``
    under EN 1992-1-1 — and ``M_x`` / ``M_y`` are the unbalanced moments
    transferred to the slab about its two in-plane axes.
    """
    rows = []
    for force in self.forces:
        parts = [f"$V$={force.V_z:~P.1f}"]
        if force.M_x.magnitude != 0:
            parts.append(f"$M_{{x}}$={force.M_x:~P.1f}")
        if force.M_y.magnitude != 0:
            parts.append(f"$M_{{y}}$={force.M_y:~P.1f}")
        rows.append(f"- {force.label or 'unlabelled'}: " + ", ".join(parts))
    return "\n".join(rows) if rows else "- no forces"


def _support_label(support: Column | WallSupport, imperial: bool) -> str:
    """What the slab sits on: its shape, its size and the free edges next to it."""
    if isinstance(support, WallSupport):
        return (
            f"{support.kind} of a long wall, $b$={_length(support.b, imperial)}, "
            f"$l$={_length(support.l, imperial)} of each face."
        )

    if support.shape == "rectangular":
        dims = f"$b$={_length(support.b, imperial)}, $h$={_length(support.h, imperial)}"
    else:
        dims = f"$D$={_length(support.b, imperial)}"
    label = f"{support.position} {support.shape} column, {dims}."

    edges = []
    if support.edge_distance_x is not None:
        edges.append(f"$x$={_length(support.edge_distance_x, imperial)}")
    if support.edge_distance_y is not None:
        edges.append(f"$y$={_length(support.edge_distance_y, imperial)}")
    if edges:
        label += " Distance to free edge: " + ", ".join(edges) + "."
    return label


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
    """The slab, the column or wall it sits on, and the forces at the node.

    The view a user reaches for at the REPL: a slab on its own does not know
    its column, and checking the geometry you just typed means seeing both.
    """
    imperial = self.slab.unit_system == "imperial"
    header = f"**Punching node {self.id}** — {_support_label(self.column, imperial)}"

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


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------


def combination(node: "PunchingNode", force: Optional["Forces"] = None) -> Tuple["Forces", "PunchingCheck"]:
    """The combination a report describes and its check.

    ``force`` picks one of those checked; without it, the one that governs,
    as :func:`~mento.punching_results.governing_check` picks it.
    """
    checks = node.punching_checks
    forces = node._checked_forces
    if force is None:
        governing = governing_check(checks)
        index = next(k for k, check in enumerate(checks) if check is governing)
    else:
        # The node may hold equal forces in place of the ones it was checked with, in the same order.
        found = [k for k, pair in enumerate(zip(forces, node.forces)) if any(one is force for one in pair)]
        if not found:
            raise ValueError(f"No results found for Forces object with ID {force.id}.")
        index = found[0]
    return forces[index], checks[index]


def _symbols(node: "PunchingNode") -> Dict[str, str]:
    return design_code(node.slab.concrete).punching_symbols


def _table(title: str, rows: List[Row]) -> Table:
    return {
        title: [row[0] for row in rows],
        "Variable": [row[1] for row in rows],
        "Value": [row[2] for row in rows],
        "Unit": [row[3] for row in rows],
    }


def _place(section: "PunchingSectionCheck") -> str:
    """Where a section runs, as a title: a key of the i18n catalog."""
    return {
        "support": "Around the support",
        "capital": "Around the capital",
        "reinforcement": "Past the reinforcement",
    }[section.around]


def _stress(value: Quantity, imperial: bool) -> float:
    """A punching stress: a whole psi, or a hundredth of a MPa."""
    return float(shown(value, "stress", imperial, 0 if imperial else 2))


def _shown_inertia(value: Quantity, imperial: bool) -> float:
    return float(round(value.to(inch**4 if imperial else cm**4).magnitude, 0))


def forces_table(node: "PunchingNode", force: "Forces") -> Table:
    """The combination as it was given, at the axis of the column."""
    imperial = node.slab.concrete.is_imperial
    moment = unit_label("moment", imperial)
    return _table(
        "Design forces",
        [
            (
                "Punching load",
                _symbols(node)["load"],
                shown(force.V_z, "force", imperial, 2),
                unit_label("force", imperial),
            ),
            ("Moment that loads the +y side", "Mx", shown(force.M_x, "moment", imperial, 2), moment),
            ("Moment that loads the +x side", "My", shown(force.M_y, "moment", imperial, 2), moment),
        ],
    )


def section_table(node: "PunchingNode", section: "PunchingSectionCheck") -> Table:
    """Where one critical section runs and its properties."""
    imperial = node.slab.concrete.is_imperial
    length = unit_label("length", imperial)
    inertia = "in⁴" if imperial else "cm⁴"

    def size(name: str, symbol: str, value: Quantity) -> Row:
        return (name, symbol, shown(value, "length", imperial, 2), length)

    return _table(
        "Critical section",
        [
            size("Distance from the face", "", section.offset),
            size("Effective height", "d", section.d),
            size("Perimeter", _symbols(node)["perimeter"], section.b_0),
            size("Width along x", "bx", section.b_x),
            size("Width along y", "by", section.b_y),
            ("Free edges it runs to", "", section.free_edges, ""),
            size("Centroid from the column axis, x", "xg", section.x_g),
            size("Centroid from the column axis, y", "yg", section.y_g),
            ("Inertia for Mx", "Jx", _shown_inertia(section.J_x, imperial), inertia),
            ("Inertia for My", "Jy", _shown_inertia(section.J_y, imperial), inertia),
        ],
    )


def strength_table(node: "PunchingNode", section: "PunchingSectionCheck") -> Table:
    """The demand and the resistance of one critical section, ending on its DCR."""
    imperial = node.slab.concrete.is_imperial
    symbols = _symbols(node)
    stress = unit_label("stress", imperial)
    moment = unit_label("moment", imperial)
    point = section.critical_point
    x, y = (f"{shown(value, 'length', imperial, 1):.1f}" for value in (point.x, point.y))
    rows: List[Row] = [
        ("Mx at the centroid of the section", "Mx", shown(section.M_x, "moment", imperial, 2), moment),
        ("My at the centroid of the section", "My", shown(section.M_y, "moment", imperial, 2), moment),
    ]
    for factor in section.factors:
        if isinstance(factor.value, Quantity):
            value, unit = _stress(factor.value, imperial), stress
        else:
            value, unit = round(factor.value, 3), ""
        rows.append((factor.name, f"{factor.symbol} ({factor.clause})", value, unit))
    rows += [
        ("Largest shear stress", symbols["demand"], _stress(section.v_u, imperial), stress),
        ("Where it is", "(x, y)", f"({x}, {y})", unit_label("length", imperial)),
        ("Shear stress capacity", symbols["capacity"], _stress(section.v_c, imperial), stress),
        ("Demand Capacity Ratio", "DCR", round(section.DCR, 3), "✅" if section.DCR <= 1 else "❌"),
    ]
    return _table("Punching strength", rows)


def node_results(node: "PunchingNode") -> None:
    """The governing combination in Markdown, one line per critical section."""
    force, check = combination(node)
    imperial = node.slab.concrete.is_imperial
    symbols, unit = _symbols(node), unit_label("stress", imperial)
    formatter = Formatter()
    lines = [f"Punching, combination {force.label or 'unlabelled'}:", ""]
    for section in check.sections:
        lines.append(
            f"- {_place(section)}, {symbols['perimeter']} = {_length(section.b_0, imperial)}: "
            f"{symbols['demand']} = {_stress(section.v_u, imperial):g} {unit}, "
            f"{symbols['capacity']} = {_stress(section.v_c, imperial):g} {unit} → "
            f"{formatter.DCR(round(section.DCR, 3))}"
        )
    _show("\n".join(lines))


def node_results_detailed(node: "PunchingNode", force: Optional["Forces"] = None) -> None:
    """One combination, section by section, as console tables."""
    force, check = combination(node, force)
    language = get_language()
    print(translate("===== PUNCHING DETAILED RESULTS =====", language))
    print(translate("Combination: {label}", language, label=force.label or "-"))
    TablePrinter("FORCES", language).print_table_data(forces_table(node, force), headers="keys")
    for section in check.sections:
        title = _place(section)
        print(f"----- {translate(title, language)} -----")
        TablePrinter(title, language).print_table_data(section_table(node, section), headers="keys")
        TablePrinter(title, language).print_table_data(strength_table(node, section), headers="keys")


def node_results_detailed_doc(node: "PunchingNode", force: Optional["Forces"] = None) -> None:
    """The same as a Word document, saved in the working directory."""
    force, check = combination(node, force)
    code = node.slab.concrete.design_code
    doc = DocumentBuilder(title="Punching shear check", language=get_language())
    doc.add_heading("Punching node {id}", level=1, id=node.id)
    doc.add_text("Made with mento {version}. Design code: {design_code}", version=MENTO_VERSION, design_code=code)
    doc.add_text("Combination: {label}", label=force.label or "-")
    doc.add_table_data(pd.DataFrame(forces_table(node, force)))
    for section in check.sections:
        doc.add_heading(_place(section), level=2)
        doc.add_table_data(pd.DataFrame(section_table(node, section)))
        doc.add_table_dcr(pd.DataFrame(strength_table(node, section)))
    doc.save(f"Punching node {node.id} check {code}.docx")
