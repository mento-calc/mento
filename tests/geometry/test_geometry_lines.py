"""The line integrals of a critical section, against closed forms and invariances.

Every integral is exact on straight segments, so the identities are checked to
1e-12; only the comparison against brute-force quadrature is looser.
"""

import math

import pytest

from mento._geometry.lines import LineProperties, absolute_moment, extents, line_properties, vertices, width


def _ring(b: float, h: float, x_0: float = 0.0, y_0: float = 0.0):
    """A closed rectangle b wide along x and h tall along y, centred at (x_0, y_0)."""
    p = [(x_0 - b / 2, y_0 - h / 2), (x_0 + b / 2, y_0 - h / 2), (x_0 + b / 2, y_0 + h / 2), (x_0 - b / 2, y_0 + h / 2)]
    return [(p[i], p[(i + 1) % 4]) for i in range(4)]


def _rotate(segments, theta: float):
    c, s = math.cos(theta), math.sin(theta)
    return [((c * x1 - s * y1, s * x1 + c * y1), (c * x2 - s * y2, s * x2 + c * y2)) for (x1, y1), (x2, y2) in segments]


def _close(a: LineProperties, b: LineProperties, rel: float = 1e-12) -> None:
    scale = max(a.I_x, a.I_y, abs(a.I_xy), 1.0)
    assert a.length == pytest.approx(b.length, rel=rel)
    assert (a.x_g, a.y_g) == pytest.approx((b.x_g, b.y_g), rel=rel, abs=rel * a.length)
    for name in ("I_x", "I_y", "I_xy"):
        assert getattr(a, name) == pytest.approx(getattr(b, name), rel=rel, abs=rel * scale)


class TestClosedForms:
    def test_a_rectangle(self):
        """Two sides b long at ±h/2 and two sides h long: I_x = b·h²/2 + h³/6."""
        b, h = 500.0, 700.0
        p = line_properties(_ring(b, h))
        assert p.length == pytest.approx(2 * (b + h), rel=1e-15)
        assert (p.x_g, p.y_g) == pytest.approx((0.0, 0.0), abs=1e-12)
        assert p.I_x == pytest.approx(b * h**2 / 2 + h**3 / 6, rel=1e-14)
        assert p.I_y == pytest.approx(h * b**2 / 2 + b**3 / 6, rel=1e-14)
        assert p.I_xy == pytest.approx(0.0, abs=1e-6)
        assert (p.proj_x, p.proj_y) == pytest.approx((2 * b, 2 * h), rel=1e-15)

    def test_a_single_segment_along_x(self):
        p = line_properties([((-3.0, 2.0), (5.0, 2.0))])
        assert (p.length, p.x_g, p.y_g) == pytest.approx((8.0, 1.0, 2.0), rel=1e-15)
        assert (p.I_x, p.I_y, p.I_xy) == pytest.approx((0.0, 8.0**3 / 12, 0.0), abs=1e-12)
        assert (p.proj_x, p.proj_y) == (8.0, 0.0)

    def test_a_diagonal_segment_has_a_product_moment(self):
        """x = y = t, dl = √2·dt: every second moment is √2·2a³/3."""
        a = 3.0
        p = line_properties([((-a, -a), (a, a))])
        expected = math.sqrt(2) * 2 * a**3 / 3
        assert (p.I_x, p.I_y, p.I_xy) == pytest.approx((expected, expected, expected), rel=1e-14)

    def test_an_open_u_moves_the_centroid_towards_its_closed_side(self):
        """Three sides of a 40 × 20 rectangle, open at +x: the classic edge-column section."""
        p = line_properties(
            [((20.0, -10.0), (-20.0, -10.0)), ((-20.0, -10.0), (-20.0, 10.0)), ((-20.0, 10.0), (20.0, 10.0))]
        )
        assert p.length == pytest.approx(100.0, rel=1e-15)
        # first moment about x = 0: two legs of 40 centred at 0, one side of 20 at -20
        assert p.x_g == pytest.approx(-20.0 * 20.0 / 100.0, rel=1e-15)
        assert p.y_g == pytest.approx(0.0, abs=1e-15)


