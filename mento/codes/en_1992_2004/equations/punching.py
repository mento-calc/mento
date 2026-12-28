"""Punching shear equations of EN 1992-1-1:2004 §6.4, with the amendment A1:2014.

Per ADR-0005 these are free functions over plain floats, in N, mm, MPa
(= N/mm²) and N·mm. Unlike ACI 318-19, EN publishes one set of coefficients, so
no function here takes an ``imperial`` flag. The coefficients are the
recommended ones: a National Annex may change them.

Geometry — where the control perimeter runs, how long it is, and what an
opening or a free edge removes from it — is not here; it belongs to the element
(see :mod:`mento.punching_placement`), which hands this module lengths already
computed. The two rules that say how much of a perimeter counts are here,
because they are the code's: :func:`reduced_side_length` and
:func:`corner_stretches`.
"""

from __future__ import annotations

import math

#: k of Table 6.1 against c_1/c_2.
_TABLE_6_1 = ((0.5, 0.45), (1.0, 0.60), (2.0, 0.70), (3.0, 0.80))

#: β with no analysis of the moments, for braced structures whose adjacent spans differ by 25 % at most.
_APPROXIMATE_BETA = {
    "interior": 1.15,
    "edge": 1.40,
    "corner": 1.50,
    "wall_end": 1.35,
    "wall_corner": 1.20,
}


# ---------------------------------------------------------------------------
# Control perimeters — §6.4.2
# ---------------------------------------------------------------------------


def control_perimeter_offset(d: float) -> float:
    """Distance from the column face to the basic control perimeter u_1, EN 1992-1-1 §6.4.2(1).

    Args:
        d: mean effective depth [mm].

    Returns:
        The offset [mm]. Twice the effective depth, against ACI's d/2.
    """
    return 2 * d


def opening_reach(d: float) -> float:
    """Distance from the loaded area within which an opening counts, EN 1992-1-1 §6.4.2(3).

    Args:
        d: mean effective depth [mm].

    Returns:
        The distance to the edge of the opening [mm].
    """
    return 6 * d


def mean_effective_depth(d_y: float, d_z: float) -> float:
    """d_eff, the mean of the two orthogonal effective depths, EN 1992-1-1 §6.4.2(1), Eq. (6.32).

    Args:
        d_y: effective depth of the reinforcement in y [mm].
        d_z: effective depth of the reinforcement in z [mm].

    Returns:
        d_eff [mm].
    """
    return (d_y + d_z) / 2


def reduced_side_length(c: float, d: float) -> float:
    """How much of a side square to a free edge the reduced perimeter u_1* keeps, EN 1992-1-1 Fig. 6.20.

    Args:
        c: side of the column square to the edge [mm].
        d: mean effective depth [mm].

    Returns:
        The stretch from the inner face of the column [mm].
    """
    return min(1.5 * d, 0.5 * c)


def corner_stretches(a_0: float, b_0: float, d: float) -> tuple[float, float]:
    """How much of each side of a long support counts from its corners.

    The shear of a long support concentrates at its corners. EN 1992-1-1 leaves
    it to the designer; this is the rule of Jiménez Montoya, Hormigón Armado,
    15th ed., §22.13.1 c) and Fig. 22.18, for a_0 > 2·b_0::

        2·a_1 ≤ min(a_0, 2·b_0, 5.6·d − 2·b_1)        2·b_1 ≤ min(b_0, 2.8·d)

    The figure draws the contour at 1.5d. Here the stretches go on the contour
    at 2d, the one Eq. (6.47) is calibrated for.

    Args:
        a_0: long side of the support [mm]; infinite for a wall.
        b_0: short side of the support, or the thickness of the wall [mm].
        d: mean effective depth [mm].

    Returns:
        a_1 and b_1, the stretch from each corner along the long and the short side [mm].
    """
    if a_0 <= 2 * b_0:
        return a_0 / 2, b_0 / 2
    b_1 = min(b_0, 2.8 * d) / 2
    a_1 = min(a_0, 2 * b_0, 5.6 * d - 2 * b_1) / 2
    return a_1, b_1


def column_perimeter(position: str, u: float, c_1: float, c_2: float, d: float) -> float:
    """u_0, the perimeter at the face of the column, EN 1992-1-1 §6.4.5(3), Eq. (6.53).

    Args:
        position: ``"interior"``, ``"edge"`` or ``"corner"``.
        u: whole perimeter of the column [mm]; it is u_0 of an interior one.
        c_1: side of the column square to the free edge [mm].
        c_2: side of the column along the free edge [mm].
        d: mean effective depth [mm].

    Returns:
        u_0 [mm].
    """
    if position == "interior":
        return u
    if position == "edge":
        return c_2 + min(3 * d, 2 * c_1)
    return min(3 * d, c_1 + c_2)


