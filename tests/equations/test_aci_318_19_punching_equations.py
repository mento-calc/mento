"""ACI 318-19 two-way (punching) shear equations, checked by hand and against published numbers.

Each case is either a hand evaluation of the printed clause or a number printed
in a published calculation, cited with document, page and the digits as
printed. Nothing here imports pint or builds a critical section: the section
properties the equations need (lengths, line second moments, the tangent
tensor) are worked out by hand in each test, so this file checks the equations
and nothing else.

Sources:

- ACI 318-19 SI and in-lb editions. Page numbers are the printed ones; the PDF
  page is two more (Table 22.6.5.2: printed p. 416, PDF p. 418).
- CRSI, *Design Guide on the ACI 318 Building Code Requirements for Structural
  Concrete* (2020). Printed page "5-n" is PDF page 137 + n.
- ACI 421.1R-92, App. B (p. 421.1R-11).
- ETABS 23.2.0 punching reports of JPR's validation models
  (``MEN_PUNZ/validaciones/etabs``): an oracle per calculation path, with the
  differences it is known to carry named where they appear.
"""

import math

import pytest

from mento.codes.aci_318_19.equations import punching as eq
from mento.codes.aci_318_19.equations import shear as shear_eq


# ---------------------------------------------------------------------------
# §22.6.4.1 critical section offset, and lambda_s (Eq. 22.5.5.1.3)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("d, expected", [(200.0, 100.0), (360.0, 180.0), (8.25, 4.125)])
def test_critical_section_offset_is_half_the_depth(d, expected):
    assert eq.critical_section_offset(d) == expected


def test_crsi_5_13_edge_section_width():
    # CRSI Ex. 5.13, Fig. 5.60 (p. 5-128): b1 = c1 + d/2 = 24.0 + 8.25/2 = 28.13 in (printed, rounded).
    assert 24.0 + eq.critical_section_offset(8.25) == pytest.approx(28.13, abs=0.005)


def test_size_effect_factor_is_the_one_way_function():
    # Note (i) of Table 22.6.5.2 points to Eq. 22.5.5.1.3: the same function, not a copy of it.
    assert eq.size_effect_factor is shear_eq.size_effect_factor


@pytest.mark.parametrize(
    "d, is_imperial, expected",
    [
        # SI: sqrt(2/(1 + 0.004*360)) = sqrt(2/2.44) = 0.905357
        (360.0, False, math.sqrt(2 / 2.44)),
        # in-lb, CRSI Ex. 5.13 (p. 5-129): sqrt(2/(1 + 8.25/10)) = 1.047, printed "1.1 > 1.0, use 1.0"
        (8.25, True, 1.0),
        # in-lb, ETABS A1 (d = 6.5 in): printed "λs = 1"
        (6.5, True, 1.0),
    ],
)
def test_size_effect_factor_for_slabs(d, is_imperial, expected):
    assert eq.size_effect_factor(d, is_imperial=is_imperial) == pytest.approx(expected, rel=1e-12)


def test_etabs_si_size_effect_factor_is_the_inch_formula():
    """Expected difference, not a tolerance: ETABS' SI model prints λs = 0.91.

    COL_CENTRAL_ACI.pdf p. 1 (d = 360 mm). The SI formula gives 0.9054; ETABS
    evaluates the in-lb one with d in inches, sqrt(2/(1 + 14.17/10)) = 0.9096.
    Both round to the printed 0.91; only the second reproduces the v_c that
    ETABS prints for the same model.
    """
    si = eq.size_effect_factor(360.0)
    inch = eq.size_effect_factor(360.0 / 25.4, is_imperial=True)
    assert round(si, 2) == round(inch, 2) == 0.91
    assert inch / si == pytest.approx(1.00468, rel=2e-5)  # the factor, as quoted to 6 digits


# ---------------------------------------------------------------------------
# alpha_s — §22.6.5.3 with R22.6.5.3; beta — Table 22.6.5.2 note (ii)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "continuous_sides, expected",
    [
        (4, 40.0),  # interior
        (3, 30.0),  # edge: CRSI Ex. 5.13 (p. 5-128) prints "αs = 30"
        (2, 20.0),  # corner: ETABS A1 (p. 1) prints "αs = 20"
    ],
)
def test_location_factor_counts_the_continuous_sides(continuous_sides, expected):
    assert eq.location_factor(continuous_sides) == expected


@pytest.mark.parametrize("continuous_sides", [0, 1, 5])
def test_location_factor_refuses_a_count_the_clause_has_no_value_for(continuous_sides):
    with pytest.raises(ValueError, match="22.6.5.3"):
        eq.location_factor(continuous_sides)


