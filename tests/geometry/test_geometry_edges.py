"""Free edges as lines: a point, the normal into the slab, and the side they face."""

import dataclasses
import math

import pytest

from mento._geometry.edges import SIDES, FreeEdge

C_X, C_Y = 400.0, 600.0


class TestFromTheFace:
    def test_plus_x_is_the_line_beyond_the_face_with_the_slab_behind(self):
        edge = FreeEdge.from_face("+x", 150.0, C_X, C_Y)
        assert edge == FreeEdge((350.0, 0.0), (-1.0, 0.0), "+x")
        assert edge.origin_distance == 350.0
        assert edge.beyond((350.0, 1e6)) == 0.0  # on the line, however far along it
        assert edge.beyond((400.0, 0.0)) == 50.0  # out of the slab
        assert edge.beyond((0.0, 0.0)) == -350.0  # the column centroid is inside

    @pytest.mark.parametrize(
        "side, point, inward",
        [
            ("+x", (250.0, 0.0), (-1.0, 0.0)),
            ("-x", (-250.0, 0.0), (1.0, 0.0)),
            ("+y", (0.0, 350.0), (0.0, -1.0)),
            ("-y", (0.0, -350.0), (0.0, 1.0)),
        ],
    )
    def test_each_side_measures_from_its_own_face(self, side, point, inward):
        """50 beyond each face: 200 + 50 along x, 300 + 50 along y."""
        edge = FreeEdge.from_face(side, 50.0, C_X, C_Y)
        assert (edge.point, edge.inward, edge.side) == (point, inward, side)
        assert edge.origin_distance == pytest.approx(math.hypot(*point), rel=1e-15)

    @pytest.mark.parametrize("side", SIDES)
    def test_a_flush_edge_runs_along_the_face(self, side):
        edge = FreeEdge.from_face(side, 0.0, C_X, C_Y)
        corners = [(sx * C_X / 2, sy * C_Y / 2) for sx in (-1, 1) for sy in (-1, 1)]
        # two corners of the column lie on the edge, the other two inside the slab
        assert sorted(edge.beyond(corner) for corner in corners) == [-C_X if "x" in side else -C_Y] * 2 + [0.0] * 2

    def test_no_coordinate_is_negative_zero(self):
        edge = FreeEdge.from_face("+y", 10.0, C_X, C_Y)
        assert math.copysign(1.0, edge.point[0]) == 1.0

    def test_it_is_a_frozen_value(self):
        edge = FreeEdge.from_face("-y", 10.0, C_X, C_Y)
        assert edge == FreeEdge.from_face("-y", 10.0, C_X, C_Y)
        with pytest.raises(dataclasses.FrozenInstanceError):
            edge.side = "+y"  # type: ignore[misc]


class TestRefusals:
    @pytest.mark.parametrize("side", ["x+", "+X", "top", "", "+z"])
    def test_an_unknown_side(self, side):
        with pytest.raises(ValueError, match="Unknown side"):
            FreeEdge.from_face(side, 0.0, C_X, C_Y)

    @pytest.mark.parametrize("distance", [-1e-9, -50.0, math.nan, math.inf])
    def test_a_distance_that_is_negative_or_not_finite(self, distance):
        with pytest.raises(ValueError, match="finite and >= 0"):
            FreeEdge.from_face("+x", distance, C_X, C_Y)

    @pytest.mark.parametrize("c_x, c_y", [(0.0, C_Y), (C_X, -1.0), (math.nan, C_Y), (C_X, math.inf)])
    def test_column_sides_that_are_not_positive_or_not_finite(self, c_x, c_y):
        with pytest.raises(ValueError, match="column sides"):
            FreeEdge.from_face("+x", 0.0, c_x, c_y)

    @pytest.mark.parametrize("inward", [(0.6, 0.8), (-math.sqrt(0.5), math.sqrt(0.5)), (-1.0, 1e-9)])
    def test_an_edge_not_parallel_to_the_faces_is_refused_by_name(self, inward):
        norm = math.hypot(*inward)
        with pytest.raises(NotImplementedError, match="not parallel to the column faces"):
            FreeEdge((300.0, 0.0), (inward[0] / norm, inward[1] / norm), "+x")

    def test_an_inward_normal_that_is_not_unit(self):
        with pytest.raises(ValueError, match="unit vector"):
            FreeEdge((300.0, 0.0), (-2.0, 0.0), "+x")

    def test_a_side_that_disagrees_with_the_normal(self):
        """An edge on +x with the slab on its +x side would face away from the column."""
        with pytest.raises(ValueError, match="side '\\+x'"):
            FreeEdge((300.0, 0.0), (1.0, 0.0), "+x")

    @pytest.mark.parametrize("point", [(math.nan, 0.0), (0.0, math.inf)])
    def test_a_point_that_is_not_finite(self, point):
        with pytest.raises(ValueError, match="finite coordinates"):
            FreeEdge(point, (-1.0, 0.0), "+x")
