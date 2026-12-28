"""The actions at a punching node: sign convention, validation and statics.

The node takes the actions the columns apply to the slab at the joint: ``V_z``
signed and positive up, ``M_x`` positive where it loads the +y side of the
column and ``M_y`` where it loads the +x side, both about its centroid O.
"""

import dataclasses
import math

import pytest

import mento
from mento.punching import PunchingForces
from mento.units import cm, ft, inch, kN, kNm, kip, mm


# ---------------------------------------------------------------------------
# The record
# ---------------------------------------------------------------------------


class TestPunchingForces:
    def test_moments_default_to_zero(self):
        actions = PunchingForces(label="ELU 1", V_z=500 * kN)
        assert actions.V_z.to("kN").magnitude == pytest.approx(500)
        assert actions.M_x.to("kN*m").magnitude == 0
        assert actions.M_y.to("kN*m").magnitude == 0

    def test_keeps_what_it_is_given(self):
        actions = PunchingForces(label="ELU 2", V_z=300 * kN, M_x=30 * kNm, M_y=-50 * kNm)
        assert actions.label == "ELU 2"
        assert actions.M_x.to("kN*m").magnitude == pytest.approx(30)
        assert actions.M_y.to("kN*m").magnitude == pytest.approx(-50)

    def test_imperial_units(self):
        actions = PunchingForces(label="1.2D+1.6L", V_z=36.03 * kip, M_x=69.32 * kip * ft)
        assert actions.M_x.to("kip*ft").magnitude == pytest.approx(69.32)

    def test_is_frozen(self):
        actions = PunchingForces(label="ELU 1", V_z=500 * kN)
        with pytest.raises(dataclasses.FrozenInstanceError):
            actions.V_z = 600 * kN  # type: ignore[misc]

    def test_fields_are_keyword_only(self):
        """Positional order is what let a member's M_y slip into a node's M_x."""
        with pytest.raises(TypeError):
            PunchingForces("ELU 1", 500 * kN)  # type: ignore[misc]

    def test_label_and_vertical_force_are_required(self):
        with pytest.raises(TypeError):
            PunchingForces(V_z=500 * kN)  # type: ignore[call-arg]
        with pytest.raises(TypeError):
            PunchingForces(label="ELU 1")  # type: ignore[call-arg]

    def test_a_negative_vertical_force_is_a_valid_action(self):
        """Uplift or a planted column: the record keeps the sign, the check decides."""
        actions = PunchingForces(label="uplift", V_z=-120 * kN)
        assert actions.V_z.to("kN").magnitude == pytest.approx(-120)

    def test_is_exported_from_the_package(self):
        assert mento.PunchingForces is PunchingForces

    # --- Validation, each refusal naming its field -------------------------

    def test_label_must_be_a_string(self):
        with pytest.raises(TypeError, match="label must be a string"):
            PunchingForces(label=1, V_z=500 * kN)  # type: ignore[arg-type]

    def test_vertical_force_must_be_a_quantity(self):
        with pytest.raises(TypeError, match="V_z must be a force Quantity"):
            PunchingForces(label="ELU 1", V_z=500)  # type: ignore[arg-type]

    def test_vertical_force_must_be_a_force(self):
        with pytest.raises(TypeError, match="V_z must be a force Quantity"):
            PunchingForces(label="ELU 1", V_z=500 * kNm)

    @pytest.mark.parametrize("name", ["M_x", "M_y"])
    def test_moments_must_be_moments(self, name):
        with pytest.raises(TypeError, match=f"{name} must be a moment"):
            PunchingForces(label="ELU 1", V_z=500 * kN, **{name: 50 * kN})

    @pytest.mark.parametrize("name", ["M_x", "M_y"])
    def test_moments_must_be_quantities(self, name):
        with pytest.raises(TypeError, match=f"{name} must be a moment"):
            PunchingForces(label="ELU 1", V_z=500 * kN, **{name: 50.0})

    @pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
    def test_vertical_force_must_be_finite(self, value):
        with pytest.raises(ValueError, match="V_z must be finite"):
            PunchingForces(label="ELU 1", V_z=value * kN)

    @pytest.mark.parametrize("name", ["M_x", "M_y"])
    def test_moments_must_be_finite(self, name):
        with pytest.raises(ValueError, match=f"{name} must be finite"):
            PunchingForces(label="ELU 1", V_z=500 * kN, **{name: math.nan * kNm})

    def test_a_length_is_not_an_action(self):
        with pytest.raises(TypeError, match="V_z must be a force Quantity"):
            PunchingForces(label="ELU 1", V_z=50 * cm)


