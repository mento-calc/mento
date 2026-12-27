from dataclasses import replace
import inspect
import math
from unittest.mock import patch

import matplotlib.pyplot as plt
import pytest

from typing import Generator

from mento.codes.aci_318_19.equations import punching as aci_punching_eq
from mento.codes.en_1992_2004.equations import punching as en_punching_eq
from mento.codes.registry import design_code
from mento.column import Column
from mento.punching import Capital, Opening, PunchingForces, PunchingNode, PunchingSlab
from mento.punching_results import PunchingCheck, PunchingCheckNotRunError, envelope_punching
from mento.forces import Forces
from mento.material import Concrete_ACI_318_19, Concrete_CIRSOC_201_25, Concrete_EN_1992_2004
from mento.units import cm, deg, mm, kN, kNm, MPa, inch, psi


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def reset_punching_node_id() -> Generator[None, None, None]:
    original = PunchingNode._last_id
    PunchingNode._last_id = 0
    yield
    PunchingNode._last_id = original


@pytest.fixture
def conc_aci() -> Concrete_ACI_318_19:
    return Concrete_ACI_318_19(name="C25", f_c=25 * MPa)


@pytest.fixture
def conc_en() -> Concrete_EN_1992_2004:
    return Concrete_EN_1992_2004(name="C25/30", f_c=25 * MPa)


@pytest.fixture
def slab(conc_aci, steel) -> PunchingSlab:
    """A 25 cm slab with Ø12/15 base mat plus Ø16/15 extra bars over the column in x."""
    slab = PunchingSlab(concrete=conc_aci, steel_bar=steel, h=25 * cm, c_c=25 * mm)
    slab.set_rebar_x(d_b1=12 * mm, s_b1=15 * cm, d_b3=16 * mm, s_b3=15 * cm)
    slab.set_rebar_y(d_b1=12 * mm, s_b1=15 * cm)
    return slab


@pytest.fixture
def bare_slab(conc_aci, steel) -> PunchingSlab:
    """The same slab with no reinforcement declared — depths from the estimate."""
    return PunchingSlab(concrete=conc_aci, steel_bar=steel, h=25 * cm, c_c=25 * mm)


@pytest.fixture
def col_interior() -> Column:
    """A 40 × 40 cm column; with no edges declared on the node, an interior one."""
    return Column(shape="rectangular", b=40 * cm, h=40 * cm)


@pytest.fixture
def col_35() -> Column:
    return Column(shape="rectangular", b=35 * cm, h=35 * cm)


#: The free edges of main's former fixtures, now declared on the node as the
#: distance from the column face. col_edge had edge_distance_x = 20 cm from the
#: centroid of a 40 cm column: flush with its +x face.
EDGE = {"+x": 0 * cm}
#: col_corner had 18 cm from the centroid of a 35 cm column in x and in y.
CORNER = {"+x": 0.5 * cm, "+y": 0.5 * cm}


@pytest.fixture
def f1() -> PunchingForces:
    return PunchingForces(label="ELU 1", V_z=500 * kN)


# ---------------------------------------------------------------------------
# Column
# ---------------------------------------------------------------------------


class TestColumn:
    def test_rectangular(self):
        col = Column(shape="rectangular", b=40 * cm, h=40 * cm)
        assert col.shape == "rectangular"
        assert col.b.to("cm").magnitude == pytest.approx(40)
        assert col.h.to("cm").magnitude == pytest.approx(40)

    def test_circular(self):
        col = Column(shape="circular", b=50 * cm)
        assert col.shape == "circular"
        assert col.b.to("cm").magnitude == pytest.approx(50)

    @pytest.mark.parametrize(
        "removed", [{"position": "edge"}, {"edge_distance_x": 20 * cm}, {"edge_distance_y": 20 * cm}]
    )
    def test_position_and_edge_distances_are_no_longer_column_fields(self, removed):
        """The free edges belong to the node now, and the position follows from them."""
        with pytest.raises(TypeError):
            Column(shape="rectangular", b=40 * cm, h=40 * cm, **removed)

    def test_the_old_positional_call_is_refused_by_name(self):
        """Column("rectangular", "edge", ...) would read "edge" as b; it says why instead."""
        with pytest.raises(TypeError, match="b must be a length Quantity.*edges"):
            Column("rectangular", "edge", 40 * cm)  # type: ignore[arg-type]

    def test_dimensions_must_be_lengths(self):
        with pytest.raises(TypeError, match="h must be a length Quantity"):
            Column(shape="rectangular", b=40 * cm, h=40)

    def test_invalid_shape(self):
        with pytest.raises(ValueError, match="shape must be"):
            Column(shape="triangular", b=40 * cm, h=40 * cm)  # type: ignore[arg-type]

    def test_repr_rectangular(self, col_interior):
        assert repr(col_interior) == "Column(Rectangular, b=40.0 cm, h=40.0 cm)"

    def test_repr_circular(self):
        assert repr(Column(shape="circular", b=50 * cm)) == "Column(Circular, d=50.0 cm)"

    @pytest.mark.parametrize("shape,side", [("rectangular", "b"), ("rectangular", "h"), ("circular", "b")])
    @pytest.mark.parametrize("value", [0, -1, math.nan, math.inf, -math.inf])
    def test_required_dimensions_are_positive_and_finite(self, shape, side, value):
        dims = {"b": 40 * cm, "h": 50 * cm}
        dims[side] = value * inch
        with pytest.raises(ValueError, match=f"Column {side}"):
            Column(shape=shape, **dims)

    def test_missing_rectangular_height(self):
        with pytest.raises(ValueError, match="Column h"):
            Column(shape="rectangular", b=40 * cm)


# ---------------------------------------------------------------------------
# PunchingSlab
# ---------------------------------------------------------------------------


