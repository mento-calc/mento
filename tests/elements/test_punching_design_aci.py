"""Independent regressions for two-way reinforcement, external polygon and envelopes."""

import math
import pytest

from mento import Column, Opening, PunchingSlab, PunchingNode, PunchingForces, StudRails
from mento.material import Concrete_ACI_318_19
from mento.codes.aci_318_19.equations import punching_reinforcement as eq
from mento.punching_results import PunchingCheckNotRunError
from mento.reports.punching import show_design
from mento.units import cm, mm, MPa, inch, psi, ksi, kip, kN


def us(steel, v=100, d=8, fc=4000, b=20, h=20, edges=None, forces=None, method="slab_axes_v11"):
    slab = PunchingSlab(
        concrete=Concrete_ACI_318_19(name="US", f_c=fc * psi), steel_bar=steel, h=(d + 2) * inch, c_c=inch * 1
    )
    slab.set_effective_depth(d * inch, d * inch)
    return PunchingNode(
        slab,
        Column(shape="rectangular", b=b * inch, h=h * inch),
        forces or PunchingForces(label="A", V_z=v * kip),
        edges=edges,
        corner_method=method,
    )


def design(node, **values):
    spec = dict(system="studs", diameter=0.5 * inch, f_yt=50 * ksi)
    return node.design(**(spec | values))


def d3(steel):
    forces = [
        PunchingForces(label=case, V_z=v * kip, M_x=x * kip * inch, M_y=y * kip * inch)
        for case, v, x, y in [("I", 6, 238, -338), ("II", 22, 377, 953)]
    ]
    return us(steel, d=5.625, edges={"-x": 0 * inch, "-y": 0 * inch}, forces=forces, method="principal_axes_421_20")


D3 = dict(diameter=0.375 * inch, f_yt=51 * ksi, legs_x=3, legs_y=3, first=2.25 * inch)


def test_d3_outer_all_vertices(steel):
    # ACI 421.1R-20 D.3, pp.25-26. E was omitted in the table. Reconstruct
    # independently in principal axes, using the exact side and diagonal lengths.
    r = design(d3(steel), **D3, lines=7, spacing=2.5 * inch)
    assert r.status == "rejected"
    assert r.issues == ("insufficient_strength", "outer_strength", "shaft_outside_slab")
    assert r.inner_DCR == pytest.approx(1.000078, abs=1e-6)
    assert r.outer.combination == "II"
    assert r.outer.b_0.magnitude == pytest.approx(69.05509, abs=1e-5)
    assert r.outer.section.centroid[0].magnitude == pytest.approx(17.37, abs=0.001)
    assert r.outer_checks[0].v_u.magnitude == pytest.approx(89, abs=0.02)
    assert sorted(p[2].magnitude for p in r.outer.section.vertex_stresses) == pytest.approx(
        [-45.305, 33.684, 65.607, 102.866], abs=0.001
    )
    # Independent transcription with rounded D.3 properties for point E (03C).
    manual = 22000 / 388 + 0.4 * (-407000) * (-13.36) / 116900 + 0.14 * 402000 * 4.59 / 9600
    assert abs(r.outer.v_u.magnitude - manual) < 0.7
    assert r.outer.DCR > 1 and r.outer_checks[0].DCR < 1
    assert r.outer.section.vertex[0].magnitude == pytest.approx(30.0625)


def test_search_uses_every_combination_and_records_trials(steel):
    node = d3(steel)
    r = design(node, **D3, spacing=2.375 * inch)
    # D.3 passes shear at line 9 but its end shafts straddle the flush free edges.
    assert r.status == "rejected" and r.issues == ("shaft_outside_slab",)
    assert r.layout.lines == 9
    centers = [pt for i in range(9) for pt in r.layout.centers(i)]
    assert len(centers) == 54
    assert sum(min(x, y) - r.layout.diameter / 2 < -10 * inch for x, y in centers) == 18
    assert r.trials[-2][2] > 1 and r.outer.DCR == pytest.approx(0.90269821)
    assert all(t[2] > 1 for t in r.trials[:-1])
    with pytest.raises(PunchingCheckNotRunError):
        _ = node.punching_checks
    node.check()
    old = node.punching_checks
    short = design(node, **D3, spacing=2.375 * inch, max_lines=8)
    assert short.issues == ("search_limit", "shaft_outside_slab")
    assert node.punching_checks is old
    assert design(node, **D3, spacing=2.5 * inch).layout is None