@pytest.mark.parametrize(
    "side_1, side_2, expected",
    [
        (24.0, 24.0, 1.0),  # CRSI Ex. 5.13 (p. 5-128): "β = 24.0/24.0 = 1.0"
        (600.0, 300.0, 2.0),
        (300.0, 600.0, 2.0),  # the order of the sides does not matter
    ],
)
def test_side_ratio_is_long_over_short(side_1, side_2, expected):
    assert eq.side_ratio(side_1, side_2) == expected


@pytest.mark.parametrize("side_1, side_2", [(0.0, 300.0), (300.0, -1.0)])
def test_side_ratio_refuses_a_side_that_is_not_positive(side_1, side_2):
    with pytest.raises(ValueError, match="positive"):
        eq.side_ratio(side_1, side_2)


# ---------------------------------------------------------------------------
# v_c — Table 22.6.5.2, as each edition prints it (printed p. 416, PDF p. 418)
# ---------------------------------------------------------------------------

SQRT_30 = math.sqrt(30.0)  # 5.477226 MPa^0.5
SQRT_4000 = math.sqrt(4000.0)  # 63.2456 psi^0.5


@pytest.mark.parametrize(
    "beta, alpha_s, d, b_0, governing",
    [
        # (a) 0.33 governs: square interior column, beta = 1, alpha_s*d/b_o = 40*200/2000 = 4.
        (1.0, 40.0, 200.0, 2000.0, 0.33),
        # (b) governs at beta = 3: 0.17 + 0.33/3 = 0.28 < 0.33 and < 0.17 + 0.083*4 = 0.502.
        (3.0, 40.0, 200.0, 2000.0, 0.17 + 0.33 / 3),
        # (c) governs on a long corner perimeter: 0.17 + 0.083*20*200/4000 = 0.253.
        (1.0, 20.0, 200.0, 4000.0, 0.17 + 0.083 * 20 * 200 / 4000),
    ],
    ids=["a", "b", "c"],
)
def test_concrete_shear_stress_si(beta, alpha_s, d, b_0, governing):
    got = eq.concrete_shear_stress(30.0, beta, alpha_s, d, b_0, 1.0, 1.0)
    assert got == pytest.approx(governing * SQRT_30, rel=1e-12)


@pytest.mark.parametrize(
    "beta, alpha_s, d, b_0, printed_sum, factored",
    [
        # (b), beta = 3: printed 0.17 + 0.33/3 = 0.2800; the factored 0.17*(1 + 2/3) would be 0.2833.
        (3.0, 40.0, 200.0, 2000.0, 0.28, 0.17 * (1 + 2 / 3)),
        # (c), alpha_s*d/b_o = 1: printed 0.17 + 0.083 = 0.253; the factored 0.083*(2 + 1) would be 0.249.
        (1.0, 20.0, 200.0, 4000.0, 0.253, 0.083 * 3),
    ],
    ids=["b", "c"],
)
def test_si_edition_prints_b_and_c_as_sums(beta, alpha_s, d, b_0, printed_sum, factored):
    """The SI edition does not factor (b) and (c): the sum it prints is the one coded."""
    got = eq.concrete_shear_stress(30.0, beta, alpha_s, d, b_0, 1.0, 1.0) / SQRT_30
    assert got == pytest.approx(printed_sum, rel=1e-12)
    assert got != pytest.approx(factored, rel=1e-3)


@pytest.mark.parametrize(
    "beta, alpha_s, d, b_0, governing",
    [
        (1.0, 40.0, 10.0, 100.0, 4.0),  # (a): 4 < 2 + 4 = 6 and < 2 + 40*10/100 = 6
        (4.0, 40.0, 10.0, 100.0, 3.0),  # (b): 2 + 4/4 = 3
        (1.0, 20.0, 6.0, 120.0, 3.0),  # (c): 2 + 20*6/120 = 3
    ],
    ids=["a", "b", "c"],
)
def test_concrete_shear_stress_in_lb(beta, alpha_s, d, b_0, governing):
    got = eq.concrete_shear_stress(4000.0, beta, alpha_s, d, b_0, 1.0, 1.0, is_imperial=True)
    assert got == pytest.approx(governing * SQRT_4000, rel=1e-12)


@pytest.mark.parametrize(
    "f_c, is_imperial, expected_root",
    [
        (30.0, False, math.sqrt(30.0)),  # below the limit: unchanged
        (80.0, False, 8.3),  # §22.6.3.1 (SI p. 412): sqrt(f'c) <= 8.3 MPa
        (12_000.0, True, 100.0),  # in-lb p. 412: sqrt(f'c) <= 100 psi
        # ETABS A1 p. 1 prints "f'c = min(f'c, 100) = min(76.168, 100) = 76.17": unchanged
        (5801.51, True, 76.168),
    ],
)
def test_the_root_of_f_c_is_limited_for_v_c(f_c, is_imperial, expected_root):
    limited = eq.max_concrete_strength_for_two_way_shear(f_c, is_imperial=is_imperial)
    assert math.sqrt(limited) == pytest.approx(expected_root, abs=5e-4)


