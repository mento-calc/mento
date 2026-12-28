"""EN 1992-1-1 punching equations, §6.4 and §9.4.3, against values worked by hand."""

import math

import pytest

from mento.codes.en_1992_2004.equations import punching as eq


class TestPerimeters:
    def test_offsets_are_multiples_of_d(self) -> None:
        assert eq.control_perimeter_offset(245.0) == 490.0
        assert eq.opening_reach(245.0) == 1470.0
        assert eq.outer_offset(245.0) == 367.5
        assert eq.outer_gap(245.0) == 490.0
        assert eq.mean_effective_depth(250.0, 240.0) == 245.0

    def test_the_reduced_side_is_the_least_of_1_5d_and_half_the_column(self) -> None:
        assert eq.reduced_side_length(400.0, 200.0) == 200.0
        assert eq.reduced_side_length(900.0, 200.0) == 300.0

    @pytest.mark.parametrize(
        ("position", "u_0"),
        # Eq. (6.53) with c1 = 400, c2 = 600 and d = 200: 3d = 600 is under 2·c1 and under c1 + c2.
        [("interior", 2000.0), ("edge", 1200.0), ("corner", 600.0)],
    )
    def test_column_perimeter(self, position: str, u_0: float) -> None:
        assert eq.column_perimeter(position, 2000.0, 400.0, 600.0, 200.0) == u_0

    def test_a_small_column_counts_whole(self) -> None:
        assert eq.column_perimeter("edge", 800.0, 200.0, 200.0, 200.0) == 600.0
        assert eq.column_perimeter("corner", 800.0, 200.0, 200.0, 200.0) == 400.0


class TestLongSupports:
    """Jiménez Montoya, §22.13.1 c)."""

    def test_a_support_up_to_twice_as_long_counts_whole(self) -> None:
        assert eq.corner_stretches(600.0, 300.0, 200.0) == (300.0, 150.0)

    def test_twice_the_short_side(self) -> None:
        # 2·b1 = min(300, 2.8·245 = 686) = 300; 2·a1 = min(1200, 600, 5.6·245 - 300 = 1072) = 600.
        assert eq.corner_stretches(1200.0, 300.0, 245.0) == (300.0, 150.0)

    def test_a_thick_wall_is_bound_by_the_depth(self) -> None:
        # 2·b1 = min(1000, 686) = 686; 2·a1 = min(2000, 1372 - 686) = 686.
        assert eq.corner_stretches(math.inf, 1000.0, 245.0) == pytest.approx((343.0, 343.0))


class TestDemand:
    @pytest.mark.parametrize(
        ("ratio", "k"), [(0.2, 0.45), (0.5, 0.45), (0.75, 0.525), (1.0, 0.6), (1.5, 0.65), (2.5, 0.75), (9.0, 0.8)]
    )
    def test_table_6_1_goes_straight_between_its_values(self, ratio: float, k: float) -> None:
        assert eq.moment_share(ratio) == pytest.approx(k)

    def test_the_share_at_an_edge_takes_the_larger_reading(self) -> None:
        assert eq.edge_moment_share(400.0, 400.0) == pytest.approx(0.45)
        # 600/(2·400) = 0.75 against 400/(2·600) = 0.33.
        assert eq.edge_moment_share(400.0, 600.0) == eq.edge_moment_share(600.0, 400.0) == pytest.approx(0.525)

    def test_eccentricity_factor(self) -> None:
        # k = 0.6, e = 125 mm, u1 = 5000 mm, W1 = 2.5e6 mm²: 0.6·125·5000/2.5e6 = 0.15.
        term = eq.eccentricity_term(0.6, -125.0, 5000.0, 2.5e6)
        assert term == pytest.approx(0.15)
        assert eq.eccentricity_factor(term) == pytest.approx(1.15)
        assert eq.eccentricity_factor(0.3, 0.4) == pytest.approx(1.5)
        assert eq.eccentricity_factor() == 1.0

    def test_reduced_perimeter_factor(self) -> None:
        assert eq.reduced_perimeter_factor(3000.0, 2500.0) == pytest.approx(1.2)
        assert eq.reduced_perimeter_factor(3000.0, 2500.0, 0.1) == pytest.approx(1.3)

    @pytest.mark.parametrize(
        ("position", "beta"),
        [("interior", 1.15), ("edge", 1.4), ("corner", 1.5), ("wall_end", 1.35), ("wall_corner", 1.2)],
    )
    def test_approximate_factors(self, position: str, beta: float) -> None:
        assert eq.approximate_eccentricity_factor(position) == beta

    def test_design_shear_stress(self) -> None:
        assert eq.design_shear_stress(800e3, 1.15, 5000.0, 200.0) == pytest.approx(0.92)


