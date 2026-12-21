"""The node builds its critical perimeter with the parameters a design code passes.

The node converts its column and its declared free edges; the code chooses the
distance, the corner style and which edges the legs run to, and composes its
own quantities (``b_o``, ``J_c``, ``u_1``) from the result. Here that
composition is written out in the tests, as a checker would do it.

Oracles, printed page = PDF page unless said otherwise:

- StructurePoint, "The Role of GammaF in Two-way Slab Punching Shear
  Calculations in ACI 318" (ACI 318-14): 16 × 16 in columns, d = 5.75 in
  (p. 3), interior column pp. 7-8, exterior column pp. 9-10.
- Bhatt, MacGinley & Choo, *Reinforced Concrete Design to Eurocodes*, 4th ed.
  (2014), §5.1.14.4-5, printed pp. 126-128 (PDF pp. 148-150): 300 × 500 mm
  column 275 mm from the free edges, d = 200 mm, basic control perimeter at 2d.
"""

import math

import pytest

from mento.column import Column
from mento.material import Concrete_ACI_318_19
from mento.punching import PunchingForces, Opening, PunchingNode, PunchingSlab
from mento.punching_perimeter import CriticalPerimeter
from mento.units import MPa, cm, ft, inch, kN, kip, mm, psi

#: StructurePoint's effective depth, in inches (p. 3).
SP_D = 5.75


@pytest.fixture
def slab(steel) -> PunchingSlab:
    """StructurePoint's 7 in slab. The perimeter does not read the slab; the node needs one."""
    return PunchingSlab(
        concrete=Concrete_ACI_318_19(name="C4", f_c=4000 * psi), steel_bar=steel, h=7 * inch, c_c=1 * inch
    )


@pytest.fixture
def sp_column() -> Column:
    return Column(shape="rectangular", b=16 * inch, h=16 * inch)


@pytest.fixture
def bhatt_column() -> Column:
    return Column(shape="rectangular", b=300 * mm, h=500 * mm)


def _j_c_about_x(perimeter: CriticalPerimeter, d: float) -> float:
    """``J_c`` for a moment about x, in in⁴: ``d·I_x + (d³/12)·Q_yy``.

    ACI's sum of ``b·d·(y − y_G)²`` over every side plus ``b·d³/12`` over the
    sides that run along y (CRSI 2020 Table 5.11). The composition belongs to
    the design code, so it lives in the test, not on the node.
    """
    return d * perimeter.I_x.to("inch**3").magnitude + d**3 / 12 * perimeter.Q_yy.to("inch").magnitude


# ---------------------------------------------------------------------------
# Interior node
# ---------------------------------------------------------------------------


class TestInteriorNode:
    def test_structurepoint_interior_column(self, slab, sp_column):
        """pp. 3, 7-8: b₀ = 87.0 in, c_AB = 21.75/2 = 10.88 in, J_c = 40 131 in⁴."""
        node = PunchingNode(slab, sp_column, PunchingForces(label="interior", V_z=75.91 * kip, M_x=11.52 * kip * ft))
        p = node.critical_perimeter(SP_D / 2 * inch)

        assert p.length.to("inch").magnitude == pytest.approx(87.0, rel=1e-12)
        assert (p.x_G.to("inch").magnitude, p.y_G.to("inch").magnitude) == pytest.approx((0, 0), abs=1e-12)
        # c_AB, from the side AB to the centroid, printed as 21.75/2 = 10.88
        assert (16 / 2 + SP_D / 2) - p.y_G.to("inch").magnitude == pytest.approx(21.75 / 2, rel=1e-12)
        assert _j_c_about_x(p, SP_D) == pytest.approx(40131, abs=0.5)  # computed 40 130.73

    def test_the_perimeter_is_closed_straight_and_on_the_slab(self, slab, sp_column):
        node = PunchingNode(slab, sp_column, PunchingForces(label="interior", V_z=75.91 * kip))
        p = node.critical_perimeter(SP_D / 2 * inch)
        assert (p.edges_reached, p.fits, p.pieces, len(p.vertices)) == ((), True, 1, 4)
        assert p.width_x.to("inch").magnitude == pytest.approx(21.75)
        assert p.width_y.to("inch").magnitude == pytest.approx(21.75)

    def test_round_corners_are_the_codes_choice(self, slab, sp_column):
        """Straight by default; ``"round"`` puts ``chords`` chords on each quarter circle."""
        node = PunchingNode(slab, sp_column, PunchingForces(label="interior", V_z=75.91 * kip))
        p = node.critical_perimeter(SP_D / 2 * inch, corners="round", chords=8)
        chord = 2 * (SP_D / 2) * math.sin(math.pi / 32)  # a chord spans a quarter turn over 8: π/16
        assert p.length.to("inch").magnitude == pytest.approx(4 * 16 + 4 * 8 * chord, rel=1e-12)
        assert len(p.vertices) == 4 * 9


