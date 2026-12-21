"""The contour around a rectangle, closed or running to free edges, against published closed forms.

The integrals are exact on the chords, so the published closed forms are met
to 1e-12 wherever the contour has no arcs; round corners converge as 1/n².
"""

import math

import pytest

from mento._geometry.contours import rectangle_offset
from mento._geometry.edges import FreeEdge
from mento._geometry.lines import absolute_moment, line_properties, width
from mento._geometry.regions import region_properties


def _edges(c_x: float, c_y: float, **distances: float) -> list:
    """Free edges by side, ``p_x=0`` for ``"+x"`` and ``m_y=5`` for ``"-y"``, measured from the face."""
    return [FreeEdge.from_face(key.replace("p_", "+").replace("m_", "-"), e, c_x, c_y) for key, e in distances.items()]


def _polygon_arc(radius: float, chords: int) -> float:
    """Length of a quarter circle drawn as ``chords`` chords with their ends on the arc."""
    return 2 * chords * radius * math.sin(math.pi / (4 * chords))


class TestTheClosedRing:
    C_X, C_Y, OFF = 400.0, 600.0, 100.0

    def test_straight_corners(self):
        """A 600 × 800 rectangle: I_x = b·h²/2 + h³/6 about the axis along x."""
        contour = rectangle_offset(self.C_X, self.C_Y, self.OFF, corners="straight")
        b, h = self.C_X + 2 * self.OFF, self.C_Y + 2 * self.OFF
        p = line_properties(contour.segments)
        assert p.length == pytest.approx(2 * (b + h), rel=1e-15)
        assert (p.x_g, p.y_g) == pytest.approx((0.0, 0.0), abs=1e-12)
        assert (p.I_x, p.I_y) == pytest.approx((b * h**2 / 2 + h**3 / 6, h * b**2 / 2 + b**3 / 6), rel=1e-14)
        assert (contour.pieces, contour.reached, contour.fits) == (1, (), True)
        assert len(contour.vertices) == 4
        assert contour.region == contour.vertices
        assert region_properties(contour.region).area == pytest.approx(b * h, rel=1e-15)

    @pytest.mark.parametrize("chords", [1, 4, 32])
    def test_round_corners(self, chords):
        """Four quarter circles of radius o around the corners, as chords with their ends on the arc."""
        contour = rectangle_offset(self.C_X, self.C_Y, self.OFF, corners="round", chords=chords)
        p = line_properties(contour.segments)
        assert p.length == pytest.approx(2 * (self.C_X + self.C_Y) + 4 * _polygon_arc(self.OFF, chords), rel=1e-14)
        assert (p.x_g, p.y_g) == pytest.approx((0.0, 0.0), abs=1e-12)
        assert len(contour.vertices) == 4 * (chords + 1)
        radii = [math.hypot(abs(x) - self.C_X / 2, abs(y) - self.C_Y / 2) for x, y in contour.vertices]
        assert radii == pytest.approx([self.OFF] * len(radii), rel=1e-14)
        # each quarter adds chords triangles of area o²·sin(π/2n)/2 to the rectangle and its four side strips
        area = (
            self.C_X * self.C_Y
            + 2 * self.OFF * (self.C_X + self.C_Y)
            + 2 * chords * self.OFF**2 * math.sin(math.pi / (2 * chords))
        )
        assert region_properties(contour.region).area == pytest.approx(area, rel=1e-14)

    def test_the_sides_of_a_round_ring_are_exactly_along_the_axes(self):
        contour = rectangle_offset(self.C_X, self.C_Y, self.OFF, corners="round", chords=7)
        assert line_properties(contour.segments).Q_xy == pytest.approx(0.0, abs=1e-9)
        assert max(x for x, _ in contour.vertices) == self.C_X / 2 + self.OFF
        assert min(y for _, y in contour.vertices) == -(self.C_Y / 2 + self.OFF)

    def test_a_zero_offset_is_the_rectangle_itself_whatever_the_corners(self):
        for corners in ("straight", "round"):
            contour = rectangle_offset(self.C_X, self.C_Y, 0.0, corners=corners)
            assert contour.vertices == ((200.0, -300.0), (200.0, 300.0), (-200.0, 300.0), (-200.0, -300.0))