def test_governing_combination_can_change(steel):
    forces = [PunchingForces(label="M", V_z=50 * kip, M_x=1500 * kip * inch), PunchingForces(label="V", V_z=100 * kip)]
    r = design(us(steel, forces=forces), lines=12, spacing=4 * inch)
    assert r.bare.combination == "M"
    assert r.outer.combination == "V"
    assert len(r.outer_checks) == 2


@pytest.mark.parametrize("sides", [(), ("-x",), ("+y",), ("-x", "-y"), ("-x", "+y"), ("+x", "+y"), ("+x", "-y")])
def test_closed_form_polygon(steel, sides):
    edges = {k: 2 * inch for k in sides}
    r = design(us(steel, edges=edges, v=20), legs_x=3, legs_y=4, lines=4, first=3 * inch, spacing=5 * inch)
    n = len(edges)
    # r=18. Axial reach=22, tangent advances 4*tan(pi/8). A corner trims a right triangle.
    cut = 22 - 4 * (math.sqrt(2) - 1)
    diagonals = 4 // (2**n)
    lengths = (256, 152, 88)
    assert r.outer.b_0.magnitude == pytest.approx(lengths[n] - diagonals * cut * (2 - math.sqrt(2)))
    assert r.outer_area.magnitude == pytest.approx(64 ** (2 - n) * 44**n - diagonals * cut**2 / 2)
    assert r.layout.legs_per_line == 14 - sum(3 if k.endswith("x") else 4 for k in sides)
    assert len(r.outer.section.vertex_stresses) == (8, 6, 4)[n]


def test_pressure_at_each_section_and_moment_signs(steel):
    q = 1.25
    r = design(
        us(steel, edges={"-x": 0 * inch, "+y": 0 * inch}, forces=PunchingForces(label="Q", V_z=32 * kip, q_u=q * psi)),
        first=2 * inch,
        spacing=4 * inch,
        lines=3,
    )
    sec = r.outer.section
    x, y = [a.magnitude for a in sec.centroid]
    hx, hy = [a.magnitude for a in r.pressure_centroid]
    w = q * r.outer_area.magnitude
    assert sec.V_net.magnitude == pytest.approx(32000 - w)
    assert sec.M_x_G.magnitude == pytest.approx(-32000 * y - w * (hy - y))
    assert sec.M_y_G.magnitude == pytest.approx(-32000 * x - w * (hx - x))
    assert sec.M_x_G.magnitude != pytest.approx(r.bare.section.M_x_G.magnitude)


def test_stud_minimum_and_spacing_failure_even_at_low_shear(steel):
    node = us(steel, v=10)
    assert design(node).status == "not_required"
    r = design(node, diameter=0.25 * inch, spacing=5 * inch, lines=4, legs_x=3, legs_y=3)
    assert r.A_v_strength.magnitude == 0
    assert r.A_v_min.magnitude == pytest.approx(2 * math.sqrt(4000) * 112 * 5 / 50000)
    assert r.status == "rejected" and r.issues == ("stud_minimum",)
    assert r.outer.DCR < 1
    show_design(r)


@pytest.mark.parametrize("bare, governs", [(1.15, "minimum"), (1.6, "strength")])
def test_the_minimum_steel_governs_just_past_the_concrete(steel, bare, governs):
    # phi 4 sqrt(f'c) b0 d is the bare strength (lambda_s = 1 at 8 in), and studs keep phi 3 sqrt(f'c) of it.
    # So the demand is (4 bare - 3) sqrt(f'c) against a minimum of 2 sqrt(f'c), §§22.6.6.1, 22.6.7.2 and 22.6.8.3.
    root = math.sqrt(4000)
    r = design(us(steel, v=bare * 0.75 * 4 * root * 112 * 8 / 1000), diameter=0.375 * inch)
    assert r.bare.DCR == pytest.approx(bare)
    per_line = root * 112 * r.layout.spacing.to("inch").magnitude / 50000
    assert r.A_v_min.magnitude == pytest.approx(2 * per_line)
    assert r.A_v_strength.magnitude == pytest.approx((4 * bare - 3) * per_line)
    assert (r.A_v_min > r.A_v_strength) == (governs == "minimum")
    assert r.A_v_required == max(r.A_v_min, r.A_v_strength)
    assert r.status == "sized" and r.A_v_provided >= r.A_v_required


