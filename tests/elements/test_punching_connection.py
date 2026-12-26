"""Acceptance examples for the local connection, with gross actions at O."""

import math

import pytest

from mento import Capital, Column, Opening, PunchingForces, PunchingNode, PunchingSlab
from mento.material import Concrete_ACI_318_19, Concrete_CIRSOC_201_25, SteelBar
from mento.punching_results import PunchingCheckNotRunError, PunchingConnection
from mento.units import MPa, inch, kN, kNm, kip, mm, psi


def load(v, mx=0, my=0):
    return PunchingForces(label="U", V_z=v * kN, M_x=mx * kNm, M_y=my * kNm)


def joint(forces, x=(12, 225), y=(12, 225), code=Concrete_ACI_318_19, **kwargs):
    slab = PunchingSlab(
        concrete=code(name="H25", f_c=25 * MPa), steel_bar=SteelBar(name="ADN", f_y=420 * MPa), h=250 * mm, c_c=25 * mm
    )
    if x:
        slab.set_rebar_x(x[0] * mm, x[1] * mm)
    if y:
        slab.set_rebar_y(y[0] * mm, y[1] * mm)
    slab.set_effective_depth(200 * mm, 200 * mm)
    return PunchingNode(slab, Column("rectangular", 400 * mm, 400 * mm), forces, **kwargs)


def req(result, clause, direction, index=0):
    (match,) = (r for r in result.requirements if (r.clause, r.direction, r.load_index) == (clause, direction, index))
    return match


@pytest.mark.parametrize("code", [Concrete_ACI_318_19, Concrete_CIRSOC_201_25])
@pytest.mark.parametrize(
    "bars,area,capacity,general_status",
    [
        ((8, 300), 192.68, 14.45, "fail"),
        ((12, 225), 578.05, 42.62, "pass"),
    ],
)
def test_shear_passes_but_transfer_fails(code, bars, area, capacity, general_status):
    result = joint(load(300, my=80), bars, bars, code).check()
    assert isinstance(result, PunchingConnection)
    assert result.status == "fail"
    assert result.shear.DCR == pytest.approx(0.767, abs=0.0005)
    shear = req(result, "8.5.1.1(d)", None)
    assert shear.status == "pass"
    assert shear.demand == result.shear.v_u and shear.capacity == result.shear.v_c
    assert shear.DCR == result.shear.DCR
    flex = req(result, "8.5.1.1(b)", "y")
    assert result.governing is flex
    assert flex.demand.to(kNm).magnitude == pytest.approx(48)
    assert flex.capacity.to(kNm).magnitude == pytest.approx(capacity, abs=0.005)
    assert flex.DCR == pytest.approx(48 / capacity, rel=0.0005)
    for direction in ("x", "y"):
        general = req(result, "8.6.1.1", direction)
        assert general.status == general_status
        assert general.demand.to(mm**2).magnitude == pytest.approx(517.5)
        assert general.capacity.to(mm**2).magnitude == pytest.approx(area, abs=0.005)
        # Peak stress exceeds the threshold, direct stress is only 0.625 MPa.
        special = req(result, "8.6.1.2", direction)
        assert special.status == "not_applicable"
        assert special.demand is None and special.DCR is None
    if general_status == "pass":
        assert [r for r in result.requirements if r.status == "fail"] == [flex]


@pytest.mark.parametrize("code", [Concrete_ACI_318_19, Concrete_CIRSOC_201_25])
def test_only_additional_minimum_fails(code):
    result = joint(load(320), code=code).check()
    assert result.status == "fail"
    assert result.shear.DCR == pytest.approx(0.539, abs=0.0005)
    failures = [r for r in result.requirements if r.status == "fail"]
    assert result.governing in failures
    assert {r.direction for r in failures} == {"x", "y"}
    for r in failures:
        assert r.clause == "8.6.1.2"
        assert r.demand.to(mm**2).magnitude == pytest.approx(730.16, abs=0.005)
        assert r.capacity.to(mm**2).magnitude == pytest.approx(578.05, abs=0.005)


def test_threshold_is_strict_and_uses_net_direct_shear():
    pressure = PunchingForces(label="U", V_z=315 * kN, q_u=0.025 * MPa)
    # 315 - 0.025*600**2/1000 = 306 kN. 306000/480000 = 0.6375 MPa.
    result = joint([load(306), pressure, load(306.01)]).check()
    assert [req(result, "8.6.1.2", "x", i).status for i in range(3)] == ["not_applicable", "not_applicable", "fail"]