class TestInvariances:
    SEGMENTS = [((0.0, 0.0), (4.0, 1.0)), ((4.0, 1.0), (3.0, 5.0)), ((3.0, 5.0), (-1.0, 3.0)), ((7.0, 7.0), (9.0, 6.0))]

    def test_moving_the_line_moves_only_the_centroid(self):
        base = line_properties(self.SEGMENTS)
        moved = line_properties([((x1 + 1e6, y1 - 2e6), (x2 + 1e6, y2 - 2e6)) for (x1, y1), (x2, y2) in self.SEGMENTS])
        assert (moved.x_g - 1e6, moved.y_g + 2e6) == pytest.approx((base.x_g, base.y_g), rel=1e-9)
        # the moments are taken about the centroid directly, so the far offset costs no precision
        assert (moved.I_x, moved.I_y, moved.I_xy) == pytest.approx((base.I_x, base.I_y, base.I_xy), rel=1e-9)

    @pytest.mark.parametrize("theta", [0.3, math.pi / 4, 2.0, -1.1])
    def test_turning_the_line_follows_the_rotation_of_axes(self, theta):
        base = line_properties(self.SEGMENTS)
        turned = line_properties(_rotate(self.SEGMENTS, theta))
        c, s = math.cos(theta), math.sin(theta)
        # y' = x·s + y·c, so ∫y'² = s²·I_y + c²·I_x + 2sc·I_xy; the polar moment does not change
        assert turned.I_x == pytest.approx(s * s * base.I_y + c * c * base.I_x + 2 * s * c * base.I_xy, rel=1e-12)
        assert turned.I_y == pytest.approx(c * c * base.I_y + s * s * base.I_x - 2 * s * c * base.I_xy, rel=1e-12)
        assert turned.I_x + turned.I_y == pytest.approx(base.I_x + base.I_y, rel=1e-12)
        assert turned.length == pytest.approx(base.length, rel=1e-14)

    def test_order_and_orientation_do_not_matter(self):
        base = line_properties(self.SEGMENTS)
        shuffled = [(b, a) for a, b in reversed(self.SEGMENTS)]
        _close(line_properties(shuffled), base)

    def test_splitting_a_segment_changes_nothing(self):
        base = line_properties(self.SEGMENTS)
        (x1, y1), (x2, y2) = self.SEGMENTS[0]
        split = [
            ((x1, y1), (x1 + 0.3 * (x2 - x1), y1 + 0.3 * (y2 - y1))),
            ((x1 + 0.3 * (x2 - x1), y1 + 0.3 * (y2 - y1)), (x2, y2)),
        ]
        _close(line_properties(split + self.SEGMENTS[1:]), base)

    def test_a_zero_length_segment_contributes_nothing(self):
        base = line_properties(self.SEGMENTS)
        _close(line_properties(self.SEGMENTS + [((2.0, 2.0), (2.0, 2.0))]), base)


class TestTangentTensor:
    """``Q = Σ Δ⊗Δ/ℓ``: the orientation of the line, which ACI's through-depth term needs."""

    SEGMENTS = TestInvariances.SEGMENTS

    def test_its_trace_is_the_length(self):
        p = line_properties(self.SEGMENTS)
        assert p.Q_xx + p.Q_yy == pytest.approx(p.length, rel=1e-14)

    def test_on_sides_along_the_axes_it_equals_the_projections(self):
        """Where every side runs along x or y, the tensor and the published |Δ| rule are the same numbers."""
        p = line_properties(_ring(500.0, 700.0))
        assert (p.Q_xx, p.Q_yy, p.Q_xy) == pytest.approx((p.proj_x, p.proj_y, 0.0), rel=1e-15, abs=1e-12)

    @pytest.mark.parametrize("theta", [0.3, math.pi / 4, 2.0, -1.1])
    def test_it_turns_with_the_axes_and_the_projections_do_not(self, theta):
        base = line_properties(self.SEGMENTS)
        turned = line_properties(_rotate(self.SEGMENTS, theta))
        c, s = math.cos(theta), math.sin(theta)
        # t'_x = c·t_x - s·t_y, so ∫t'_x² = c²·Q_xx + s²·Q_yy - 2sc·Q_xy
        assert turned.Q_xx == pytest.approx(c * c * base.Q_xx + s * s * base.Q_yy - 2 * s * c * base.Q_xy, rel=1e-12)
        assert turned.Q_xy == pytest.approx(
            s * c * (base.Q_xx - base.Q_yy) + (c * c - s * s) * base.Q_xy, rel=1e-12, abs=1e-12 * base.length
        )
        # the projections are not a tensor: their sum changes when the line turns
        assert turned.proj_x + turned.proj_y != pytest.approx(base.proj_x + base.proj_y, rel=1e-3)

    def test_a_diagonal_segment(self):
        p = line_properties([((0.0, 0.0), (3.0, 4.0))])
        assert (p.Q_xx, p.Q_yy, p.Q_xy) == pytest.approx((9 / 5, 16 / 5, 12 / 5), rel=1e-15)
        assert (p.proj_x, p.proj_y) == (3.0, 4.0)