class TestPunchingSlab:
    # --- Effective depths derived from the declared bars -------------------

    def test_d_avg_estimate_without_rebar(self, bare_slab):
        # Two mats of the Ø16 estimate: d_avg = h - c_c - 16 mm = 209 mm
        assert bare_slab.d_avg.to("mm").magnitude == pytest.approx(209.0)

    def test_depths_without_rebar_straddle_the_estimate(self, bare_slab):
        # x outside y: 250 - 25 - 8 and 250 - 25 - 16 - 8
        assert bare_slab.d_x.to("mm").magnitude == pytest.approx(217.0)
        assert bare_slab.d_y.to("mm").magnitude == pytest.approx(201.0)

    def test_depths_from_declared_bars(self, slab):
        # Ø16 governs in x, Ø12 in y; x is the outer mat.
        assert slab.d_x.to("mm").magnitude == pytest.approx(217.0)  # 250 - 25 - 8
        assert slab.d_y.to("mm").magnitude == pytest.approx(203.0)  # 250 - 25 - 16 - 6
        assert slab.d_avg.to("mm").magnitude == pytest.approx(210.0)

    def test_outer_direction_swaps_the_layers(self, conc_aci, steel):
        slab = PunchingSlab(concrete=conc_aci, steel_bar=steel, h=25 * cm, c_c=25 * mm, outer_direction="y")
        slab.set_rebar_x(d_b1=16 * mm, s_b1=15 * cm)
        slab.set_rebar_y(d_b1=12 * mm, s_b1=15 * cm)
        assert slab.d_y.to("mm").magnitude == pytest.approx(219.0)  # 250 - 25 - 6
        assert slab.d_x.to("mm").magnitude == pytest.approx(205.0)  # 250 - 25 - 12 - 8

    def test_largest_bar_governs_the_depth_of_a_mat(self, conc_aci, steel):
        slab = PunchingSlab(concrete=conc_aci, steel_bar=steel, h=25 * cm, c_c=25 * mm)
        slab.set_rebar_x(d_b1=10 * mm, s_b1=20 * cm, d_b3=20 * mm, s_b3=20 * cm)
        assert slab.d_x.to("mm").magnitude == pytest.approx(215.0)  # 250 - 25 - 10

    def test_invalid_outer_direction(self, conc_aci, steel):
        with pytest.raises(ValueError, match="outer_direction must be 'x' or 'y'"):
            PunchingSlab(concrete=conc_aci, steel_bar=steel, h=25 * cm, c_c=25 * mm, outer_direction="z")  # type: ignore[arg-type]

    # --- Reinforcement ratios derived from the same bars -------------------

    def test_A_s_sums_base_mat_and_extra_bars(self, slab):
        # (pi*12^2/4 + pi*16^2/4) / 150 mm = 2.0944 mm2/mm = 20.944 cm2/m
        assert slab.A_s_x.to("cm**2/m").magnitude == pytest.approx(20.944, rel=1e-3)
        assert slab.A_s_y.to("cm**2/m").magnitude == pytest.approx(7.540, rel=1e-3)

    def test_rho_is_A_s_over_d(self, slab):
        assert slab.rho_x == pytest.approx(20.944e-4 / 0.217, rel=1e-3)
        assert slab.rho_y == pytest.approx(7.540e-4 / 0.203, rel=1e-3)

    def test_rho_l_is_the_geometric_mean(self, slab):
        assert slab.rho_l == pytest.approx(math.sqrt(slab.rho_x * slab.rho_y))

    def test_rho_is_none_without_rebar(self, bare_slab):
        assert bare_slab.rho_x is None
        assert bare_slab.rho_y is None
        assert bare_slab.rho_l is None
        assert bare_slab.A_s_x is None
        assert bare_slab.has_rebar is False

    def test_rho_l_needs_both_directions(self, conc_aci, steel):
        slab = PunchingSlab(concrete=conc_aci, steel_bar=steel, h=25 * cm, c_c=25 * mm)
        slab.set_rebar_x(d_b1=12 * mm, s_b1=15 * cm)
        assert slab.rho_x is not None
        assert slab.rho_y is None
        assert slab.rho_l is None
        assert slab.has_rebar is False

    def test_extra_bars_raise_rho(self, conc_aci, steel):
        base_only = PunchingSlab(concrete=conc_aci, steel_bar=steel, h=25 * cm, c_c=25 * mm)
        base_only.set_rebar_x(d_b1=12 * mm, s_b1=15 * cm)
        reinforced = PunchingSlab(concrete=conc_aci, steel_bar=steel, h=25 * cm, c_c=25 * mm)
        reinforced.set_rebar_x(d_b1=12 * mm, s_b1=15 * cm, d_b3=16 * mm, s_b3=15 * cm)
        assert reinforced.rho_x > base_only.rho_x

    def test_set_rebar_replaces_rather_than_merges(self, slab):
        slab.set_rebar_x(d_b1=12 * mm, s_b1=15 * cm)
        assert slab.A_s_x.to("cm**2/m").magnitude == pytest.approx(7.540, rel=1e-3)

    # --- No back door between rho and d ------------------------------------

    def test_assigning_d_avg_is_refused(self, slab):
        with pytest.raises(AttributeError, match="set_effective_depth"):
            slab.d_avg = 19.8 * cm

    def test_set_effective_depth_rederives_rho(self, slab):
        rho_x_before = slab.rho_x
        slab.set_effective_depth(d_x=20.7 * cm, d_y=19.3 * cm)
        assert slab.d_avg.to("cm").magnitude == pytest.approx(20.0)
        assert slab.rho_x == pytest.approx(slab.A_s_x.to("cm**2/m").magnitude * 1e-4 / 0.207, rel=1e-3)
        assert slab.rho_x > rho_x_before  # a shallower d raises the ratio

    def test_set_effective_depth_one_direction_only(self, slab):
        slab.set_effective_depth(d_y=19.0 * cm)
        assert slab.d_x.to("mm").magnitude == pytest.approx(217.0)
        assert slab.d_y.to("cm").magnitude == pytest.approx(19.0)

    def test_set_effective_depth_needs_a_depth(self, slab):
        with pytest.raises(ValueError, match="needs d_x, d_y, or both"):
            slab.set_effective_depth()

    def test_set_effective_depth_rejects_non_length(self, slab):
        with pytest.raises(TypeError, match="d_x must be a length Quantity"):
            slab.set_effective_depth(d_x=20.7)

    def test_set_effective_depth_rejects_non_positive(self, slab):
        with pytest.raises(ValueError, match="d_y must be greater than zero"):
            slab.set_effective_depth(d_y=0 * cm)

    def test_rho_is_not_a_constructor_argument(self, conc_aci, steel):
        with pytest.raises(TypeError):
            PunchingSlab(concrete=conc_aci, steel_bar=steel, h=25 * cm, c_c=25 * mm, rho_x=0.01)  # type: ignore[call-arg]

    # --- Imperial ----------------------------------------------------------

    def test_d_avg_imperial_estimate(self, steel):
        conc_imp = Concrete_ACI_318_19(name="C4", f_c=4000 * psi)
        slab = PunchingSlab(concrete=conc_imp, steel_bar=steel, h=10 * inch, c_c=1 * inch)
        # d_avg = 10 - 1 - 0.625 = 8.375 inch
        assert slab.d_avg.to("inch").magnitude == pytest.approx(8.375)
        assert slab.d_x.to("inch").magnitude == pytest.approx(8.6875)
        assert slab.d_y.to("inch").magnitude == pytest.approx(8.0625)

    def test_imperial_rho_from_bars(self, steel):
        conc_imp = Concrete_ACI_318_19(name="C4", f_c=4000 * psi)
        slab = PunchingSlab(concrete=conc_imp, steel_bar=steel, h=10 * inch, c_c=1 * inch)
        slab.set_rebar_x(d_b1=0.625 * inch, s_b1=12 * inch)
        assert slab.A_s_x.to("inch**2/ft").magnitude == pytest.approx(0.3068, rel=1e-3)
        assert slab.rho_x == pytest.approx(0.0255663 / 8.6875, rel=1e-3)

    # --- Bar declaration validation ----------------------------------------

    def test_diameter_without_spacing_is_refused(self, bare_slab):
        with pytest.raises(ValueError, match="position 1 in x need a spacing"):
            bare_slab.set_rebar_x(d_b1=12 * mm)

    def test_spacing_without_diameter_is_refused(self, bare_slab):
        with pytest.raises(ValueError, match="position 3 in y need a diameter"):
            bare_slab.set_rebar_y(d_b1=12 * mm, s_b1=15 * cm, s_b3=15 * cm)

    def test_rejects_non_length_diameter(self, bare_slab):
        with pytest.raises(TypeError, match="d_b1 must be a length Quantity"):
            bare_slab.set_rebar_x(d_b1=12, s_b1=15 * cm)

    def test_rejects_negative_spacing(self, bare_slab):
        with pytest.raises(ValueError, match="s_b1 must be greater than or equal to zero"):
            bare_slab.set_rebar_x(d_b1=12 * mm, s_b1=-15 * cm)

    def test_a_refused_declaration_leaves_the_slab_untouched(self, slab):
        with pytest.raises(ValueError):
            slab.set_rebar_x(d_b1=25 * mm)
        assert slab.A_s_x.to("cm**2/m").magnitude == pytest.approx(20.944, rel=1e-3)

    # --- Geometry validation (unchanged) ------------------------------------

    def test_unit_system_metric(self, slab):
        assert slab.unit_system == "metric"

    def test_unit_system_from_concrete(self, conc_en, steel):
        slab_en = PunchingSlab(concrete=conc_en, steel_bar=steel, h=25 * cm, c_c=25 * mm)
        assert slab_en.unit_system == "metric"

    def test_h_and_cc_stored(self, slab):
        assert slab.h.to("cm").magnitude == pytest.approx(25)
        assert slab.c_c.to("mm").magnitude == pytest.approx(25)

    def test_d_avg_thicker_slab(self, conc_aci, steel):
        slab = PunchingSlab(concrete=conc_aci, steel_bar=steel, h=30 * cm, c_c=30 * mm)
        # 300mm - 30mm - 16mm = 254mm
        assert slab.d_avg.to("mm").magnitude == pytest.approx(254.0)

    def test_rejects_non_positive_thickness(self, conc_aci, steel):
        with pytest.raises(ValueError, match="h must be greater than zero"):
            PunchingSlab(concrete=conc_aci, steel_bar=steel, h=0 * cm, c_c=25 * mm)

    def test_rejects_negative_cover(self, conc_aci, steel):
        with pytest.raises(ValueError, match="c_c must be greater than or equal to zero"):
            PunchingSlab(concrete=conc_aci, steel_bar=steel, h=25 * cm, c_c=-10 * mm)

    def test_rejects_cover_that_consumes_the_depth(self, conc_aci, steel):
        with pytest.raises(ValueError, match="d_avg must be greater than zero"):
            PunchingSlab(concrete=conc_aci, steel_bar=steel, h=10 * cm, c_c=9 * cm)

    def test_rejects_rebar_that_consumes_the_depth(self, conc_aci, steel):
        slab = PunchingSlab(concrete=conc_aci, steel_bar=steel, h=12 * cm, c_c=8 * cm)
        with pytest.raises(ValueError, match="d_avg must be greater than zero"):
            slab.set_rebar_x(d_b1=32 * mm, s_b1=15 * cm)

    def test_rejects_non_length_thickness(self, conc_aci, steel):
        with pytest.raises(TypeError, match="h must be a length Quantity"):
            PunchingSlab(concrete=conc_aci, steel_bar=steel, h=25, c_c=25 * mm)

    def test_rejects_non_length_cover(self, conc_aci, steel):
        with pytest.raises(TypeError, match="c_c must be a length Quantity"):
            PunchingSlab(concrete=conc_aci, steel_bar=steel, h=25 * cm, c_c=25)


