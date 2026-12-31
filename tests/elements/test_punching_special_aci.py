"""Public checks of openings, shear caps and drop panels. Values in mm, N, MPa unless stated."""

import math
from dataclasses import replace
import pytest

from mento import Capital, Column, Opening, PunchingNode, PunchingSlab, PunchingForces
from mento.material import Concrete_ACI_318_19
from mento.units import MPa, mm, cm, kN, kNm, inch, psi, kip
from mento.punching_results import PunchingCheckNotRunError
from mento.reports.punching import show_check


def node(steel, holes=(), cap=None, edges=None, forces=None, method=None):
    slab = PunchingSlab(
        concrete=Concrete_ACI_318_19(name="H25", f_c=25 * MPa), steel_bar=steel, h=250 * mm, c_c=25 * mm
    )
    slab.set_effective_depth(200 * mm, 200 * mm)
    return PunchingNode(
        slab,
        Column(shape="rectangular", b=40 * cm, h=400 * mm),
        forces or PunchingForces(label="ELU", V_z=500 * kN),
        openings=list(holes),
        capital=cap,
        edges=edges,
        corner_method=method,
    )


def box(x, y=0, b=20, h=20):
    return Opening("rectangular", x * cm, y * cm, b=b * cm, h=h * cm)


def circle(x, y=0, r=10):
    return Opening("circular", x * cm, y * cm, diameter=2 * r * cm)


@pytest.mark.parametrize("op", [circle(130), circle(131), box(130), box(-130), box(90, 110), circle(140, 60)])
def test_at_or_beyond_four_h(steel, op):
    regular = node(steel).check().shear
    r = node(steel, [op]).check().shear
    assert not r.section.active_openings
    assert r.b_0 == regular.b_0
    assert r.DCR == pytest.approx(regular.DCR, abs=1e-13)


@pytest.mark.parametrize("op", [circle(129.999), box(129.999), box(89.99, 110)])
def test_strict_shortest_distance_not_to_centre(steel, op):
    r = node(steel, [op]).check().shear
    assert r.section.active_openings == (1,)
    assert r.b_0.magnitude < 2400


def test_asymmetric_redistribution(steel):
    r = node(steel, [box(80, 0, 40)]).check().shear
    sec = r.section
    assert r.b_0.magnitude == pytest.approx(2300)
    assert sec.centroid[0].magnitude == pytest.approx(-300 * 100 / 2300)
    assert sec.M_y_G.to("kN*m").magnitude == pytest.approx(500 * 0.3 * 100 / 2300)
    assert sec.J[1].magnitude == pytest.approx(
        200 * ((2 * 600 * 300**2 + 2 * 600**3 / 12) - 100 * 300**2 - 2300 * (30000 / 2300) ** 2) + 200**3 / 12 * 1200
    )
    assert sec.direct.magnitude == pytest.approx(500000 / (200 * 2300))
    assert r.v_u > sec.direct
    assert len(sec.resisting_segments) == 5 and len(sec.vertex_stresses) == 6


def test_tensor_off_axis_and_multiple_cuts(steel):
    r = node(steel, [circle(100, 0, 20), circle(100, 25, 12), box(0, 90, 40), box(0, 95, 10, 10)]).check().shear
    assert r.b_0.magnitude == pytest.approx(2400 - 324.73, abs=0.005)
    assert r.section.method == "coupled_tensor"
    assert r.section.J_xy_slab.magnitude != 0
    # Recover the gradient from two nonparallel full legs. Check the matrix independently.
    sec = r.section
    v = {(round(x.magnitude), round(y.magnitude)): z.magnitude for x, y, z in sec.vertex_stresses}
    ax = (v[300, -300] - v[-300, -300]) / 600
    ay = (v[-300, 300] - v[-300, -300]) / 600
    jx, jy = [item.magnitude for item in sec.J]
    prod = sec.J_xy_slab.magnitude
    assert jy * ax + prod * ay == pytest.approx(sec.gamma_v[1] * sec.M_y_G.magnitude)
    assert prod * ax + jx * ay == pytest.approx(sec.gamma_v[0] * sec.M_x_G.magnitude)


def test_uniform_pressure_only_on_real_area(steel):
    f = PunchingForces(label="Q", V_z=500 * kN, q_u=0.01 * MPa)
    r = node(steel, [circle(30, 0, 5), circle(30, 0, 5)], forces=f).check().shear
    z = r.section
    hole = math.pi * 50**2 / 2
    assert z.pressure_area.magnitude == pytest.approx(360000 - hole)
    assert z.pressure_centroid[0].magnitude == pytest.approx(-hole * (300 - 200 / (3 * math.pi)) / (360000 - hole))
    assert z.V_net.magnitude == pytest.approx(500000 - 0.01 * (360000 - hole))
    assert z.M_y_G.magnitude == pytest.approx(
        -z.V_net.magnitude * z.centroid[0].magnitude + 0.01 * hole * (300 - 200 / (3 * math.pi))
    )


@pytest.mark.parametrize("width,governs", [(1000, "shear_cap"), (2000, "column")])
def test_two_levels_by_hand(steel, width, governs):
    r = node(steel, cap=Capital(width * mm, width * mm, 200 * mm)).check().shear
    inside, outside = r.section_checks
    assert r.section.reference == governs
    assert inside.d.magnitude == 400 and outside.d.magnitude == 200
    assert inside.b_0.magnitude == 3200
    assert inside.DCR == pytest.approx(500000 / (3200 * 400 * 0.75 * 0.33 * 5 * math.sqrt(2 / 2.6)))
    length = 4 * (width + 200)
    expected = 500000 / (length * 200 * 0.75 * (0.17 + 0.083 * 40 * 200 / length) * 5)
    assert outside.DCR == pytest.approx(expected)
    assert r.DCR == max(inside.DCR, outside.DCR)
    show_check(r)


