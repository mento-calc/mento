"""The actions at a punching node: sign convention and validation.

The node takes the actions the columns apply to the slab at the joint: ``V_z``
signed and positive up, ``M_x`` and ``M_y`` by the right-hand rule about the
slab's axes through the column centroid O, z up.
"""

import dataclasses
import math

import pytest

import mento
from mento.punching import PunchingForces
from mento.units import cm, ft, kN, kNm, kip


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