class TestOpening:
    def test_rectangular_opening(self):
        op = Opening(shape="rectangular", x=80 * cm, y=60 * cm, b=40 * cm, h=40 * cm)
        assert op.shape == "rectangular"
        assert op.x.to("cm").magnitude == pytest.approx(80)
        assert op.y.to("cm").magnitude == pytest.approx(60)
        assert op.b.to("cm").magnitude == pytest.approx(40)
        assert op.h.to("cm").magnitude == pytest.approx(40)

    def test_circular_opening(self):
        op = Opening(shape="circular", x=50 * cm, y=50 * cm, diameter=30 * cm)
        assert op.shape == "circular"
        assert op.diameter.to("cm").magnitude == pytest.approx(30)

    def test_negative_offsets(self):
        op = Opening(shape="rectangular", x=-80 * cm, y=-60 * cm, b=40 * cm, h=40 * cm)
        assert op.x.to("cm").magnitude == pytest.approx(-80)
        assert op.y.to("cm").magnitude == pytest.approx(-60)

    def test_invalid_shape(self):
        with pytest.raises(ValueError, match="Opening shape must be"):
            Opening(shape="oval", x=50 * cm, y=50 * cm)  # type: ignore[arg-type]

    def test_default_dimensions_zero(self):
        op = Opening(shape="rectangular", x=50 * cm, y=50 * cm)
        assert op.b.to("cm").magnitude == pytest.approx(0)
        assert op.h.to("cm").magnitude == pytest.approx(0)
        assert op.diameter.to("cm").magnitude == pytest.approx(0)


# ---------------------------------------------------------------------------
# Capital
# ---------------------------------------------------------------------------


class TestCapital:
    def test_basic_construction(self):
        cap = Capital(b=100 * cm, h=100 * cm, thickness=25 * cm)
        assert cap.b.to("cm").magnitude == pytest.approx(100)
        assert cap.h.to("cm").magnitude == pytest.approx(100)
        assert cap.thickness.to("cm").magnitude == pytest.approx(25)

    def test_rectangular_capital(self):
        cap = Capital(b=120 * cm, h=80 * cm, thickness=30 * cm)
        assert cap.b.to("cm").magnitude == pytest.approx(120)
        assert cap.h.to("cm").magnitude == pytest.approx(80)

    def test_zero_thickness_raises(self):
        with pytest.raises(ValueError, match="Capital thickness must be positive"):
            Capital(b=100 * cm, h=100 * cm, thickness=0 * cm)

    def test_negative_thickness_raises(self):
        with pytest.raises(ValueError, match="Capital thickness must be positive"):
            Capital(b=100 * cm, h=100 * cm, thickness=-5 * cm)


# ---------------------------------------------------------------------------
# PunchingNode
# ---------------------------------------------------------------------------