# CRSI, "Design Guide on the ACI 318 Building Code Requirements for Structural
# Concrete", 2020, Table 5.11, p. 5-22 (PDF p. 159): section properties at d/2
# around a rectangular column flush with the edges, moment about x. c_1 is the
# column side along y, c_2 along x, and AB the side at y = -(c_1 + d)/2. The
# table prints closed forms, not numbers:
#   case 1, interior:  b_1 = c_1 + d,   b_2 = c_2 + d,   c_AB = b_1/2,
#                      J_c/c_AB = [b_1·d·(b_1 + 3·b_2) + d³]/3
#   case 2, edge ∥ y:  b_1 = c_1 + d,   b_2 = c_2 + d/2, c_AB = b_1/2,
#                      J_c/c_AB = [b_1·d·(b_1 + 6·b_2) + d³]/6
#   case 3, edge ∥ x:  b_1 = c_1 + d/2, b_2 = c_2 + d,   c_AB = b_1²/(2·b_1 + b_2),
#                      J_c/c_AB = [2·b_1²·d·(b_1 + 2·b_2) + d³·(2·b_1 + b_2)]/(6·b_1)
#   case 4, corner:    b_1 = c_1 + d/2, b_2 = c_2 + d/2, c_AB = b_1²/[2·(b_1 + b_2)],
#                      J_c/c_AB = [b_1²·d·(b_1 + 4·b_2) + d³·(b_1 + b_2)]/(6·b_1)
def _crsi_table_5_11(case: int, c_1: float, c_2: float, d: float) -> tuple:
    """``(c_AB, J_c)`` as printed in CRSI Table 5.11."""
    if case == 1:
        b_1, b_2 = c_1 + d, c_2 + d
        c_ab = b_1 / 2
        j_over_c = (b_1 * d * (b_1 + 3 * b_2) + d**3) / 3
    elif case == 2:
        b_1, b_2 = c_1 + d, c_2 + d / 2
        c_ab = b_1 / 2
        j_over_c = (b_1 * d * (b_1 + 6 * b_2) + d**3) / 6
    elif case == 3:
        b_1, b_2 = c_1 + d / 2, c_2 + d
        c_ab = b_1**2 / (2 * b_1 + b_2)
        j_over_c = (2 * b_1**2 * d * (b_1 + 2 * b_2) + d**3 * (2 * b_1 + b_2)) / (6 * b_1)
    else:
        b_1, b_2 = c_1 + d / 2, c_2 + d / 2
        c_ab = b_1**2 / (2 * (b_1 + b_2))
        j_over_c = (b_1**2 * d * (b_1 + 4 * b_2) + d**3 * (b_1 + b_2)) / (6 * b_1)
    return c_ab, j_over_c * c_ab


#: The flush free edges the legs run to in each case of the table.
REACH_5_11 = {1: (), 2: ("+x",), 3: ("+y",), 4: ("+x", "+y")}

#: (c_1, c_2, d): the four dimension sets the port checked Table 5.11 with.
DIMENSIONS_5_11 = [(40, 40, 20), (30, 60, 25), (70, 25, 12), (11.81, 11.81, 14.18)]


class TestCrsiTable511:
    @pytest.mark.parametrize("c_1, c_2, d", DIMENSIONS_5_11)
    @pytest.mark.parametrize("case", [1, 2, 3, 4])
    def test_the_centroid_and_the_ingredients_of_j_c(self, case, c_1, c_2, d):
        c_x, c_y = float(c_2), float(c_1)
        edges = [FreeEdge.from_face(side, 0.0, c_x, c_y) for side in REACH_5_11[case]]
        contour = rectangle_offset(c_x, c_y, d / 2, corners="straight", edges=edges, reach=REACH_5_11[case])
        p = line_properties(contour.segments)
        c_ab, j_c = _crsi_table_5_11(case, c_1, c_2, d)
        assert p.y_g + (c_1 + d) / 2 == pytest.approx(c_ab, rel=1e-12)
        # ACI's J_c about x, composed here only to check the ingredients:
        # d·∫(y - y_g)² dl plus the through-depth term d³/12 on the sides along y.
        assert d * p.I_x + d**3 / 12 * p.Q_yy == pytest.approx(j_c, rel=1e-12)
        assert (contour.reached, contour.fits) == (REACH_5_11[case], True)


