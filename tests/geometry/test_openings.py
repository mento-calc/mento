"""Exact-length and moment checks independent of design-code selection."""

from math import asin, pi, sqrt, tan
import pytest

from mento._geometry.lines import line_properties
from mento._geometry.contours import rectangle_offset
from mento._geometry.openings import Void, subtract_shadows, void_integrals

BOX = (-30, 30, -30, 30)
RING = rectangle_offset(40, 40, 10, corners="straight").segments


@pytest.mark.parametrize("x,r", [(100, 20), (60, 15), (45, 5), (1000, 20), (10000, 20), (-100, 20)])
def test_circle_tangent_and_centroid(x, r):
    p = line_properties(subtract_shadows(RING, [Void(x, 0, r, r, True)]))
    cut = 60 * tan(asin(r / abs(x)))
    assert p.length == pytest.approx(240 - cut, abs=1e-10)
    assert p.x_g == pytest.approx(-30 * (1 if x > 0 else -1) * cut / (240 - cut), abs=1e-10)
    assert abs(p.y_g) < 1e-10


@pytest.mark.parametrize("x", [80, -80])
def test_rectangle_exact_properties_and_negative_axis_wrap(x):
    # Slope of extreme ray 10/60. The missing line is 10 cm high.
    p = line_properties(subtract_shadows(RING, [Void(x, 0, 20, 10)]))
    assert p.length == pytest.approx(230)
    assert p.x_g == pytest.approx(-(1 if x > 0 else -1) * 300 / 230)
    assert p.I_x == pytest.approx(144000 - 10**3 / 12)
    assert p.I_y == pytest.approx(144000 - 10 * 30**2 - 230 * p.x_g**2)
    assert abs(p.I_xy) < 1e-8


def test_previous_four_shadows_nested_and_overlapping():
    holes = [Void(100, 0, 20, 20, True), Void(100, 25, 12, 12, True), Void(0, 90, 20, 10), Void(0, 95, 5, 5)]
    p = line_properties(subtract_shadows(RING, holes))
    assert 240 - p.length == pytest.approx(32.473, abs=0.0005)
    assert subtract_shadows(RING, holes) == subtract_shadows(RING, holes[::-1] + holes)


def test_diagonal_crosses_two_faces():
    p = line_properties(subtract_shadows(RING, [Void(100, 100, 20, 20)]))
    assert p.length == pytest.approx(220)
    assert p.x_g == pytest.approx(-550 / 220)
    assert p.y_g == pytest.approx(p.x_g)
    assert p.I_xy == pytest.approx(-15000 - 220 * p.x_g * p.y_g)


def test_all_shadowed():
    with pytest.raises(ValueError, match="entire"):
        subtract_shadows(RING, [Void(0, 50, 60, 5), Void(0, -50, 60, 5), Void(50, 0, 5, 60), Void(-50, 0, 5, 60)])


@pytest.mark.parametrize("q", [-1, 1])
def test_half_disk_pressure_integrals(q):
    # Centroid of a half disk measured inward from its diameter.
    a = pi * 4**2 / 2
    assert void_integrals([Void(q * 30, 7, 4, 4, True)], BOX) == pytest.approx((a, q * a * (30 - 16 / (3 * pi)), a * 7))
    assert void_integrals([Void(7, q * 30, 4, 4, True)], BOX) == pytest.approx((a, a * 7, q * a * (30 - 16 / (3 * pi))))


def test_area_union():
    pair = [Void(1, 0, 2, 2, True), Void(-1, 0, 2, 2, True)]
    assert void_integrals(pair + pair, BOX) == pytest.approx((8 * pi - (8 * pi / 3 - 2 * sqrt(3)), 0.0, 0.0), abs=1e-10)
    assert void_integrals([Void(0, 0, 6, 3), Void(1, 0, 1, 1, True)], BOX) == pytest.approx((72, 0, 0))
    assert void_integrals([Void(0, 0, 3, 3, True), Void(0, 2, 4, 2)], BOX) == pytest.approx((32 + 4.5 * pi, 0, 64 - 18))


@pytest.mark.parametrize("arg", [(1, 2, 0, 3), (1, 2, 1, 2, True), (1, float("nan"), 2, 2)])
def test_bad_dimensions(arg):
    with pytest.raises(ValueError):
        Void(*arg)