def test_concrete_shear_stress_scales_with_both_lambdas():
    full = eq.concrete_shear_stress(30.0, 1.0, 40.0, 200.0, 2000.0, 1.0, 1.0)
    reduced = eq.concrete_shear_stress(30.0, 1.0, 40.0, 200.0, 2000.0, 0.8, 0.75)
    assert reduced == pytest.approx(0.8 * 0.75 * full, rel=1e-12)


def test_crsi_5_13_edge_column():
    """CRSI Ex. 5.13, p. 5-128: f'c = 4,000 psi (p. 5-126), beta = 1, alpha_s = 30, b_o = 88.5 in.

    Printed: phi*v_c = least of 189.7 / 284.6 / 227.5 psi, so 189.7 psi, (a).
    """
    v_c = eq.concrete_shear_stress(4000.0, 1.0, 30.0, 8.25, 88.5, 1.0, 1.0, is_imperial=True)
    assert round(0.75 * v_c, 1) == 189.7


def test_etabs_a1_corner_column():
    """ETABS A1 corner, TEST_aci_impreial-A1-Level3.pdf pp. 1-2.

    f'c = 5801.51 psi, beta = 1, alpha_s = 20, d = 6.5 in, b_o = 42.52 in.
    Printed: "min (304.671, 457.006, 385.209) 0.75 = 228.5 lb/in²".
    """
    v_c = eq.concrete_shear_stress(5801.51, 1.0, 20.0, 6.5, 42.52, 1.0, 1.0, is_imperial=True)
    assert round(v_c, 3) == 304.671
    assert round(0.75 * v_c, 1) == 228.5


def test_etabs_si_interior_is_the_in_lb_table_converted():
    """Expected difference, not a tolerance: ETABS' SI model evaluates the in-lb table.

    COL_CENTRAL_ACI.pdf pp. 1-2: 300 x 300 mm, d = 360 mm, f'c = 30 MPa, b_o = 2640 mm,
    printed "min (1.655, 2.482, 3.084)". Its (a) is 4*lambda_s*sqrt(f'c [psi]) converted to
    MPa, with lambda_s from d in inches. The SI table prints 0.33 and lambda_s from d in mm,
    so mento's v_c is 1.1 % lower: 1.00648 from the coefficient times 1.00468 from lambda_s.
    """
    psi_per_mpa = 145.0377
    lambda_s_inch = eq.size_effect_factor(360.0 / 25.4, is_imperial=True)
    etabs_a = 4 * lambda_s_inch * math.sqrt(30.0 * psi_per_mpa) / psi_per_mpa
    assert round(etabs_a, 3) == 1.655

    ours = eq.concrete_shear_stress(30.0, 1.0, 40.0, 360.0, 2640.0, eq.size_effect_factor(360.0), 1.0)
    assert etabs_a / ours == pytest.approx(1.00648 * 1.00468, rel=5e-5)  # the two factors, as quoted to 6 digits


# ---------------------------------------------------------------------------
# gamma_f — Eq. (8.4.2.2.2); gamma_v — Eq. (8.4.4.2.2); v_uv — §22.6.1.4
# ---------------------------------------------------------------------------


def test_gamma_f_is_0_6_for_a_square_section():
    # 1/(1 + 2/3) = 0.6, and gamma_v = 0.4: the 60/40 split of Hanson and Hanson (R8.4.4.2.2).
    gamma_f = eq.moment_fraction_by_flexure(500.0, 500.0)
    assert gamma_f == pytest.approx(0.6, rel=1e-12)
    assert eq.moment_fraction_by_shear(gamma_f) == pytest.approx(0.4, rel=1e-12)


def test_crsi_5_13_gamma_v():
    # CRSI Ex. 5.13, p. 5-128: b1 = 28.13, b2 = 32.25 in, printed "γv = 1 − 0.62 = 0.38".
    gamma_f = eq.moment_fraction_by_flexure(28.13, 32.25)
    assert round(gamma_f, 2) == 0.62
    assert round(eq.moment_fraction_by_shear(gamma_f), 2) == 0.38