class TestCrsiEquation512:
    """CRSI 2020, Eq. 5.12, p. 5-18 (PDF p. 155): an edge column set back x from the edge.

    b_o = 2·(x + c_1 + d/2) + (c_2 + d) with legs to the edge, while x ≤ c_2/2 + d;
    the closed 2·(c_1 + d) + 2·(c_2 + d) beyond. c_1 is the side across the edge.
    """

    C_1, C_2, D = 500.0, 400.0, 200.0  # the U and the ring tie at x = c_2/2 + d = 400

    @pytest.mark.parametrize("x", [0.0, 150.0, 399.0, 400.0, 401.0, 900.0])
    def test_the_legs_are_shorter_exactly_while_x_is_below_c_2_over_2_plus_d(self, x):
        edges = _edges(self.C_1, self.C_2, p_x=x)
        u = rectangle_offset(self.C_1, self.C_2, self.D / 2, corners="straight", edges=edges, reach=("+x",))
        ring = rectangle_offset(self.C_1, self.C_2, self.D / 2, corners="straight", edges=edges)
        b_u = line_properties(u.segments).length
        b_ring = line_properties(ring.segments).length
        assert b_u == pytest.approx(2 * (x + self.C_1 + self.D / 2) + (self.C_2 + self.D), rel=1e-15)
        assert b_ring == pytest.approx(2 * (self.C_1 + self.D) + 2 * (self.C_2 + self.D), rel=1e-15)
        assert (b_u < b_ring) is (x < self.C_2 / 2 + self.D)
        assert ring.fits is (x >= self.D / 2)


class TestEnW1:
    """EN 1992-1-1:2004 W_1 = ∫|e| dl over u_1 at 2d, round corners: the chord error falls as 1/n²."""

    C_1, C_2, D = 400.0, 600.0, 200.0

    def _errors(self, build, direction, exact):
        errors = []
        for chords in (8, 16, 32, 64, 128):
            contour = build(chords)
            p = line_properties(contour.segments)
            # e from the centroid of the perimeter: EN 6.4.3(4), p. 103
            w = absolute_moment(contour.segments, direction, (p.x_g, p.y_g))
            errors.append(abs(w / exact - 1))
        return errors

    def test_eq_6_41_for_an_interior_column(self):
        """Eq. (6.41), p. 102: W_1 = c_1²/2 + c_1·c_2 + 4·c_2·d + 16·d² + 2π·d·c_1, c_1 along the eccentricity."""
        c_1, c_2, d = self.C_1, self.C_2, self.D
        exact = c_1**2 / 2 + c_1 * c_2 + 4 * c_2 * d + 16 * d**2 + 2 * math.pi * d * c_1
        errors = self._errors(lambda n: rectangle_offset(c_1, c_2, 2 * d, corners="round", chords=n), (1.0, 0.0), exact)
        assert errors[-1] < 1e-5
        for coarse, fine in zip(errors, errors[1:]):
            assert coarse / fine == pytest.approx(4.0, rel=0.02)

    def test_eq_6_45_for_an_edge_column_with_legs_to_the_edge(self):
        """Eq. (6.45), p. 103: W_1 = c_2²/4 + c_1·c_2 + 4·c_1·d + 8·d² + π·d·c_2, about the axis across the edge.

        c_1 is the side across the edge and c_2 the side along it; the column is
        flush with the edge and u_1 is the Fig. 6.15 perimeter, legs and two arcs.
        """
        c_1, c_2, d = self.C_1, self.C_2, self.D
        exact = c_2**2 / 4 + c_1 * c_2 + 4 * c_1 * d + 8 * d**2 + math.pi * d * c_2
        edges = _edges(c_1, c_2, p_x=0.0)

        def build(n):
            return rectangle_offset(c_1, c_2, 2 * d, corners="round", chords=n, edges=edges, reach=("+x",))

        errors = self._errors(build, (0.0, 1.0), exact)
        assert errors[-1] < 1e-5
        for coarse, fine in zip(errors, errors[1:]):
            assert coarse / fine == pytest.approx(4.0, rel=0.02)