class TestPunchingNode:
    def test_id_auto_increments(self, slab, col_interior, f1):
        n1 = PunchingNode(slab=slab, column=col_interior, forces=f1)
        n2 = PunchingNode(slab=slab, column=col_interior, forces=f1)
        assert n1.id == 1
        assert n2.id == 2

    def test_id_read_only(self, slab, col_interior, f1):
        node = PunchingNode(slab=slab, column=col_interior, forces=f1)
        with pytest.raises(AttributeError):
            node.id = 99  # type: ignore[misc]

    def test_single_force_wrapped_in_list(self, slab, col_interior, f1):
        node = PunchingNode(slab=slab, column=col_interior, forces=f1)
        assert isinstance(node.forces, list)
        assert len(node.forces) == 1
        assert node.forces[0] is f1

    def test_list_of_forces(self, slab, col_interior):
        fa = PunchingForces(label="1.4D", V_z=400 * kN)
        fb = PunchingForces(label="1.2D+1.6L", V_z=500 * kN)
        node = PunchingNode(slab=slab, column=col_interior, forces=[fa, fb])
        assert len(node.forces) == 2

    def test_a_tuple_of_forces_becomes_a_list(self, slab, col_interior, f1):
        node = PunchingNode(slab=slab, column=col_interior, forces=(f1, f1))
        assert node.forces == [f1, f1]

    def test_member_forces_are_refused_with_the_reason(self, slab, col_interior):
        """A member's Forces signs M_y as sagging and V_z as a magnitude, and carries N_x."""
        member = Forces(label="ELU", V_z=300 * kN, M_y=50 * kNm)
        with pytest.raises(TypeError, match="takes PunchingForces, not Forces") as refused:
            PunchingNode(slab=slab, column=col_interior, forces=member)
        message = str(refused.value)
        assert "sagging" in message and "N_x" in message and "right-hand rule" in message

    def test_member_forces_inside_a_list_are_refused(self, slab, col_interior, f1):
        with pytest.raises(TypeError, match="not Forces"):
            PunchingNode(slab=slab, column=col_interior, forces=[f1, Forces(label="ELU", V_z=300 * kN)])

    def test_anything_else_is_refused(self, slab, col_interior):
        with pytest.raises(TypeError, match="forces takes PunchingForces"):
            PunchingNode(slab=slab, column=col_interior, forces={"V_z": 300 * kN})

    def test_a_refused_node_takes_no_id(self, slab, col_interior, f1):
        with pytest.raises(TypeError):
            PunchingNode(slab=slab, column=col_interior, forces=Forces(label="ELU", V_z=300 * kN))
        assert PunchingNode(slab=slab, column=col_interior, forces=f1).id == 1

    def test_actions_moved_off_the_joint_are_refused(self, slab, col_interior, f1):
        """Moments already moved with about() would be moved a second time."""
        moved = f1.about(0 * cm, 13 * cm)
        with pytest.raises(ValueError, match="moved twice") as refused:
            PunchingNode(slab=slab, column=col_interior, forces=[f1, moved])
        assert "'ELU 1'" in str(refused.value)
        assert "13 cm" in str(refused.value)

    def test_actions_moved_back_to_the_joint_are_accepted(self, slab, col_interior, f1):
        back = f1.about(0 * cm, 13 * cm).about(0 * cm, -13 * cm)
        assert PunchingNode(slab=slab, column=col_interior, forces=back).forces == [back]

    def test_default_no_openings(self, slab, col_interior, f1):
        node = PunchingNode(slab=slab, column=col_interior, forces=f1)
        assert node.openings == []

    def test_default_no_capital(self, slab, col_interior, f1):
        node = PunchingNode(slab=slab, column=col_interior, forces=f1)
        assert node.capital is None

    def test_with_openings(self, slab, col_interior, f1):
        op = Opening(shape="rectangular", x=80 * cm, y=60 * cm, b=40 * cm, h=40 * cm)
        node = PunchingNode(slab=slab, column=col_interior, forces=f1, openings=[op])
        assert len(node.openings) == 1
        assert node.openings[0] is op

    def test_with_capital(self, slab, col_interior, f1):
        cap = Capital(b=100 * cm, h=100 * cm, thickness=25 * cm)
        node = PunchingNode(slab=slab, column=col_interior, forces=f1, capital=cap)
        assert node.capital is cap

    def test_edge_column_node(self, slab, col_interior, f1):
        node = PunchingNode(slab=slab, column=col_interior, forces=f1, edges=EDGE)
        assert dict(node.edges) == {"+x": 0 * cm}

    def test_corner_column_node(self, slab, col_35, f1):
        cap = Capital(b=100 * cm, h=100 * cm, thickness=25 * cm)
        op = Opening(shape="rectangular", x=-80 * cm, y=-60 * cm, b=40 * cm, h=40 * cm)
        node = PunchingNode(slab=slab, column=col_35, forces=f1, openings=[op], capital=cap, edges=CORNER)
        assert set(node.edges) == {"+x", "+y"}
        assert node.capital is not None
        assert len(node.openings) == 1

    # --- Free edges, declared on the node -----------------------------------

    def test_no_free_edge_by_default(self, slab, col_interior, f1):
        assert dict(PunchingNode(slab=slab, column=col_interior, forces=f1).edges) == {}

    def test_edges_are_kept_as_given_in_side_order(self, slab, col_interior, f1):
        node = PunchingNode(slab=slab, column=col_interior, forces=f1, edges={"-y": 15 * cm, "+x": 2 * inch})
        assert list(node.edges) == ["+x", "-y"]
        assert node.edges["+x"].to("inch").magnitude == pytest.approx(2)
        assert node.edges["-y"].to("cm").magnitude == pytest.approx(15)

    def test_edges_are_read_only(self, slab, col_interior, f1):
        node = PunchingNode(slab=slab, column=col_interior, forces=f1, edges=EDGE)
        with pytest.raises(TypeError):
            node.edges["-x"] = 0 * cm  # type: ignore[index]

    def test_the_declared_mapping_is_copied(self, slab, col_interior, f1):
        declared = {"+x": 0 * cm}
        node = PunchingNode(slab=slab, column=col_interior, forces=f1, edges=declared)
        declared["-y"] = 10 * cm
        assert list(node.edges) == ["+x"]

    def test_edges_are_keyword_only(self, slab, col_interior, f1):
        with pytest.raises(TypeError):
            PunchingNode(slab, col_interior, f1, None, None, EDGE)  # type: ignore[misc]

    def test_edges_must_be_a_mapping(self, slab, col_interior, f1):
        with pytest.raises(TypeError, match="edges must be a mapping"):
            PunchingNode(slab=slab, column=col_interior, forces=f1, edges=["+x"])  # type: ignore[arg-type]

    @pytest.mark.parametrize("side", ["x", "+z", "north", "+X"])
    def test_an_unknown_side_is_refused_by_name(self, slab, col_interior, f1, side):
        with pytest.raises(ValueError, match="parallel to the slab axes") as refused:
            PunchingNode(slab=slab, column=col_interior, forces=f1, edges={side: 0 * cm})
        assert repr(side) in str(refused.value)

    def test_an_edge_distance_must_be_a_length(self, slab, col_interior, f1):
        with pytest.raises(TypeError, match=r"edges\['-y'\] must be a length Quantity"):
            PunchingNode(slab=slab, column=col_interior, forces=f1, edges={"-y": 15})

    def test_an_edge_distance_cannot_be_negative(self, slab, col_interior, f1):
        with pytest.raises(ValueError, match=r"edges\['\+y'\] .* cannot be negative"):
            PunchingNode(slab=slab, column=col_interior, forces=f1, edges={"+y": -5 * cm})

    def test_an_edge_distance_must_be_finite(self, slab, col_interior, f1):
        with pytest.raises(ValueError, match=r"edges\['-x'\] must be finite"):
            PunchingNode(slab=slab, column=col_interior, forces=f1, edges={"-x": math.inf * cm})

    def test_a_node_refused_for_its_edges_takes_no_id(self, slab, col_interior, f1):
        with pytest.raises(ValueError):
            PunchingNode(slab=slab, column=col_interior, forces=f1, edges={"+y": -5 * cm})
        assert PunchingNode(slab=slab, column=col_interior, forces=f1).id == 1

    def test_check_interior_area(self, slab, col_interior, f1):
        node = PunchingNode(slab=slab, column=col_interior, forces=f1)
        result = node.check().shear
        assert result.b_0.to("mm").magnitude == pytest.approx(2440)
        assert result.v_u.to("MPa").magnitude == pytest.approx(500000 / (2440 * 210))

    def test_design_requires_reinforcement_data(self, slab, col_interior, f1):
        node = PunchingNode(slab=slab, column=col_interior, forces=f1)
        with pytest.raises(TypeError, match="diameter"):
            node.design()

    def test_repr_contains_shape(self, slab, col_interior, f1):
        node = PunchingNode(slab=slab, column=col_interior, forces=f1)
        r = repr(node)
        assert "PunchingNode" in r
        assert "Rectangular" in r
        assert "edges" not in r

    def test_repr_with_edges_capital_and_openings(self, slab, col_35, f1):
        cap = Capital(b=100 * cm, h=100 * cm, thickness=25 * cm)
        op = Opening(shape="circular", x=60 * cm, y=60 * cm, diameter=30 * cm)
        node = PunchingNode(slab=slab, column=col_35, forces=f1, openings=[op], capital=cap, edges=CORNER)
        r = repr(node)
        assert "edges=+x/+y" in r
        assert "openings=1" in r
        assert "capital=" in r

    def test_biaxial_forces(self, slab, col_interior):
        f = PunchingForces(label="ELU", V_z=300 * kN, M_y=50 * kNm, M_x=30 * kNm)
        node = PunchingNode(slab=slab, column=col_interior, forces=f)
        assert node.forces[0].M_x.to("kN*m").magnitude == pytest.approx(30)

    # --- Plot (smoke tests — just verify no exception is raised) ---

    @pytest.mark.filterwarnings("ignore::UserWarning")
    def test_plot_interior_rectangular(self, slab, col_interior, f1):
        node = PunchingNode(slab=slab, column=col_interior, forces=f1)
        node.plot()

    @pytest.mark.filterwarnings("ignore::UserWarning")
    def test_plot_edge_column(self, slab, col_interior, f1):
        node = PunchingNode(slab=slab, column=col_interior, forces=f1, edges=EDGE)
        node.plot()

    @pytest.mark.filterwarnings("ignore::UserWarning")
    def test_plot_corner_with_capital_and_opening(self, slab, col_35, f1):
        cap = Capital(b=100 * cm, h=100 * cm, thickness=25 * cm)
        op = Opening(shape="rectangular", x=-80 * cm, y=-60 * cm, b=40 * cm, h=40 * cm)
        node = PunchingNode(slab=slab, column=col_35, forces=f1, openings=[op], capital=cap, edges=CORNER)
        node.plot()

    @pytest.mark.filterwarnings("ignore::UserWarning")
    def test_plot_draws_each_free_edge_at_its_distance_from_the_face(self, slab, col_interior, f1):
        """The 40 cm column has its faces at 20 cm: +x flush at 20, -y 15 cm out at -35."""
        node = PunchingNode(slab=slab, column=col_interior, forces=f1, edges={"+x": 0 * cm, "-y": 15 * cm})
        with patch("mento.plots.punching.plt.show"), patch("mento.plots.punching.plt.close"):
            node.plot()
        ax = plt.gcf().axes[0]
        edge_lines = [line for line in ax.get_lines() if line.get_color() == "#003399"]
        assert len(edge_lines) == 2
        plus_x, minus_y = edge_lines
        assert list(plus_x.get_xdata()) == pytest.approx([20.0, 20.0])
        assert list(minus_y.get_ydata()) == pytest.approx([-35.0, -35.0])
        assert "free edges +x, -y" in ax.get_title()
        plt.close("all")

    @pytest.mark.filterwarnings("ignore::UserWarning")
    def test_plot_circular_column(self, slab, f1):
        col = Column(shape="circular", b=50 * cm)
        node = PunchingNode(slab=slab, column=col, forces=f1)
        node.plot()

    @pytest.mark.filterwarnings("ignore::UserWarning")
    def test_plot_circular_opening(self, slab, col_interior, f1):
        op = Opening(shape="circular", x=70 * cm, y=70 * cm, diameter=30 * cm)
        node = PunchingNode(slab=slab, column=col_interior, forces=f1, openings=[op])
        node.plot()


