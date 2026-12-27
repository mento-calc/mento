"""End-to-end ACI punching checks. Inputs are gross joint actions at O."""

import math
from dataclasses import replace

import pytest

from mento.column import Column
from mento.material import Concrete_ACI_318_19, Concrete_CIRSOC_201_25
from mento.punching import PunchingForces, PunchingSlab, PunchingNode
from mento.punching_results import PunchingCheckNotRunError
from mento.units import MPa, cm, inch, kN, kip, lbf, mm, psi

D = "slab_axes_v11"
G = "principal_axes_421_20"
L = {"-x": 0 * inch, "-y": 0 * inch}


def make(steel, c, d, loads, edges=None, method=None, fc=4000):
    slab = PunchingSlab(
        concrete=Concrete_ACI_318_19(name="C", f_c=fc * psi), steel_bar=steel, h=(d + 2) * inch, c_c=inch * 1
    )
    slab.set_effective_depth(d * inch, d * inch)
    col = Column(shape="rectangular", b=c * inch, h=c * inch)
    return PunchingNode(slab, col, loads, edges=edges, corner_method=method)


def load(v=20, x=0, y=0, q=0, label="A"):
    return PunchingForces(label=label, V_z=v * kip, M_x=x * kip * inch, M_y=y * kip * inch, q_u=q * psi)


@pytest.mark.parametrize("method,expected", [(D, 188.349), (G, 254.25627)])
def test_wight_A1(steel, method, expected):
    # 8th ed. Example 13-10 step 11. 12 in column, setbacks inferred from
    # printed a=19.1, d=6.25. Book gives moments in kip-ft already at G.
    gap = 19.1 - 12 - 6.25 / 2
    e = 0.75 * 19.1 - 6 - gap
    f = load(23.8, 16.9 * 12 + 23.8 * e, 19.7 * 12 + 23.8 * e)
    r = make(steel, 12, 6.25, f, {k: gap * inch for k in L}, method).check().shear
    assert r.v_u.to("psi").magnitude == pytest.approx(expected, abs=0.001)
    assert r.section.method == method
    assert r.section.M_x_G.to("kip*foot").magnitude == pytest.approx(16.9)
    assert r.section.M_y_G.to("kip*foot").magnitude == pytest.approx(19.7)
    assert (r.DCR > 1) == (method == G)


@pytest.mark.parametrize("v,x,y,traditional,guide", [(6, 238, -338, 237.46, 192.24), (22, 377, 953, 261.52, 364.56)])
def test_guide_D3_inner(steel, v, x, y, traditional, guide):
    # D.3 cases I and II, inner section only. Map the guide's signs to the sides loaded.
    for method, expected in ((D, traditional), (G, guide)):
        r = make(steel, 20, 5.625, load(v, x, y), L, method).check().shear
        assert r.v_u.to("psi").magnitude == pytest.approx(expected, abs=0.01)
        assert r.section.alpha_s == 20
        if method == G:
            assert r.section.gamma_v == pytest.approx((0.4, 0.2674788903886))
            assert abs(r.section.angle) == pytest.approx(math.pi / 4)


@pytest.mark.parametrize("method,expected", [(D, 240.95217), (G, 302.72608)])
def test_crc80_g2(steel, method, expected):
    r = make(steel, 16, 6.6, load(40.4, 482.4, 482.4), L, method, 7090).check().shear
    assert r.v_u.to("psi").magnitude == pytest.approx(expected, abs=0.001)
    assert r.section.M_x_G.to("kip*inch").magnitude == pytest.approx(482.4 - 40.4 * 6.475)


@pytest.mark.parametrize("method,ratio", [(D, 0.64725958), (G, 0.89015753)])
def test_u65_as_gross_reaction_at_column(steel, method, ratio):
    # This is the alternative O hypothesis, not the v11 R:S input at G.
    f = load(25.982, -44.5956 * 12, 44.5035 * 12, 250 / 144)
    r = make(steel, 18, 6.5, f, {"-x": 6 * inch, "+y": 6 * inch}, method, 5801.51).check().shear
    assert r.DCR == pytest.approx(ratio)
    assert r.section.V_net.to("lbf").magnitude == pytest.approx(25982 - 250 / 144 * 27.25**2)
    assert sorted(v.to("inch").magnitude for v in r.section.candidate_lengths) == pytest.approx([54.5, 79, 79, 98])
    assert r.b_0.to("inch").magnitude == pytest.approx(54.5)


def test_minimum_perimeter_and_envelope(steel):
    node = make(steel, 16, 8, [load(40, label="gravity"), load(20, 400, -500, label="wind")], {"+x": 30 * inch})
    env = node.check().shear
    assert env.combination == "wind"
    assert env.label == "envelope"
    assert env.section == node.punching_checks[1].section
    assert env.section.edges == ()
    assert env.b_0.to("inch").magnitude == pytest.approx(96)
    assert node.punching_checks[0].v_u.to("psi").magnitude == pytest.approx(40000 / 96 / 8)
    node.forces.append(load(q=1000))
    with pytest.raises(ValueError, match="positive net"):
        node.check()
    with pytest.raises(PunchingCheckNotRunError):
        _ = node.punching_checks