# ---------------------------------------------------------------------------
# Demand — §6.4.3
# ---------------------------------------------------------------------------


def moment_share(ratio: float) -> float:
    """k, the share of the moment that goes as uneven shear, EN 1992-1-1 Table 6.1.

    Linear between the values of the table and constant past its ends.

    Args:
        ratio: c_1/c_2, the side of the column along the eccentricity over the one across it.

    Returns:
        k, dimensionless.
    """
    if ratio <= _TABLE_6_1[0][0]:
        return _TABLE_6_1[0][1]
    for (low, k_low), (high, k_high) in zip(_TABLE_6_1, _TABLE_6_1[1:]):
        if ratio <= high:
            return k_low + (k_high - k_low) * (ratio - low) / (high - low)
    return _TABLE_6_1[-1][1]


def edge_moment_share(c_1: float, c_2: float) -> float:
    """k for an eccentricity along the free edge, EN 1992-1-1 §6.4.3(4).

    The clause enters Table 6.1 with c_1/(2·c_2). Its Fig. 6.20 calls c_1 the
    side square to the edge, while the table calls c_1 the one along the
    eccentricity. The two agree on a square column only; the larger k of the
    two readings is given.

    Args:
        c_1: one side of the column [mm].
        c_2: the other [mm].

    Returns:
        k, dimensionless.
    """
    return moment_share(max(c_1, c_2) / (2 * min(c_1, c_2)))


def eccentricity_term(k: float, e: float, u_1: float, W_1: float) -> float:
    """What an eccentricity adds to β, the k·(M_Ed/V_Ed)·(u_1/W_1) of EN 1992-1-1 Eqs. (6.39) and (6.44).

    Args:
        k: the share of :func:`moment_share`.
        e: eccentricity M_Ed/V_Ed about the centroid of the perimeter [mm]; its sign does not matter.
        u_1: length of the control perimeter [mm].
        W_1: its distribution modulus, ∫|e|·dl [mm²], Eq. (6.40).

    Returns:
        The term, dimensionless.
    """
    return k * abs(e) * u_1 / W_1


def eccentricity_factor(*terms: float) -> float:
    """β for an eccentric load, EN 1992-1-1 §6.4.3(3), Eq. (6.39).

    With moments about both axes their terms add up as in Eq. (6.43), the root
    of the sum of the squares.

    Args:
        terms: the :func:`eccentricity_term` along each axis that has one.

    Returns:
        β, dimensionless and not less than 1.0.
    """
    return 1 + math.hypot(*terms)


def reduced_perimeter_factor(u_1: float, u_1_red: float, term_par: float = 0.0) -> float:
    """β of an edge or a corner column whose load is eccentric toward the slab.

    EN 1992-1-1 §6.4.3(4), Eq. (6.44), and §6.4.3(5), Eq. (6.46), the same
    without an eccentricity along the edge.

    Args:
        u_1: length of the basic control perimeter [mm].
        u_1_red: length of the reduced one, u_1* of Fig. 6.20 [mm].
        term_par: :func:`eccentricity_term` of the eccentricity along the free edge.

    Returns:
        β, dimensionless.
    """
    return u_1 / u_1_red + term_par


def approximate_eccentricity_factor(position: str) -> float:
    """β when no moments are given, EN 1992-1-1 §6.4.3(6), Fig. 6.21N.

    For structures whose lateral stability does not depend on the frames and
    whose adjacent spans differ by 25 % at most. The end and the corner of a
    wall are not in EN 1992-1-1: their values are those of the German National
    Annex, DIN EN 1992-1-1/NA, NDP to 6.4.3(6).

    Args:
        position: ``"interior"``, ``"edge"``, ``"corner"``, ``"wall_end"`` or ``"wall_corner"``.

    Returns:
        β, dimensionless.
    """
    return _APPROXIMATE_BETA[position]


def design_shear_stress(V_Ed: float, beta: float, u: float, d: float) -> float:
    """v_Ed, the design shear stress on a perimeter, EN 1992-1-1 §6.4.3(3), Eq. (6.38).

    Args:
        V_Ed: design shear transferred to the slab [N] — the ``V_z`` of the
            load combination, see ``docs/source/user_guide/local_axes.rst``.
        beta: the eccentricity factor.
        u: length of the perimeter being checked [mm].
        d: mean effective depth [mm].

    Returns:
        v_Ed [MPa].
    """
    return beta * V_Ed / (u * d)


# ---------------------------------------------------------------------------
# Resistance without shear reinforcement — §6.4.4
# ---------------------------------------------------------------------------


