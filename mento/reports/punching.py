"""Notebook views of a punching shear node.

The punching counterpart to :mod:`mento.reports.views` and
:mod:`mento.reports.walls`: turning what a user typed into something they can
read back. ``PunchingSlab.data`` and ``PunchingNode.data`` delegate here so the
elements never import IPython (ADR-0004).

The labels of the result tables are English and go through the catalog of
:mod:`mento.i18n` when printed or written; the symbols are the design code's own
(``DesignCode.punching_symbols``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

import pandas as pd
from docx.shared import Cm
from IPython.display import Markdown, display

from mento._version import __version__ as MENTO_VERSION
from mento.codes.registry import design_code
from mento.column import WallSupport
from mento.i18n import get_language, translate
from mento.precompute import shown, unit_label
from mento.punching_rebar import PunchingReinforcement, StirrupStrips, StudRails
from mento.punching_results import governing_check
from mento.results import VERDICT_COLUMN, DocumentBuilder, Formatter, TablePrinter
from mento.units import Quantity, cm, inch

if TYPE_CHECKING:
    from mento.punching import PunchingForces, PunchingNode, PunchingSlab
    from mento.punching_results import (
        PunchingCheck,
        PunchingComparison,
        PunchingConnection,
        PunchingDesign,
        PunchingFactor,
        PunchingRequirement,
        PunchingSectionCheck,
    )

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
    """One line per load combination: the vertical force and both moments.

    The node's actions are what the columns apply to the slab at the joint:
    ``V_z`` signed and positive up, ``M_x`` / ``M_y`` positive where they load
    the +y / +x side (:class:`~mento.punching.PunchingForces`). They keep the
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
        header = f"**Punching node {self.id}** — {column.kind} of a long wall, $b$={_length(column.b, imperial)}, "
        if column.l is None:
            header += "$l$ of each face by the rule of the design code."
        else:
            header += f"$l$={_length(column.l, imperial)} of each face."
    else:
        if column.shape == "rectangular":
            dims = f"$b$={_length(column.b, imperial)}, $h$={_length(column.h, imperial)}"
        else:
            dims = f"$D$={_length(column.b, imperial)}"
        if column.shape == "regular_polygon":
            dims += f", {column.sides} sides, first vertex on +x"
        if self.rotation.magnitude:
            dims += f", turned {self.rotation.to('degree').magnitude:g}°"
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


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------


def combination(
    node: "PunchingNode", force: Optional["PunchingForces"] = None
) -> Tuple["PunchingForces", "PunchingCheck"]:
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
            raise ValueError(f"No results found for the combination {force.label!r}.")
        index = found[0]
    return forces[index], checks[index]


def _symbols(node: "PunchingNode", section: Optional["PunchingSectionCheck"] = None) -> Dict[str, str]:
    """The names of the design code, and those a section has of its own over them."""
    symbols = design_code(node.slab.concrete).punching_symbols
    return symbols if section is None else {**symbols, **section.symbols}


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


def forces_table(node: "PunchingNode", force: "PunchingForces") -> Table:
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
            *_pressure(force, imperial),
        ],
    )


def _pressure(force: "PunchingForces", imperial: bool) -> List[Row]:
    """The load inside the perimeter, when the combination was given with it."""
    if force.q_u.magnitude == 0:
        return []
    unit, label = ("lbf/ft**2", "psf") if imperial else ("kN/m**2", "kN/m²")
    return [("Pressure inside the perimeter", "qu", round(force.q_u.to(unit).magnitude, 2), label)]


_CORNER_METHOD = {
    "slab_axes_v11": "Corner solved in the slab axes",
    "principal_axes_421_20": "Corner solved in the principal axes",
}


def _opening_rows(section: "PunchingSectionCheck") -> List[Row]:
    """The openings that take a side of the section and not the shadow between their tangents."""
    touched = [i for i in section.openings_as_edge if i not in section.openings_beyond]
    return [
        (name, "", ", ".join(map(str, which)), "")
        for name, which in (
            ("Openings taken as a free edge", touched),
            ("Openings that take the side facing them", section.openings_beyond),
        )
        if which
    ]