def test_metric_closed_stirrups(steel):
    slab = PunchingSlab(concrete=Concrete_ACI_318_19(name="H25", f_c=25 * MPa), steel_bar=steel, h=25 * cm, c_c=2 * cm)
    slab.set_effective_depth(200 * mm, 200 * mm)
    node = PunchingNode(
        slab, Column(shape="rectangular", b=40 * cm, h=40 * cm), PunchingForces(label="U", V_z=680 * kN)
    )
    r = design(node, system="stirrups", diameter=10 * mm, f_yt=500 * MPa)
    assert r.status == "sized" and r.layout.legs_x % 2 == 0
    assert r.layout.f_yt.magnitude == 420
    assert r.s_detail.magnitude == 100 and r.A_v_min.magnitude == 0
    assert r.A_v_required.magnitude == pytest.approx((680000 / (2400 * 200 * 0.75) - 0.17 * 5) * 2400 * 100 / 420)
    assert r.outer.v_c.magnitude == pytest.approx(0.75 * 0.17 * 5)
    assert "stirrup_depth" in design(node, system="stirrups", diameter=14 * mm).issues


def test_si_beta_size_limit_and_threshold():
    vc, out = eq.concrete_with_reinforcement(100, 6, 30, 250, 4000, 1, studs=True, is_imperial=False)
    assert vc == pytest.approx(0.17 * (1 + 2 / 6) * 8.3)
    assert out == pytest.approx(0.17 * 8.3)
    vc, out = eq.concrete_with_reinforcement(25, 1, 20, 500, 50000, 1, studs=True, is_imperial=False)
    assert vc == pytest.approx(0.083 * 2.2 * 5 * math.sqrt(2 / 3))
    assert out == pytest.approx(0.17 * 5 * math.sqrt(2 / 3))
    for v, s in ((1.875, 150), (1.875001, 100)):
        assert eq.peripheral_spacing(200, v, 25, 0.75, studs=True, is_imperial=False) == s


def test_no_false_pass_at_ceiling_or_unsupported_topology(steel):
    assert "stress_ceiling" in design(us(steel, v=500)).issues
    with pytest.raises(ValueError, match="corner_method"):
        design(us(steel, edges={"+x": 0 * inch, "+y": 0 * inch}, method=None))


def test_automatic_and_fixed_legs(steel):
    node = us(steel, v=185)
    r = design(node)
    assert r.status == "sized" and r.layout.lines > 1
    assert r.A_v_required <= r.A_v_provided and r.outer.DCR <= 1
    limited = design(node, legs_x=3, legs_y=3)
    assert limited.status == "sized" and limited.layout.spacing <= limited.s_max
    fixed = design(node, first=5 * inch, spacing=7 * inch, lines=3, legs_x=2)
    assert set(fixed.issues) >= {"first_line", "transverse_spacing", "radial_spacing"}
    assert "review_short_first_offset" in design(node, first=1 * inch, lines=5).advisories


@pytest.mark.parametrize(
    "bad",
    [
        {"system": "other"},
        {"first": 0 * inch},
        {"diameter": 1 * kip},
        {"lines": True},
        {"f_yt": float("nan") * psi},
        {"legs_x": 1},
        {"max_lines": 0},
        {"spacing": -1 * inch},
        {"bar_area": 2 * inch**2},
    ],
)
def test_invalid_inputs(steel, bad):
    with pytest.raises(ValueError):
        design(us(steel), **bad)


