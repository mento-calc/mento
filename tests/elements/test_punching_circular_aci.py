"""Round and regular supports. Physical gaps are given from actual faces in all cases."""

import math
import pytest

from mento import Capital, Column, PunchingNode, PunchingSlab, PunchingForces, Opening
from mento.material import Concrete_ACI_318_19
from mento.units import MPa, mm, cm, kN, kNm, inch, psi, kip
from mento.punching_perimeter import PerimeterFloats
from mento._geometry.lines import line_properties

ARC = "circular_arc"
SQ = "equivalent_square"
V11 = "slab_axes_v11"
P421 = "principal_axes_421_20"


def node(steel, model=ARC, edges=None, method=V11, column=None, force=None, **kwargs):
    slab = PunchingSlab(concrete=Concrete_ACI_318_19(name="H25", f_c=25 * MPa), steel_bar=steel, h=25 * cm, c_c=25 * mm)
    slab.set_effective_depth(200 * mm, 20 * cm)
    return PunchingNode(
        slab,
        column or Column("circular", 40 * cm),
        force or PunchingForces(label="V", V_z=500 * kN),
        column_model=model,
        corner_method=method,
        edges=edges,
        **kwargs,
    )


@pytest.mark.parametrize("r,d,rounded", [(30, 20, 1759292), (55, 40, 21828833)])
def test_claude_arcs_part_b(r, d, rounded):
    p = PerimeterFloats.round_section(r, {}, "cm")
    assert p.length == pytest.approx(math.tau * r)
    assert p.I_x == p.I_y == pytest.approx(math.pi * r**3)
    assert p.Q_xx == p.Q_yy == pytest.approx(math.pi * r)
    assert (p.I_xy, p.Q_xy, p.x_G, p.y_G) == (0, 0, 0, 0)
    assert p.enclosed_area == pytest.approx(math.pi * r * r)
    assert (p.proj_x, p.proj_y) == (4 * r, 4 * r)
    assert round(d * p.I_x + d**3 * p.Q_yy / 12) == rounded
    for v in [(1, 0), (0, 2), (-4, 3)]:
        assert p.W(v, (0, 0)) == pytest.approx(4 * r * r)
    assert p.W((1, 0), (2 * r, 0)) == pytest.approx(4 * math.pi * r * r)


def test_chords_converge_from_below():
    prev = None
    for n in (8, 16, 32, 64):
        xy = [(30 * math.cos(t * math.tau / (4 * n)), 30 * math.sin(t * math.tau / (4 * n))) for t in range(4 * n)]
        lines = line_properties(tuple(zip(xy, xy[1:] + xy[:1])))
        error = 1 - lines.length / (60 * math.pi)
        assert error > 0 and lines.I_x < math.pi * 30**3
        if prev:
            assert prev / error == pytest.approx(4, rel=0.002)
        prev = error


@pytest.mark.parametrize("mx,my", [(30, 40), (-40, 30), (-30, -40), (40, -30), (50, 0), (0, 50)])
def test_peak_of_affine_field_on_circle(steel, mx, my):
    f = PunchingForces(label="Q", V_z=500 * kN, M_x=mx * kNm, M_y=my * kNm, q_u=0.01 * MPa)
    r = node(steel, force=f).check().shear
    p = r.section
    j = 200 * math.pi * 300**3 + 200**3 * math.pi * 300 / 12
    direct = (500000 - 0.01 * math.pi * 300**2) / (math.tau * 300 * 200)
    assert p.J[0].magnitude == pytest.approx(j)
    assert r.v_u.magnitude == pytest.approx(direct + 0.4 * 50e6 * 300 / j)
    assert [z.magnitude for z in p.vertex] == pytest.approx([-my * 6, mx * 6])
    assert p.beta == 1 and p.alpha_s == 40
    assert len(p.arcs) == 4 and not p.resisting_segments and p.column_model == ARC
    assert len(p.vertex_stresses) == (6 if mx * my else 4)