# ---------------------------------------------------------------------------
# Markdown views
# ---------------------------------------------------------------------------


class TestPunchingData:
    def test_slab_data_reports_bars_depths_and_ratios(self, slab):
        with patch("mento.reports.punching.display") as mock_display:
            assert slab.data is None
        mock_display.assert_called_once()
        md = slab._md_data
        assert "Ø12/15.0 cm ++ Ø16/15.0 cm" in md
        assert "21.7 cm" in md and "20.3 cm" in md  # d_x, d_y
        assert f"{slab.rho_x:.4f}" in md
        assert slab.concrete.name in md

    def test_slab_data_says_when_no_rebar_is_declared(self, bare_slab):
        with patch("mento.reports.punching.display"):
            bare_slab.data
        md = bare_slab._md_data
        assert "not declared" in md
        assert "set_rebar_x()" in md
        assert "—" in md  # rho renders as a dash rather than a zero

    def test_slab_data_imperial(self, steel):
        conc_imp = Concrete_ACI_318_19(name="C4", f_c=4000 * psi)
        slab = PunchingSlab(concrete=conc_imp, steel_bar=steel, h=10 * inch, c_c=1 * inch)
        slab.set_rebar_x(d_b1=0.625 * inch, s_b1=12 * inch)
        with patch("mento.reports.punching.display"):
            slab.data
        assert "in" in slab._md_data
        assert "cm" not in slab._md_data

    def test_node_data_shows_column_slab_and_forces(self, slab, col_interior):
        f = PunchingForces(label="ELU", V_z=300 * kN, M_y=50 * kNm, M_x=30 * kNm)
        node = PunchingNode(slab=slab, column=col_interior, forces=f, edges=EDGE)
        with patch("mento.reports.punching.display") as mock_display:
            assert node.data is None
        rendered = " ".join(str(call.args[0].data) for call in mock_display.call_args_list)
        assert "edge" in rendered and "rectangular" in rendered
        assert "free edge" in rendered
        assert "ELU" in rendered
        assert "M_{x}" in rendered and "M_{y}" in rendered
        # The punching demand is Vu / VEd, the vertical load at the connection.
        assert "$V$=300.0 kN" in rendered
        assert "$N$" not in rendered
        assert slab._md_data in rendered

    def test_node_data_shows_the_actions_in_the_slab_units(self, steel, col_interior):
        """PunchingForces keeps the units it was given; the view converts, as Forces used to."""
        conc_imp = Concrete_ACI_318_19(name="C4", f_c=4000 * psi)
        slab_imp = PunchingSlab(concrete=conc_imp, steel_bar=steel, h=10 * inch, c_c=1 * inch)
        f = PunchingForces(label="1.2D+1.6L", V_z=160.27 * kN, M_x=94.0 * kNm)
        node = PunchingNode(slab=slab_imp, column=col_interior, forces=f)
        with patch("mento.reports.punching.display") as mock_display:
            node.data
        rendered = " ".join(str(call.args[0].data) for call in mock_display.call_args_list)
        assert "$V$=36.0 kip" in rendered
        assert "$M_{x}$=69.3 ft" in rendered  # the product dot differs between pint releases

    def test_node_data_omits_absent_moments(self, slab, col_interior, f1):
        node = PunchingNode(slab=slab, column=col_interior, forces=f1)
        with patch("mento.reports.punching.display") as mock_display:
            node.data
        rendered = " ".join(str(call.args[0].data) for call in mock_display.call_args_list)
        assert "M_{x}" not in rendered
        assert "M_{y}" not in rendered

    def test_node_data_with_capital_and_openings(self, slab, col_35, f1):
        cap = Capital(b=100 * cm, h=100 * cm, thickness=25 * cm)
        op = Opening(shape="circular", x=60 * cm, y=60 * cm, diameter=30 * cm)
        node = PunchingNode(slab=slab, column=col_35, forces=f1, openings=[op], capital=cap, edges=CORNER)
        with patch("mento.reports.punching.display") as mock_display:
            node.data
        rendered = " ".join(str(call.args[0].data) for call in mock_display.call_args_list)
        assert "Capital" in rendered
        assert "1 opening(s)" in rendered

    def test_node_data_circular_column(self, slab, f1):
        col = Column(shape="circular", b=50 * cm)
        node = PunchingNode(slab=slab, column=col, forces=f1)
        with patch("mento.reports.punching.display") as mock_display:
            node.data
        rendered = " ".join(str(call.args[0].data) for call in mock_display.call_args_list)
        assert "D$=50.0 cm" in rendered
        assert "free edge" not in rendered


# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------


def _check(label: str, dcr: float, v_c: float = 1.0) -> PunchingCheck:
    return PunchingCheck(
        label=label,
        b_0=200 * cm,
        d=21 * cm,
        v_u=dcr * v_c * MPa,
        v_c=v_c * MPa,
        DCR=dcr,
    )


class TestPunchingCheckEnvelope:
    def test_envelope_is_the_worst_combination(self):
        env = envelope_punching([_check("a", 0.40), _check("b", 0.90), _check("c", 0.55)])
        assert env.DCR == pytest.approx(0.90)
        assert env.label == "envelope"

    def test_envelope_carries_the_capacity_its_dcr_was_formed_from(self):
        env = envelope_punching([_check("a", 0.90, v_c=1.0), _check("b", 0.40, v_c=2.0)])
        assert env.v_c.to("MPa").magnitude == pytest.approx(1.0)
        assert (env.v_u / env.DCR).to("MPa").magnitude == pytest.approx(env.v_c.to("MPa").magnitude)

    def test_a_tie_on_dcr_breaks_to_the_lowest_resistance(self):
        env = envelope_punching([_check("a", 0.0, v_c=2.0), _check("b", 0.0, v_c=1.0)])
        assert env.v_c.to("MPa").magnitude == pytest.approx(1.0)

    def test_envelope_needs_a_combination(self):
        with pytest.raises(ValueError, match="at least one checked combination"):
            envelope_punching([])

    def test_result_is_frozen(self):
        with pytest.raises(AttributeError):
            _check("a", 0.5).DCR = 0.9  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Check skeleton: dispatch and preconditions (the equations are Phase 2 / 5)
# ---------------------------------------------------------------------------


class TestPunchingCheckWiring:
    @pytest.mark.parametrize(
        "concrete",
        [
            Concrete_ACI_318_19(name="C25", f_c=25 * MPa),
            Concrete_CIRSOC_201_25(name="H25", f_c=25 * MPa),
            Concrete_EN_1992_2004(name="C25/30", f_c=25 * MPa),
        ],
        ids=lambda c: c.design_code,
    )
    def test_every_code_registers_a_punching_check(self, concrete):
        assert design_code(concrete).check_punching is not None

    def test_check_needs_a_force(self, slab, col_interior, f1):
        node = PunchingNode(slab=slab, column=col_interior, forces=f1)
        node.forces = []
        with pytest.raises(ValueError, match="at least one PunchingForces"):
            node.check()

    def test_results_are_not_readable_before_check(self, slab, col_interior, f1):
        node = PunchingNode(slab=slab, column=col_interior, forces=f1)
        with pytest.raises(PunchingCheckNotRunError, match=r"call check\(\) first"):
            node.punching_checks

    def test_aci_check_reaches_the_resistance(self, slab, col_interior, f1):
        node = PunchingNode(slab=slab, column=col_interior, forces=f1)
        result = node.check().shear
        assert result.v_c.to("MPa").magnitude == pytest.approx(0.75 * 0.33 * 5)
        assert result.DCR == pytest.approx(500000 / (2440 * 210 * 1.2375))

    def test_en_check_reaches_the_missing_equations(self, conc_en, steel, col_interior, f1):
        slab_en = PunchingSlab(concrete=conc_en, steel_bar=steel, h=25 * cm, c_c=25 * mm)
        slab_en.set_rebar_x(d_b1=12 * mm, s_b1=15 * cm)
        slab_en.set_rebar_y(d_b1=12 * mm, s_b1=15 * cm)
        node = PunchingNode(slab=slab_en, column=col_interior, forces=f1)
        with pytest.raises(NotImplementedError, match="Phase 5"):
            node.check()

    def test_a_force_without_vertical_load_is_refused_by_name(self, slab, col_interior):
        node = PunchingNode(
            slab=slab, column=col_interior, forces=PunchingForces(label="ELU", V_z=0 * kN, M_y=50 * kNm)
        )
        with pytest.raises(ValueError, match="V_z"):
            node.check()

    def test_en_refuses_a_slab_with_no_declared_rho(self, conc_en, steel, col_interior, f1):
        bare_en = PunchingSlab(concrete=conc_en, steel_bar=steel, h=25 * cm, c_c=25 * mm)
        node = PunchingNode(slab=bare_en, column=col_interior, forces=f1)
        with pytest.raises(ValueError, match="set_rebar_x"):
            node.check()

    def test_aci_does_not_need_rho(self, bare_slab, col_interior, f1):
        """ACI's v_c never reads rho, so an undeclared one must not block the check."""
        node = PunchingNode(slab=bare_slab, column=col_interior, forces=f1)
        assert node.check().shear.d.to("mm").magnitude == pytest.approx(209.0)

    def test_capital_uses_two_sections(self, slab, col_interior, f1):
        cap = Capital(b=100 * cm, h=100 * cm, thickness=25 * cm)
        node = PunchingNode(slab=slab, column=col_interior, forces=f1, capital=cap)
        result = node.check().shear
        assert [r.section.reference for r in result.section_checks] == ["column", "shear_cap"]

    def test_opening_reduces_resisting_perimeter(self, slab, col_interior, f1):
        op = Opening(shape="rectangular", x=60 * cm, y=0 * cm, b=40 * cm, h=40 * cm)
        node = PunchingNode(slab=slab, column=col_interior, forces=f1, openings=[op])
        result = node.check().shear
        assert result.b_0 < result.section.gross_length

    def test_the_node_keeps_every_combination_and_returns_their_envelope(self, slab, col_interior, monkeypatch):
        """The wiring around the equations, exercised without them.

        Stands in for the checker so that storing the per-combination results and
        enveloping them is covered now rather than waiting on Phase 2.
        """
        results = iter([_check("a", 0.40), _check("b", 0.90)])

        class _StubCode:
            def requires(self, hook: str):
                assert hook == "check_punching"
                return lambda node, force: next(results)

        monkeypatch.setattr("mento.punching.design_code", lambda concrete: _StubCode())

        fa = PunchingForces(label="a", V_z=400 * kN)
        fb = PunchingForces(label="b", V_z=900 * kN)
        node = PunchingNode(slab=slab, column=col_interior, forces=[fa, fb])

        envelope = node.check().shear
        assert envelope.DCR == pytest.approx(0.90)
        assert [c.label for c in node.punching_checks] == ["a", "b"]

    def test_cirsoc_design_uses_metric_registry(self, slab, col_interior, f1):
        slab.concrete = Concrete_CIRSOC_201_25(name="H25", f_c=25 * MPa)
        node = PunchingNode(slab=slab, column=col_interior, forces=f1)
        result = node.design(system="studs", diameter=10 * mm, f_yt=420 * MPa)
        assert result.status == "not_required"
        assert result.bare.section.edition == "CIRSOC 201-25"