# ---------------------------------------------------------------------------
# Edge node
# ---------------------------------------------------------------------------


class TestEdgeNode:
    @pytest.fixture
    def node(self, slab, sp_column) -> PunchingNode:
        """StructurePoint's exterior column, flush with the edge on −y, the slab on +y.

        The joint moment is a restraint moment: the column pushes the interior
        (+y) side up, a positive M_x (p. 4: V_u = 36.03 kip, M_sc = 69.32 kip·ft).
        """
        actions = PunchingForces(label="exterior", V_z=36.03 * kip, M_x=69.32 * kip * ft)
        return PunchingNode(slab, sp_column, actions, edges={"-y": 0 * inch})

    def test_structurepoint_exterior_column(self, node):
        """pp. 3, 9-10: b₁ = 16 + 5.75/2 = 18.88, b₂ = 21.75, b₀ = 59.5 in, c_AB = 5.99 in, J_c = 14 110 in⁴."""
        p = node.critical_perimeter(SP_D / 2 * inch, edges=("-y",))

        assert p.width_y.to("inch").magnitude == pytest.approx(16 + SP_D / 2, rel=1e-12)  # b₁
        assert p.width_x.to("inch").magnitude == pytest.approx(16 + SP_D, rel=1e-12)  # b₂
        assert p.length.to("inch").magnitude == pytest.approx(59.5, rel=1e-12)
        c_AB = (16 / 2 + SP_D / 2) - p.y_G.to("inch").magnitude
        assert c_AB == pytest.approx(5.99, abs=0.005)  # computed 5.9877
        # computed 14 109.47. The formula line on p. 9 shows the rounded 18.88
        # and 5.99, which would give 14 119; the printed 14 110 is the unrounded
        # result to the nearest ten, so the test holds it to 1e-4
        assert _j_c_about_x(p, SP_D) == pytest.approx(14110, rel=1e-4)

    def test_the_moment_moves_to_the_centroid_of_that_perimeter(self, node):
        """p. 9: M_u = 69.32 − 36.03 × (8 + 5.75/2 − 5.99)/12 = 54.65 kip·ft.

        The node's perimeter gives G, and the node's actions move to it:
        the two halves of D-05 used together, as a checker will.
        """
        p = node.critical_perimeter(SP_D / 2 * inch, edges=("-y",))
        at_g = node.forces[0].about(p.x_G, p.y_G)
        assert at_g.M_x.to("kip*ft").magnitude == pytest.approx(54.65, abs=0.005)  # computed 54.6456
        assert at_g.M_y.to("kip*ft").magnitude == pytest.approx(0, abs=1e-12)

    def test_with_no_edges_selected_it_is_the_ring_and_does_not_fit(self, node):
        """``edges=()`` reaches none of the declared edges; the declared one still decides ``fits``."""
        ring = node.critical_perimeter(SP_D / 2 * inch, edges=())
        assert (ring.edges_reached, ring.fits) == ((), False)
        assert ring.length.to("inch").magnitude == pytest.approx(87.0)
        legs = node.critical_perimeter(SP_D / 2 * inch, edges=("-y",))
        assert (legs.edges_reached, legs.fits, legs.pieces) == (("-y",), True, 1)

    def test_bhatt_edge_column_eurocode_shape(self, slab, bhatt_column):
        """Printed p. 127 (PDF 149): u₁ = c₂ + π·2d + 2·(500 + 275) = 3107 mm.

        The 300 mm side is parallel to the edge on −y, which lies 275 mm off the
        face, closer than 2d = 400 mm, so the legs run to it (Fig. 5.30). With
        128 chords per quarter the inscribed arcs sit 0.008 mm under π·2d; the
        default 32 sit 0.13 mm under, which is why the test asks for more.
        """
        node = PunchingNode(slab, bhatt_column, PunchingForces(label="Bhatt", V_z=450 * kN), edges={"-y": 275 * mm})
        p = node.critical_perimeter(400 * mm, corners="round", chords=128, edges=("-y",))
        assert p.length.to("mm").magnitude == pytest.approx(3107, abs=0.5)  # computed 3106.63
        assert p.length.to("mm").magnitude == pytest.approx(300 + math.pi * 400 + 2 * 775, rel=1e-5)
        assert p.fits


# ---------------------------------------------------------------------------
# Corner node
# ---------------------------------------------------------------------------