def _rounded_ring(c_1: float, c_2: float, r: float, chords: int):
    """A c_1 × c_2 rectangle offset by r with rounded corners, each quarter circle as ``chords`` chords."""
    points = []
    for k, (sx, sy) in enumerate([(1, -1), (1, 1), (-1, 1), (-1, -1)]):
        for j in range(chords + 1):
            phi = (k - 1) * math.pi / 2 + j * (math.pi / 2) / chords
            points.append((sx * c_1 / 2 + r * math.cos(phi), sy * c_2 / 2 + r * math.sin(phi)))
    return [(points[i], points[(i + 1) % len(points)]) for i in range(len(points))]


class TestAbsoluteMoment:
    """``∫|e| dl``: EN 1992-1-1's W, checked against its own closed form."""

    def test_en_eq_6_41_for_an_interior_column(self):
        """W_1 = c_1²/2 + c_1·c_2 + 4·c_2·d + 16·d² + 2π·d·c_1, the chord error falling as 1/n²."""
        c_1, c_2, d = 400.0, 600.0, 200.0
        exact = c_1**2 / 2 + c_1 * c_2 + 4 * c_2 * d + 16 * d**2 + 2 * math.pi * d * c_1
        errors = []
        for chords in (8, 16, 32, 64, 128):
            w = absolute_moment(_rounded_ring(c_1, c_2, 2 * d, chords), (1.0, 0.0), (0.0, 0.0))
            errors.append(abs(w / exact - 1))
        assert errors[-1] < 1e-5  # 7.8e-6 at 128 chords per quarter
        for coarse, fine in zip(errors, errors[1:]):
            assert coarse / fine == pytest.approx(4.0, rel=0.02)

    def test_a_segment_crossing_the_axis_is_split_where_e_changes_sign(self):
        # e runs from -1 to 3 along a segment 4 long: ∫|e| = (1² + 3²)/2 = 5
        assert absolute_moment([((-1.0, 0.0), (3.0, 0.0))], (1.0, 0.0), (0.0, 0.0)) == pytest.approx(5.0, rel=1e-15)

    def test_the_direction_is_normalised(self):
        segs = _ring(40.0, 60.0)
        assert absolute_moment(segs, (3.0, 0.0), (0.0, 0.0)) == pytest.approx(
            absolute_moment(segs, (1.0, 0.0), (0.0, 0.0)), rel=1e-15
        )

    def test_a_zero_direction_is_refused(self):
        with pytest.raises(ValueError, match="non-zero"):
            absolute_moment(_ring(40.0, 60.0), (0.0, 0.0), (0.0, 0.0))


def test_the_integrals_agree_with_brute_force_quadrature():
    """Midpoint rule on 20 000 pieces per segment: independent of the closed forms."""
    segments = TestInvariances.SEGMENTS
    n = 20_000
    points = []
    for (x1, y1), (x2, y2) in segments:
        ell = math.hypot(x2 - x1, y2 - y1) / n
        points += [(x1 + (k + 0.5) / n * (x2 - x1), y1 + (k + 0.5) / n * (y2 - y1), ell) for k in range(n)]
    length = sum(w for _, _, w in points)
    x_g = sum(x * w for x, _, w in points) / length
    y_g = sum(y * w for _, y, w in points) / length
    p = line_properties(segments)
    assert p.I_x == pytest.approx(sum((y - y_g) ** 2 * w for _, y, w in points), rel=1e-8)
    assert p.I_y == pytest.approx(sum((x - x_g) ** 2 * w for x, _, w in points), rel=1e-8)
    assert p.I_xy == pytest.approx(sum((x - x_g) * (y - y_g) * w for x, y, w in points), rel=1e-8)