# ---------------------------------------------------------------------------
# Statics: the moments about another point
# ---------------------------------------------------------------------------


def _cross(r: tuple[float, float, float], f: tuple[float, float, float]) -> tuple[float, float, float]:
    """r × f, written out, so the test does not reuse the formula it checks."""
    return (r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0])


class TestAbout:
    @pytest.mark.parametrize(
        ("V", "x", "y", "dM_x", "dM_y"),
        [
            # An upward V at O, with G on the +x side, lifts the -x side of G: -M_y.
            (100, 0.2, 0.0, 0.0, -20.0),
            # G on the -x side: V lifts the +x side of G: +M_y.
            (100, -0.2, 0.0, 0.0, 20.0),
            # G on the +y side: V lifts the -y side of G: -M_x.
            (100, 0.0, 0.2, -20.0, 0.0),
            # G on the -y side: V lifts the +y side of G: +M_x.
            (100, 0.0, -0.2, 20.0, 0.0),
            # A downward V turns every one of them over.
            (-100, 0.2, 0.0, 0.0, 20.0),
            (-100, 0.0, 0.2, 20.0, 0.0),
            # Both offsets at once add.
            (100, 0.2, 0.3, -30.0, -20.0),
        ],
    )
    def test_hand_cases_for_each_sign(self, V, x, y, dM_x, dM_y):
        """V in kN, x and y in m, the changes in kN·m, from M_x = 10 and M_y = -5."""
        joint = PunchingForces(label="c", V_z=V * kN, M_x=10 * kNm, M_y=-5 * kNm)
        moved = joint.about(x * 100 * cm, y * 100 * cm)
        assert moved.M_x.to("kN*m").magnitude == pytest.approx(10 + dM_x)
        assert moved.M_y.to("kN*m").magnitude == pytest.approx(-5 + dM_y)

    def test_matches_the_cross_product(self):
        """M_G = M_O + r_GO × F with r_GO = O − G. ``M_y`` is the right-hand moment with its sign changed."""
        V, M_x, M_y, x, y = 250.0, 40.0, -15.0, 0.35, -0.12
        joint = PunchingForces(label="c", V_z=V * kN, M_x=M_x * kNm, M_y=M_y * kNm)
        moved = joint.about(x * 100 * cm, y * 100 * cm)
        transfer = _cross((-x, -y, 0.0), (0.0, 0.0, V))
        assert moved.M_x.to("kN*m").magnitude == pytest.approx(M_x + transfer[0])
        assert moved.M_y.to("kN*m").magnitude == pytest.approx(M_y - transfer[1])
        assert transfer[2] == 0.0

    def test_vertical_force_and_label_do_not_change(self):
        joint = PunchingForces(label="ELU 3", V_z=300 * kN, M_x=20 * kNm)
        moved = joint.about(15 * cm, -10 * cm)
        assert moved.label == "ELU 3"
        assert moved.V_z == joint.V_z
        assert isinstance(moved, PunchingForces)

    def test_about_the_same_point_changes_nothing(self):
        joint = PunchingForces(label="c", V_z=300 * kN, M_x=20 * kNm, M_y=-7 * kNm)
        moved = joint.about(0 * cm, 0 * cm)
        assert moved.M_x.to("kN*m").magnitude == pytest.approx(20)
        assert moved.M_y.to("kN*m").magnitude == pytest.approx(-7)

    def test_two_moves_add_and_the_opposite_move_undoes(self):
        joint = PunchingForces(label="c", V_z=300 * kN, M_x=20 * kNm, M_y=-7 * kNm)
        twice = joint.about(10 * cm, 4 * cm).about(-3 * cm, 12 * cm)
        once = joint.about(7 * cm, 16 * cm)
        assert twice.M_x.to("kN*m").magnitude == pytest.approx(once.M_x.to("kN*m").magnitude)
        assert twice.M_y.to("kN*m").magnitude == pytest.approx(once.M_y.to("kN*m").magnitude)
        back = once.about(-7 * cm, -16 * cm)
        assert back.M_x.to("kN*m").magnitude == pytest.approx(20)
        assert back.M_y.to("kN*m").magnitude == pytest.approx(-7)

    def test_the_joint_actions_are_left_untouched(self):
        joint = PunchingForces(label="c", V_z=300 * kN, M_x=20 * kNm)
        joint.about(10 * cm, 10 * cm)
        assert joint.M_x.to("kN*m").magnitude == pytest.approx(20)

    @pytest.mark.parametrize("name", ["x", "y"])
    def test_the_point_must_be_a_length(self, name):
        joint = PunchingForces(label="c", V_z=300 * kN)
        point = {"x": 10 * cm, "y": 10 * cm, name: 10}
        with pytest.raises(TypeError, match=f"{name} must be a length Quantity"):
            joint.about(**point)

    def test_the_point_must_be_finite(self):
        joint = PunchingForces(label="c", V_z=300 * kN)
        with pytest.raises(ValueError, match="y must be finite"):
            joint.about(10 * cm, math.inf * cm)

    # --- Published cases ---------------------------------------------------

    def test_structurepoint_exterior_column(self):
        """StructurePoint, "The Role of GammaF in Two-way Slab Punching Shear
        Calculations (ACI 318-14)", exterior column, p. 9.

        16 × 16 in column flush with the slab edge, d = 5.75 in, three-sided
        section with c_AB = 5.99 in. The column centroid is 8 + 5.75/2 in from
        AB, so the section centroid lies 8 + 5.75/2 − 5.99 = 4.885 in from it,
        toward the interior. Printed: M_u = 69.32 − 36.03 × 4.885/12 = 54.65 kip·ft.

        Here the free edge is on −y and the slab on +y. The joint moment is a
        restraint moment: the column pushes the interior (+y) side up, +M_x.
        """
        joint = PunchingForces(label="SP exterior", V_z=36.03 * kip, M_x=69.32 * kip * ft)
        at_centroid = joint.about(0 * cm, 4.885 * inch)
        assert at_centroid.M_x.to("kip*ft").magnitude == pytest.approx(54.65, abs=0.005)

    def test_structurepoint_exterior_column_turned_to_the_other_axis(self):
        """The same column with the free edge on +x and the slab on −x.

        The restraint now pushes the −x side up, which is −M_y, and the section
        centroid lies at x = −4.885 in: M_y − V·x gives the same 54.65 kip·ft.
        """
        joint = PunchingForces(label="SP exterior", V_z=36.03 * kip, M_y=-69.32 * kip * ft)
        at_centroid = joint.about(-4.885 * inch, 0 * cm)
        assert at_centroid.M_y.to("kip*ft").magnitude == pytest.approx(-54.65, abs=0.005)
        assert at_centroid.M_x.to("kip*ft").magnitude == pytest.approx(0)

    def test_etabs_edge_column_b1_n1(self):
        """ETABS 23.2.0, ACI 318-19 punching report of edge column B1, Story1
        (point 45), metric model TEST_METRICO_ACI_v2, 1.2D+1.6L; reproduced in
        Comparativa_ACI_vs_EN.pdf (JPR), PDF p. 12 (report) and p. 14 (column
        end forces).

        Joint moment from the column end moments (p. 14), in kip·ft: CSI's
        positive M2 is the opposite of the right-hand moment, so
        M_x = M2_below,J − M2_above,I = 14.4548 − (−25.0095) = 39.4643.
        V = 34.565 kip, the report's "Shear Force" (p. 12).

        Section centroid from the geometry: 300 × 300 mm column, face flush
        with the free edge on −y, d = 210 mm; ETABS runs each leg 0.1 mm past
        the face (b₀ printed 51.9764 in = 1320.2 mm, against 900 + 2d = 1320).
        ETABS prints "Moment Mu2" = 24.643 kip·ft at the section centroid (p. 12).
        """
        leg, leg_from, inner_side, inner_y = 405.1, -150.1, 510.0, 255.0  # mm, from O
        b_0 = 2 * leg + inner_side
        y_G = (2 * leg * (leg_from + inner_y) / 2 + inner_side * inner_y) / b_0
        assert b_0 / 25.4 == pytest.approx(51.9764, abs=1e-4)

        joint = PunchingForces(label="B1 N1", V_z=34.565 * kip, M_x=(14.4548 - (-25.0095)) * kip * ft)
        at_centroid = joint.about(0 * cm, y_G * mm)
        assert at_centroid.M_x.to("kip*ft").magnitude == pytest.approx(24.643, abs=0.0005)