def section_table(node: "PunchingNode", section: "PunchingSectionCheck") -> Table:
    """Where one critical section runs and its properties."""
    imperial = node.slab.concrete.is_imperial
    length = unit_label("length", imperial)
    inertia = "in⁴" if imperial else "cm⁴"
    inertias: List[Row] = [
        (name, symbol, _shown_inertia(value, imperial), inertia)
        for name, symbol, value in (
            ("Inertia for Mx", "Jx", section.J_x),
            ("Inertia for My", "Jy", section.J_y),
            ("Product of inertia", "Jxy", section.J_xy),
        )
        if value is not None and (symbol != "Jxy" or _shown_inertia(value, imperial))
    ]

    def size(name: str, symbol: str, value: Quantity) -> Row:
        # Adding 0 takes the sign out of a rounded -0.0.
        return (name, symbol, shown(value, "length", imperial, 2) + 0, length)

    return _table(
        "Critical section",
        [
            size("Distance from the face", "", section.offset),
            size("Effective height", "d", section.d),
            size("Perimeter", _symbols(node, section)["perimeter"], section.b_0),
            size("Width along x", "bx", section.b_x),
            size("Width along y", "by", section.b_y),
            ("Free edges it runs to", "", section.free_edges, ""),
            *_opening_rows(section),
            size("Centroid from the column axis, x", "xg", section.x_g),
            size("Centroid from the column axis, y", "yg", section.y_g),
            *inertias,
            *([(_CORNER_METHOD[section.corner_method], "", "", "")] if section.corner_method else []),
        ],
    )


def strength_table(node: "PunchingNode", section: "PunchingSectionCheck") -> Table:
    """The demand and the resistance of one critical section, ending on its DCR."""
    imperial = node.slab.concrete.is_imperial
    symbols = _symbols(node, section)
    stress = unit_label("stress", imperial)
    moment = unit_label("moment", imperial)
    rows: List[Row] = []
    if any(force.q_u.magnitude for force in node._checked_forces):
        rows.append(
            (
                "Load less the pressure",
                symbols["load"],
                shown(section.V, "force", imperial, 2),
                unit_label("force", imperial),
            )
        )
    # A section with no inertia has one stress all around, and the moment is in its β.
    where = "at the centroid of the section" if section.J_x is not None else "that goes into β"
    rows += [
        (f"Mx {where}", "Mx", shown(section.M_x, "moment", imperial, 2), moment),
        (f"My {where}", "My", shown(section.M_y, "moment", imperial, 2), moment),
    ]
    rows += [_factor_row(factor, imperial) for factor in section.factors]
    rows.append(("Largest shear stress", symbols["demand"], _stress(section.v_u, imperial), stress))
    if section.J_x is not None:
        # A stress spread evenly is the same everywhere.
        point = section.critical_point
        x, y = (f"{shown(value, 'length', imperial, 1):.1f}" for value in (point.x, point.y))
        rows.append(("Where it is", "(x, y)", f"({x}, {y})", unit_label("length", imperial)))
    rows += [
        ("Shear stress capacity", symbols["capacity"], _stress(section.v_c, imperial), stress),
        ("Demand Capacity Ratio", "DCR", round(section.DCR, 3), "✅" if section.DCR <= 1 else "❌"),
    ]
    return _table("Punching strength", rows)


def _factor_row(factor: "PunchingFactor", imperial: bool) -> Row:
    """A factor of the check in the units of what it is: a stress, a length, an area or a plain number."""
    value, unit = factor.value, ""
    if not isinstance(value, Quantity):
        # A reinforcement ratio needs more decimals than a factor near one.
        value = round(value, 3 if value >= 0.1 else 5)
    elif value.check("[length]"):
        value, unit = shown(value, "length", imperial, 2), unit_label("length", imperial)
    elif value.check("[area]"):
        value, unit = shown(value, "area", imperial, 2), unit_label("area", imperial)
    else:
        value, unit = _stress(value, imperial), unit_label("stress", imperial)
    return factor.name, f"{factor.symbol} ({factor.clause})", value, unit