class TestFreeEdges:
    C_X, C_Y, OFF = 400.0, 600.0, 100.0

    def _build(self, corners, reach=(), chords=32, **distances):
        edges = _edges(self.C_X, self.C_Y, **distances)
        return rectangle_offset(self.C_X, self.C_Y, self.OFF, corners=corners, chords=chords, edges=edges, reach=reach)

    @pytest.mark.parametrize("corners", ["straight", "round"])
    def test_an_edge_exactly_at_the_offset(self, corners):
        """The ring touches the edge and still fits; the legs end where the ring's corners were."""
        ring = self._build(corners, p_x=self.OFF)
        legs = self._build(corners, reach=("+x",), p_x=self.OFF)
        assert ring.fits and legs.fits
        assert max(x for x, _ in ring.vertices) == self.C_X / 2 + self.OFF
        side = (
            self.C_Y + 2 * self.OFF
            if corners == "straight"
            else self.C_Y + 2 * _polygon_arc(self.OFF, 32) - 2 * self.OFF
        )
        assert line_properties(legs.segments).length == pytest.approx(
            line_properties(ring.segments).length - side, rel=1e-14
        )
        if corners == "straight":
            assert region_properties(legs.region).area == pytest.approx(region_properties(ring.region).area, rel=1e-15)

    @pytest.mark.parametrize("corners", ["straight", "round"])
    def test_an_edge_closer_than_the_offset(self, corners):
        """The ring would cross it, so it does not fit; the legs stop at the edge line."""
        e = self.OFF / 2
        ring = self._build(corners, p_x=e)
        legs = self._build(corners, reach=("+x",), p_x=e)
        assert not ring.fits
        assert legs.fits
        assert max(x for x, _ in legs.vertices) == self.C_X / 2 + e

    def test_a_straight_u_and_its_region(self):
        e = 250.0
        u = self._build("straight", reach=("+x",), p_x=e)
        x_far, x_near, y = self.C_X / 2 + e, -(self.C_X / 2 + self.OFF), self.C_Y / 2 + self.OFF
        assert u.segments == (
            ((x_far, y), (x_near, y)),
            ((x_near, y), (x_near, -y)),
            ((x_near, -y), (x_far, -y)),
        )
        assert (u.pieces, u.reached, u.fits) == (1, ("+x",), True)
        assert u.vertices == ((x_far, y), (x_near, y), (x_near, -y), (x_far, -y))
        region = region_properties(u.region)
        assert (region.area, region.x_c, region.y_c) == pytest.approx(
            ((x_far - x_near) * 2 * y, (x_far + x_near) / 2, 0.0), rel=1e-15, abs=1e-12
        )

    def test_round_legs_leave_the_face_straight_and_meet_the_edge_square(self):
        """EN Fig. 6.15: arcs only at the corners away from the edge."""
        u = self._build("round", reach=("+x",), chords=4, p_x=0.0)
        edge_x = self.C_X / 2
        at_edge = [s for s in u.segments if edge_x in (s[0][0], s[1][0])]
        assert len(at_edge) == 2
        assert all(a[1] == b[1] for a, b in at_edge)  # legs along x, perpendicular to the edge
        # one straight side at -x, two arcs of 4 chords, two legs from the face to the edge
        assert len(u.segments) == 1 + 2 * 4 + 2
        assert line_properties(u.segments).length == pytest.approx(
            self.C_Y + 2 * _polygon_arc(self.OFF, 4) + 2 * self.C_X, rel=1e-15
        )

    @pytest.mark.parametrize("corners, arcs", [("straight", 0), ("round", 1)])
    def test_a_corner_runs_to_two_edges_as_one_l(self, corners, arcs):
        corner = self._build(corners, reach=("+x", "+y"), chords=4, p_x=30.0, p_y=50.0)
        assert (corner.pieces, corner.reached, corner.fits) == (1, ("+x", "+y"), True)
        assert len(corner.segments) == 2 + 4 * arcs
        region = region_properties(corner.region)
        x_near, y_near = self.C_X / 2 + self.OFF, self.C_Y / 2 + self.OFF
        full = (self.C_X / 2 + 30.0 + x_near) * (self.C_Y / 2 + 50.0 + y_near)
        # the round corner cuts the square o × o less the polygon of 4 triangles o²·sin(π/8)/2
        cut = 0.0 if corners == "straight" else self.OFF**2 - 4 * self.OFF**2 * math.sin(math.pi / 8) / 2
        assert region.area == pytest.approx(full - cut, rel=1e-14)

    def test_opposite_edges_leave_two_pieces(self):
        both = self._build("round", reach=("+x", "-x"), p_x=10.0, m_x=20.0)
        assert (both.pieces, both.reached) == (2, ("+x", "-x"))
        assert len(both.segments) == 2  # every corner is next to a reached edge: no arcs
        assert width(both.segments, (1.0, 0.0)) == pytest.approx(self.C_X + 30.0, rel=1e-15)
        assert region_properties(both.region).area == pytest.approx(
            (self.C_X + 30.0) * (self.C_Y + 2 * self.OFF), rel=1e-15
        )

    def test_three_edges_leave_one_side(self):
        three = self._build("round", reach=("+x", "-x", "+y"), p_x=0.0, m_x=0.0, p_y=0.0)
        assert three.segments == (((-200.0, -400.0), (200.0, -400.0)),)
        assert three.pieces == 1

    def test_a_reached_edge_does_not_excuse_another_that_cuts_the_contour(self):
        legs = self._build("straight", reach=("+x",), p_x=500.0, p_y=self.OFF / 2)
        assert not legs.fits

    @pytest.mark.parametrize("corners", ["straight", "round"])
    def test_minus_x_mirrors_plus_x(self, corners):
        plus = self._build(corners, reach=("+x",), p_x=70.0)
        minus = self._build(corners, reach=("-x",), m_x=70.0)
        p, m = line_properties(plus.segments), line_properties(minus.segments)
        assert (m.length, m.x_g, m.I_x, m.I_y) == pytest.approx((p.length, -p.x_g, p.I_x, p.I_y), rel=1e-14)