# ---------------------------------------------------------------------------
# The point the moments are about
# ---------------------------------------------------------------------------


class TestMomentsAbout:
    """The actions record the point their moments are taken about, so actions
    moved to a section centroid cannot pass for actions at the joint."""

    def test_actions_as_entered_are_about_the_joint(self):
        joint = PunchingForces(label="c", V_z=300 * kN, M_x=20 * kNm)
        x, y = joint.moments_about
        assert x.to("mm").magnitude == 0
        assert y.to("mm").magnitude == 0

    def test_the_point_cannot_be_declared(self):
        """Only about() moves it: a declared point would be D-10's named option."""
        with pytest.raises(TypeError):
            PunchingForces(label="c", V_z=300 * kN, moments_about=(5 * cm, 0 * cm))  # type: ignore[call-arg]

    def test_about_records_the_point(self):
        moved = PunchingForces(label="c", V_z=300 * kN).about(15 * cm, -10 * cm)
        x, y = moved.moments_about
        assert x.to("cm").magnitude == pytest.approx(15)
        assert y.to("cm").magnitude == pytest.approx(-10)

    def test_two_moves_add_their_points_and_the_opposite_returns_to_the_joint(self):
        joint = PunchingForces(label="c", V_z=300 * kN, M_x=20 * kNm, M_y=-7 * kNm)
        twice = joint.about(10 * cm, 4 * cm).about(-3 * cm, 12 * cm)
        x, y = twice.moments_about
        assert x.to("cm").magnitude == pytest.approx(7)
        assert y.to("cm").magnitude == pytest.approx(16)
        back = twice.about(-7 * cm, -16 * cm)
        assert back.moments_about[0].to("cm").magnitude == pytest.approx(0, abs=1e-12)
        assert back.moments_about[1].to("cm").magnitude == pytest.approx(0, abs=1e-12)

    def test_the_joint_actions_keep_their_point(self):
        joint = PunchingForces(label="c", V_z=300 * kN, M_x=20 * kNm)
        joint.about(10 * cm, 10 * cm)
        assert joint.moments_about[0].to("mm").magnitude == 0
        assert joint.moments_about[1].to("mm").magnitude == 0

    def test_the_point_keeps_the_units_it_is_given(self):
        moved = PunchingForces(label="c", V_z=36.03 * kip).about(0 * inch, 4.885 * inch)
        assert moved.moments_about[1].units == inch
        assert moved.moments_about[1].magnitude == pytest.approx(4.885)

    def test_the_same_moments_about_another_point_are_other_actions(self):
        """With no vertical force the moments do not change, but the point does."""
        joint = PunchingForces(label="c", V_z=0 * kN, M_x=20 * kNm)
        moved = joint.about(10 * cm, 0 * cm)
        assert moved.M_x == joint.M_x
        assert moved != joint