def methods_table(node: "PunchingNode", check: "PunchingCheck") -> Optional[Table]:
    """The shear DCR of one combination by both corner methods, when neither was chosen."""
    assert node._connection is not None
    both = node._connection.comparison
    if both is None:
        return None
    assert check.load_index is not None
    pair = both.checks[check.load_index]
    rows: List[Row] = [
        (name, "DCR", round(one.DCR, 3), "✅" if one.DCR <= 1 else "❌")
        for name, one in zip(("In the slab axes", "In the principal axes"), pair, strict=True)
    ]
    return _table("Shear by both corner methods", rows)


REASONS = {
    "missing_top_steel": "Not checked: the top bars are not declared",
    "missing_bottom_steel": "Not checked: the moment asks for bottom bars",
    "variable_strip_depth": "Not checked: the depth changes within the strip",
    "not_tension_controlled": "The strip is not tension controlled",
    "step_reinforcement": "Not checked: strip past the capital",
    "opening_reinforcement": "Not checked: an opening cuts the strip",
    "polygon_strip": "Not checked: strip of a polygonal column",
    "rotated_strip": "Not checked: strip of a turned column",
    "strip_checks_unavailable": "Not checked: the code has no strip checks yet",
}


def connection_table(node: "PunchingNode", check: "PunchingCheck") -> Table:
    """What the connection asks of the slab around the column, besides shear: flexure and minimum steel."""
    imperial = node.slab.concrete.is_imperial
    rows: List[Row] = []
    assert node._connection is not None
    for item in node._connection.requirements:
        if item.name == "shear_stress" or item.status == "not_applicable" or item.load_index != check.load_index:
            continue
        clause = f"§{item.clause}" if item.clause else ""
        moment = item.name == "moment_flexure"
        kind, digits = ("moment", 2) if moment else ("area", 2)
        unit, axis = unit_label(kind, imperial), item.direction or ""
        if item.demand is not None:
            name = f"M{axis} carried by flexure" if moment else f"Minimum steel of the strip, bars along {axis}"
            symbol = f"γf·M{axis}" if moment else f"As,min ({clause})"
            rows.append((name, symbol, shown(item.demand, kind, imperial, digits), unit))
        if item.capacity is not None:
            name = "Flexural strength of the strip" if moment else "Steel in the strip"
            rows.append((name, "ØMn" if moment else "As", shown(item.capacity, kind, imperial, digits), unit))
        if item.reason is not None:
            rows.append((REASONS[item.reason], clause, "", "❌" if item.status == "fail" else "—"))
        if item.DCR is not None:
            mark = "✅" if item.status == "pass" else "❌"
            rows.append(("Demand Capacity Ratio", f"DCR ({clause})" if moment else "DCR", round(item.DCR, 3), mark))
    return _table("Flexural transfer and minimum steel", rows)


#: Rules on the detailing of the reinforcement: what the table calls them, the
#: kind of their unit and the requirements that give the least and the most.
_DETAILING = (
    ("Slab thickness", "length", "slab_depth", None),
    ("First row from the face", "length", "first_row_near", "first_row_far"),
    ("Rows of reinforcement", "", "rows", None),
    ("Spacing between rows", "length", None, "radial_spacing"),
    ("Spacing between legs, first rows", "length", None, "tangential_spacing"),
    ("Spacing between legs, outer rows", "length", None, "tangential_spacing_outside"),
    ("Area of one leg", "area", "leg_area", None),
)


#: Column widths of the detailing table in Word: a limit table with the clause of each rule.
_DETAILING_WIDTHS = [Cm(width) for width in (5.5, 2.2, 1.6, 1.6, 1.6, 1.6, 1.3)]