class TestCornerNode:
    @pytest.fixture
    def node(self, slab, bhatt_column) -> PunchingNode:
        """Bhatt's corner column, 275 mm from free edges on −x and −y (Fig. 5.31)."""
        edges = {"-x": 275 * mm, "-y": 275 * mm}
        return PunchingNode(slab, bhatt_column, PunchingForces(label="Bhatt", V_z=180 * kN), edges=edges)

    def test_bhatt_corner_column(self, node):
        """Printed p. 128 (PDF 150): u₁ = 300 + 275 + 500 + 275 + π·200 = 1978 mm."""
        p = node.critical_perimeter(400 * mm, corners="round", chords=128, edges=("-x", "-y"))
        assert p.length.to("mm").magnitude == pytest.approx(1978, abs=0.5)  # computed 1978.31
        assert p.length.to("mm").magnitude == pytest.approx(300 + 275 + 500 + 275 + math.pi * 200, rel=1e-5)
        assert (p.edges_reached, p.fits, p.pieces) == (("-x", "-y"), True, 1)

    def test_legs_to_one_edge_cross_the_other(self, node):
        """Reaching only −x, the part beyond the −y face lies 400 mm out and the edge 275 mm."""
        p = node.critical_perimeter(400 * mm, corners="round", edges=("-x",))
        assert (p.edges_reached, p.fits) == (("-x",), False)

    def test_the_same_node_in_any_unit(self, slab):
        """Column in cm, edges in mm, offset in inches: the perimeter comes back in the column's unit."""
        in_mm = PunchingNode(
            slab,
            Column(shape="rectangular", b=300 * mm, h=500 * mm),
            PunchingForces(label="mm", V_z=180 * kN),
            edges={"-x": 275 * mm, "-y": 275 * mm},
        ).critical_perimeter(400 * mm, corners="round", edges=("-x", "-y"))
        mixed = PunchingNode(
            slab,
            Column(shape="rectangular", b=30 * cm, h=50 * cm),
            PunchingForces(label="mixed", V_z=180 * kN),
            edges={"-x": 275 * mm, "-y": 27.5 * cm},
        ).critical_perimeter(400 / 25.4 * inch, corners="round", edges=("-x", "-y"))

        assert mixed.unit == "centimeter"
        assert mixed.length.units == cm
        for name in ("length", "x_G", "y_G", "width_x", "width_y"):
            assert getattr(mixed, name).to("mm").magnitude == pytest.approx(
                getattr(in_mm, name).to("mm").magnitude, rel=1e-12
            ), name
        assert mixed.I_x.to("mm**3").magnitude == pytest.approx(in_mm.I_x.to("mm**3").magnitude, rel=1e-12)


# ---------------------------------------------------------------------------
# The choices of free edges
# ---------------------------------------------------------------------------


class TestFreeEdgeSubsets:
    def test_an_interior_node_has_only_the_ring(self, slab, sp_column):
        node = PunchingNode(slab, sp_column, PunchingForces(label="i", V_z=500 * kN))
        assert node.free_edge_subsets() == ((),)

    def test_an_edge_node_has_the_ring_and_the_legs(self, slab, sp_column):
        node = PunchingNode(slab, sp_column, PunchingForces(label="e", V_z=500 * kN), edges={"-y": 0 * inch})
        assert node.free_edge_subsets() == ((), ("-y",))

    def test_a_corner_node_in_side_order_whatever_the_declaration_order(self, slab, sp_column):
        node = PunchingNode(
            slab, sp_column, PunchingForces(label="c", V_z=500 * kN), edges={"+y": 5 * cm, "-x": 0 * cm}
        )
        assert node.free_edge_subsets() == ((), ("-x",), ("+y",), ("-x", "+y"))

    def test_every_choice_builds_except_all_four_sides(self, slab, sp_column):
        edges = {side: 5 * cm for side in ("+x", "-x", "+y", "-y")}
        node = PunchingNode(slab, sp_column, PunchingForces(label="island", V_z=500 * kN), edges=edges)
        subsets = node.free_edge_subsets()
        assert len(subsets) == len(set(subsets)) == 16
        assert subsets[-1] == ("+x", "-x", "+y", "-y")
        for subset in subsets[:-1]:
            assert node.critical_perimeter(10 * cm, edges=subset).edges_reached == subset
        with pytest.raises(ValueError, match="all four sides"):
            node.critical_perimeter(10 * cm, edges=subsets[-1])

    def test_at_bhatts_corner_only_the_legs_to_both_edges_fit(self, slab, bhatt_column):
        """The node reports whether each choice lies on the slab; which one governs is the code's (D-30)."""
        edges = {"-x": 275 * mm, "-y": 275 * mm}
        node = PunchingNode(slab, bhatt_column, PunchingForces(label="Bhatt", V_z=180 * kN), edges=edges)
        fits = {s: node.critical_perimeter(400 * mm, corners="round", edges=s).fits for s in node.free_edge_subsets()}
        assert fits == {(): False, ("-x",): False, ("-y",): False, ("-x", "-y"): True}