def test_etabs_b1_edge_gamma_v_per_axis():
    """ETABS B1 edge, TEST_aci_impreial-B1-Level3.pdf p. 1: printed Gamma v2 = 0.383, Gamma v3 = 0.417.

    18 x 18 in column, d = 6.5 in, free edge at -y with the face 0.01 in inside it
    (b_o = 2*21.26 + 24.5 = 67.02 in, as printed). The section is 21.26 in along y
    and 24.5 in along x. The moment about x (axis 2) spans along y, so its b_1 is 21.26.
    """
    along_x, along_y = 18 + 6.5, 18 + 3.25 + 0.01
    assert 2 * along_y + along_x == pytest.approx(67.02, rel=1e-12)
    gamma_v_x = eq.moment_fraction_by_shear(eq.moment_fraction_by_flexure(along_y, along_x))
    gamma_v_y = eq.moment_fraction_by_shear(eq.moment_fraction_by_flexure(along_x, along_y))
    assert round(gamma_v_x, 3) == 0.383
    assert round(gamma_v_y, 3) == 0.417


@pytest.mark.parametrize("b_1, b_2", [(0.0, 500.0), (500.0, -1.0)])
def test_gamma_f_refuses_a_width_that_is_not_positive(b_1, b_2):
    with pytest.raises(ValueError, match="positive"):
        eq.moment_fraction_by_flexure(b_1, b_2)


def test_crsi_5_13_direct_stress():
    # CRSI Ex. 5.13, p. 5-128: V = 80.8 kip on A_c = 730.2 in² (b_o = 2*28.13 + 32.25 = 88.51, d = 8.25),
    # printed "80,800/730.2 ... = 110.7".
    assert round(eq.direct_shear_stress(80_800.0, 88.51, 8.25), 1) == 110.7


def test_direct_stress_keeps_the_sign_of_the_shear():
    assert eq.direct_shear_stress(-100_000.0, 2000.0, 200.0) == pytest.approx(-0.25, rel=1e-12)


# ---------------------------------------------------------------------------
# J_c — three named rules for R8.4.4.2.3
#
# The line integrals are worked out by hand for sections whose sides run along
# x or y, with the parallel-axis theorem per side: a side of length L along y,
# whose midpoint sits e from the centroid in y, adds L³/12 + L*e² to
# I_x = ∫(y - y_G)² dl; a side along x adds L*e². Along y, Δy²/ℓ = |Δy| = L.
# The moment is about x, so b1 (the side of the lever arm) runs along y.
# ---------------------------------------------------------------------------


def _crsi_table_5_11(case: int, b1: float, b2: float, d: float) -> tuple[float, float, float]:
    """I_x, Q_yy and the printed J_c (CRSI Table 5.11, p. 5-22) of one case.

    J_c is the table's J_c/c_AB times c_AB, as printed. b1 runs along y.
    """
    if case == 1:  # interior: two sides of b1 along y, two of b2 along x at +-b1/2
        I_x = 2 * b1**3 / 12 + 2 * b2 * (b1 / 2) ** 2
        Q_yy = 2 * b1
        c_AB = b1 / 2
        J_c = (b1 * d * (b1 + 3 * b2) + d**3) / 3 * c_AB
    elif case == 2:  # edge, bending parallel to the edge: one side of b1 along y, two of b2 at +-b1/2
        I_x = b1**3 / 12 + 2 * b2 * (b1 / 2) ** 2
        Q_yy = b1
        c_AB = b1 / 2
        J_c = (b1 * d * (b1 + 6 * b2) + d**3) / 6 * c_AB
    elif case == 3:  # edge, bending perpendicular to it: two sides of b1 along y, one of b2 at AB
        c_AB = b1**2 / (2 * b1 + b2)
        I_x = 2 * (b1**3 / 12 + b1 * (b1 / 2 - c_AB) ** 2) + b2 * c_AB**2
        Q_yy = 2 * b1
        J_c = (2 * b1**2 * d * (b1 + 2 * b2) + d**3 * (2 * b1 + b2)) / (6 * b1) * c_AB
    else:  # corner: one side of b1 along y, one of b2 at AB
        c_AB = b1**2 / (2 * (b1 + b2))
        I_x = b1**3 / 12 + b1 * (b1 / 2 - c_AB) ** 2 + b2 * c_AB**2
        Q_yy = b1
        J_c = (b1**2 * d * (b1 + 4 * b2) + d**3 * (b1 + b2)) / (6 * b1) * c_AB
    return I_x, Q_yy, J_c


@pytest.mark.parametrize("case", [1, 2, 3, 4])
@pytest.mark.parametrize("b1, b2, d", [(28.125, 32.25, 8.25), (660.0, 500.0, 360.0), (21.26, 24.5, 6.5)])
def test_tensor_rule_reproduces_crsi_table_5_11(case, b1, b2, d):
    I_x, Q_yy, J_c = _crsi_table_5_11(case, b1, b2, d)
    J_x, _, _ = eq.polar_moments_tensor(d, I_x, 1.0, 0.0, 1.0, Q_yy, 0.0)
    assert J_x == pytest.approx(J_c, rel=1e-12)


