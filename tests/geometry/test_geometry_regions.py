"""The integrals over a region in plan, against closed forms."""

import pytest

from mento._geometry.regions import region_properties


class TestRegion:
    def test_a_rectangle(self):
        r = region_properties([(0.0, 0.0), (4.0, 0.0), (4.0, 2.0), (0.0, 2.0)])
        assert (r.area, r.x_c, r.y_c) == pytest.approx((8.0, 2.0, 1.0), rel=1e-15)

    def test_orientation_does_not_matter(self):
        cw = region_properties([(0.0, 0.0), (0.0, 3.0), (6.0, 0.0)])
        ccw = region_properties([(0.0, 0.0), (6.0, 0.0), (0.0, 3.0)])
        assert (cw.area, cw.x_c, cw.y_c) == pytest.approx((ccw.area, ccw.x_c, ccw.y_c), rel=1e-15)
        assert (ccw.area, ccw.x_c, ccw.y_c) == pytest.approx((9.0, 2.0, 1.0), rel=1e-15)

    def test_an_l_shaped_region(self):
        """A 4 × 4 square less its 2 × 2 top-right quarter: area 12, centroid pulled to (5/3, 5/3)."""
        r = region_properties([(0.0, 0.0), (4.0, 0.0), (4.0, 2.0), (2.0, 2.0), (2.0, 4.0), (0.0, 4.0)])
        assert (r.area, r.x_c, r.y_c) == pytest.approx((12.0, 5 / 3, 5 / 3), rel=1e-15)

    def test_a_degenerate_region_is_refused(self):
        with pytest.raises(ValueError, match="no area"):
            region_properties([(0.0, 0.0), (1.0, 1.0), (2.0, 2.0)])