def test_governing_combinations_can_differ_even_with_duplicate_labels():
    node = joint([load(300), load(30, my=-65)])
    result = node.check()
    assert result.status == "pass" and result.comparison is None
    assert result.shear.load_index == 0
    assert result.shear.combination == "#1 U"
    assert node.punching_checks[1].combination == "#2 U"
    flex = req(result, "8.5.1.1(b)", "y", 1)
    assert result.governing is flex
    assert flex.demand.to(kNm).magnitude == pytest.approx(-39)
    assert flex.DCR == pytest.approx(39 / 42.62, rel=0.0002)


@pytest.mark.parametrize("v,expected", [(100, "incomplete"), (700, "fail")])
def test_effective_depth_is_not_steel_and_known_failure_has_priority(v, expected):
    result = joint(load(v), x=None, y=None).check()
    assert result.status == expected
    assert result.governing.status == expected
    assert (result.governing.name == "shear_stress") == (expected == "fail")
    for r in result.requirements:
        if r.status == "incomplete":
            assert r.reason == "missing_top_steel"
            assert r.capacity is None and r.DCR is None
    assert req(result, "8.6.1.1", "x").status == "incomplete"


def test_moment_about_y_uses_only_x_bars_and_x_depth():
    node = joint(load(100, my=80), y=None)
    node.slab.set_effective_depth(180 * mm, 220 * mm)
    result = node.check()
    area = math.pi * 12**2 / 4 * 1150 / 225
    a = area * 420 / (0.85 * 25 * 1150)
    assert result.status == "fail" and result.governing.direction == "y"
    assert result.governing.capacity.to(kNm).magnitude == pytest.approx(0.9 * area * 420 * (180 - a / 2) / 1e6)
    assert req(result, "8.6.1.1", "x").status == "pass"
    assert req(result, "8.5.1.1(b)", "x").reason == "missing_top_steel"


def test_principal_axes_induce_signed_transverse_flexure_at_zero_mx_g():
    # G=(175,175) mm, M(G)=(0,-30) kN m. The L has principal widths in ratio 2:1.
    node = joint(load(100, 17.5, -47.5), edges={"-x": 0 * mm, "-y": 0 * mm}, corner_method="principal_axes_421_20")
    result = node.check()
    assert result.method == "principal_axes_421_20"
    section = result.shear.section
    assert section.M_x_G.magnitude == pytest.approx(0)
    assert section.M_y_G.to(kNm).magnitude == pytest.approx(-30)
    # The existing 421 scenario assigns 0.60 and uses the adjusted projected ratio (0.5 - 0.2).
    f1, f2 = 0.60, 1 / (1 + 2 / 3 * math.sqrt(0.5 - 0.2))
    mx, my = req(result, "8.5.1.1(b)", "x"), req(result, "8.5.1.1(b)", "y")
    assert mx.demand.to(kNm).magnitude == pytest.approx(15 * (f2 - f1))
    assert my.demand.to(kNm).magnitude == pytest.approx(-15 * (f1 + f2))
    assert mx.DCR > 0 and my.DCR > 0
    assert section.flexural_fractions == (None, pytest.approx((f1 + f2) / 2))
    assert req(result, "8.6.1.1", "x").demand.to(mm**2).magnitude == pytest.approx(0.0018 * 775 * 250)


def test_sagging_at_free_edge_cannot_borrow_the_top_mat():
    result = joint(load(50, my=-5), edges={"+x": 0 * mm}).check()
    flex = req(result, "8.5.1.1(b)", "y")
    assert result.status == flex.status == "incomplete"
    assert flex.reason == "missing_bottom_steel" and flex.capacity is None
    assert req(result, "8.5.1.1(b)", "x").status == "pass"
    assert req(result, "8.6.1.1", "x").demand.to(mm**2).magnitude == pytest.approx(517.5)
    assert req(result, "8.6.1.1", "y").demand.to(mm**2).magnitude == pytest.approx(348.75)


def test_excess_steel_must_not_be_given_a_tension_controlled_capacity():
    result = joint(load(100, my=1), x=(25, 50)).check()
    assert result.status == "fail"
    assert result.governing.clause == "8.3.3.1"
    assert result.governing.reason == "not_tension_controlled"
    assert result.governing.capacity is None