@pytest.mark.parametrize("c1, c2, d", [(300.0, 500.0, 200.0), (500.0, 300.0, 200.0), (24.0, 24.0, 8.25)])
def test_tensor_rule_reproduces_r8_4_4_2_3_interior(c1, c2, d):
    """R8.4.4.2.3 (SI p. 108): J_c = d(c1+d)³/6 + (c1+d)d³/6 + d(c2+d)(c1+d)²/2."""
    b1, b2 = c1 + d, c2 + d
    I_x, Q_yy, _ = _crsi_table_5_11(1, b1, b2, d)
    J_x, _, _ = eq.polar_moments_tensor(d, I_x, 1.0, 0.0, 1.0, Q_yy, 0.0)
    assert J_x == pytest.approx(d * b1**3 / 6 + b1 * d**3 / 6 + d * b2 * b1**2 / 2, rel=1e-12)


def test_etabs_si_interior_j():
    # COL_CENTRAL_ACI.pdf p. 1: 300 x 300 mm, d = 360 mm, printed "Section Inertia I 22 = 7413120 cm⁴".
    I_x, Q_yy, _ = _crsi_table_5_11(1, 660.0, 660.0, 360.0)
    J_x, _, _ = eq.polar_moments_tensor(360.0, I_x, 1.0, 0.0, 1.0, Q_yy, 0.0)
    assert J_x / 1e4 == pytest.approx(7_413_120, abs=0.5)


def test_etabs_b1_edge_j_both_axes():
    """ETABS B1 edge, TEST_aci_impreial-B1-Level3.pdf p. 1: printed I 22 = 22799.66, I 33 = 50000.78 in⁴.

    d = 6.5 in; the section is 21.26 in along y (to the free edge at -y) and 24.5 in along x.
    About x the moment bends it perpendicular to the edge (Table 5.11 case 3, b1 = 21.26);
    about y, parallel to it (case 2, b1 = 24.5).
    """
    I_x, Q_yy, _ = _crsi_table_5_11(3, 21.26, 24.5, 6.5)
    I_y, Q_xx, _ = _crsi_table_5_11(2, 24.5, 21.26, 6.5)
    J_x, J_y, J_xy = eq.polar_moments_tensor(6.5, I_x, I_y, 0.0, Q_xx, Q_yy, 0.0)
    assert J_x == pytest.approx(22_799.66, rel=1e-5)
    assert J_y == pytest.approx(50_000.78, rel=1e-5)
    assert J_xy == 0.0


def test_crsi_5_13_j_over_c():
    # CRSI Ex. 5.13, p. 5-128: Table 5.11 case 3, b1 = 28.13, b2 = 32.25, d = 8.25, printed "Jc/cAB = 7,460 in.³".
    b1, b2, d = 28.13, 32.25, 8.25
    I_x, Q_yy, _ = _crsi_table_5_11(3, b1, b2, d)
    J_x, _, _ = eq.polar_moments_tensor(d, I_x, 1.0, 0.0, 1.0, Q_yy, 0.0)
    assert round(J_x / (b1**2 / (2 * b1 + b2)), -1) == 7460


# The ETABS A1 corner: 18 x 18 in column whose faces sit 0.01 in inside the two free edges
# (-x and -y), d = 6.5 in. The section is an L of two equal legs, l = 12.25 + 9.01 = 21.26 in,
# meeting at C = (12.25, 12.25) from the column centroid (b_o = 2l = 42.52 in, as printed).
# Each leg's midpoint is l/2 from C, so the centroid G is C - (l/4, l/4), and about G:
#   leg along x at y = l/4, midpoint x = -l/4:  I_x += l*(l/4)^2            I_xy += l*(-l/4)*(l/4)
#   leg along y at x = l/4, midpoint y = -l/4:  I_x += l^3/12 + l*(l/4)^2   I_xy += l*(l/4)*(-l/4)
# so I_x = I_y = 5l^3/24, I_xy = -l^3/8, Q_xx = Q_yy = l, Q_xy = 0, proj_x = proj_y = l.
A1_LEG = 21.26
A1_D = 6.5
A1_I = 5 * A1_LEG**3 / 24
A1_I_XY = -(A1_LEG**3) / 8


def test_etabs_a1_corner_j():
    # TEST_aci_impreial-A1-Level3.pdf p. 1: printed "I 22 = 13499.08 in⁴", "I 33 = 13499.08 in⁴" and
    # "I 23 = 0 in⁴": ETABS sets I23 to zero at corners (its manual, p. 2-25), though the L has one.
    J_x, J_y, J_xy = eq.polar_moments_tensor(A1_D, A1_I, A1_I, A1_I_XY, A1_LEG, A1_LEG, 0.0)
    assert J_x == pytest.approx(13_499.08, rel=1e-5)
    assert J_y == J_x
    assert J_xy == pytest.approx(-A1_D * A1_LEG**3 / 8, rel=1e-12)  # -7807.5 in⁴