def test_v11_12_does_not_hide_inner_failure(steel):
    # v11 Multiple cases row 12, AL assesses the outside only.
    load = PunchingForces(label="12", V_z=777.26 * kip, M_x=607.53 * 12 * kip * inch, M_y=1089.66 * 12 * kip * inch)
    node = us(steel, d=23.5, b=24, h=24, fc=6000, forces=load)
    r = design(node, system="stirrups", f_yt=60 * ksi, first=10 * inch, spacing=5 * inch, legs_x=3, legs_y=3, lines=10)
    assert r.status == "rejected" and r.issues == ("insufficient_strength",)
    assert r.s_max.magnitude == pytest.approx(2.893061945)
    assert r.inner_DCR == pytest.approx(1.40361458)
    assert r.outer.DCR == pytest.approx(0.923128212)
    assert "review_stirrup_pairing" in r.advisories


@pytest.mark.parametrize(
    "method,inner,outer",
    [("slab_axes_v11", 0.880869107, 0.929704461), ("principal_axes_421_20", 1.430428354, 2.024838740)],
)
def test_v11_64_transfers_to_each_centroid(steel, method, inner, outer):
    # Corner 3. Inner G from the two straight legs with lengths 33 and 20.
    xg = (-13 * 20 + 3.5 * 33) / 53
    yg = (-11 * 33 - 1 * 20) / 53
    load = PunchingForces(
        label="64",
        V_z=25.96 * kip,
        M_x=(-169 * 12 + 25.96 * yg) * kip * inch,
        M_y=(-170 * 12 + 25.96 * xg) * kip * inch,
    )
    node = us(steel, d=10, b=16, h=12, fc=5801.51, edges={"+x": 12 * inch, "+y": 3 * inch}, forces=load, method=method)
    r = design(node, first=4 * inch, spacing=5 * inch, legs_x=4, legs_y=4, lines=3)
    assert r.bare.section.M_x_G.to("kip*ft").magnitude == pytest.approx(-169)
    assert r.outer.section.M_x_G.to("kip*ft").magnitude == pytest.approx(-149.947, abs=0.001)
    assert r.inner_DCR == pytest.approx(inner)
    assert r.outer.DCR == pytest.approx(outer)
    assert ("stress_ceiling" in r.issues) == (method == "principal_axes_421_20")


def test_stud_auto_caps_by_a_flush_edge(steel):
    r = design(us(steel, v=100, edges={"-x": 0 * inch}), f_yt=75 * ksi, lines=5)
    assert r.layout.f_yt.magnitude == 60000
    assert "shaft_outside_slab" in r.issues
    assert r.layout.legs_per_line == r.layout.legs_x + 2 * r.layout.legs_y


def corner(steel, gap, cover, v=230, **values):
    """40x40 column at a corner of the slab, both free edges ``gap`` mm past its faces."""
    slab = PunchingSlab(concrete=Concrete_ACI_318_19(name="H25", f_c=25 * MPa), steel_bar=steel, h=25 * cm, c_c=cover)
    slab.set_effective_depth(200 * mm, 200 * mm)
    node = PunchingNode(
        slab,
        Column(shape="rectangular", b=40 * cm, h=40 * cm),
        PunchingForces(label="U", V_z=v * kN),
        edges={"+x": gap * mm, "+y": gap * mm},
        corner_method="slab_axes_v11",
    )
    return node, design(node, **(dict(diameter=10 * mm, f_yt=420 * MPa) | values))


# A round head of 10 times the area of a 10 mm shank: 10 sqrt(10) = 31.62 mm, so 15.81 mm past the axis.
HEAD = 10.0 * math.sqrt(10)