class TestRefusals:
    @pytest.mark.parametrize("c_x, c_y, offset", [(0.0, 1.0, 1.0), (1.0, math.inf, 1.0), (1.0, 1.0, -1.0)])
    def test_sizes(self, c_x, c_y, offset):
        with pytest.raises(ValueError, match="finite"):
            rectangle_offset(c_x, c_y, offset, corners="straight")

    def test_an_unknown_corner_style(self):
        with pytest.raises(ValueError, match="'straight' or 'round'"):
            rectangle_offset(1.0, 1.0, 1.0, corners="mitre")

    @pytest.mark.parametrize("chords", [0, -3, 2.0, True])
    def test_chords_that_are_not_a_positive_integer(self, chords):
        with pytest.raises(ValueError, match="integer >= 1"):
            rectangle_offset(1.0, 1.0, 1.0, corners="round", chords=chords)

    def test_reaching_a_side_with_no_edge(self):
        with pytest.raises(ValueError, match="no free edge is declared"):
            rectangle_offset(4.0, 6.0, 1.0, corners="straight", edges=_edges(4.0, 6.0, p_x=0.0), reach=("+y",))

    def test_reaching_an_unknown_side_or_a_bare_string(self):
        with pytest.raises(ValueError, match="Unknown side"):
            rectangle_offset(4.0, 6.0, 1.0, corners="straight", reach=("x+",))
        with pytest.raises(ValueError, match="collection of sides"):
            rectangle_offset(4.0, 6.0, 1.0, corners="straight", edges=_edges(4.0, 6.0, p_x=0.0), reach="+x")

    def test_two_edges_on_one_side(self):
        edges = _edges(4.0, 6.0, p_x=0.0) + _edges(4.0, 6.0, p_x=3.0)
        with pytest.raises(ValueError, match="Two free edges"):
            rectangle_offset(4.0, 6.0, 1.0, corners="straight", edges=edges)

    def test_an_edge_through_the_rectangle(self):
        with pytest.raises(ValueError, match="passes through the rectangle"):
            rectangle_offset(4.0, 6.0, 1.0, corners="straight", edges=[FreeEdge((1.5, 0.0), (-1.0, 0.0), "+x")])

    def test_something_that_is_not_a_free_edge(self):
        with pytest.raises(TypeError, match="must be FreeEdge"):
            rectangle_offset(4.0, 6.0, 1.0, corners="straight", edges=[("+x", 0.0)])

    def test_all_four_sides_reached(self):
        edges = _edges(4.0, 6.0, p_x=0.0, m_x=0.0, p_y=0.0, m_y=0.0)
        with pytest.raises(ValueError, match="all four sides"):
            rectangle_offset(4.0, 6.0, 1.0, corners="straight", edges=edges, reach=("+x", "-x", "+y", "-y"))
