"""Independent hand calculations of CIRSOC 201-25 and cross-edition checks."""

import math
import pytest
from mento import Column, Opening, Capital, PunchingForces, PunchingSlab, PunchingNode
from mento.material import Concrete_CIRSOC_201_25 as CIR, Concrete_ACI_318_19 as ACI
from mento.units import MPa, kPa, kN, kNm, mm, cm, inch, psi, kip
from mento.codes.aci_318_19.punching_rules import cirsoc_rules
from mento.punching_results import PunchingCheckNotRunError
from mento.reports.punching import show_check, show_design


def joint(steel, cls=CIR, b=400, h=400, depth=200, fc=25 * MPa, v=500, column=None, load=None, **kwargs):
    slab = PunchingSlab(concrete=cls(name="test", f_c=fc), steel_bar=steel, h=(depth + 50) * mm, c_c=25 * mm)
    slab.set_effective_depth((depth - 5) * mm, (depth + 5) * mm)
    return PunchingNode(
        slab, column or Column("rectangular", b * mm, h * mm), load or PunchingForces(label="V", V_z=v * kN), **kwargs
    )


@pytest.mark.parametrize(
    "b,h,d,row",
    [
        (400, 400, 200, "a"),
        (900, 300, 200, "b"),
        (1200, 1200, 200, "c"),
        (2800, 1600, 250, "c"),
        (2000, 500, 400, "b"),
        (300, 300, 500, "a"),
    ],
)
@pytest.mark.parametrize("cls", [CIR, ACI])
def test_full_rows_and_control(steel, b, h, d, row, cls):
    r = joint(steel, cls, b, h, d).check().shear
    sec = r.section
    beta = max(b, h) / min(b, h)
    length = 2 * (b + h + 2 * d)
    coeffs = (
        (0.33, 0.17 * (1 + 2 / beta), 0.083 * (2 + 40 * d / length))
        if cls is CIR
        else (0.33, 0.17 + 0.33 / beta, 0.17 + 0.083 * 40 * d / length)
    )
    size = min(1, math.sqrt(2 / (1 + d / 250)))
    expected = [0.75 * 5 * size * c for c in coeffs]
    assert sec.strength_table == "22.6.5.2"
    assert [key for key, val in sec.strength_rows] == list("abc")
    assert [val.magnitude for key, val in sec.strength_rows] == pytest.approx(expected)
    assert sec.governing_rows == (row,)
    assert r.v_c.magnitude == pytest.approx(min(expected))
    assert r.DCR == pytest.approx(500000 / (length * d * min(expected)))
    assert sec.lambda_s == pytest.approx(size)


@pytest.mark.parametrize("cls,b", [(CIR, 637.5), (ACI, 618.75)])
def test_ab_tie(steel, cls, b):
    assert joint(steel, cls, b, 300).check().shear.section.governing_rows == ("a", "b")


def test_change_of_control_close_to_transition(steel):
    assert joint(steel, ACI, 630, 300).check().shear.section.governing_rows == ("b",)
    assert joint(steel, CIR, 630, 300).check().shear.section.governing_rows == ("a",)
    assert joint(steel, ACI, 825, 825).check().shear.section.governing_rows == ("a",)
    assert joint(steel, CIR, 825, 825).check().shear.section.governing_rows == ("c",)


@pytest.mark.parametrize("b,h,v,exceeds_aci", [(900, 300, 676, True), (1200, 1200, 1208, False)])
def test_opposite_directions_across_one(steel, b, h, v, exceeds_aci):
    a = joint(steel, ACI, b, h, v=v).check().shear
    c = joint(steel, CIR, b, h, v=v).check().shear
    assert a.v_u == c.v_u and a.section.J == c.section.J
    assert (a.DCR > 1) == exceeds_aci and (c.DCR > 1) != exceeds_aci