@pytest.mark.parametrize(
    "gap,issue",
    [
        (0, "shaft_outside_slab"),
        (4.9, "shaft_outside_slab"),
        (5, "edge_cover"),
        (6, "edge_cover"),
        (20, "edge_cover"),
        (40, "edge_cover"),  # 40 - 15.81 = 24.19 mm of cover
        (41, None),  # 25.19 mm
        (60, None),
    ],
)
def test_head_by_a_free_edge(steel, gap, issue):
    # Without the size of the head and the rail the outer legs stay flush with the column.
    _, bare = corner(steel, gap, 25 * mm)
    assert bare.issues == (() if issue is None else (issue,)) and bare.layout.spans is None
    assert bare.status == ("incomplete" if issue is None else "rejected")
    assert bare.missing == ("head", "rail_width")
    # With them they move in by what is missing, and not a millimetre more.
    _, r = corner(steel, gap, 25 * mm, head=HEAD * mm, rail_width=25 * mm)
    assert (r.status, r.issues, r.missing) == ("sized", (), ())
    room = r.layout.edge_distance({"+x": gap * mm, "+y": gap * mm}).to("mm").magnitude
    assert room == pytest.approx(max(gap, HEAD / 2 + 25))
    assert (r.layout.spans is None) == (issue is None)
    assert r.layout.legs_x == bare.layout.legs_x and r.outer.DCR == pytest.approx(bare.outer.DCR)


@pytest.mark.parametrize(
    "product,clear",
    [
        (dict(head=32 * mm, rail_width=25 * mm), 41),
        (dict(head=32 * mm, rail_width=45 * mm), 47.5),
        (dict(head=32 * mm, rail_width=25 * mm, edge_cover=40 * mm), 56),
        (dict(system="stirrups"), 30),
    ],
)
def test_the_widest_part_and_the_cover_set_the_place_of_the_outer_leg(steel, product, clear):
    _, r = corner(steel, 0, 25 * mm, v=190, **product)
    assert r.status == "sized"
    for low, high in r.layout.spans:
        assert (low.to("mm").magnitude, high.to("mm").magnitude) == pytest.approx((-200, 200 - clear))
    assert corner(steel, clear, 25 * mm, **product)[1].layout.spans is None
    assert corner(steel, 45, 25 * mm, head=32 * mm)[1].missing == ("rail_width",)
    assert corner(steel, 45, 25 * mm, rail_width=25 * mm)[1].missing == ("head",)


@pytest.mark.parametrize("sides", [("+x",), ("-x",), ("-y",), ("-x", "+y"), ("-x", "-y"), ("+x", "-y")])
@pytest.mark.parametrize("gap", [0, 12])
def test_the_moved_legs_are_where_the_placement_puts_them(steel, sides, gap):
    """Same legs as ``reinforcement_layout()``, whose section past them has the same outline."""

    def make(cover, **extra):
        slab = PunchingSlab(
            concrete=Concrete_ACI_318_19(name="H25", f_c=25 * MPa), steel_bar=steel, h=25 * cm, c_c=cover * mm
        )
        slab.set_effective_depth(200 * mm, 200 * mm)
        return PunchingNode(
            slab,
            Column(shape="rectangular", b=40 * cm, h=50 * cm),
            PunchingForces(label="U", V_z=250 * kN),
            edges={side: gap * mm for side in sides},
            corner_method="slab_axes_v11",
            **extra,
        )

    r = design(make(25), diameter=10 * mm, f_yt=420 * MPa, head=32 * mm, rail_width=25 * mm, lines=5)
    p = r.layout
    # The placement keeps the cover from the shank: 25 mm from a head of 32 are 36 from a shank of 10.
    rails = StudRails(d_b=10 * mm, s_0=p.first, s=p.spacing, n=5, rails_x=p.legs_x, rails_y=p.legs_y)
    placed = make(36, reinforcement=rails)
    ours = sorted(
        (round(x.to("mm").magnitude, 6), round(y.to("mm").magnitude, 6)) for k in range(5) for x, y in p.centers(k)
    )
    theirs = sorted((round(x, 6), round(y, 6)) for row in placed.reinforcement_layout().rows for x, y in row)
    assert len(ours) == len(theirs)
    assert [q for leg in ours for q in leg] == pytest.approx([q for leg in theirs for q in leg], abs=1e-5)


def test_heads_that_touch_are_refused(steel):
    product = dict(head=60 * mm, rail_width=25 * mm, lines=4, legs_x=2)
    assert "shaft_interference" not in corner(steel, 60, 25 * mm, **product, legs_y=7)[1].issues  # 66.7 mm apart
    assert "shaft_interference" in corner(steel, 0, 25 * mm, **product, legs_y=7)[1].issues  # 57.5 mm