def test_tensor_and_projected_rules_agree_when_every_side_runs_along_an_axis():
    # On the A1 L every side runs along x or y, so Δy²/ℓ = |Δy| and ΔxΔy/ℓ = 0: the same three numbers.
    tensor = eq.polar_moments_tensor(A1_D, A1_I, A1_I, A1_I_XY, A1_LEG, A1_LEG, 0.0)
    projected = eq.polar_moments_projected(A1_D, A1_I, A1_I, A1_I_XY, A1_LEG, A1_LEG)
    assert tensor == pytest.approx(projected, rel=1e-15)


def test_tensor_and_projected_rules_differ_on_inclined_sides():
    """A square of side s turned 45 degrees: each side has |Δx| = |Δy| = s/√2.

    Q_xx = Q_yy = 4*(s/√2)²/s = 2s, and Q_xy = 0 (the four sides alternate in sign);
    Σ|Δx| = Σ|Δy| = 4s/√2 = 2√2*s. The plan integrals are the same for both rules.
    """
    s, d, I_plan, I_xy = 500.0, 200.0, 1.0e8, 0.0
    J_x_t, J_y_t, _ = eq.polar_moments_tensor(d, I_plan, I_plan, I_xy, 2 * s, 2 * s, 0.0)
    J_x_p, J_y_p, _ = eq.polar_moments_projected(d, I_plan, I_plan, I_xy, 2 * math.sqrt(2) * s, 2 * math.sqrt(2) * s)
    assert J_x_p - J_x_t == pytest.approx(d**3 / 12 * (2 * math.sqrt(2) - 2) * s, rel=1e-9)
    assert J_y_p - J_y_t == pytest.approx(J_x_p - J_x_t, rel=1e-12)


def test_only_the_tensor_rule_puts_a_d3_term_in_j_xy():
    # One side of length L at 45 degrees: Δx = Δy = L/√2, so Q_xx = Q_yy = Q_xy = L/2 and |Δx| = |Δy| = L/√2.
    L, d, I_plan, I_xy = 300.0, 200.0, 1.0e7, 2.0e6
    _, _, J_xy_t = eq.polar_moments_tensor(d, I_plan, I_plan, I_xy, L / 2, L / 2, L / 2)
    _, _, J_xy_p = eq.polar_moments_projected(d, I_plan, I_plan, I_xy, L / math.sqrt(2), L / math.sqrt(2))
    assert J_xy_t - J_xy_p == pytest.approx(d**3 / 12 * L / 2, rel=1e-12)
    assert J_xy_p == d * I_xy


def test_plan_rule_is_the_tensor_rule_without_the_d3_term():
    I_x, Q_yy, _ = _crsi_table_5_11(1, 660.0, 500.0, 360.0)
    J_x_plan, J_y_plan, J_xy_plan = eq.polar_moments_plan(360.0, I_x, 2.0e8, 3.0e7)
    J_x_tensor, _, _ = eq.polar_moments_tensor(360.0, I_x, 2.0e8, 3.0e7, 1.0, Q_yy, 0.0)
    assert J_x_tensor - J_x_plan == pytest.approx(360.0**3 / 12 * Q_yy, rel=1e-12)
    assert (J_y_plan, J_xy_plan) == (360.0 * 2.0e8, 360.0 * 3.0e7)


# ---------------------------------------------------------------------------
# v_u — the linear field of §8.4.4.2.3, coupled and uncoupled, and the governing vertex
# ---------------------------------------------------------------------------

# The A1 L, its three vertices about the centroid G: the inner corner C, and the two leg ends
# at the free edges.
A1_VERTICES = [(A1_LEG / 4, A1_LEG / 4), (-3 * A1_LEG / 4, A1_LEG / 4), (A1_LEG / 4, -3 * A1_LEG / 4)]
KIP_FT = 12_000.0  # lb·in


# ETABS A1 corner, TEST_aci_impreial-A1-Level3.pdf p. 1, as printed: V = 25.994 kip,
# b_o = 42.52 in, d = 6.5 in, Gamma v2 = Gamma v3 = 0.4, Moment M u2 = 44.4542 kip-ft,
# Moment M u3 = -44.7095 kip-ft (already at the section's centroid), I 22 = I 33 = 13499.08 in⁴.
# ETABS axis 2 is x and axis 3 is y; its Mu3 loads the -x side, so M_sc_y takes the opposite sign.
A1_V_UV = 25_994.0 / (42.52 * 6.5)
A1_MOMENTS = (0.4, 44.4542 * KIP_FT, 0.4, 44.7095 * KIP_FT)  # gamma_v_x, M_sc_x, gamma_v_y, M_sc_y
A1_J_PRINTED = 13_499.08