def test_imperial_strip_and_minimum_in_square_inches():
    slab = PunchingSlab(
        concrete=Concrete_ACI_318_19(name="C", f_c=4000 * psi),
        steel_bar=SteelBar(name="60", f_y=60000 * psi),
        h=10 * inch,
        c_c=1 * inch,
    )
    slab.set_rebar_x(0.625 * inch, 8 * inch)
    slab.set_rebar_y(0.625 * inch, 8 * inch)
    slab.set_effective_depth(8 * inch, 8 * inch)
    forces = [PunchingForces(label="U", V_z=v * kip, M_x=300 * kip * inch) for v in (70, 80)]
    result = PunchingNode(slab, Column("rectangular", 16 * inch, 16 * inch), forces).check()
    assert req(result, "8.6.1.2", "x", 0).status == "not_applicable"
    special = req(result, "8.6.1.2", "x", 1)
    assert special.demand.to(inch**2).magnitude == pytest.approx(5 * 80000 * 46 / (8 * 0.75 * 40 * 60000))
    area = math.pi * 0.625**2 / 4 * 46 / 8
    assert special.capacity.to(inch**2).magnitude == pytest.approx(area)
    flex = req(result, "8.5.1.1(b)", "x")
    a = area * 60000 / (0.85 * 4000 * 46)
    assert flex.capacity.to(kip * inch).magnitude == pytest.approx(0.9 * area * 60 * (8 - a / 2))
    assert flex.demand.to(kip * inch).magnitude == pytest.approx(180)


def test_principal_axis_fraction_is_not_clipped_to_one():
    # Mirrored L, M(G) = (10,1). The small component of the residual is 1.32887.
    node = joint(load(100, -7.5, -16.5), edges={"-x": 0 * mm, "+y": 0 * mm}, corner_method="principal_axes_421_20")
    result = node.check()
    assert result.shear.section.flexural_fractions[1] == pytest.approx(1.32887, abs=0.00001)
    assert req(result, "8.5.1.1(b)", "y").demand.to(kNm).magnitude == pytest.approx(1.32887, abs=0.00001)


def test_opening_or_step_cannot_pass_on_uniform_mat_data_alone():
    hole = Opening("rectangular", 800 * mm, 0 * mm, b=200 * mm, h=200 * mm)
    for inputs, reason in [
        (dict(openings=[hole]), "opening_reinforcement"),
        (dict(capital=Capital(1600 * mm, 1600 * mm, 80 * mm)), "step_reinforcement"),
    ]:
        result = joint(load(20), x=(16, 150), y=(16, 150), **inputs).check()
        assert result.shear.DCR < 1
        assert result.status == "incomplete" and result.governing.reason == reason


def test_variable_strip_depth_does_not_credit_the_thickening_across_the_whole_strip():
    cap = Capital(1000 * mm, 1000 * mm, 80 * mm)
    result = joint(load(20), x=(16, 150), y=(16, 150), capital=cap).check()
    # b_slab = 400 + 2*min(1.5*330,300+1.5*250) = 1390. Only 1000 mm is thickened.
    gross = 1390 * 250 + 1000 * 80
    assert req(result, "8.6.1.1", "y").demand.to(mm**2).magnitude == pytest.approx(0.0018 * gross)
    assert req(result, "8.5.1.1(b)", "x").reason == "variable_strip_depth"
    assert result.status == "incomplete"


def test_drop_panel_flexure_depth_limited_by_projection_along_span():
    cap = Capital(1200 * mm, 1800 * mm, 150 * mm, kind="drop_panel", span_x=3600 * mm, span_y=5400 * mm)
    result = joint(load(20, my=1), x=(16, 150), y=(16, 150), capital=cap).check()
    # x bars, strip width in y 1600, projection in x 400. Only 400/4 of 150 counts.
    area = math.pi * 16**2 / 4 * 1600 / 150
    a = area * 420 / (0.85 * 25 * 1600)
    assert req(result, "8.5.1.1(b)", "y").capacity.to(kNm).magnitude == pytest.approx(
        0.90 * area * 420 * (300 - a / 2) / 1e6
    )


def test_failed_strip_reevaluation_clears_saved_shear(monkeypatch):
    node = joint(load(100))
    assert node.check().status == "pass"

    def invalid(*args):
        raise ValueError("invalid strip")

    monkeypatch.setattr("mento.codes.aci_318_19.punching_connection._strip_checks", invalid)
    with pytest.raises(ValueError, match="invalid strip"):
        node.check()
    with pytest.raises(PunchingCheckNotRunError):
        _ = node.punching_checks