def test_edge(steel):
    # U: G = (24*20 + 2*20*10)/64 = 13.75 in from edge, O at 8.
    f = load(40, 0, 40 * 5.75)
    r = make(steel, 16, 8, f, {"-x": 0 * inch}).check().shear
    assert r.section.alpha_s == 30
    assert r.section.centroid[0].to("inch").magnitude == pytest.approx(5.75)
    assert r.v_u.to("psi").magnitude == pytest.approx(40000 / (64 * 8))


def test_tied_minima(steel):
    # 24+2*(20+16)=96, same as the closed perimeter.
    r = make(steel, 16, 8, load(), {"-x": 16 * inch}).check().shear
    assert len(r.section.candidate_lengths) == 2
    assert r.section.edges == ("-x",)
    assert r.v_u > r.section.direct


@pytest.mark.parametrize("method", [D, G])
def test_rotation_non_square_and_pressure(steel, method):
    f = load(47, 245, 391, 0.25)
    g = load(47, 391, -245, 0.25)
    a = make(steel, 14, 7, f, {"-x": 1 * inch, "+y": 2 * inch}, method)
    b = make(steel, 22, 7, g, {"-y": 25.4 * mm, "-x": 5.08 * cm}, method)
    a.column.h = 22 * inch
    b.column.h = 14 * inch
    assert a.check().shear.DCR == pytest.approx(b.check().shear.DCR)


def test_explicit_method_and_unsupported_inputs(steel):
    with pytest.raises(ValueError, match="corner_method"):
        make(steel, 16, 8, load(), L).check()
    with pytest.raises(ValueError, match="corner_method"):
        make(steel, 16, 8, load(), L, "typo")
    with pytest.raises(NotImplementedError, match="Reversed"):
        make(steel, 16, 8, load(-1)).check()
    with pytest.raises(ValueError, match="q_u"):
        load(q=-1)
    with pytest.raises(TypeError, match="q_u"):
        replace(load(), q_u=lbf * 1)
    with pytest.raises(ValueError, match="joint"):
        n = make(steel, 16, 8, load())
        n.forces.append(load().about(1 * inch, 0 * inch))
        n.check()


def test_comparison_keeps_the_selection_and_marks_the_crossing(steel, monkeypatch):
    # A1 from Wight, with another much smaller load combination.
    gap = 19.1 - 12 - 6.25 / 2
    e = 0.75 * 19.1 - 6 - gap
    f = load(23.8, 16.9 * 12 + 23.8 * e, 19.7 * 12 + 23.8 * e, label="A1")
    n = make(steel, 12, 6.25, [load(2, label="low"), f], {k: gap * inch for k in L}, G)
    initial = n.check().shear
    stored = n.punching_checks
    pair = n.compare_corner_methods()
    assert pair.different_outcome and pair.crossings == ("A1",)
    assert pair.slab_axes.DCR < 1 < pair.principal_axes.DCR
    assert initial == pair.principal_axes
    assert n.punching_checks is stored and n.corner_method == G
    messages = []
    monkeypatch.setattr("mento.reports.punching._show", messages.append)
    n.show_results(compare=True)
    assert any("Review required" in s for s in messages)
    assert any("A1" in s and "differing" in s for s in messages)
    assert any("principal_axes_421_20" in s for s in messages)
    n.show_results()
    assert "above limit" in messages[-1]


def test_comparison_requires_a_governing_corner(steel):
    with pytest.raises(ValueError, match="No governing L"):
        make(steel, 16, 8, load()).compare_corner_methods()


def test_independent_envelopes_and_signed_peaks(steel):
    # D.3 cases from above. Scale case I above case II for D only.
    first = load(6 * 1.3, 238 * 1.3, -338 * 1.3, label="I")
    second = load(22, 377, 953, label="II")
    pair = make(steel, 20, 5.625, [first, second], L).compare_corner_methods()
    assert pair.slab_axes.combination == "I"
    assert pair.principal_axes.combination == "II"
    for r in (pair.slab_axes, pair.principal_axes):
        assert r.v_u == abs(r.section.signed_stress)
        assert len(r.section.vertex_stresses) == 3
    assert not pair.different_outcome


def test_metric_pressure_units_and_strength_cap(steel):
    slab = PunchingSlab(concrete=Concrete_ACI_318_19(name="C80", f_c=80 * MPa), steel_bar=steel, h=45 * cm, c_c=30 * mm)
    slab.set_effective_depth(400 * mm, 400 * mm)
    n = PunchingNode(
        slab,
        Column(shape="rectangular", b=40 * cm, h=40 * cm),
        PunchingForces(label="p", V_z=1000 * kN, q_u=0.01 * MPa),
    )
    r = n.check().shear
    assert r.section.V_net.to("kN").magnitude == pytest.approx(993.6)
    assert r.v_c.to("MPa").magnitude == pytest.approx(0.75 * 0.33 * 8.3 * math.sqrt(2 / 2.6))
    assert r.section.direct == r.v_u


def test_other_standard_has_distinct_coefficients(steel):
    slab = PunchingSlab(
        concrete=Concrete_CIRSOC_201_25(name="H25", f_c=25 * MPa), steel_bar=steel, h=25 * cm, c_c=25 * mm
    )
    n = PunchingNode(slab, Column(shape="rectangular", b=40 * cm, h=40 * cm), PunchingForces(label="x", V_z=40 * kN))
    result = n.check().shear
    assert result.section.edition == "CIRSOC 201-25"
    assert dict(result.section.strength_rows)["b"].magnitude == pytest.approx(0.75 * 0.17 * 3 * 5)