# ---------------------------------------------------------------------------
# What the node refuses
# ---------------------------------------------------------------------------


class TestRefusals:
    def test_a_circular_column_is_refused_by_name(self, slab):
        node = PunchingNode(slab, Column(shape="circular", b=40 * cm), PunchingForces(label="c", V_z=500 * kN))
        with pytest.raises(NotImplementedError, match="rectangular column only; this node's column is circular"):
            node.critical_perimeter(10 * cm)

    def test_a_node_with_openings_is_refused(self, slab, sp_column):
        opening = Opening(shape="rectangular", x=60 * cm, y=0 * cm, b=20 * cm, h=20 * cm)
        node = PunchingNode(slab, sp_column, PunchingForces(label="o", V_z=500 * kN), openings=[opening])
        with pytest.raises(NotImplementedError, match="no critical perimeter deducts them yet"):
            node.critical_perimeter(10 * cm)

    def test_a_node_with_free_edges_is_asked_which_ones_the_legs_reach(self, slab, sp_column):
        """The ring is 87.0 in against the 59.5 in of the real perimeter: 46 % too much b_o.

        So the short call is refused on a node that declares an edge, and
        ``edges=()`` is how the ring is asked for on purpose.
        """
        node = PunchingNode(slab, sp_column, PunchingForces(label="e", V_z=500 * kN), edges={"-y": 0 * inch})
        with pytest.raises(ValueError, match=r"declares the free edges \('-y',\)"):
            node.critical_perimeter(SP_D / 2 * inch)
        assert node.critical_perimeter(SP_D / 2 * inch, edges=()).length.to("inch").magnitude == pytest.approx(87.0)

    def test_a_node_with_no_free_edge_needs_no_edges(self, slab, sp_column):
        node = PunchingNode(slab, sp_column, PunchingForces(label="i", V_z=500 * kN))
        assert node.critical_perimeter(SP_D / 2 * inch).edges_reached == ()

    def test_edges_is_a_sequence_of_sides_not_one_string(self, slab, sp_column):
        node = PunchingNode(slab, sp_column, PunchingForces(label="e", V_z=500 * kN), edges={"+x": 0 * cm})
        with pytest.raises(TypeError, match="sequence of sides"):
            node.critical_perimeter(10 * cm, edges="+x")

    def test_an_edge_not_declared_on_the_node_is_refused(self, slab, sp_column):
        node = PunchingNode(slab, sp_column, PunchingForces(label="e", V_z=500 * kN), edges={"+x": 0 * cm})
        with pytest.raises(ValueError, match=r"declared on the node, \('\+x',\); '\+y' is not one of them"):
            node.critical_perimeter(10 * cm, edges=("+y",))

    def test_all_four_sides_leave_no_perimeter(self, slab, sp_column):
        edges = {side: 5 * cm for side in ("+x", "-x", "+y", "-y")}
        node = PunchingNode(slab, sp_column, PunchingForces(label="e", V_z=500 * kN), edges=edges)
        with pytest.raises(ValueError, match="all four sides"):
            node.critical_perimeter(10 * cm, edges=("+x", "-x", "+y", "-y"))

    def test_the_offset_must_be_a_length(self, slab, sp_column):
        node = PunchingNode(slab, sp_column, PunchingForces(label="e", V_z=500 * kN))
        with pytest.raises(TypeError, match="offset must be a length with units"):
            node.critical_perimeter(10)
        with pytest.raises(ValueError, match="offset must be a length"):
            node.critical_perimeter(10 * MPa)

    def test_an_unknown_corner_style_is_refused(self, slab, sp_column):
        node = PunchingNode(slab, sp_column, PunchingForces(label="e", V_z=500 * kN))
        with pytest.raises(ValueError, match="'straight' or 'round'"):
            node.critical_perimeter(10 * cm, corners="chamfered")


@pytest.mark.parametrize("count,expected", [(0, 1), (1, 1), (2, 1), (3, 1), (4, 0)])
def test_codex_fitting_flush(slab, sp_column, count, expected):
    sides = ("+x", "-x", "+y", "-y")[:count]
    node = PunchingNode(slab, sp_column, PunchingForces(label="U", V_z=1 * kip), edges={s: 0 * mm for s in sides})
    valid = node.fitting_perimeters(3 * inch)
    assert len(valid) == expected
    if valid:
        assert valid[0].edges_reached == sides
        assert valid[0].pieces == (2 if count == 2 else 1)


def test_codex_fitting_keeps_more_than_one(slab, sp_column):
    node = PunchingNode(slab, sp_column, PunchingForces(label="U", V_z=1 * kip), edges={"+x": 4 * inch, "+y": 0 * mm})
    valid = node.fitting_perimeters(3 * inch)
    assert [p.edges_reached for p in valid] == [("+y",), ("+x", "+y")]
