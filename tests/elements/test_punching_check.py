"""What the ACI/CIRSOC punching check does around its equations.

Which section is checked, what the combination puts on it and what the node
shows afterwards. Lengths in mm unless the name says so.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import pytest

from mento import (
    Capital,
    Column,
    Concrete_ACI_318_19,
    Concrete_CIRSOC_201_25,
    PunchingForces,
    MPa,
    Opening,
    PunchingNode,
    PunchingSlab,
    SteelBar,
    StudRails,
    WallSupport,
    inch,
    kN,
    kNm,
    mm,
    psi,
    set_language,
)
from mento.i18n import ES
from mento.punching_results import PunchingCheckNotRunError, envelope_punching
from mento.reports import punching as reports
from mento.units import lbf

#: φ of shear times Table 22.6.5.2(a) for f'c = 30 MPa; the depths here have λs = 1.
PHI_V_C = 0.75 * 0.33 * math.sqrt(30)


def gamma_v(b_1: float, b_2: float) -> float:
    """§8.4.4.2.2, written out so the tests do not read it from the code they check."""
    return 1 - 1 / (1 + 2 / 3 * math.sqrt(b_1 / b_2))


def force(V: float = 480, M_x: float = 0, M_y: float = 0, label: str = "1.2D+1.6L") -> PunchingForces:
    return PunchingForces(label=label, V_z=V * kN, M_x=M_x * kNm, M_y=M_y * kNm)


def node(support: Column | WallSupport, *forces: PunchingForces, concrete: Any = None, **options: Any) -> PunchingNode:
    """A 250 mm slab with d = 200 mm in both directions."""
    slab = PunchingSlab(
        concrete=concrete or Concrete_ACI_318_19(name="C30", f_c=30 * MPa),
        steel_bar=SteelBar(name="ADN 420", f_y=420 * MPa),
        h=250 * mm,
        c_c=20 * mm,
    )
    slab.set_effective_depth(d_x=200 * mm, d_y=200 * mm)
    return PunchingNode(slab, support, list(forces) or [force()], **options)


def column() -> Column:
    return Column(shape="rectangular", b=300 * mm, h=500 * mm)


def in_mm(value: Any) -> float:
    return float(value.to("mm").magnitude)


# --- One section -------------------------------------------------------------


@pytest.mark.parametrize("concrete", [Concrete_ACI_318_19, Concrete_CIRSOC_201_25])
def test_a_centred_load(concrete: Any) -> None:
    """480 kN over 2400 x 200 mm is 1 MPa, against 0.75 x 2."""
    check = node(column(), concrete=concrete(name="H30", f_c=30 * MPa)).check().shear
    assert in_mm(check.b_0) == pytest.approx(2400)
    assert check.v_u.to("MPa").magnitude == pytest.approx(1.0)
    assert check.v_c.to("MPa").magnitude == pytest.approx(PHI_V_C)
    assert check.DCR == pytest.approx(1 / PHI_V_C)
    assert len(check.sections) == 1
    assert check.governing_section.free_edges == 0


def test_what_the_resistance_was_read_from() -> None:
    section = node(column()).check().shear.governing_section
    values = [section.factor(key).value for key in ("beta", "alpha_s", "lambda_s")]
    assert values == pytest.approx([500 / 300, 40, 1.0])
    assert section.factor("v_c").value.to("MPa").magnitude == pytest.approx(PHI_V_C / 0.75)


def test_a_circular_column_has_beta_one() -> None:
    check = node(Column(shape="circular", b=400 * mm), column_model="equivalent_square").check().shear
    assert check.governing_section.factor("beta").value == pytest.approx(1.0)


@pytest.mark.parametrize(("moment", "side"), [("M_y", (1, 0)), ("M_x", (0, 1))])
@pytest.mark.parametrize("sign", [1, -1])
def test_a_positive_moment_loads_the_positive_side(moment: str, side: tuple[int, int], sign: int) -> None:
    """My > 0 loads the +x side and Mx > 0 the +y side, by the same amount the other one loses."""
    check = node(column(), force(**{moment: sign * 60})).check().shear
    point = check.governing_section.critical_point
    loaded = in_mm(point.x) * side[0] + in_mm(point.y) * side[1]
    assert loaded * sign == pytest.approx(250 * side[0] + 350 * side[1])
    stresses = [p.v.to("MPa").magnitude for line in check.governing_section.contour for p in line]
    assert max(stresses) - 1 == pytest.approx(1 - min(stresses))
    assert max(stresses) > 1


def test_the_two_moments_add_at_one_corner() -> None:
    check = node(column(), force(M_x=30, M_y=40)).check().shear
    point = check.governing_section.critical_point
    assert (in_mm(point.x), in_mm(point.y)) == pytest.approx((250, 350))
    J_x, J_y = 36_866_666_666.67, 22_333_333_333.33
    gamma_v_x, gamma_v_y = gamma_v(700, 500), gamma_v(500, 700)
    expected = 1 + gamma_v_x * 30e6 * 350 / J_x + gamma_v_y * 40e6 * 250 / J_y
    assert check.v_u.to("MPa").magnitude == pytest.approx(expected)


def test_the_span_of_each_moment() -> None:
    """b_1 is the width along y for M_x and along x for M_y."""
    section = node(column()).check().shear.governing_section
    assert section.factor("gamma_v_x").value == pytest.approx(gamma_v(700, 500))
    assert section.factor("gamma_v_y").value == pytest.approx(gamma_v(500, 700))


def test_the_largest_stress_may_be_the_reversed_one() -> None:
    """The centroid of an edge section sits by its inner side, so the side at the edge has the long arm.

    A moment that loads the inner side unloads the other one by more than it adds.
    """
    check = node(column(), force(V=10, M_y=-60), edges={"+x": 0 * mm}).check().shear
    stresses = [p.v.to("MPa").magnitude for line in check.governing_section.contour for p in line]
    assert abs(min(stresses)) > max(stresses)
    assert check.v_u.to("MPa").magnitude == pytest.approx(-min(stresses))


# --- Free edges --------------------------------------------------------------


def test_the_moment_goes_to_the_centroid_of_an_edge_section() -> None:
    """Flush with +x: legs of 400, 700 and 400, so x_g = 150 - 400 + 2*400*200/1500 = -143.33.

    480 kN on the axis of the column turn 480 * 0.14333 = 68.8 kNm towards the edge.
    """
    check = node(column(), force(M_y=-90, M_x=20), edges={"+x": 0 * mm}).check().shear
    section = check.governing_section
    assert section.free_edges == 1
    assert in_mm(section.x_g) == pytest.approx(-143.333, abs=1e-3)
    assert section.M_y.to("kN*m").magnitude == pytest.approx(-90 + 68.8)
    assert section.M_x.to("kN*m").magnitude == pytest.approx(20)
    assert section.factor("alpha_s").value == 30


def test_the_location_comes_from_the_contour() -> None:
    """Two metres to the edge: the section closes around the column."""
    section = node(column(), edges={"+x": 1850 * mm}).check().shear.governing_section
    assert section.free_edges == 0
    assert section.factor("alpha_s").value == 40


@pytest.mark.parametrize(
    "case",
    [
        dict(edges={"+x": 0 * mm, "+y": 0 * mm}, corner_method="principal_axes_421_20"),
        dict(openings=[Opening(shape="rectangular", x=400 * mm, y=300 * mm, b=100 * mm, h=100 * mm)]),
    ],
    ids=["corner", "opening off the axes"],
)
def test_a_section_without_an_axis_of_symmetry_shows_its_product_of_inertia(case: dict[str, Any]) -> None:
    checked = node(column(), **case)
    section = checked.check().shear.governing_section
    assert section.J_xy.magnitude != 0
    assert "Product of inertia" in reports.section_table(checked, section)["Critical section"]


def test_a_wall_is_refused() -> None:
    with pytest.raises(NotImplementedError, match="wall"):
        node(WallSupport(kind="end", b=250 * mm, l=250 * mm)).check().shear


# --- Openings ----------------------------------------------------------------


def opening(x: float) -> Opening:
    return Opening(shape="rectangular", x=x * mm, y=0 * mm, b=200 * mm, h=200 * mm)


def test_an_opening_takes_perimeter_out_and_moves_the_centroid() -> None:
    """Near face at x = 400 and 200 wide: the tangents leave 2*250*100/400 = 125 out of the +x side."""
    check = node(column(), openings=[opening(500)]).check().shear
    section = check.governing_section
    assert in_mm(section.b_0) == pytest.approx(2400 - 125)
    assert in_mm(section.x_g) == pytest.approx(-125 * 250 / 2275)
    assert section.M_y.to("kN*m").magnitude == pytest.approx(480 * 0.125 * 250 / 2275)
    # The widths that split the moment are the ones of the whole contour.
    assert (in_mm(section.b_x), in_mm(section.b_y)) == pytest.approx((500, 700))


def test_two_openings_leave_two_lines() -> None:
    check = node(column(), openings=[opening(500), opening(-500)]).check().shear
    assert len(check.governing_section.contour) == 2
    assert in_mm(check.governing_section.x_g) == pytest.approx(0, abs=1e-9)


@pytest.mark.parametrize(("gap", "counts"), [(999, True), (1001, False)])
def test_an_opening_counts_within_four_thicknesses(gap: float, counts: bool) -> None:
    """4h = 1000 mm from the face at x = 150 to the near face of the opening."""
    check = node(column(), openings=[opening(150 + gap + 100)]).check().shear
    assert (in_mm(check.b_0) < 2399) is counts


# --- Capital -----------------------------------------------------------------


def test_a_capital_gives_two_sections_with_their_own_depth() -> None:
    """Around the column d = 350 and the offset 175; around the 900 x 1000 capital, 200 and 100."""
    capital = Capital(b=900 * mm, h=1000 * mm, thickness=150 * mm)
    check = node(column(), capital=capital).check().shear
    inner, outer = check.sections
    assert (inner.around, outer.around) == ("support", "capital")
    assert (in_mm(inner.d), in_mm(inner.offset)) == pytest.approx((350, 175))
    assert (in_mm(outer.d), in_mm(outer.offset)) == pytest.approx((200, 100))
    assert in_mm(inner.b_0) == pytest.approx(2 * (650 + 850))
    assert in_mm(outer.b_0) == pytest.approx(2 * (1100 + 1200))
    assert inner.factor("beta").value == pytest.approx(500 / 300)
    assert outer.factor("beta").value == pytest.approx(1000 / 900)
    assert check.governing_section is outer
    assert check.DCR == pytest.approx(480e3 / (4600 * 200) / check.v_c.to("MPa").magnitude)


def test_a_small_capital_still_has_both_sections() -> None:
    """Extends 150 for 150 of thickness (§8.2.5): the section around the column, at 175, keeps d = 350."""
    capital = Capital(b=600 * mm, h=800 * mm, thickness=150 * mm)
    check = node(column(), capital=capital).check().shear
    inner, outer = check.sections
    assert in_mm(inner.b_0) == pytest.approx(2 * (650 + 850))
    assert in_mm(outer.b_0) == pytest.approx(2 * (800 + 1000))
    assert check.governing_section is outer
    assert outer.v_u.to("MPa").magnitude == pytest.approx(480e3 / (3600 * 200))


def test_the_column_can_govern_over_a_small_capital() -> None:
    """2600 × 250 mm² around the column against 3360 × 200 around the capital."""
    capital = Capital(b=640 * mm, h=640 * mm, thickness=50 * mm)
    check = node(Column(shape="rectangular", b=400 * mm, h=400 * mm), capital=capital).check().shear
    inner, outer = check.sections
    assert in_mm(inner.b_0) == pytest.approx(2600)
    assert in_mm(outer.b_0) == pytest.approx(3360)
    assert check.governing_section is inner
    assert inner.v_u.to("MPa").magnitude == pytest.approx(480e3 / (2600 * 250))


# --- Units, forces and envelope ----------------------------------------------


def test_inches_give_the_same_connection() -> None:
    slab = PunchingSlab(
        concrete=Concrete_ACI_318_19(name="4 ksi", f_c=4000 * psi),
        steel_bar=SteelBar(name="Gr. 60", f_y=60000 * psi),
        h=9 * inch,
        c_c=0.75 * inch,
    )
    slab.set_effective_depth(d_x=8 * inch, d_y=8 * inch)
    support = Column(shape="rectangular", b=12 * inch, h=16 * inch)
    combination = PunchingForces(label="U", V_z=88_000 * lbf, M_y=100_000 * lbf * inch)
    check = PunchingNode(slab, support, combination).check().shear

    assert check.b_0.to("inch").magnitude == pytest.approx(88)
    assert check.governing_section.offset.to("inch").magnitude == pytest.approx(4)
    # b_x = 20, b_y = 24: J_y = 8*(20**3/6 + 24*20**2/2) + 8**3*20/6.
    J_y = 8 * (20**3 / 6 + 24 * 20**2 / 2) + 8**3 * 20 / 6
    assert check.governing_section.J_y.to("inch**4").magnitude == pytest.approx(J_y)
    expected = 88_000 / (88 * 8) + gamma_v(20, 24) * 100_000 * 10 / J_y
    assert check.v_u.to("psi").magnitude == pytest.approx(expected)


def _more_load(case: PunchingNode) -> None:
    case.forces.append(force(2000, label="b"))


def _new_opening(case: PunchingNode) -> None:
    case.openings.append(Opening(shape="rectangular", x=500 * mm, y=0 * mm, b=400 * mm, h=400 * mm))


def _thinner(case: PunchingNode) -> None:
    case.slab.set_effective_depth(d_x=120 * mm, d_y=120 * mm)


def _larger_column(case: PunchingNode) -> None:
    case.column.h = 1000 * mm  # type: ignore[union-attr]


def _another_moment(case: PunchingNode) -> None:
    case.forces[0] = force(M_y=100, label="a")


def _studs(case: PunchingNode) -> None:
    case.reinforcement = StudRails(d_b=10 * mm, s_0=80 * mm, s=100 * mm, n=4, rails_x=3, rails_y=2)


@pytest.mark.parametrize("change", [_more_load, _new_opening, _thinner, _larger_column, _another_moment, _studs])
def test_a_result_does_not_outlive_its_node(change: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    case = node(column(), force(label="a"))
    case.check()
    assert case.is_checked
    case.data
    case.results  # reading changes nothing
    assert case.is_checked
    change(case)
    assert not case.is_checked
    with pytest.raises(PunchingCheckNotRunError, match="changed since its last check"):
        case.results
    labels: list[str] = []
    monkeypatch.setattr(plt, "show", lambda: labels.extend(plt.gca().get_legend_handles_labels()[1]))
    case.plot()
    assert "Critical section" not in labels


def test_a_check_that_fails_leaves_no_result() -> None:
    case = node(column(), force(label="a"))
    case.check()
    case.forces.append(force(-1, label="b"))
    with pytest.raises(NotImplementedError, match="[Rr]eversed"):
        case.check()
    case.forces.pop()
    with pytest.raises(PunchingCheckNotRunError, match="call check"):
        case.punching_checks


def test_the_envelope_keeps_the_sections_of_its_combination() -> None:
    case = node(column(), force(480, label="a"), force(400, M_y=200, label="b"))
    envelope = case.check().shear
    first, second = case.punching_checks
    assert envelope.label == "envelope"
    assert envelope.DCR == second.DCR > first.DCR
    assert envelope.sections == second.sections


def test_an_unknown_factor_is_named() -> None:
    section = node(column()).check().shear.governing_section
    with pytest.raises(KeyError, match="gamma_v_y"):
        section.factor("rho")


# --- What the node shows -----------------------------------------------------


@pytest.fixture
def checked() -> PunchingNode:
    capital = Capital(b=900 * mm, h=1000 * mm, thickness=150 * mm)
    case = node(column(), force(label="a"), force(400, M_x=20, M_y=300, label="b"), capital=capital)
    case.check()
    return case


def test_results_name_the_governing_combination(checked: PunchingNode, capsys: pytest.CaptureFixture[str]) -> None:
    shown: list[str] = []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(reports, "_show", shown.append)
        checked.results
    assert "combination b" in shown[-2]
    assert "Around the support" in shown[-2] and "Around the capital" in shown[-2]


def test_results_before_a_check_show_only_the_data(monkeypatch: pytest.MonkeyPatch) -> None:
    shown: list[str] = []
    monkeypatch.setattr(reports, "_show", shown.append)
    node(column()).results
    assert not any("combination" in text for text in shown)
    assert any("Forces" in text for text in shown)


def test_the_detailed_tables(checked: PunchingNode, capsys: pytest.CaptureFixture[str]) -> None:
    checked.results_detailed()
    out = capsys.readouterr().out
    assert "===== PUNCHING DETAILED RESULTS =====" in out
    assert "§8.4.4.2.2" in out and "Øvc" in out
    assert "Combination: b" in out
    assert out.index("Around the support") < out.index("Around the capital")
    combination, check = reports.combination(checked)
    assert combination.label == "b"
    table = reports.strength_table(checked, check.governing_section)
    assert table["Value"][-1] == round(check.DCR, 3)


def test_one_combination_can_be_asked_for(checked: PunchingNode) -> None:
    first = checked.forces[0]
    assert reports.combination(checked, first)[1] is checked.punching_checks[0]
    with pytest.raises(ValueError, match="No results found"):
        reports.combination(checked, force())
    # Equal forces in place of the checked ones leave the results standing.
    checked.forces = [force(label="a"), force(400, M_x=20, M_y=300, label="b")]
    assert reports.combination(checked, checked.forces[1])[1] is checked.punching_checks[1]


def test_the_report_speaks_spanish(checked: PunchingNode, capsys: pytest.CaptureFixture[str]) -> None:
    labels: list[Any] = ["Around the support", "Around the capital", "Past the reinforcement"]
    labels += [text for text, _ in reports._closing(checked)]
    labels += ["Slab around the column", "Punching shear check", "Punching node {id}", "Combination: {label}"]
    combination, check = reports.combination(checked)
    tables = [reports.forces_table(checked, combination), reports.connection_table(checked, check)]
    for section in check.sections:
        tables += [reports.section_table(checked, section), reports.strength_table(checked, section)]
    for table in tables:
        labels += [*table.keys(), *next(iter(table.values()))]
    assert sorted({label for label in labels if label not in ES}) == []
    set_language("es")
    try:
        checked.results_detailed()
    finally:
        set_language("en")
    assert "RESULTADOS DETALLADOS DE PUNZONADO" in capsys.readouterr().out


def test_the_word_document(checked: PunchingNode, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from docx import Document

    monkeypatch.chdir(tmp_path)
    checked.results_detailed_doc()
    (path,) = tmp_path.glob("Punching node *.docx")
    assert len(Document(str(path)).tables) == 6


def test_the_plot_adds_the_sections_once_checked(checked: PunchingNode, monkeypatch: pytest.MonkeyPatch) -> None:
    labels: list[str] = []
    monkeypatch.setattr(plt, "show", lambda: labels.extend(plt.gca().get_legend_handles_labels()[1]))
    checked.plot()
    assert labels.count("Critical section") == 1
    assert f"DCR {envelope_punching(checked.punching_checks).DCR:.2f}" in labels


def test_the_shown_stress_is_the_checked_one() -> None:
    """The contour of a corner, solved in the principal axes, peaks at the stress and the place of the check."""
    case = node(
        column(), force(M_x=20, M_y=35), edges={"+x": 0 * mm, "-y": 60 * mm}, corner_method="principal_axes_421_20"
    )
    check = case.check().shear
    point = check.governing_section.critical_point
    assert abs(point.v.to("MPa").magnitude) == pytest.approx(check.v_u.to("MPa").magnitude)
    assert (in_mm(point.x), in_mm(point.y)) == pytest.approx([in_mm(v) for v in check.section.vertex])


def test_the_connection_closes_the_report(capsys: pytest.CaptureFixture[str]) -> None:
    """Shear complies and the declared top bars do not carry the moment: the report has to say it."""
    case = node(column(), force(V=300, M_y=80, label="wind"))
    case.slab.set_rebar_x(8 * mm, 300 * mm)
    case.slab.set_rebar_y(8 * mm, 300 * mm)
    case.slab.set_effective_depth(d_x=200 * mm, d_y=200 * mm)
    result = case.check()
    assert result.shear.DCR < 1 and result.status == "fail"
    case.results_detailed()
    out = capsys.readouterr().out
    assert "My carried by flexure" in out
    assert "The connection does not comply; wind governs it." in out