def test_the_layout_found_is_the_same_when_entered_as_fixed(steel):
    product = dict(head=32 * mm, rail_width=25 * mm)
    node, found = corner(steel, 0, 25 * mm, **product)
    p = found.layout
    fixed = design(
        node,
        **product,
        diameter=10 * mm,
        f_yt=420 * MPa,
        legs_x=p.legs_x,
        legs_y=p.legs_y,
        first=p.first,
        spacing=p.spacing,
        lines=p.lines,
    )
    assert fixed.status == found.status == "sized"
    assert fixed.layout == p and fixed.outer.DCR == pytest.approx(found.outer.DCR)


def test_no_product_data_is_asked_for_away_from_the_edges(steel):
    r = design(us(steel, v=185))
    assert r.status == "sized" and r.missing == ()


def test_a_product_that_is_not_a_shear_stud_is_refused(steel):
    # 28.02 mm is the side of a square of 10 times the area; no smaller head has it.
    corner(steel, 50, 25 * mm, head=28.1 * mm)
    for bad in (dict(head=28 * mm), dict(rail_width=9 * mm), dict(edge_cover=0 * mm), dict(head=1 * kN)):
        with pytest.raises(ValueError):
            corner(steel, 50, 25 * mm, **bad)
    with pytest.raises(ValueError, match="headed studs"):
        corner(steel, 50, 25 * mm, system="stirrups", head=32 * mm)


def test_missing_product_data_shows_in_the_plot_and_the_note(steel, tmp_path):
    from docx import Document

    spec = dict(system="studs", diameter=10 * mm, f_yt=420 * MPa)
    node, r = corner(steel, 60, 25 * mm)
    assert r.status == "incomplete"
    show_design(r)
    text = " ".join(t.get_text() for t in node.plot_results(design_options=spec).texts)
    assert "INCOMPLETO" in text and "head" in text and "rail_width" in text
    doc = Document(node.punching_results_detailed_doc(tmp_path / "edge.docx", design_options=spec))
    assert any("Datos por declarar" in p.text for p in doc.paragraphs)


def test_the_note_says_where_the_moved_legs_are(steel, tmp_path):
    from docx import Document

    spec = dict(system="studs", diameter=10 * mm, f_yt=420 * MPa, head=32 * mm, rail_width=25 * mm)
    node, r = corner(steel, 0, 25 * mm)
    show_design(design(node, **spec))
    doc = Document(node.punching_results_detailed_doc(tmp_path / "moved.docx", design_options=spec))
    assert any(
        "se corren hacia adentro" in p.text and "de −200,0 a 159,0 mm a lo largo de y" in p.text for p in doc.paragraphs
    )


def test_scheduled_pitch_rechecks_both_perimeters(steel):
    from mento.reports.punching_doc import _dimension

    n = us(steel, v=261)
    opts = dict(diameter=0.375 * inch, legs_x=3, legs_y=3)
    result = design(n, **opts)
    assert result.status == "sized"
    pitch = _dimension(result.layout.spacing, "inch")
    assert pitch == "2,97"
    fixed = design(n, **opts, lines=result.layout.lines, spacing=float(pitch.replace(",", ".")) * inch)
    assert fixed.status == "sized"
    assert fixed.inner_DCR == pytest.approx(result.inner_DCR)
    assert fixed.outer.DCR == pytest.approx(result.outer.DCR)
    assert _dimension(2.375 * inch, "inch") == "2,375"


def test_rejected_plot_identifies_failure_even_when_outer_passes(steel):
    n = us(steel, v=185)
    opts = dict(system="studs", diameter=0.5 * inch, f_yt=50 * ksi, first=5 * inch, spacing=7 * inch, lines=6, legs_x=2)
    result = n.design(**opts)
    assert result.outer.DCR < 1 and result.status == "rejected"
    fig = n.plot_results(design_options=opts)
    text = " ".join(t.get_text() for t in fig.texts)
    assert "RECHAZADO" in text and "Exterior" in text
    assert "Primera línea" in text and "Paso radial" in text and "Separación transversal" in text


# --- Free edges and openings away from the column ----------------------------

