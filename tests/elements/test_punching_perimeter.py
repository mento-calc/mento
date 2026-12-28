"""The critical perimeter with units: the same geometry whatever unit it is built in."""

import dataclasses
import math

import pytest

from mento.punching_perimeter import CriticalPerimeter, PerimeterFloats, build_critical_perimeter
from mento.units import cm, inch, kN, mm

LENGTHS = ("length", "x_G", "y_G", "Q_xx", "Q_yy", "Q_xy", "proj_x", "proj_y", "width_x", "width_y", "located_length")
MOMENTS = ("I_x", "I_y", "I_xy")


def _corner(unit):
    """A 40 × 60 cm corner column, perimeter at 10 cm, legs to +x (5 cm off the face) and to a flush -y."""
    k = (1 * cm).to(unit).magnitude
    return build_critical_perimeter(
        40 * k * unit,
        60 * k * unit,
        10 * k * unit,
        corners="round",
        chords=8,
        edges={"+x": 5 * k * unit, "-y": 0 * unit},
        reach=("+x", "-y"),
    )


class TestUnits:
    @pytest.mark.parametrize("unit", [mm, inch])
    def test_mm_cm_and_inch_give_the_same_perimeter(self, unit):
        base, other = _corner(cm), _corner(unit)
        for name in LENGTHS:
            assert getattr(other, name).to("mm").magnitude == pytest.approx(
                getattr(base, name).to("mm").magnitude, rel=1e-12, abs=1e-9
            ), name
        for name in MOMENTS:
            assert getattr(other, name).to("mm**3").magnitude == pytest.approx(
                getattr(base, name).to("mm**3").magnitude, rel=1e-12, abs=1e-3
            ), name
        assert other.enclosed_area.to("mm**2").magnitude == pytest.approx(
            base.enclosed_area.to("mm**2").magnitude, rel=1e-12
        )
        for (x, y), (u, v) in zip(other.vertices, base.vertices):
            assert (x.to("mm").magnitude, y.to("mm").magnitude) == pytest.approx(
                (u.to("mm").magnitude, v.to("mm").magnitude), rel=1e-12, abs=1e-9
            )
        assert (other.pieces, other.edges_reached, other.fits) == (base.pieces, base.edges_reached, base.fits)

    def test_each_property_carries_its_dimension(self):
        p = _corner(cm)
        assert p.unit == "centimeter"
        assert p.length.check("[length]") and p.x_G.check("[length]") and p.Q_xx.check("[length]")
        assert p.I_x.check("[length]**3") and p.I_xy.check("[length]**3")
        assert p.enclosed_area.check("[length]**2")
        assert p.W((1.0, 0.0), (p.x_G, p.y_G)).check("[length]**2")
        assert all(x.check("[length]") and y.check("[length]") for x, y in p.vertices)

    def test_w_takes_its_point_in_any_unit(self):
        p = _corner(cm)
        in_cm = p.W((0.0, 1.0), (p.x_G, p.y_G))
        in_mm = p.W((0.0, 1.0), (p.x_G.to("mm"), p.y_G.to("mm")))
        assert in_mm.to("cm**2").magnitude == pytest.approx(in_cm.to("cm**2").magnitude, rel=1e-14)


class TestAnInteriorRing:
    """A 40 × 60 cm column, straight corners at 10 cm: a 60 × 80 cm ring."""

    P = build_critical_perimeter(40 * cm, 60 * cm, 10 * cm, corners="straight")

    def test_its_properties(self):
        p = self.P
        assert p.length.to("cm").magnitude == pytest.approx(280.0, rel=1e-15)
        assert (p.x_G.magnitude, p.y_G.magnitude) == pytest.approx((0.0, 0.0), abs=1e-12)
        # I_x = b·h²/2 + h³/6 with b = 60 along x and h = 80 along y
        assert p.I_x.to("cm**3").magnitude == pytest.approx(60 * 80**2 / 2 + 80**3 / 6, rel=1e-14)
        assert (p.Q_xx.magnitude, p.Q_yy.magnitude, p.Q_xy.magnitude) == pytest.approx((120.0, 160.0, 0.0), abs=1e-12)
        assert (p.proj_x.magnitude, p.proj_y.magnitude) == (120.0, 160.0)
        assert (p.width_x.magnitude, p.width_y.magnitude) == (60.0, 80.0)
        assert (p.pieces, p.edges_reached, p.fits) == (1, (), True)
        assert p.located_length == p.length
        assert p.enclosed_area.to("cm**2").magnitude == pytest.approx(4800.0, rel=1e-15)
        assert [c.magnitude for c in p.enclosed_centroid] == pytest.approx([0.0, 0.0], abs=1e-12)
        assert len(p.vertices) == 4

    def test_w_about_its_centroid(self):
        """∫|x| dl over a 60 × 80 ring: two sides of 80 at 30, plus 2·(2·30²/2) on the sides along x."""
        w = self.P.W((1.0, 0.0), (0 * cm, 0 * cm))
        assert w.to("cm**2").magnitude == pytest.approx(2 * 80 * 30 + 2 * 30**2, rel=1e-15)