@pytest.mark.parametrize("k", ["+x", "-x", "+y", "-y"])
def test_semicircle_and_two_legs(steel, k):
    r = node(steel, edges={k: 20 * mm}).check().shear
    p = r.section
    assert r.b_0.magnitude == pytest.approx(math.pi * 300 + 440)
    assert p.pressure_area.magnitude == pytest.approx(math.pi * 300**2 / 2 + 440 * 300)
    first = -2 * 300**2 + 220**2
    axis = 0 if k[1] == "x" else 1
    sign = 1 if k[0] == "+" else -1
    assert p.centroid[axis].magnitude == pytest.approx(sign * first / r.b_0.magnitude)
    assert p.centroid[1 - axis].magnitude == pytest.approx(0)
    assert len(p.arcs) == len(p.resisting_segments) == 2 and p.alpha_s == 30


@pytest.mark.parametrize("sx,sy", [(1, 1), (1, -1), (-1, 1), (-1, -1)])
@pytest.mark.parametrize("method", [V11, P421])
def test_reflections_with_biaxial_moments(steel, sx, sy, method):
    def solve(x, y):
        edges = {("+" if x > 0 else "-") + "x": 0 * cm, ("+" if y > 0 else "-") + "y": 30 * mm}
        f = PunchingForces(label="ELU", V_z=420 * kN, M_x=65 * y * kNm, M_y=32 * x * kNm, q_u=0.006 * MPa)
        return node(steel, edges=edges, method=method, force=f).check().shear

    r = solve(sx, sy)
    p = r.section
    assert r.b_0.magnitude == pytest.approx(math.pi * 150 + 430)
    assert p.pressure_area.magnitude == pytest.approx(math.pi * 300**2 / 4 + 430 * 300 + 200 * 230)
    assert p.alpha_s == 20 and len(p.arcs) == 1 and len(p.resisting_segments) == 2
    ref = solve(1, 1)
    assert r.DCR == pytest.approx(ref.DCR)
    assert p.J_xy_slab.magnitude == pytest.approx(sx * sy * ref.section.J_xy_slab.magnitude)
    assert p.method == method


def test_free_edge_choice_and_tie(steel):
    r = node(steel, edges={"+y": 400 * mm}).check().shear
    assert not r.section.edges and len(r.section.candidate_lengths) == 2
    r = node(steel, edges={"+y": (math.pi * 150 - 200) * mm}).check().shear
    assert len(r.section_checks) == 2
    assert r.DCR == max(s.DCR for s in r.section_checks)


@pytest.mark.parametrize("edges", [{}, {"+x": 0 * mm}, {"-x": 20 * mm, "+y": 0 * cm}])
@pytest.mark.parametrize("method", [V11, P421])
def test_square_preserves_actual_edge_locations(steel, edges, method):
    a = 200 * math.sqrt(math.pi)
    f = PunchingForces(label="V", V_z=450 * kN, M_x=35 * kNm, M_y=-20 * kNm, q_u=0.02 * MPa)
    r = node(steel, SQ, edges, method, force=f).check().shear
    manual = (
        node(
            steel,
            None,
            {k: v + (200 - a / 2) * mm for k, v in edges.items()},
            method,
            Column("rectangular", a * mm, a * mm),
            f,
        )
        .check()
        .shear
    )
    assert r.DCR == pytest.approx(manual.DCR)
    assert r.section.equivalent_side.magnitude == pytest.approx(a)
    assert r.section.column_model == SQ and not r.section.arcs
    assert r.section.pressure_area.magnitude == pytest.approx(manual.section.pressure_area.magnitude)


@pytest.mark.parametrize("n", [3, 4, 5, 6, 8, 12])
def test_regular_polygon(steel, n):
    col = Column("regular_polygon", 40 * cm, sides=n)
    pts = col.polygon_vertices("mm")
    area = sum(x * v - y * u for (x, y), (u, v) in zip(pts, pts[1:] + pts[:1])) / 2
    r = node(steel, SQ, column=col).check().shear
    assert r.section.equivalent_side.magnitude**2 == pytest.approx(area)
    assert r.b_0.magnitude == pytest.approx(4 * (math.sqrt(area) + 200))
    assert col.face_distances("mm")["-x"] == pytest.approx(-min(x for x, y in pts))