def detailing_table(node: "PunchingNode") -> Optional[Table]:
    """The rules on the detailing of a declared reinforcement, where the code of the slab checks them."""
    assert node._connection is not None
    found = {item.name: item for item in node._connection.requirements if item.load_index is None}
    if node.reinforcement is None or "rows" not in found:
        return None
    imperial = node.slab.concrete.is_imperial
    table: Table = {"Detailing of the reinforcement": [], "Clause": [], "Unit": []}
    table |= {"Value": [], "Min.": [], "Max.": [], VERDICT_COLUMN: []}
    for name, kind, least, most in _DETAILING:
        if most and most not in found:
            continue
        cells: Dict[str, Any] = {"Max.": ""}
        rules = [found[key] for key in (least, most) if key]
        if kind:
            # A least value is the demand of its rule, and what there is its capacity.
            low, high = found.get(least or ""), found.get(most or "")
            cells = {"Min.": low and low.demand, "Max.": high and high.capacity}
            cells["Value"] = low.capacity if low else rules[0].demand
            cells = {key: "" if x is None else shown(x, kind, imperial, 2) for key, x in cells.items()}
        else:
            placed, fewest = rules[0].capacity, rules[0].demand
            assert placed is not None and fewest is not None
            cells |= {"Value": int(placed.magnitude), "Min.": int(fewest.magnitude)}
        cells |= {"Detailing of the reinforcement": name, "Clause": f"§{rules[0].clause}"}
        cells |= {"Unit": unit_label(kind, imperial)}
        cells |= {VERDICT_COLUMN: "✅" if all(rule.status == "pass" for rule in rules) else "❌"}
        for column in table:
            table[column].append(cells[column])
    return table


_STATUS = {
    "pass": "The connection complies in all combinations; {label} governs it.",
    "fail": "The connection does not comply; {label} governs it.",
    "incomplete": "The connection is not fully checked; see {label}.",
}


def _strip_requirements(result: "PunchingConnection") -> List["PunchingRequirement"]:
    """What the connection asks of the slab around the column: nothing under a code that only checks punching."""
    rules = {name for _, _, *names in _DETAILING for name in names}
    return [item for item in result.requirements if item.name != "shear_stress" and item.name not in rules]


def _slab_tables(node: "PunchingNode", check: "PunchingCheck") -> List[Tuple[str, Table]]:
    """The tables that come after the critical sections, each with its heading."""
    assert node._connection is not None
    tables = []
    detailing = detailing_table(node)
    if detailing is not None:
        tables.append(("Reinforcement", detailing))
    if _strip_requirements(node._connection):
        tables.append(("Slab around the column", connection_table(node, check)))
    return tables


_BEYOND = (
    "An opening the section does not touch takes the side facing it, not its tangents: "
    "this is an interpretation of §22.6.4.3, to be accepted by the engineer."
)


def _closing(node: "PunchingNode") -> List[Tuple[str, Dict[str, str]]]:
    """What the whole connection comes to, whatever combination is shown."""
    result = node._connection
    assert result is not None
    if result.governing.reason == "corner_methods_differ":
        return [("The two corner methods do not agree on this connection: choose one with corner_method.", {})]
    index = result.governing.load_index
    label = node.punching_checks[index].combination if index is not None else "-"
    lines = [(_STATUS[result.status], {"label": label or "-"})]
    if result.governing.reason in ("detailing", "one_row"):
        lines = [("The connection does not comply: the detailing of the reinforcement is out of its limits.", {})]
    if not _strip_requirements(result):
        lines.append(("Only punching is checked here: the flexure of the slab goes apart.", {}))
    if any(section.openings_beyond for check in node.punching_checks for section in check.sections):
        lines.append((_BEYOND, {}))
    if node.column_model == "circular_arc":
        lines.append(("The round contour is an exploratory model: review the moment transfer on its arcs.", {}))
    return lines