class TestRefusals:
    def test_no_segments(self):
        with pytest.raises(ValueError, match="at least one segment"):
            line_properties([])

    @pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
    def test_a_coordinate_that_is_not_finite(self, bad):
        with pytest.raises(ValueError, match="finite"):
            line_properties([((0.0, 0.0), (bad, 1.0))])

    def test_zero_total_length(self):
        with pytest.raises(ValueError, match="positive length"):
            line_properties([((1.0, 1.0), (1.0, 1.0))])


class TestExtentsAndVertices:
    """The span of a line along a direction, and the points where a linear field peaks."""

    U = [((20.0, -10.0), (-20.0, -10.0)), ((-20.0, -10.0), (-20.0, 10.0)), ((-20.0, 10.0), (20.0, 10.0))]

    def test_a_rectangle_spans_its_sides(self):
        segments = _ring(500.0, 700.0, x_0=100.0, y_0=-50.0)
        assert extents(segments, (1.0, 0.0)) == pytest.approx((-150.0, 350.0), rel=1e-15)
        assert extents(segments, (0.0, 1.0)) == pytest.approx((-400.0, 300.0), rel=1e-15)
        assert (width(segments, (1.0, 0.0)), width(segments, (0.0, 1.0))) == pytest.approx((500.0, 700.0), rel=1e-15)

    def test_an_open_u_spans_less_than_it_projects(self):
        """Two legs 40 long along x: the projection is 80, the width only 40.

        Half the projection is the span along the legs, where the line crosses
        every x value twice, and is wrong across them: the back face crosses
        every y value once, so there the projection is the span itself.
        """
        p = line_properties(self.U)
        assert (width(self.U, (1.0, 0.0)), width(self.U, (0.0, 1.0))) == (40.0, 20.0)
        assert (p.proj_x, p.proj_y) == (80.0, 20.0)
        assert p.proj_x / 2 == width(self.U, (1.0, 0.0))
        assert p.proj_y == width(self.U, (0.0, 1.0))

    def test_any_direction_and_its_length_do_not_matter(self):
        """Along the diagonal a 2 × 2 square spans its diagonal, 2√2; −n spans the same."""
        segments = _ring(2.0, 2.0)
        assert width(segments, (1.0, 1.0)) == pytest.approx(2 * math.sqrt(2), rel=1e-15)
        assert width(segments, (3.0, 3.0)) == pytest.approx(width(segments, (1.0, 1.0)), rel=1e-15)
        assert width(segments, (-1.0, -1.0)) == pytest.approx(width(segments, (1.0, 1.0)), rel=1e-15)

    def test_a_segment_spans_its_length_along_itself(self):
        assert width([((0.0, 0.0), (3.0, 4.0))], (3.0, 4.0)) == pytest.approx(5.0, rel=1e-15)
        assert width([((0.0, 0.0), (3.0, 4.0))], (-4.0, 3.0)) == pytest.approx(0.0, abs=1e-15)

    def test_the_vertices_of_a_ring_come_once_each_in_order(self):
        assert vertices(_ring(4.0, 2.0)) == ((-2.0, -1.0), (2.0, -1.0), (2.0, 1.0), (-2.0, 1.0))

    def test_the_vertices_of_an_open_line_include_its_ends(self):
        assert vertices(self.U) == ((20.0, -10.0), (-20.0, -10.0), (-20.0, 10.0), (20.0, 10.0))

    def test_separate_pieces_and_repeated_points(self):
        segments = [
            ((0.0, 0.0), (1.0, 0.0)),
            ((5.0, 5.0), (6.0, 5.0)),
            ((1.0, 0.0), (0.0, 0.0)),
            ((2.0, 2.0), (2.0, 2.0)),
        ]
        assert vertices(segments) == ((0.0, 0.0), (1.0, 0.0), (5.0, 5.0), (6.0, 5.0), (2.0, 2.0))

    def test_no_segments_and_no_direction_are_refused(self):
        with pytest.raises(ValueError, match="at least one segment"):
            extents([], (1.0, 0.0))
        with pytest.raises(ValueError, match="at least one segment"):
            vertices([])
        with pytest.raises(ValueError, match="non-zero"):
            width(_ring(4.0, 2.0), (0.0, 0.0))

    def test_a_coordinate_that_is_not_finite_is_refused(self):
        with pytest.raises(ValueError, match="finite"):
            extents([((0.0, 0.0), (math.inf, 1.0))], (1.0, 0.0))