# ---------------------------------------------------------------------------
# Equation stubs
# ---------------------------------------------------------------------------


def _public_equations(module) -> list:
    return [
        getattr(module, name)
        for name in dir(module)
        if not name.startswith("_") and inspect.isfunction(getattr(module, name))
    ]


class TestEquationStubs:
    """The equations are recreated from a validated Calcpad sheet, one at a time.

    Until each lands, its stub must raise rather than return a wrong number, and
    these tests shrink as the module fills in.
    """

    @pytest.mark.parametrize("module", [aci_punching_eq, en_punching_eq], ids=["aci", "en"])
    def test_the_module_declares_equations(self, module):
        assert _public_equations(module), f"{module.__name__} declares no equations"

    @pytest.mark.parametrize("module", [en_punching_eq], ids=["en"])
    def test_no_stub_returns_a_number(self, module):
        for function in _public_equations(module):
            n_args = len(inspect.signature(function).parameters)
            with pytest.raises(NotImplementedError, match="punching-roadmap"):
                function(*([0.0] * n_args))


class TestJointReference:
    def test_relabel(self, slab, col_interior):
        joint = PunchingForces(label="A", V_z=500 * kN, M_x=30 * kNm, M_y=-10 * kNm)
        moved = joint.about(100 * mm, -5 * cm)
        copy = replace(moved, label="B")
        assert copy.moments_about == moved.moments_about
        assert copy.M_x.to("kN*m").magnitude == pytest.approx(55)
        assert copy.M_y.to("kN*m").magnitude == pytest.approx(40)
        with pytest.raises(ValueError, match="Combination 'B'"):
            PunchingNode(slab, col_interior, copy)

    def test_cancellation(self, slab, col_interior, f1):
        back = f1.about(0.1 * cm, 1 * inch).about(0.2 * cm, 0 * mm).about(-0.3 * cm, -25.4 * mm)
        PunchingNode(slab, col_interior, back)
        assert back.moments_about == (0 * mm, 0 * mm)

    def test_small_real_displacement(self, slab, col_interior, f1):
        with pytest.raises(ValueError, match="column centroid"):
            PunchingNode(slab, col_interior, f1.about(1e-15 * mm, 0 * mm))

    @pytest.mark.parametrize("empty", [[], ()])
    def test_no_combinations(self, slab, col_interior, empty):
        with pytest.raises(ValueError, match="at least one PunchingForces"):
            PunchingNode(slab, col_interior, empty)
        assert PunchingNode._last_id == 0

    def test_opposite_edges(self, slab, col_interior, f1):
        edges = {"+x": 0 * cm, "-x": 0 * cm}
        node = PunchingNode(slab, col_interior, f1, edges=edges)
        assert node.edges == edges
        with pytest.raises(NotImplementedError):
            node.check()


def test_rechecking_after_edit_matches_new_slab(conc_aci, steel):
    def make(cover):
        slab = PunchingSlab(concrete=conc_aci, steel_bar=steel, h=250 * mm, c_c=cover * mm)
        slab.set_rebar_x(16 * mm, 150 * mm)
        slab.set_rebar_y(16 * mm, 150 * mm)
        return PunchingNode(slab, Column("rectangular", 400 * mm, 400 * mm), PunchingForces(label="U", V_z=560 * kN))

    n = make(25)
    assert n.check().shear.DCR == pytest.approx(0.8888311)
    n.slab.c_c = 55 * mm
    assert n.check().shear.DCR == pytest.approx(1.0915691)
    assert n.check().shear.DCR == pytest.approx(make(55).check().shear.DCR)
    n.slab.h = 260 * mm
    n.slab.outer_direction = "y"
    assert n.slab.d_x == 181 * mm and n.slab.d_y == 197 * mm


def test_invalid_rebar_does_not_change_slab(slab):
    before = slab.d_x, slab.d_y, slab.A_s_x
    with pytest.raises(ValueError):
        slab.set_rebar_x(300 * mm, 400 * mm)
    assert before == (slab.d_x, slab.d_y, slab.A_s_x)


@pytest.mark.parametrize("bad", [math.inf, -math.inf, math.nan])
def test_nonfinite_bar_and_depth(slab, bad):
    with pytest.raises(ValueError):
        slab.set_rebar_x(16 * mm, bad * mm)
    with pytest.raises(ValueError):
        slab.set_rebar_y(bad * mm, 150 * mm)
    with pytest.raises(ValueError):
        slab.set_effective_depth(d_x=bad * mm)


def test_release_one_depth(slab):
    slab.set_effective_depth(d_x=180 * mm)
    slab.set_effective_depth(d_y=190 * mm)
    slab.clear_effective_depth("x")
    assert slab.d_x.to("mm").magnitude == pytest.approx(217)
    assert slab.d_y == 190 * mm