def test_drop_dimensions_and_clear_old_snapshot(steel):
    cap = Capital(2000 * mm, 1800 * mm, 62.5 * mm, kind="drop_panel", span_x=6000 * mm, span_y=5400 * mm)
    n = node(steel, cap=cap)
    r = n.check().shear
    assert r.section_checks[1].section.reference == "drop_panel"
    assert r.section_checks[1].section.beta == pytest.approx(2 / 1.8)
    n.capital = replace(cap, span_x=6001 * mm)
    with pytest.raises(ValueError, match="8.2.4"):
        n.check()
    with pytest.raises(PunchingCheckNotRunError):
        _ = n.punching_checks
    n.capital = replace(cap, thickness=62.49 * mm)
    with pytest.raises(ValueError, match="8.2.4"):
        n.check()


def test_cap_with_combined_holes_and_loads(steel):
    f = PunchingForces(label="V", V_z=500 * kN, q_u=0.005 * MPa)
    g = PunchingForces(label="M", V_z=450 * kN, M_x=140 * kNm)
    n = node(steel, [box(88)], Capital(100 * cm, 100 * cm, 20 * cm), forces=[f, g])
    r = n.check().shear
    assert len(n.punching_checks) == 2
    a, b = n.punching_checks[0].section_checks
    assert a.b_0.magnitude == pytest.approx(3200 - 800 * 100 / 780)
    assert b.b_0.magnitude == pytest.approx(4800 - 1200 * 100 / 780)
    assert a.section.V_net.magnitude == pytest.approx(500000 - 0.005 * 800**2)
    assert b.section.V_net.magnitude == pytest.approx(500000 - 0.005 * 1200**2)
    assert r.DCR == max(v.DCR for check in n.punching_checks for v in check.section_checks)


@pytest.mark.parametrize("sx,sy", [(1, 1), (1, -1), (-1, 1), (-1, -1)])
def test_clipped_corner_both_methods(steel, sx, sy):
    edges = {("+" if sx == 1 else "-") + "x": 0 * mm, ("+" if sy == 1 else "-") + "y": 0 * mm}
    n = node(steel, [circle(-85 * sx, -10 * sy)], Capital(100 * cm, 100 * cm, 20 * cm), edges)
    pair = n.compare_corner_methods()
    for r in (pair.slab_axes, pair.principal_axes):
        a, b = r.section_checks
        assert a.section.gross_length.magnitude == pytest.approx(1200)
        assert b.section.gross_length.magnitude == pytest.approx(1600)
        assert 0 < a.b_0.magnitude < 1200 and 0 < b.b_0.magnitude < 1600
        assert b.section.pressure_area.magnitude == pytest.approx(800 * 800)
    assert pair.slab_axes.DCR != pytest.approx(pair.principal_axes.DCR)


def test_edge_notch_and_guard_against_unsafe_design(steel):
    n = node(steel, [circle(100)], edges={"-y": 0 * mm})
    r = n.check().shear
    assert r.section.edges == ("-y",)
    assert r.section.gross_length.magnitude == pytest.approx(1600)
    with pytest.raises(NotImplementedError, match="layout"):
        n.design(system="studs", diameter=10 * mm, f_yt=420 * MPa)
    # A disc across the edge is a notch. Out of the slab, or over two edges, it is not one.
    n.openings = [circle(100, -10)]
    assert n.check().shear.section.edges == ("-y",)
    n.openings = [circle(100, -40)]
    with pytest.raises(ValueError, match="past a free edge"):
        n.check()


def test_invalid_and_unmodelled(steel):
    for bad in (box(10), circle(0), circle(70, r=-1), box(100, h=0), circle(math.nan)):
        with pytest.raises(ValueError):
            node(steel, [bad]).check()
    with pytest.raises(ValueError, match="8.2.5"):
        node(steel, cap=Capital(60 * cm, 60 * cm, 11 * cm)).check()
    steep = Capital(60 * cm, 60 * cm, 15 * cm, kind="drop_panel", span_x=180 * cm, span_y=180 * cm)
    with pytest.raises(NotImplementedError, match="extends less than its thickness"):
        node(steel, cap=steep).check()
    with pytest.raises(NotImplementedError, match="layout"):
        node(steel, cap=Capital(100 * cm, 100 * cm, 20 * cm)).design(system="studs", diameter=10 * mm, f_yt=420 * MPa)


def test_imperial_mixed_units(steel):
    slab = PunchingSlab(
        concrete=Concrete_ACI_318_19(name="US", f_c=4000 * psi), steel_bar=steel, h=10 * inch, c_c=1 * inch
    )
    slab.set_effective_depth(8 * inch, 8 * inch)
    n = PunchingNode(
        slab,
        Column(shape="rectangular", b=16 * inch, h=16 * inch),
        PunchingForces(label="US", V_z=100 * kip),
        openings=[Opening("rectangular", 762 * mm, 0 * mm, b=10 * inch, h=10 * inch)],
    )
    r = n.check().shear
    assert r.b_0.to("inch").magnitude == pytest.approx(96 - 24 / 5)
    assert r.v_c.to("psi").magnitude == pytest.approx(0.75 * 4 * math.sqrt(4000))
