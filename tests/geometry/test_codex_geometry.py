"""Independent numerical checks by Codex. No design-code assumptions."""

from itertools import combinations
from math import cos, dist, inf, nan, pi, sin, sqrt
from random import Random

import pytest

from mento._geometry.contours import rectangle_offset
from mento._geometry.edges import FreeEdge
from mento._geometry.lines import absolute_moment, line_properties
from mento._geometry.regions import region_properties


@pytest.mark.parametrize("bad", [nan, inf, -inf])
def test_bad_region(bad):
    with pytest.raises(ValueError, match="finite"):
        region_properties([(0, 0), (3, 0), (1, bad)])


@pytest.mark.parametrize("base", [1e8, 1e10, -1e12])
def test_far_rectangle(base):
    points = [(base + x, base + y) for x, y in [(0, 0), (401, 0), (401, 303), (0, 303)]]
    r = region_properties(points)
    assert r.area == 401 * 303
    assert r.x_c == base + 200.5
    assert r.y_c == base + 151.5


@pytest.mark.parametrize("segments", [[], [((0, 0), (0, 0))], [((0, 0), (inf, 3))]])
def test_bad_line_for_absolute_moment(segments):
    with pytest.raises(ValueError):
        absolute_moment(segments, (1, 0), (0, 0))


@pytest.mark.parametrize("bad", [nan, inf, -inf])
def test_bad_axis_point(bad):
    with pytest.raises(ValueError, match="finite"):
        absolute_moment([((0, 0), (5, 1))], (1, 0), (bad, 1))


@pytest.mark.parametrize("seed", range(32))
def test_gauss(seed):
    # Two interior Gauss nodes integrate all quadratic monomials exactly.
    rng = Random(seed)
    points = [(rng.uniform(-500, 500), rng.uniform(-300, 300)) for _ in range(9)]
    segments = list(zip(points, points[1:]))
    samples = []
    for a, b in segments:
        for sign in (-1, 1):
            t = (1 + sign / sqrt(3)) / 2
            samples.append(((1 - t) * a[0] + t * b[0], (1 - t) * a[1] + t * b[1], dist(a, b) / 2))
    length = sum(w for x, y, w in samples)
    gx = sum(x * w for x, y, w in samples) / length
    gy = sum(y * w for x, y, w in samples) / length
    ix = sum(w * (y - gy) ** 2 for x, y, w in samples)
    iy = sum(w * (x - gx) ** 2 for x, y, w in samples)
    ixy = sum(w * (x - gx) * (y - gy) for x, y, w in samples)
    p = line_properties(segments)
    assert (p.length, p.x_g, p.y_g) == pytest.approx((length, gx, gy), abs=1e-10, rel=1e-13)
    assert (p.I_x, p.I_y, p.I_xy) == pytest.approx((ix, iy, ixy), rel=1e-12, abs=1e-7)
    assert p.Q_xx + p.Q_yy == pytest.approx(length, rel=1e-13)


@pytest.mark.parametrize("angle", [0, pi / 7, pi / 2, -pi / 3])
@pytest.mark.parametrize("scale", [1, 1 / 25.4, 1000])
def test_rotated_absolute_moment(angle, scale):
    u, v = cos(angle), sin(angle)
    a = (-3 * scale * u, -3 * scale * v)
    b = (7 * scale * u, 7 * scale * v)
    # Areas of triangles with bases and heights 3 and 7.
    assert absolute_moment([(a, b)], (u, v), (0, 0)) == pytest.approx(29 * scale**2, rel=1e-13)


SIDES = ("+x", "-x", "+y", "-y")


@pytest.mark.parametrize("reach", [r for k in range(4) for r in combinations(SIDES, k)])
def test_straight_edges(reach):
    distances = dict(zip(SIDES, [0, 35, 40, 75]))
    edges = [FreeEdge.from_face(s, distances[s], 400, 300) for s in reach]
    contour = rectangle_offset(400, 300, 100, corners="straight", edges=edges, reach=reach)
    left, right, bottom, top = [distances[s] if s in reach else 100 for s in ("-x", "+x", "-y", "+y")]
    w, h = 400 + left + right, 300 + top + bottom
    length = sum(h if s.endswith("x") else w for s in SIDES if s not in reach)
    assert line_properties(contour.segments).length == length
    assert contour.pieces == (2 if set(reach) in ({"+x", "-x"}, {"+y", "-y"}) else 1)
    r = region_properties(contour.region)
    assert (r.area, r.x_c, r.y_c) == pytest.approx((w * h, (right - left) / 2, (top - bottom) / 2))


def test_round_convergence():
    # Exact parallel body of a 400 x 300 rectangle with radius 100.
    limits = (1400 + 200 * pi, 120000 + 140000 + 10000 * pi)
    previous = None
    for n in (4, 8, 16, 32, 64):
        c = rectangle_offset(400, 300, 100, corners="round", chords=n)
        values = (line_properties(c.segments).length, region_properties(c.region).area)
        errors = [limit - value for limit, value in zip(limits, values)]
        assert min(errors) > 0
        if previous:
            assert all(3.9 < old / new < 4.1 for old, new in zip(previous, errors))
        previous = errors