def test_duplicate_labels_and_geometry_preparation(slab, col_interior):
    from mento.codes import ACI_318_19_punching as engine

    forces = [PunchingForces(label="U", V_z=v * kN) for v in (300, 600)]
    op = Opening("rectangular", 60 * cm, 0 * cm, b=40 * cm, h=40 * cm)
    n = PunchingNode(slab, col_interior, forces, openings=[op])
    with patch.object(engine, "special_sections", wraps=engine.special_sections) as prepare:
        r = n.check().shear
        assert prepare.call_count == 1
        assert r.load_index == 1 and r.combination == "#2 U"
        assert n.punching_checks[0].label == "U"
        assert r.section_checks[0].load_index == 1
        n.check()
        assert prepare.call_count == 2


def test_opening_rotation_defaults_to_zero() -> None:
    opening = Opening(
        shape="rectangular",
        x=40 * cm,
        y=0 * cm,
        b=40 * cm,
        h=20 * cm,
    )

    assert opening.rotation.to("degree").magnitude == pytest.approx(0.0)


def test_opening_rotation_is_passed_to_geometry() -> None:
    opening = Opening(
        shape="rectangular",
        x=40 * cm,
        y=0 * cm,
        b=40 * cm,
        h=20 * cm,
        rotation=90 * deg,
    )

    angles = opening.shadow_angles()

    expected = math.atan2(20.0, 30.0)
    assert angles == pytest.approx((-expected, expected))


def test_opening_circular_shadow_converts_units_and_diameter() -> None:
    opening = Opening(
        shape="circular",
        x=400 * mm,
        y=0 * cm,
        diameter=40 * cm,
    )

    angles = opening.shadow_angles()

    # Center distance: 400 mm. Radius: 200 mm.
    # Half-angle: 30 degrees.
    assert angles == pytest.approx((-math.pi / 6, math.pi / 6))


def test_node_critical_section_interior(
    bare_slab: PunchingSlab,
    f1: PunchingForces,
) -> None:
    bare_slab.set_effective_depth(
        d_x=190 * mm,
        d_y=210 * mm,
    )
    column = Column(
        shape="rectangular",
        b=30 * cm,
        h=500 * mm,
    )
    node = PunchingNode(
        slab=bare_slab,
        column=column,
        forces=f1,
    )

    result = node.critical_section(offset=10 * cm)

    # Critical contour: 500 x 700 mm. Effective depth: 200 mm.
    assert result.b_0 == pytest.approx(2400.0)
    assert result.A_c == pytest.approx(480_000.0)
    assert (result.x_g, result.y_g) == pytest.approx((0.0, 0.0))
    assert result.extents == pytest.approx((500.0, 700.0))

    assert result.J_x == pytest.approx(36_866_666_666.6667)
    assert result.J_y == pytest.approx(22_333_333_333.3333)
    assert result.J_xy == pytest.approx(0.0)

    assert result.parts == 1
    assert len(result.segments) == 4


@pytest.fixture
def interior_geometry_node(
    bare_slab: PunchingSlab,
    f1: PunchingForces,
) -> PunchingNode:
    bare_slab.set_effective_depth(d_x=190 * mm, d_y=210 * mm)

    column = Column(
        shape="rectangular",
        b=30 * cm,
        h=50 * cm,
    )

    return PunchingNode(slab=bare_slab, column=column, forces=f1)


@pytest.mark.parametrize("unit", ["mm", "cm", "inch"])
def test_node_properties_normalize_length_units(
    interior_geometry_node: PunchingNode,
    unit: str,
) -> None:
    node = interior_geometry_node
    node.column.b = (30 * cm).to(unit)
    node.column.h = (50 * cm).to(unit)
    node.slab.set_effective_depth(
        d_x=(190 * mm).to(unit),
        d_y=(210 * mm).to(unit),
    )

    result = node.critical_section((10 * cm).to(unit))

    assert result.b_0 == pytest.approx(2400.0)
    assert result.A_c == pytest.approx(480_000.0)
    assert result.extents == pytest.approx((500.0, 700.0))
    assert result.J_x == pytest.approx(36_866_666_666.6667)
    assert result.J_y == pytest.approx(22_333_333_333.3333)


@pytest.mark.parametrize("quad_segs", [1, 8, 32])
def test_node_properties_pass_rounding_options(
    interior_geometry_node: PunchingNode,
    quad_segs: int,
) -> None:
    result = interior_geometry_node.critical_section(
        10 * cm,
        corner_style="round",
        quad_segs=quad_segs,
    )

    expected = 1600.0 + 8 * quad_segs * 100.0 * math.sin(math.pi / (4 * quad_segs))

    assert result.b_0 == pytest.approx(expected)
    assert result.A_c == pytest.approx(expected * 200.0)
    assert len(result.segments) == 4 + 4 * quad_segs


def test_node_properties_accept_zero_offset(
    interior_geometry_node: PunchingNode,
) -> None:
    result = interior_geometry_node.critical_section(0 * mm)

    assert result.b_0 == pytest.approx(1600.0)
    assert result.extents == pytest.approx((300.0, 500.0))


@pytest.mark.parametrize("offset", [100.0, None, 1 * MPa])
def test_node_properties_reject_invalid_offset_type(
    interior_geometry_node: PunchingNode,
    offset: object,
) -> None:
    with pytest.raises(TypeError, match="offset must be a length Quantity"):
        interior_geometry_node.critical_section(
            offset,  # type: ignore[arg-type]
        )


@pytest.mark.parametrize(
    "value",
    [-1.0, float("nan"), float("inf"), float("-inf")],
)
def test_node_properties_forward_invalid_offset_value(
    interior_geometry_node: PunchingNode,
    value: float,
) -> None:
    with pytest.raises(ValueError, match="Offset must be finite and nonnegative"):
        interior_geometry_node.critical_section(value * cm)


def test_node_properties_read_current_dimensions_and_depth(
    interior_geometry_node: PunchingNode,
) -> None:
    node = interior_geometry_node
    first = node.critical_section(10 * cm)

    node.column.b = 40 * cm
    second = node.critical_section(10 * cm)

    assert second.b_0 == pytest.approx(2600.0)
    assert second.A_c == pytest.approx(520_000.0)

    node.slab.set_effective_depth(d_x=210 * mm, d_y=210 * mm)
    third = node.critical_section(10 * cm)

    assert third.b_0 == pytest.approx(2600.0)
    assert third.A_c == pytest.approx(546_000.0)

    # Previously returned results must remain unchanged.
    assert first.b_0 == pytest.approx(2400.0)
    assert first.A_c == pytest.approx(480_000.0)
    assert second.A_c == pytest.approx(520_000.0)


def test_node_geometry_does_not_mark_node_checked(
    interior_geometry_node: PunchingNode,
) -> None:
    node = interior_geometry_node
    node.forces = []  # Geometry does not require a load combination.

    node.critical_section(10 * cm)

    with pytest.raises(PunchingCheckNotRunError):
        _ = node.punching_checks


def test_node_properties_forward_invalid_corner_style(
    interior_geometry_node: PunchingNode,
) -> None:
    with pytest.raises(ValueError, match="Corner style"):
        interior_geometry_node.critical_section(
            10 * cm,
            corner_style="other",  # type: ignore[arg-type]
        )