@pytest.mark.parametrize(
    "cls,fc,permitted",
    [
        (CIR, 19.99 * MPa, False),
        (CIR, 20000 * kPa, True),
        (ACI, 17 * MPa, True),
        (ACI, 16.99 * MPa, False),
        (ACI, 2500 * psi, True),
        (ACI, 2499 * psi, False),
    ],
)
def test_minimum_material_strength(steel, cls, fc, permitted):
    n = joint(steel, cls, fc=fc)
    if permitted:
        assert n.check().shear.DCR > 0
    else:
        with pytest.raises(ValueError, match="19.2.1.1"):
            n.check()
        with pytest.raises(PunchingCheckNotRunError):
            _ = n.punching_checks


def test_metric_boundary(steel):
    with pytest.raises(ValueError, match="SI units"):
        joint(steel, CIR, fc=4000 * psi)
    with pytest.raises(ValueError, match="metric"):
        cirsoc_rules(True)
    n = joint(
        steel,
        CIR,
        column=Column("rectangular", 12 * inch, 24 * inch),
        load=PunchingForces(label="mixed", V_z=100 * kip),
    )
    r = n.check().shear
    assert r.b_0.magnitude == pytest.approx(2 * (36 * 25.4 + 400))
    assert r.section.edition == "CIRSOC 201-25"


@pytest.mark.parametrize("edges,alpha", [({}, 40), ({"+x": 0 * mm}, 30), ({"+x": 0 * mm, "-y": 0 * mm}, 20)])
@pytest.mark.parametrize("method", ["principal_axes_421_20", "slab_axes_v11"])
def test_actions_numerically_independent_of_strength(steel, edges, alpha, method):
    loads = [
        PunchingForces(label="A", V_z=310 * kN),
        PunchingForces(label="B", V_z=430 * kN, M_x=62 * kNm, M_y=-39 * kNm, q_u=10 * kPa),
    ]
    a, c = [
        joint(steel, cls, 1200, 1200, edges=edges, corner_method=method, load=loads).check().shear for cls in (ACI, CIR)
    ]
    assert a.combination == c.combination
    assert c.section.alpha_s == alpha
    assert a.section.vertex_stresses == c.section.vertex_stresses
    assert a.section.J == c.section.J
    assert a.section.V_net == c.section.V_net
    assert c.v_c.magnitude == pytest.approx(0.75 * 5 * 0.083 * (2 + alpha * 200 / c.b_0.magnitude))


@pytest.mark.parametrize("model", ["circular_arc", "equivalent_square"])
def test_circle_branch(steel, model):
    c = joint(steel, column=Column("circular", 150 * cm), column_model=model).check().shear
    assert c.section.column_model == model and c.section.governing_rows == ("c",)
    assert c.v_c.magnitude == pytest.approx(0.75 * 5 * 0.083 * (2 + 40 * 200 / c.b_0.magnitude))


def test_non_governing_level_keeps_code_and_local_size(steel):
    n = joint(
        steel,
        capital=Capital(180 * cm, 180 * cm, 20 * cm),
        openings=[Opening("circular", 100 * cm, 0 * cm, diameter=15 * cm)],
    )
    r = n.check().shear
    assert len(r.section_checks) == 2
    for a in r.section_checks:
        p = a.section
        assert p.edition == "CIRSOC 201-25"
        assert dict(p.strength_rows)["c"].magnitude == pytest.approx(
            0.75 * 5 * 0.083 * (2 + 40 * a.d.magnitude / a.b_0.magnitude) * p.lambda_s
        )
    assert r.section_checks[0].section.lambda_s < r.section_checks[1].section.lambda_s