def size_effect_factor(d: float) -> float:
    """k, the size effect factor, EN 1992-1-1 §6.4.4(1).

    Args:
        d: mean effective depth [mm].

    Returns:
        k, dimensionless and not greater than 2.0.
    """
    return min(1 + math.sqrt(200 / d), 2.0)


def reinforcement_ratio(rho_y: float, rho_z: float) -> float:
    """ρ_l, the bonded tension reinforcement ratio, EN 1992-1-1 §6.4.4(1).

    The geometric mean of the two orthogonal ratios, each measured over a slab
    width of the column width plus 3·d each side, and capped at 0.02.

    Args:
        rho_y: reinforcement ratio in y, dimensionless.
        rho_z: reinforcement ratio in z, dimensionless.

    Returns:
        ρ_l, dimensionless.
    """
    return min(math.sqrt(rho_y * rho_z), 0.02)


def min_shear_stress(k: float, f_ck: float) -> float:
    """v_min, the floor under the concrete resistance, EN 1992-1-1 §6.4.4(1), Eq. (6.3N).

    Args:
        k: the size effect factor of :func:`size_effect_factor`.
        f_ck: characteristic cylinder strength [MPa].

    Returns:
        v_min [MPa].
    """
    return 0.035 * k**1.5 * math.sqrt(f_ck)


def concrete_shear_stress(
    k: float,
    rho_l: float,
    f_ck: float,
    sigma_cp: float = 0.0,
    gamma_c: float = 1.5,
) -> float:
    """v_Rd,c, the punching resistance without reinforcement, EN 1992-1-1 §6.4.4(1), Eq. (6.47).

    Not less than ``v_min + k_1·σ_cp``; see :func:`min_shear_stress`.

    Args:
        k: the size effect factor of :func:`size_effect_factor`.
        rho_l: the reinforcement ratio of :func:`reinforcement_ratio`.
        f_ck: characteristic cylinder strength [MPa].
        sigma_cp: mean concrete normal stress from prestress or axial load [MPa].
        gamma_c: partial factor for concrete, dimensionless.

    Returns:
        v_Rd,c [MPa].
    """
    stress = 0.18 / gamma_c * k * (100 * rho_l * f_ck) ** (1 / 3)
    return max(stress, min_shear_stress(k, f_ck)) + 0.1 * sigma_cp


def closer_perimeter_factor(a: float, d: float) -> float:
    """2d/a, what v_Rd,c grows on a perimeter closer than the basic one, EN 1992-1-1 §6.4.4(2), Eq. (6.50).

    For the bases of columns, where the pressure of the soil takes off part of
    the load and the perimeter that governs may be inside 2d.

    Args:
        a: distance from the face of the column to the perimeter [mm].
        d: mean effective depth [mm].

    Returns:
        The factor, dimensionless; 1 at 2d.
    """
    return control_perimeter_offset(d) / a


def max_shear_stress(f_ck: float, gamma_c: float = 1.5) -> float:
    """v_Rd,max, the crushing limit at the column perimeter u_0, EN 1992-1-1/A1:2014 §6.4.5(3).

    0.4·ν·f_cd, with ν of Eq. (6.6N) and f_cd without α_cc, as in the shear of
    beams. The first edition had 0.5·ν·f_cd.

    Args:
        f_ck: characteristic cylinder strength [MPa].
        gamma_c: partial factor for concrete, dimensionless.

    Returns:
        v_Rd,max [MPa].
    """
    return 0.4 * 0.6 * (1 - f_ck / 250) * f_ck / gamma_c


# ---------------------------------------------------------------------------
# Resistance with shear reinforcement — §6.4.5 and §9.4.3
# ---------------------------------------------------------------------------


def effective_steel_stress(d: float, f_ywd: float) -> float:
    """f_ywd,ef, the effective design strength of the punching reinforcement, EN 1992-1-1 §6.4.5(1).

    Args:
        d: mean effective depth [mm].
        f_ywd: design yield strength of the shear reinforcement [MPa].

    Returns:
        f_ywd,ef [MPa].
    """
    return min(250 + 0.25 * d, f_ywd)


def max_reinforced_factor() -> float:
    """k_max, how far reinforcement can take v_Rd,c, EN 1992-1-1/A1:2014 §6.4.5(1)."""
    return 1.5