class TestFloats:
    def test_converting_once_gives_what_building_in_that_unit_gives(self):
        from_cm = _corner(cm).floats("mm")
        built_in_mm = _corner(mm).floats("mm")
        assert isinstance(from_cm, PerimeterFloats) and from_cm.unit == "mm"
        for name in LENGTHS + MOMENTS + ("enclosed_area",):
            assert getattr(from_cm, name) == pytest.approx(getattr(built_in_mm, name), rel=1e-12, abs=1e-6), name
        assert from_cm.W((1.0, 0.0), (from_cm.x_G, from_cm.y_G)) == pytest.approx(
            built_in_mm.W((1.0, 0.0), (built_in_mm.x_G, built_in_mm.y_G)), rel=1e-12
        )

    def test_the_floats_are_the_properties_in_that_unit(self):
        p = _corner(cm)
        f = p.floats("inch")
        assert f.length == pytest.approx(p.length.to("inch").magnitude, rel=1e-14)
        assert f.I_y == pytest.approx(p.I_y.to("inch**3").magnitude, rel=1e-14)
        assert f.enclosed_centroid == pytest.approx(tuple(c.to("inch").magnitude for c in p.enclosed_centroid))
        assert (f.pieces, f.edges_reached, f.fits) == (p.pieces, p.edges_reached, p.fits)

    def test_in_its_own_unit_nothing_is_recomputed(self):
        p = _corner(cm)
        assert p.floats("cm").length == p.length.magnitude
        assert p.floats("cm").unit == "cm"


class TestEdgesAndReach:
    def test_a_flush_edge_column_runs_its_legs_to_the_edge(self):
        """CRSI 2020 Table 5.11 case 2 (p. 5-22): b_1 = c_1 + d, b_2 = c_2 + d/2 for c_1 = c_2 = 40, d = 20 cm."""
        d = 20 * cm
        p = build_critical_perimeter(40 * cm, 40 * cm, d / 2, corners="straight", edges={"+x": 0 * cm}, reach=("+x",))
        assert p.length.to("cm").magnitude == pytest.approx(60 + 2 * 50, rel=1e-15)
        assert (p.width_x.to("cm").magnitude, p.width_y.to("cm").magnitude) == pytest.approx((50.0, 60.0))
        assert p.proj_x.to("cm").magnitude == pytest.approx(100.0)
        assert p.edges_reached == ("+x",)

    def test_a_declared_edge_not_reached_that_the_ring_crosses(self):
        p = build_critical_perimeter(40 * cm, 40 * cm, 10 * cm, corners="straight", edges={"+x": 5 * cm})
        assert not p.fits

    def test_it_is_frozen(self):
        p = build_critical_perimeter(40 * cm, 40 * cm, 10 * cm, corners="straight")
        with pytest.raises(dataclasses.FrozenInstanceError):
            p.unit = "mm"  # type: ignore[misc]
        assert isinstance(p, CriticalPerimeter)


class TestRefusals:
    def test_a_plain_number(self):
        with pytest.raises(TypeError, match="c_x must be a length with units"):
            build_critical_perimeter(40, 40 * cm, 10 * cm, corners="straight")
        with pytest.raises(TypeError, match="offset must be a length"):
            build_critical_perimeter(40 * cm, 40 * cm, 10, corners="straight")

    def test_a_quantity_that_is_not_a_length(self):
        with pytest.raises(ValueError, match="c_y must be a length"):
            build_critical_perimeter(40 * cm, 40 * kN, 10 * cm, corners="straight")

    def test_an_edge_distance_without_units_or_on_an_unknown_side(self):
        with pytest.raises(TypeError, match=r"edges\['\+x'\]"):
            build_critical_perimeter(40 * cm, 40 * cm, 10 * cm, corners="straight", edges={"+x": 0.0})
        with pytest.raises(ValueError, match="Unknown side"):
            build_critical_perimeter(40 * cm, 40 * cm, 10 * cm, corners="straight", edges={"x+": 0 * cm})

    def test_a_negative_edge_distance(self):
        with pytest.raises(ValueError, match="finite and >= 0"):
            build_critical_perimeter(40 * cm, 40 * cm, 10 * cm, corners="straight", edges={"+x": -1 * cm})

    def test_floats_in_something_that_is_not_a_length(self):
        p = build_critical_perimeter(40 * cm, 40 * cm, 10 * cm, corners="straight")
        with pytest.raises(ValueError, match="The unit 'kN' must be a length"):
            p.floats("kN")

    def test_a_point_without_units(self):
        p = build_critical_perimeter(40 * cm, 40 * cm, 10 * cm, corners="straight")
        with pytest.raises(TypeError, match="point x"):
            p.W((1.0, 0.0), (0.0, 0 * cm))

    def test_the_corner_style_has_no_default(self):
        with pytest.raises(TypeError, match="corners"):
            build_critical_perimeter(40 * cm, 40 * cm, 10 * cm)  # type: ignore[call-arg]


def test_round_corners_converge_on_the_circle():
    """The length of a round ring tends to 2(c_x + c_y) + 2π·offset as the chords multiply."""
    exact = 2 * (40 + 60) + 2 * math.pi * 10
    p = build_critical_perimeter(40 * cm, 60 * cm, 10 * cm, corners="round", chords=256)
    assert p.length.to("cm").magnitude == pytest.approx(exact, rel=1e-6)