def node_results(node: "PunchingNode") -> None:
    """The governing combination in Markdown, one line per critical section."""
    force, check = combination(node)
    imperial = node.slab.concrete.is_imperial
    unit = unit_label("stress", imperial)
    formatter = Formatter()
    lines = [f"Punching, combination {force.label or 'unlabelled'}:", ""]
    for section in check.sections:
        symbols = _symbols(node, section)
        lines.append(
            f"- {_place(section)}, {symbols['perimeter']} = {_length(section.b_0, imperial)}: "
            f"{symbols['demand']} = {_stress(section.v_u, imperial):g} {unit}, "
            f"{symbols['capacity']} = {_stress(section.v_c, imperial):g} {unit} → "
            f"{formatter.DCR(round(section.DCR, 3))}"
        )
    methods = methods_table(node, check)
    if methods is not None:
        names, values = methods["Shear by both corner methods"], methods["Value"]
        lines += [f"- {name}: {formatter.DCR(value)}" for name, value in zip(names, values, strict=True)]
    _show("\n".join(lines))
    for text, fields in _closing(node):
        _show(f"**{text.format(**fields)}**")


def node_results_detailed(node: "PunchingNode", force: Optional["PunchingForces"] = None) -> None:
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
    methods = methods_table(node, check)
    if methods is not None:
        title = "Corner"
        print(f"----- {translate(title, language)} -----")
        TablePrinter(title, language).print_table_data(methods, headers="keys")
    for title, table in _slab_tables(node, check):
        print(f"----- {translate(title, language)} -----")
        TablePrinter(title, language).print_table_data(table, headers="keys")
    for text, fields in _closing(node):
        print(translate(text, language, **fields))


def node_results_detailed_doc(node: "PunchingNode", force: Optional["PunchingForces"] = None) -> None:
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
    methods = methods_table(node, check)
    if methods is not None:
        doc.add_heading("Corner", level=2)
        doc.add_table_data(pd.DataFrame(methods))
    for title, table in _slab_tables(node, check):
        doc.add_heading(title, level=2)
        if VERDICT_COLUMN in table:
            doc.add_table_min_max(pd.DataFrame(table), widths=_DETAILING_WIDTHS)
        else:
            doc.add_table_data(pd.DataFrame(table))
    for text, fields in _closing(node):
        doc.add_text(text, **fields)
    doc.save(f"Punching node {node.id} check {code}.docx")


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
    for name, _, which, _ in _opening_rows(result.governing_section):
        _show(f"{name}: {which}.")
    if result.governing_section.openings_beyond:
        _show(f"**{_BEYOND}**")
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
    for place, pair in (("Bare", result.corner_bare), ("Outer", result.corner_outer)):
        if pair is not None:
            parts.append(
                f"{place} corner by both methods. Slab axes DCR {pair.slab_axes.DCR:.5f}, "
                f"principal axes DCR {pair.principal_axes.DCR:.5f}."
            )
    if result.issues:
        parts.append("**Review** " + ", ".join(result.issues))
    if result.missing:
        parts.append("**Declare** " + ", ".join(result.missing) + " to place the steel by the free edge.")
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
        if p.spans is not None:
            along = [f"{low:~P.1f} to {high:~P.1f} along {t}" for (low, high), t in zip(p.spans, "yx")]
            parts.append("Moved in from the free edge: legs from " + " and from ".join(along) + ", off the axis.")
        for side, fit in p.cut_short:
            parts.append(f"Towards the free edge at {side} only {fit} of the {p.lines} lines fit.")
    if result.reinforcement is not None:
        parts.append(_reinforcement_label(result.reinforcement, imperial=False))
    if result.inner_DCR is not None and result.A_v_required is not None:
        parts.append(
            f"Inner DCR {result.inner_DCR:.6f}. Required per line {result.A_v_required:~P.6f}, "
            f"provided {result.A_v_provided:~P.6f}."
        )
    if result.outer is not None:
        p_out = result.outer
        parts.append(f"Outer DCR {p_out.DCR:.6f} ({p_out.combination}), perimeter {p_out.b_0:~P.3f}.")
    parts.append("Check anchorage, actual fit, cover, flexure and integrity separately.")
    _show("\n\n".join(parts))