def reinforced_shear_stress(v_Rd_c: float, A_sw: float, s_r: float, f_ywd_ef: float, u_1: float) -> float:
    """v_Rd,cs with vertical shear reinforcement, EN 1992-1-1/A1:2014 §6.4.5(1), Eq. (6.52).

    Args:
        v_Rd_c: resistance without reinforcement [MPa], :func:`concrete_shear_stress`.
        A_sw: area of one perimeter of shear reinforcement around the column [mm²].
        s_r: radial spacing of those perimeters [mm].
        f_ywd_ef: strength of :func:`effective_steel_stress` [MPa].
        u_1: length of the basic control perimeter [mm].

    Returns:
        v_Rd,cs [MPa], never above ``k_max·v_Rd,c``.
    """
    stress = 0.75 * v_Rd_c + 1.5 * A_sw * f_ywd_ef / (s_r * u_1)
    return min(stress, max_reinforced_factor() * v_Rd_c)


def required_steel_area(v_Ed: float, v_Rd_c: float, s_r: float, f_ywd_ef: float, u_1: float) -> float:
    """A_sw each perimeter of shear reinforcement needs, EN 1992-1-1 §6.4.5(1), Eq. (6.52) solved for it.

    Args:
        v_Ed: design shear stress at u_1 [MPa].
        v_Rd_c: resistance without reinforcement [MPa].
        s_r: radial spacing [mm].
        f_ywd_ef: strength of :func:`effective_steel_stress` [MPa].
        u_1: length of the basic control perimeter [mm].

    Returns:
        A_sw [mm²]; 0 where the concrete share alone carries the stress.
    """
    return max(v_Ed - 0.75 * v_Rd_c, 0.0) * u_1 * s_r / (1.5 * f_ywd_ef)


def outer_perimeter(V_Ed: float, beta: float, v_Rd_c: float, d: float) -> float:
    """u_out, the perimeter where no shear reinforcement is needed, EN 1992-1-1 §6.4.5(4), Eq. (6.54).

    Args:
        V_Ed: design shear [N].
        beta: the eccentricity factor.
        v_Rd_c: resistance without reinforcement [MPa].
        d: mean effective depth [mm].

    Returns:
        u_out [mm].
    """
    return beta * V_Ed / (v_Rd_c * d)


def outer_offset(d: float) -> float:
    """Farthest the last perimeter of reinforcement can be inside u_out, EN 1992-1-1 §6.4.5(4) [mm]."""
    return 1.5 * d


def outer_gap(d: float) -> float:
    """Gap between the outermost legs past which u_out breaks into parts, EN 1992-1-1 Fig. 6.22 [mm].

    Each part goes on half of it past the last leg.
    """
    return 2 * d


def first_row_limits(d: float) -> tuple[float, float]:
    """From the face of the column to the first perimeter of legs, EN 1992-1-1 §9.4.3(4) and Fig. 9.10 [mm]."""
    return 0.3 * d, 0.5 * d


def max_radial_spacing(d: float) -> float:
    """Farthest two perimeters of legs can be apart, EN 1992-1-1 §9.4.3(1) [mm]."""
    return 0.75 * d


def max_tangential_spacing(d: float, *, inside: bool) -> float:
    """Farthest two legs of a perimeter can be apart, EN 1992-1-1 §9.4.3(1) [mm].

    Args:
        d: mean effective depth [mm].
        inside: whether the perimeter is within the basic control perimeter, at 2d of the loaded area.
    """
    return 1.5 * d if inside else 2 * d


def min_leg_area(s_r: float, s_t: float, f_ck: float, f_yk: float) -> float:
    """A_sw,min of one vertical leg, EN 1992-1-1 §9.4.3(2), Eq. (9.11).

    Args:
        s_r: radial spacing [mm].
        s_t: tangential spacing [mm].
        f_ck: characteristic cylinder strength [MPa].
        f_yk: characteristic yield strength of the shear reinforcement [MPa].

    Returns:
        The area of a leg [mm²].
    """
    return 0.08 * math.sqrt(f_ck) / f_yk * s_r * s_t / 1.5


def min_slab_depth() -> float:
    """Least depth of a slab with shear reinforcement, EN 1992-1-1 §9.3.2(1) [mm]."""
    return 200.0


def anchorage_length(d_b: float, f_yd: float, f_ctm: float, h: float, gamma_c: float = 1.5) -> float:
    """l_b,rqd of a straight top bar at its design strength, EN 1992-1-1 §8.4.3, Eq. (8.3).

    With f_bd of Eq. (8.2). The top of a slab deeper than 250 mm is in poor
    bond conditions, Fig. 8.2. Bars up to 32 mm.

    Args:
        d_b: diameter of the bar [mm].
        f_yd: design yield strength [MPa].
        f_ctm: mean tensile strength of the concrete [MPa].
        h: depth of the slab [mm].
        gamma_c: partial factor for concrete, dimensionless.

    Returns:
        The length [mm].
    """
    f_bd = 2.25 * (1.0 if h <= 250 else 0.7) * 0.7 * f_ctm / gamma_c
    return d_b / 4 * f_yd / f_bd