BY_EDGE = dict(diameter=0.375 * inch, head=1.25 * inch, rail_width=1 * inch)


def test_a_far_edge_or_opening_changes_nothing(steel):
    alone = design(us(steel, v=261), **BY_EDGE)
    assert alone.status == "sized"
    far = us(steel, v=261)
    far.openings = [Opening("rectangular", x=200 * inch, y=0 * inch, b=12 * inch, h=12 * inch)]
    cases = [far] + [us(steel, v=261, edges=dict.fromkeys(e, 240 * inch)) for e in (["+x"], ["+x", "-x"], ["-x", "+y"])]
    for node in cases:
        found = design(node, **BY_EDGE)
        assert found.status == "sized" and found.layout.cut_short == ()
        assert found.layout.lines == alone.layout.lines
        assert found.outer.DCR == pytest.approx(alone.outer.DCR)
    # So far away the size of the head cannot matter.
    assert design(us(steel, v=261, edges={"+x": 120 * inch}), diameter=0.375 * inch).missing == ()


def test_the_outer_section_runs_to_an_edge_past_the_inner_one(steel):
    fixed = dict(first=4 * inch, spacing=5 * inch, lines=4, legs_x=3, legs_y=3)
    # r = 19, so the closed section is 23 from the faces and its corners lose 19 + 4 (2 - sqrt 2).
    corner = 23 - 4 * (math.sqrt(2) - 1)
    lost = corner * (2 - math.sqrt(2))
    closed = design(us(steel, v=261), **BY_EDGE, **fixed)
    assert closed.outer.b_0.magnitude == pytest.approx(4 * 66 - 4 * lost)
    result = design(us(steel, v=261, edges={"+x": 20 * inch}), **BY_EDGE, **fixed)
    assert result.bare.section.edges == () and result.outer.section.edges == ("+x",)
    assert result.outer.b_0.magnitude == pytest.approx(66 + 2 * (20 + 23 + 20) - 2 * lost)
    # 20 less 1 of cover and half a head leaves room at 4, 9 and 14, not at 19.
    assert result.layout.cut_short == (("+x", 3),)
    assert sum(x.magnitude > 10.01 and abs(y.magnitude) <= 10 for x, y in result.layout.centers(2)) == 3
    assert not any(x.magnitude > 10.01 and abs(y.magnitude) <= 10 for x, y in result.layout.centers(3))
    assert not {"edge_cover", "edge_lines"} & set(result.issues)


def test_too_few_lines_towards_an_edge(steel):
    # A narrow column: the closed inner section is the shortest although only one line fits.
    node = us(steel, v=150, h=2, edges={"+x": 9.3 * inch})
    result = design(node, **BY_EDGE, first=4 * inch, spacing=4 * inch, lines=3, legs_x=2, legs_y=3)
    assert result.bare.section.edges == ()
    assert result.layout.cut_short == (("+x", 1),) and "edge_lines" in result.issues


def test_an_opening_that_counts_is_refused(steel):
    # 4h is 40 in. The second one is past it but inside a long arrangement.
    for x, lines in ((45, None), (56, 12)):
        node = us(steel, v=261)
        node.openings = [Opening("rectangular", x=x * inch, y=0 * inch, b=10 * inch, h=10 * inch)]
        with pytest.raises(NotImplementedError, match="22.6.4.3"):
            design(node, **BY_EDGE, first=4 * inch, spacing=5 * inch, lines=lines)


def test_the_reports_say_where_lines_stop(steel, tmp_path, monkeypatch):
    from docx import Document

    node = us(steel, v=261, edges={"+x": 20 * inch})
    options = dict(system="studs", f_yt=50 * ksi, first=4 * inch, spacing=5 * inch, lines=4, **BY_EDGE)
    shown = []
    monkeypatch.setattr("mento.reports.punching._show", shown.append)
    show_design(node.design(**options))
    assert "at +x only 3 of the 4 lines" in shown[0]
    doc = Document(node.punching_results_detailed_doc(tmp_path / "far.docx", design_options=options))
    assert any("+x entran 3 de las 4 líneas" in p.text for p in doc.paragraphs)