def test_etabs_a1_uncoupled_stress_is_the_printed_one():
    # Printed p. 2: "Max Design Shear Stress = 262.56 lb/in²". ETABS takes I23 = 0 at corners.
    stresses = [
        eq.shear_stress_uncoupled(A1_V_UV, *A1_MOMENTS, A1_J_PRINTED, A1_J_PRINTED, x, y) for x, y in A1_VERTICES
    ]
    assert round(eq.governing_shear_stress(stresses), 2) == 262.56
    assert eq.governing_shear_stress(stresses) == stresses[0]  # at the inner corner C


def test_etabs_a1_coupled_stress_with_the_l_product_term():
    """The same section and loads with the L's own J_xy = d*(-l³/8) = -7807.5 in⁴.

    About 493.7 psi, x1.88 the printed value. This number is computed, not printed:
    the redesign research (followup_2, §5, row "ETABS A1") gives 493.72156 with J from the
    geometry (13499.0786 in⁴); ETABS prints no coupled stress at a corner.
    """
    J_xy = A1_D * A1_I_XY
    stresses = [
        eq.shear_stress_coupled(A1_V_UV, *A1_MOMENTS, A1_J_PRINTED, A1_J_PRINTED, J_xy, x, y) for x, y in A1_VERTICES
    ]
    assert eq.governing_shear_stress(stresses) == pytest.approx(493.72, abs=0.01)
    assert eq.governing_shear_stress(stresses) == stresses[0]


@pytest.mark.parametrize(
    "V, M, printed",
    [
        (62_100.0, 112.7, 154.0),  # 1.2D + QE + 0.5L, p. 5-129: "= 85.1 + 68.9 = 154.0 psi"
        (80_800.0, 112.1, 179.2),  # 1.2D + 1.6L, p. 5-128: "= 110.7 + 68.5 = 179.2 psi"
    ],
    ids=["seismic", "gravity"],
)
def test_crsi_5_13_edge_column_stress(V, M, printed):
    """CRSI Ex. 5.13: v = V/A_c + gamma_v*M_sc*c_AB/J_c with A_c = 730.2 in², J_c/c_AB = 7,460 in³, gamma_v = 0.38.

    gamma_v is used rounded, as CRSI does. The edge is at +y, so AB, the face away
    from it, sits at y = -c_AB and a negative moment about x loads it.
    62,100/730.2 is 85.04, which CRSI prints as 85.1: hence the 0.1 psi tolerance.
    """
    b1, b2, d = 28.13, 32.25, 8.25
    c_AB = b1**2 / (2 * b1 + b2)
    J_x = 7460.0 * c_AB
    v_uv = eq.direct_shear_stress(V, 2 * b1 + b2, d)
    # M_sc_y = 0 and x = 0, so J_y does not enter; it only has to be positive.
    v_u = eq.shear_stress_uncoupled(v_uv, 0.38, -M * KIP_FT, 0.38, 0.0, J_x, J_x, 0.0, -c_AB)
    assert v_u == pytest.approx(printed, abs=0.1)
    assert eq.shear_stress_coupled(v_uv, 0.38, -M * KIP_FT, 0.38, 0.0, J_x, J_x, 0.0, 0.0, -c_AB) == v_u


def test_positive_moments_raise_the_stress_on_plus_y_and_plus_x():
    """Moments the column applies to the slab: +M_x loads +y, +M_y loads +x."""
    J = 1.0e10
    only_M_x = [eq.shear_stress_coupled(1.0, 0.4, 1.0e8, 0.4, 0.0, J, J, 0.0, 0.0, y) for y in (300.0, -300.0)]
    only_M_y = [eq.shear_stress_coupled(1.0, 0.4, 0.0, 0.4, 1.0e8, J, J, 0.0, x, 0.0) for x in (300.0, -300.0)]
    assert only_M_x[0] > 1.0 > only_M_x[1]
    assert only_M_y[0] > 1.0 > only_M_y[1]


def _returned_by_the_walls(stress, d: float) -> tuple[float, float, float]:
    """V, M_x, M_y the vertical stresses give back on the A1 L, integrated exactly.

    v is linear along each leg, so ∫v dl = ℓ(v1 + v2)/2 and ∫y*v dl = ℓ[y1(2v1 + v2) + y2(v1 + 2v2)]/6.
    M_x = ∫y*v dA and M_y = ∫x*v dA: each moment is positive when it loads its positive side.
    """
    corner, end_x, end_y = A1_VERTICES
    V = M_x = M_y = 0.0
    for (x1, y1), (x2, y2) in [(end_x, corner), (corner, end_y)]:
        v1, v2 = stress(x1, y1), stress(x2, y2)
        V += d * A1_LEG * (v1 + v2) / 2
        M_x += d * A1_LEG * (y1 * (2 * v1 + v2) + y2 * (v1 + 2 * v2)) / 6
        M_y += d * A1_LEG * (x1 * (2 * v1 + v2) + x2 * (v1 + 2 * v2)) / 6
    return V, M_x, M_y


