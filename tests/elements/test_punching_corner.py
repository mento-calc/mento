"""A corner column checked without choosing how its L section is solved."""

from __future__ import annotations

import pytest

from mento import Concrete_ACI_318_19, SteelBar, cm, kN, kNm, mm, MPa
from mento.i18n import set_language
from mento.punching import Column, PunchingForces, PunchingNode, PunchingSlab

CORNER = {"-x": 0 * mm, "+y": 0 * mm}
SLAB, PRINCIPAL = "slab_axes_v11", "principal_axes_421_20"


def load(label: str, V: float, Mx: float = 0, My: float = 0) -> PunchingForces:
    return PunchingForces(label=label, V_z=V * kN, M_x=Mx * kNm, M_y=My * kNm)


def corner(*forces: PunchingForces, steel: bool = False, method: str | None = None, edges: dict | None = None):
    """A 400 x 400 mm column in a 250 mm slab, d = 200 mm."""
    slab = PunchingSlab(
        concrete=Concrete_ACI_318_19(name="C25", f_c=25 * MPa),
        steel_bar=SteelBar(name="ADN 420", f_y=420 * MPa),
        h=250 * mm,
        c_c=25 * mm,
    )
    if steel:
        slab.set_rebar_x(16 * mm, 10 * cm)
        slab.set_rebar_y(16 * mm, 10 * cm)
    slab.set_effective_depth(200 * mm, 200 * mm)
    column = Column("rectangular", 400 * mm, 400 * mm)
    return PunchingNode(slab, column, list(forces), edges=edges or CORNER, corner_method=method)


LIGHT = load("light", 60, -12, 12)  # Both comply.
SPLIT = load("split", 130, -46, 44)  # 0.850 and 1.102.
HEAVY = load("heavy", 400, -100, 100)  # Neither complies.


def test_both_methods_complying_is_a_pass() -> None:
    node = corner(LIGHT, steel=True)
    result = node.check()
    assert result.status == "pass"
    assert result.method is None
    assert [one.status for one in result.by_method] == ["pass", "pass"]
    assert max(result.comparison.slab_axes.DCR, result.comparison.principal_axes.DCR) == result.shear.DCR < 1


def test_neither_complying_is_a_fail() -> None:
    result = corner(HEAVY, steel=True).check()
    assert result.status == "fail"
    assert min(result.comparison.slab_axes.DCR, result.comparison.principal_axes.DCR) > 1


def test_methods_that_differ_ask_for_a_choice() -> None:
    node = corner(SPLIT, steel=True)
    result = node.check()
    assert result.status == "incomplete"
    assert result.governing.reason == "corner_methods_differ"
    assert result.comparison.slab_axes.DCR == pytest.approx(0.84970, abs=1e-5)
    assert result.comparison.principal_axes.DCR == pytest.approx(1.10236, abs=1e-5)
    assert result.comparison.crossings == ("split",)


@pytest.mark.parametrize("method", [SLAB, PRINCIPAL])
def test_each_method_is_the_one_of_a_node_that_chose_it(method: str) -> None:
    forces = (LIGHT, SPLIT, HEAVY)
    both = corner(*forces, steel=True).check()
    chosen = corner(*forces, steel=True, method=method).check()
    one = both.by_method[method == PRINCIPAL]
    assert chosen.comparison is None and chosen.by_method == ()
    assert (chosen.method, chosen.status) == (method, one.status)
    assert chosen.shear.DCR == one.shear.DCR
    assert [r.DCR for r in chosen.requirements] == [r.DCR for r in one.requirements]


def test_one_combination_that_fails_both_ways_is_enough() -> None:
    result = corner(SPLIT, HEAVY, steel=True).check()
    assert result.status == "fail"
    assert result.comparison.crossings == ("split",)


def test_agreeing_in_shear_does_not_hide_missing_steel() -> None:
    result = corner(LIGHT).check()
    assert result.status == "incomplete"
    assert result.governing.reason == "missing_top_steel"


def test_edges_too_far_for_an_l_section_have_one_result() -> None:
    result = corner(load("far", 300), edges={"-x": 3000 * mm, "+y": 3000 * mm}).check()
    assert result.comparison is None and result.by_method == ()
    assert result.shear.section.edges == ()


def test_the_saved_checks_are_those_of_the_shear_shown() -> None:
    node = corner(LIGHT, SPLIT)
    result = node.check()
    assert node.corner_method is None
    assert max(check.DCR for check in node.punching_checks) == result.shear.DCR
    assert {check.section.method for check in node.punching_checks} == {PRINCIPAL}


def test_the_report_shows_both_values(capsys: pytest.CaptureFixture[str]) -> None:
    node = corner(SPLIT)
    node.check()
    set_language("es")
    try:
        node.results_detailed()
    finally:
        set_language("en")
    text = capsys.readouterr().out
    assert "0.85" in text and "1.102" in text
    assert "Hay que elegir uno con corner_method" in text


def test_the_report_of_a_chosen_method_has_no_comparison(capsys: pytest.CaptureFixture[str]) -> None:
    node = corner(SPLIT, method=SLAB)
    node.check()
    node.results_detailed()
    text = capsys.readouterr().out
    assert "both corner methods" not in text
    assert "Corner solved in the slab axes" in text


def test_the_stress_plot_draws_both_methods() -> None:
    figure = corner(SPLIT).plot_results()
    labels = [
        text.get_text() for axes in figure.axes for text in (axes.get_legend().get_texts() if axes.get_legend() else [])
    ]
    assert "Ejes de losa" in labels and "Principales" in labels