@pytest.mark.parametrize("system,row", [("studs", "e"), ("stirrups", "a")])
@pytest.mark.parametrize("b,h", [(400, 400), (1300, 1300), (1200, 240)])
def test_reinforced_limits_same_in_both_metric_editions(steel, system, row, b, h):
    a, c = [
        joint(steel, cls, b, h, v=620).design(system=system, diameter=10 * mm, f_yt=420 * MPa, spacing=90 * mm, lines=4)
        for cls in (ACI, CIR)
    ]
    assert a.outer.DCR == pytest.approx(c.outer.DCR)
    assert a.inner_DCR == pytest.approx(c.inner_DCR)
    assert c.outer.section.edition == "CIRSOC 201-25"
    assert c.outer.section.strength_table == "22.6.6.1" and c.outer.section.governing_rows == (row,)
    assert c.outer.v_c.magnitude == pytest.approx(0.75 * 5 * 0.17)
    k = 0.17 if system == "stirrups" else min(0.25, 0.17 * (1 + 2 * h / b), 0.083 * (2 + 8000 / c.bare.b_0.magnitude))
    assert c.phi_vc_inner.magnitude == pytest.approx(0.75 * 5 * k)


@pytest.mark.parametrize(
    "grade,fy,db",
    [
        ("ADN 420", 420, 10),
        ("ADN 420 S", 420, 12),
        ("AL 220", 220, 8),
        ("AL 220 S", 220, 6),
        ("AM 500 N", 500, 5),
        ("ATR 500 N", 500, 12),
    ],
)
def test_material_selection(steel, grade, fy, db):
    r = joint(steel).design(system="stirrups", diameter=db * mm, f_yt=fy * MPa, steel_grade=grade, lines=3)
    assert r.layout.steel_grade == grade and r.layout.f_yt.magnitude == fy
    assert r.phi_vs.magnitude == pytest.approx(
        0.75 * r.A_v_provided.magnitude * fy / (2400 * r.layout.spacing.magnitude)
    )


@pytest.mark.parametrize(
    "grade,fy,db",
    [
        (None, 500, 10),
        ("ADN 420", 420, 12.7),
        ("ADN 420", 500, 10),
        ("AL 220", 220, 32),
        ("ATR 500 N", 500, 4.5),
        ("AM 500 N", 500, 13),
        ("X", 420, 10),
        ("AM 500 N", 420, 10),
    ],
)
def test_refuse_unsupported_materials(steel, grade, fy, db):
    with pytest.raises(ValueError):
        joint(steel).design(system="stirrups", diameter=db * mm, f_yt=fy * MPa, steel_grade=grade, lines=2)


def test_no_implicit_500_mpa_studs(steel):
    with pytest.raises(NotImplementedError, match="20.4.1"):
        joint(steel).design(system="studs", diameter=12 * mm, f_yt=500 * MPa)
    with pytest.raises(ValueError, match="stirrups only"):
        joint(steel).design(system="studs", diameter=12 * mm, f_yt=420 * MPa, steel_grade="ADN 420")


def test_high_strength_cap_limited_to_vc(steel):
    r = joint(steel, fc=100 * MPa).design(system="studs", diameter=10 * mm, f_yt=420 * MPa, lines=3)
    assert r.bare.section.fc_for_vc.magnitude == pytest.approx(68.89)
    assert r.phi_vc_inner.magnitude == pytest.approx(0.75 * 0.25 * 8.3)
    assert r.vu_limit.magnitude == pytest.approx(0.75 * 0.66 * 10)
    assert r.A_v_min.magnitude == pytest.approx(0.17 * 10 * 2400 * r.layout.spacing.magnitude / 420)


def test_registry_report(steel, monkeypatch):
    messages = []
    monkeypatch.setattr("mento.reports.punching._show", messages.append)
    n = joint(steel, CIR, 900, 300, v=800)
    show_check(n.check().shear)
    show_design(n.design(system="stirrups", diameter=10 * mm, f_yt=420 * MPa, lines=2))
    lines = " ".join(messages)
    for expected in ["CIRSOC 201-25", "22.6.5.2", "22.6.6.1", "ADN 420", "Governing b"]:
        assert expected in lines