def test_only_the_coupled_field_gives_back_the_moments_it_carries():
    """On the A1 L with J = d*I (no d³ term), the vertical stresses must return V and gamma_v*M exactly.

    The coupled field does; the uncoupled one, which ignores J_xy, gives back less than half.
    """
    J_x, J_y, J_xy = eq.polar_moments_plan(A1_D, A1_I, A1_I, A1_I_XY)
    V, M_x, M_y = 25_994.0, 44.4542 * KIP_FT, 44.7095 * KIP_FT
    v_uv = eq.direct_shear_stress(V, 2 * A1_LEG, A1_D)

    coupled = _returned_by_the_walls(
        lambda x, y: eq.shear_stress_coupled(v_uv, 0.4, M_x, 0.4, M_y, J_x, J_y, J_xy, x, y), A1_D
    )
    assert coupled == pytest.approx((V, 0.4 * M_x, 0.4 * M_y), rel=1e-12)

    uncoupled = _returned_by_the_walls(
        lambda x, y: eq.shear_stress_uncoupled(v_uv, 0.4, M_x, 0.4, M_y, J_x, J_y, x, y), A1_D
    )
    assert uncoupled[0] == pytest.approx(V, rel=1e-12)
    assert abs(uncoupled[1]) < 0.5 * abs(0.4 * M_x)
    assert abs(uncoupled[2]) < 0.5 * abs(0.4 * M_y)


@pytest.mark.parametrize(
    "rule",
    [
        lambda: eq.polar_moments_tensor(A1_D, A1_I, A1_I, A1_I_XY, A1_LEG, A1_LEG, 0.0),
        lambda: eq.polar_moments_projected(A1_D, A1_I, A1_I, A1_I_XY, A1_LEG, A1_LEG),
    ],
)
def test_a_d3_rule_returns_v_exactly_and_the_moments_short(rule):
    """The d³ term is not a line integral of the in-plane lever arm, so the moments come back short.

    On the A1 L the two d³ rules give the same J here (every side runs along
    an axis), and the field returns 0.9143 of gamma_v*M_x and 0.9147 of
    gamma_v*M_y: about 9 % short. V is exact, as with :func:`polar_moments_plan`.
    """
    J_x, J_y, J_xy = rule()
    V, M_x, M_y = 25_994.0, 44.4542 * KIP_FT, 44.7095 * KIP_FT
    v_uv = eq.direct_shear_stress(V, 2 * A1_LEG, A1_D)

    got = _returned_by_the_walls(
        lambda x, y: eq.shear_stress_coupled(v_uv, 0.4, M_x, 0.4, M_y, J_x, J_y, J_xy, x, y), A1_D
    )
    assert got[0] == pytest.approx(V, rel=1e-12)
    assert got[1] / (0.4 * M_x) == pytest.approx(0.91433, abs=5e-6)
    assert got[2] / (0.4 * M_y) == pytest.approx(0.91469, abs=5e-6)


@pytest.mark.parametrize(
    "J_x, J_y, J_xy",
    [
        (0.0, 1.0e8, 0.0),  # a straight section along x: nothing to lever a moment about x
        (1.0e8, 1.0e8, 1.0e8),  # J_x*J_y = J_xy²
        (1.0e8, -1.0e8, 0.0),  # not a section at all
    ],
)
def test_a_singular_system_is_refused_by_name(J_x, J_y, J_xy):
    with pytest.raises(ValueError, match="singular"):
        eq.shear_stress_coupled(1.0, 0.4, 1.0e7, 0.4, 1.0e7, J_x, J_y, J_xy, 100.0, 100.0)


def test_the_uncoupled_field_refuses_a_zero_j_too():
    with pytest.raises(ValueError, match="singular"):
        eq.shear_stress_uncoupled(1.0, 0.4, 1.0e7, 0.4, 0.0, 0.0, 1.0e8, 0.0, 100.0)


@pytest.mark.parametrize(
    "stresses, governing",
    [
        ([1.0, -3.0, 2.0], -3.0),  # the largest in magnitude, with its sign
        ([0.5, 2.5, -1.0], 2.5),
        ([3.0, -3.0], 3.0),  # a tie keeps the first
    ],
)
def test_governing_shear_stress_is_the_largest_magnitude_signed(stresses, governing):
    assert eq.governing_shear_stress(stresses) == governing


def test_governing_shear_stress_needs_a_vertex():
    with pytest.raises(ValueError, match="8.4.4.2.1"):
        eq.governing_shear_stress([])