@pytest.mark.parametrize("n", [1, 2, None, True, 3.7])
def test_invalid_polygon(n):
    with pytest.raises(ValueError, match="sides"):
        Column("regular_polygon", 40 * cm, sides=n)


def test_polygon_edge_guard(steel):
    tri = Column("regular_polygon", 40 * cm, sides=3)
    with pytest.raises(NotImplementedError, match="extends beyond"):
        node(steel, SQ, {"-x": 0 * cm}, column=tri).check()
    with pytest.raises(NotImplementedError, match="cut the actual"):
        node(steel, SQ, column=Column("circular", 200 * cm)).check()
    with pytest.raises(NotImplementedError, match="Regular polygons"):
        node(steel, SQ, column=tri, capital=Capital(100 * cm, 100 * cm, 20 * cm)).check()


def test_no_implicit_choice(steel):
    with pytest.raises(ValueError, match="column_model"):
        node(steel, None).check()
    with pytest.raises(ValueError, match="corner_method"):
        node(steel, ARC, {"+x": 0 * cm, "+y": 0 * cm}, None).check()
    with pytest.raises(ValueError, match="circular_arc"):
        node(steel, ARC, column=Column("regular_polygon", 40 * cm, sides=8))
    with pytest.raises(ValueError, match="rectangular"):
        node(steel, SQ, column=Column("rectangular", 40 * cm, 40 * cm))
    with pytest.raises(NotImplementedError, match="Opposite"):
        node(steel, edges={"+x": 0 * mm, "-x": 0 * mm}).check()


def test_circle_clearance_real_face(steel):
    def opening(x, y=0):
        return Opening("circular", x * mm, y * mm, diameter=200 * mm)

    assert node(steel, SQ, openings=[opening(1299)]).check().shear.section.active_openings == (1,)
    assert not node(steel, SQ, openings=[opening(1300)]).check().shear.section.active_openings
    assert not node(steel, SQ, openings=[opening(930, 930)]).check().shear.section.active_openings
    with pytest.raises(ValueError, match="intersecting"):
        node(steel, SQ, openings=[opening(299)]).check()
    with pytest.raises(NotImplementedError, match="equivalent_square"):
        node(steel, ARC, openings=[opening(780)]).check()


def test_two_levels(steel):
    cap = Capital(100 * cm, 100 * cm, 20 * cm)
    r = node(steel, SQ, capital=cap).check().shear
    inner, outer = r.section_checks
    assert inner.d.magnitude == 400 and inner.section.equivalent_side is not None
    assert outer.b_0.magnitude == 4800 and outer.section.equivalent_side is None
    with pytest.raises(NotImplementedError, match="equivalent_square"):
        node(steel, ARC, capital=cap).check()


@pytest.mark.parametrize("model", [SQ, ARC])
def test_design_guard_and_envelope(steel, model):
    n = node(steel, model, force=[PunchingForces(label="A", V_z=300 * kN), PunchingForces(label="B", V_z=400 * kN)])
    assert n.check().shear.combination == "B"
    with pytest.raises(NotImplementedError, match="rectangular"):
        n.design(system="studs", diameter=10 * mm, f_yt=420 * MPa)


def test_imperial_circle_and_mixed_units(steel):
    slab = PunchingSlab(
        concrete=Concrete_ACI_318_19(name="US", f_c=4000 * psi), steel_bar=steel, h=10 * inch, c_c=1 * inch
    )
    slab.set_effective_depth(8 * inch, 8 * inch)
    n = PunchingNode(slab, Column("circular", 406.4 * mm), PunchingForces(label="US", V_z=80 * kip), column_model=ARC)
    r = n.check().shear
    assert r.b_0.to("inch").magnitude == pytest.approx(24 * math.pi)
    assert r.v_u.to("psi").magnitude == pytest.approx(80000 / (8 * 24 * math.pi))