class TestResistance:
    def test_size_effect(self) -> None:
        assert eq.size_effect_factor(200.0) == 2.0
        assert eq.size_effect_factor(100.0) == 2.0
        assert eq.size_effect_factor(800.0) == pytest.approx(1.5)

    def test_reinforcement_ratio(self) -> None:
        assert eq.reinforcement_ratio(0.004, 0.009) == pytest.approx(0.006)
        assert eq.reinforcement_ratio(0.03, 0.03) == 0.02

    def test_concrete_shear_stress(self) -> None:
        # 0.12·2·(100·0.01·27)^(1/3) = 0.24·3 = 0.72, over v_min = 0.035·2^1.5·√27 = 0.514.
        assert eq.concrete_shear_stress(2.0, 0.01, 27.0) == pytest.approx(0.72)
        assert eq.min_shear_stress(2.0, 27.0) == pytest.approx(0.5144, abs=1e-4)
        assert eq.concrete_shear_stress(2.0, 0.0, 27.0) == eq.min_shear_stress(2.0, 27.0)
        assert eq.concrete_shear_stress(2.0, 0.01, 27.0, sigma_cp=1.0) == pytest.approx(0.82)
        assert eq.concrete_shear_stress(2.0, 0.01, 27.0, gamma_c=1.2) == pytest.approx(0.90)

    def test_a_closer_perimeter_resists_more(self) -> None:
        assert eq.closer_perimeter_factor(200.0, 200.0) == 2.0
        assert eq.closer_perimeter_factor(400.0, 200.0) == 1.0

    def test_max_shear_stress(self) -> None:
        # ν = 0.6·(1 - 30/250) = 0.528 and f_cd = 20: 0.4·0.528·20.
        assert eq.max_shear_stress(30.0) == pytest.approx(4.224)

    def test_effective_steel_stress(self) -> None:
        assert eq.effective_steel_stress(245.0, 434.8) == pytest.approx(311.25)
        assert eq.effective_steel_stress(245.0, 300.0) == 300.0

    def test_reinforced_shear_stress(self) -> None:
        # 0.75·0.5 + 1.5·500·300/(150·5000) = 0.375 + 0.3, under 1.5·0.5.
        assert eq.reinforced_shear_stress(0.5, 500.0, 150.0, 300.0, 5000.0) == pytest.approx(0.675)
        assert eq.reinforced_shear_stress(0.5, 5000.0, 150.0, 300.0, 5000.0) == pytest.approx(0.75)

    def test_the_steel_asked_for_gives_the_stress_back(self) -> None:
        A_sw = eq.required_steel_area(0.70, 0.5, 150.0, 300.0, 5000.0)
        assert eq.reinforced_shear_stress(0.5, A_sw, 150.0, 300.0, 5000.0) == pytest.approx(0.70)
        assert eq.required_steel_area(0.30, 0.5, 150.0, 300.0, 5000.0) == 0.0

    def test_outer_perimeter(self) -> None:
        assert eq.outer_perimeter(800e3, 1.15, 0.5, 200.0) == pytest.approx(9200.0)


class TestDetailing:
    def test_limits_with_d(self) -> None:
        assert eq.first_row_limits(200.0) == pytest.approx((60.0, 100.0))
        assert eq.max_radial_spacing(200.0) == 150.0
        assert eq.max_tangential_spacing(200.0, inside=True) == 300.0
        assert eq.max_tangential_spacing(200.0, inside=False) == 400.0
        assert eq.min_slab_depth() == 200.0

    def test_min_leg_area(self) -> None:
        # Eq. (9.11) with vertical legs: 1.5·A/(s_r·s_t) ≥ 0.08·√25/500 = 0.0008.
        assert eq.min_leg_area(150.0, 300.0, 25.0, 500.0) == pytest.approx(0.0008 * 150 * 300 / 1.5)

    def test_anchorage_length(self) -> None:
        # f_bd = 2.25·0.7·3.0/1.5 = 3.15 in good bond; Ø12 at 435 MPa: 3·435/3.15 = 414.3.
        assert eq.anchorage_length(12.0, 435.0, 3.0, 250.0) == pytest.approx(414.29, abs=0.01)
        assert eq.anchorage_length(12.0, 435.0, 3.0, 300.0) == pytest.approx(414.29 / 0.7, abs=0.02)
