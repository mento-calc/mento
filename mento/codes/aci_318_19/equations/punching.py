"""Two-way (punching) shear equations of ACI 318-19 and CIRSOC 201-25.

The registry supplies each edition's coefficients for Table 22.6.5.2.
The direct equation API defaults to ACI for compatibility.

Per ADR-0005 these are free functions over plain floats. Two unit systems, one
per set of published coefficients:

- metric — N, mm, MPa (= N/mm²), N·mm
- imperial — lb, in, psi, lb·in

ACI publishes separately rounded coefficients for the two (``0.33√f'c`` in MPa
against ``4√f'c`` in psi), so a function whose coefficients differ takes the
``is_imperial`` keyword of the package and works in either. The unit *system*
is a parameter; the units within it are fixed and stated per argument.

Geometry — where the critical section runs, how long it is, and where its
centroid sits once an opening or a free edge has clipped it — is not here. It
belongs to the element, which hands this module the section's integrals
already computed; see :mod:`mento.punching`.

Axes and signs: x and y lie in the slab, right-handed with z up, and a point of
the section is measured from the section's centroid. ``V_u`` is positive when
the column pushes the slab up. The moments ``M_sc_x`` and ``M_sc_y`` are the
ones the column applies to the slab, taken at the section's centroid, and each
sign says which side it loads: a positive ``M_sc_x`` raises the stress on the
+y side and a positive ``M_sc_y`` on the +x side. The pair does not follow the
right-hand rule.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

# lambda_s: note (i) of Table 22.6.5.2 sends two-way shear to Eq. 22.5.5.1.3,
# the one one-way shear uses, so the one function serves both. It is the same
# in CIRSOC 201-25, cap included. Not covered yet: §22.6.6.2 of both codes
# permits lambda_s = 1.0 when the slab carries stirrups or headed studs that
# meet its conditions (a) or (b).
from mento.codes.aci_318_19.equations.shear import size_effect_factor

__all__ = [
    "critical_section_offset",
    "size_effect_factor",
    "location_factor",
    "side_ratio",
    "max_concrete_strength_for_two_way_shear",
    "concrete_shear_stress",
    "concrete_shear_limits",
    "moment_fraction_by_flexure",
    "moment_fraction_by_shear",
    "effective_strip_width",
    "minimum_strip_steel",
    "direct_shear_stress",
    "polar_moments_tensor",
    "polar_moments_projected",
    "polar_moments_plan",
    "shear_stress_coupled",
    "shear_stress_uncoupled",
    "governing_shear_stress",
    "net_section_actions",
    "corner_axes_421",
]

# A 2x2 system whose determinant falls below this fraction of J_x*J_y is taken
# as singular: the section is a straight line and has no lever for one moment.
_SINGULAR = 1e-12


def net_section_actions(
    V: float,
    M_x: float,
    M_y: float,
    q: float,
    area: float,
    centroid: tuple[float, float],
    load_center: tuple[float, float],
) -> tuple[float, float, float]:
    """Statics at the centroid of ACI 318-19 §8.4.4.2.2.

    Reduce the gross reaction at O and uniform downward pressure on the
    enclosed area to G. The full-area pressure is a loading assumption.
    """
    x, y = centroid
    h, k = load_center
    w = q * area
    return V - w, M_x - V * y - w * (k - y), M_y - V * x - w * (h - x)


def corner_axes_421(
    J_x: float,
    J_y: float,
    J_xy: float,
    vertices: Sequence[tuple[float, float]],
) -> tuple[float, float, float, float, float]:
    """ACI 421.1R-20 B.5–B.13 for an L. Inputs are line inertias times d.

    The local x coordinate has the smaller second moment (J_y in local axes).
    Use the full projected spans, not the sum of projected segment lengths.
    Return rotation (rad), principal J_x and J_y, then gamma_vx and gamma_vy.
    """
    angle = 0.5 * math.atan2(-2 * J_xy, J_x - J_y)
    c, s = math.cos(angle), math.sin(angle)
    jx = s * s * J_y + c * c * J_x - 2 * c * s * J_xy
    jy = c * c * J_y + s * s * J_x + 2 * c * s * J_xy
    if not (jx > 0 and jy > _SINGULAR * jx):
        raise ValueError("Degenerate principal axes for a corner section.")
    u = [c * x + s * y for x, y in vertices]
    v = [-s * x + c * y for x, y in vertices]
    ratio = (max(u) - min(u)) / (max(v) - min(v))
    gy = 1 - 1 / (1 + (2 / 3) * math.sqrt(max(0.0, ratio - 0.2)))
    return angle, jx, jy, 0.4, gy


def critical_section_offset(d: float) -> float:
    """Distance from the column face to the critical section — ACI 318-19 / CIRSOC 201-25 §22.6.4.1.

    The clause locates the section so that b_o is a minimum, but "need not be
    closer than d/2" to the faces of the column, load or reaction area (a),
    or to a change in slab thickness (b). This is that d/2; which section
    governs is the caller's search, not this function's. Identical in both
    codes, as are §22.6.4.1.1 (straight sides for a square or rectangular
    column) and §22.6.4.1.2 (a circular column may be taken as a square of
    equal area).

    Args:
        d: Effective depth, the average of the two directions of §22.6.2.1
            (mm, or in).

    Returns:
        d/2 (mm, or in). Same expression in both unit systems.
    """
    return d / 2


def location_factor(continuous_sides: int) -> float:
    """alpha_s from the sides of continuous slab around the section — ACI 318-19 / CIRSOC 201-25 §22.6.5.3.

    The clause names the column: 40 interior, 30 edge, 20 corner, the same
    three numbers in both codes. ACI 318-19 R22.6.5.3 and CIRSOC 201-25
    C 22.6.5.3 say those names mean critical sections with a continuous slab
    on four, three and two sides, and that count is what this takes. The
    column's position is then read off the critical section that governs, not
    declared on the column.

    Args:
        continuous_sides: Sides of the critical section in continuous slab:
            4, 3 or 2.

    Returns:
        alpha_s, dimensionless. Same value in both unit systems.

    Raises:
        ValueError: For any other count, which the clause gives no value for.
    """
    alpha_s = {4: 40.0, 3: 30.0, 2: 20.0}
    if continuous_sides not in alpha_s:
        raise ValueError(
            f"alpha_s is defined for a critical section with continuous slab on 4, 3 or 2 sides "
            f"(ACI 318-19 §22.6.5.3 and R22.6.5.3), not {continuous_sides!r}."
        )
    return alpha_s[continuous_sides]


def side_ratio(side_1: float, side_2: float) -> float:
    """beta, the ratio of the long to the short side — ACI 318-19 Table 22.6.5.2, note (ii).

    The sides are those of the column, concentrated load or reaction area. For
    other shapes R22.6.5.2 takes the longest overall dimension of the effective
    loaded area over the largest dimension perpendicular to it; the caller
    measures those two and passes them here.

    Args:
        side_1: One side (mm, or in).
        side_2: The other side, in the same unit. Order does not matter.

    Returns:
        beta, dimensionless and never below 1.

    Raises:
        ValueError: If a side is not positive.
    """
    if not (side_1 > 0 and side_2 > 0):
        raise ValueError(f"beta needs two positive sides (ACI 318-19 Table 22.6.5.2), got {side_1!r} and {side_2!r}.")
    return max(side_1, side_2) / min(side_1, side_2)


def max_concrete_strength_for_two_way_shear(f_c: float, *, is_imperial: bool = False) -> float:
    """Concrete strength usable for v_c in two-way shear — ACI 318-19 / CIRSOC 201-25 §22.6.3.1.

    The clause, the same in both codes, limits sqrt(f'c) to 8.3 MPa (100 psi) "to calculate v_c for
    two-way shear". It is returned as the f'c whose root is that limit,
    8.3² = 68.89 MPa (10,000 psi), so :func:`concrete_shear_stress` takes it
    unchanged. The limit is for v_c only: the maximum v_u of Table 22.6.6.3
    and the stud minimum of §22.6.8.3 take the specified f'c.

    Args:
        f_c: Specified concrete compressive strength (MPa, or psi).

    Returns:
        f'c for v_c (MPa, or psi).
    """
    cap = 100.0**2 if is_imperial else 8.3**2
    return min(f_c, cap)


# Table 22.6.5.2 expanded into (a, b0, b1, c0, c1).
# Row b = b0 + b1/beta. Row c = c0 + c1*alpha_s*d/b_0.
ACI_SI = (0.33, 0.17, 0.33, 0.17, 0.083)
ACI_US = (4.0, 2.0, 4.0, 2.0, 1.0)
CIRSOC_SI = (0.33, 0.17, 0.34, 0.166, 0.083)


def concrete_shear_limits(
    f_c: float,
    beta: float,
    alpha_s: float,
    d: float,
    b_0: float,
    lambda_s: float,
    lambda_factor: float,
    coefficients: tuple[float, float, float, float, float],
) -> tuple[float, float, float]:
    """ACI 318-19 / CIRSOC 201-25 Table 22.6.5.2, rows (a)–(c) before phi. Supply limited f_c."""
    a, first_b, second_b, first_c, second_c = coefficients

    def stress(coefficient: float) -> float:
        """Apply the common factors of ACI 318-19 / CIRSOC 201-25 Table 22.6.5.2."""
        return coefficient * lambda_s * lambda_factor * math.sqrt(f_c)

    return stress(a), stress(first_b + second_b / beta), stress(first_c + second_c * alpha_s * d / b_0)


def concrete_shear_stress(
    f_c: float,
    beta: float,
    alpha_s: float,
    d: float,
    b_0: float,
    lambda_s: float,
    lambda_factor: float,
    *,
    is_imperial: bool = False,
) -> float:
    """Two-way concrete shear stress v_c without shear reinforcement — ACI 318-19 Table 22.6.5.2.

    The least of (a), (b) and (c), each written the way its edition prints
    it, and the two editions do not print the same form. The in-lb edition
    factors (b) and (c): ``(2 + 4/beta)`` and ``(2 + alpha_s*d/b_o)``. The SI
    edition writes them as sums: ``(0.17 + 0.33/beta)`` and
    ``(0.17 + 0.083*alpha_s*d/b_o)``, not ``0.17*(1 + 2/beta)`` and
    ``0.083*(2 + alpha_s*d/b_o)``. Both are coded as printed (p. 416 of each
    edition), so neither result is a conversion of the other.

    CIRSOC 201-25 Tabla 22.6.5.2 is in SI and keeps the factored form,
    ``0.17*(1 + 2/beta)`` and ``0.083*(2 + alpha_s*d/b_o)``: 0.34/beta against
    0.33/beta, and 0.166 against 0.17. The gap is small but real, and those
    coefficients are passed to concrete_shear_limits by the registry-backed checker.
    Reinforced sections have their own table, 22.6.6.1.

    Args:
        f_c: Specified concrete compressive strength (MPa, or psi), already
            limited by :func:`max_concrete_strength_for_two_way_shear`; its
            root is used as given.
        beta: Ratio of long to short side, from :func:`side_ratio`.
        alpha_s: From :func:`location_factor`.
        d: Effective depth (mm, or in).
        b_0: Perimeter of the critical section (mm, or in).
        lambda_s: Size effect factor, from :func:`size_effect_factor`.
        lambda_factor: Lightweight concrete factor lambda, §19.2.4.

    Returns:
        v_c (MPa, or psi).
    """
    return min(
        concrete_shear_limits(f_c, beta, alpha_s, d, b_0, lambda_s, lambda_factor, ACI_US if is_imperial else ACI_SI)
    )


def moment_fraction_by_flexure(b_1: float, b_2: float) -> float:
    """Fraction of M_sc transferred by flexure gamma_f — ACI 318-19 Eq. (8.4.2.2.2) / CIRSOC 201-25 ec. (8.4.2.2.2).

    ``gamma_f = 1/(1 + (2/3)*sqrt(b_1/b_2))``: 0.6 for a square section, the
    same in both codes. Two neighbouring clauses, also identical in both, are
    not applied here: Table 8.4.2.2.3 gives the effective slab width b_slab
    that gamma_f*M_sc has to be resisted within, and the increase of
    §8.4.2.2.4 (Table 8.4.2.2.4) is a separate permission.

    Args:
        b_1: Dimension of the critical section measured in the direction of
            the span for which moments are determined (mm, or in). For a
            moment about x the span runs along y, so b_1 is the section's
            width along y.
        b_2: Dimension of the critical section perpendicular to b_1 (mm, or in).

    Returns:
        gamma_f, dimensionless. Same expression in both unit systems.
    """
    if not (b_1 > 0 and b_2 > 0):
        raise ValueError(f"gamma_f needs two positive widths (ACI 318-19 Eq. 8.4.2.2.2), got {b_1!r} and {b_2!r}.")
    return 1 / (1 + (2 / 3) * math.sqrt(b_1 / b_2))


def moment_fraction_by_shear(gamma_f: float) -> float:
    """Fraction of M_sc transferred by eccentricity of shear gamma_v — ACI 318-19 Eq. (8.4.4.2.2) / CIRSOC 201-25 ec. (8.4.4.2.2).

    Identical in both codes, which apply it at the centroid of the critical
    section: that is what makes the coordinates of :func:`shear_stress_coupled`
    centroidal rather than measured from the column.

    Args:
        gamma_f: The flexural fraction, from :func:`moment_fraction_by_flexure`.

    Returns:
        gamma_v = 1 - gamma_f, dimensionless.
    """
    return 1 - gamma_f


def effective_strip_width(
    column: float,
    h: float,
    gap_minus: float,
    gap_plus: float,
    *,
    extra_depth: float = 0.0,
    projection: float = 0.0,
) -> float:
    """Width transverse to the bars, ACI 318-19 / CIRSOC 201-25 Table 8.4.2.2.3.

    Gaps are from the column faces to the slab edges (infinity if absent).
    A centred drop or shear cap projects beyond each column face.
    """
    side = min(1.5 * (h + extra_depth), projection + 1.5 * h)
    return column + min(side, gap_minus) + min(side, gap_plus)


def minimum_strip_steel(
    v_uv: float,
    b_slab: float,
    b_0: float,
    phi: float,
    alpha_s: float,
    f_y: float,
    lambda_s: float,
    lam: float,
    f_c: float,
    *,
    is_imperial: bool = False,
) -> float | None:
    """Additional minimum, ACI 318-19 / CIRSOC 201-25 §8.6.1.2, per strip.

    Compare direct stress alone to the strict threshold using specified f'c.
    None means the provision is inactive. SI uses 0.17 with MPa, US 2 with psi.
    """
    coefficient = 2.0 if is_imperial else 0.17
    if v_uv <= phi * coefficient * lambda_s * lam * math.sqrt(f_c):
        return None
    return 5 * v_uv * b_slab * b_0 / (phi * alpha_s * f_y)


def direct_shear_stress(V_u: float, b_0: float, d: float) -> float:
    """Two-way shear stress without moment transfer v_uv — ACI 318-19 §22.6.1.4.

    §22.6.1.4 has two-way shear resisted by a section of depth d along the
    critical perimeter b_o. v_uv is the factored shear over that area, which
    the notation of Chapter 2 defines "without moment transfer". The stress
    from gamma_v*M_sc is added to it under §8.4.4.2.

    Args:
        V_u: Factored shear transferred at the section (N, or lb). Its sign is
            kept, so a stress that reverses comes back negative.
        b_0: Perimeter of the critical section (mm, or in).
        d: Effective depth (mm, or in).

    Returns:
        v_uv = V_u/(b_o*d) (MPa, or psi). Same expression in both unit systems.
    """
    return V_u / (b_0 * d)


# J_c. R8.4.4.2.3 calls it the property "analogous to polar moment of inertia"
# and prints it for an interior column only; for other sections the published
# practice disagrees on the through-depth (d³) term. The three rules below are
# kept apart, each named after where it comes from, and none is the default.
#
# The inputs are integrals along the critical section, in the slab's axes and
# about the section's centroid, with the second moments named by the axis they
# are ABOUT: I_x = ∫(y − y_G)² dl weighs distances along y. So J_x, the one
# that pairs with a moment about x, takes its d³ term from the length that
# runs along y.


def polar_moments_tensor(
    d: float, I_x: float, I_y: float, I_xy: float, Q_xx: float, Q_yy: float, Q_xy: float
) -> tuple[float, float, float]:
    """J_c with the d³ term resolved on each side's direction — for ACI 318-19 R8.4.4.2.3.

    R8.4.4.2.3's interior J_c is ``d(c_1+d)³/6 + (c_1+d)d³/6 + d(c_2+d)(c_1+d)²/2``.
    Its first and last terms are d times the second moment of the line; the
    middle one is ``ℓ*d³/12`` of each face that runs along the lever arm. This
    rule writes that term as ``(d³/12)*Σ ℓ t⊗t``, the tangent tensor ``Q``, so
    it turns with the axes like the plan term does and adds a product term:

        J_x  = d*I_x  + (d³/12)*Q_yy
        J_y  = d*I_y  + (d³/12)*Q_xx
        J_xy = d*I_xy + (d³/12)*Q_xy

    No ACI document prints it for a general polygon. Where every side runs
    along x or y it is R8.4.4.2.3, CRSI Table 5.11 and
    :func:`polar_moments_projected`, term by term.

    Args:
        d: Effective depth (mm, or in).
        I_x: ∫(y - y_G)² dl along the section (mm³, or in³).
        I_y: ∫(x - x_G)² dl (mm³, or in³).
        I_xy: ∫(x - x_G)(y - y_G) dl (mm³, or in³).
        Q_xx: Σ Δx²/ℓ over the straight sides (mm, or in).
        Q_yy: Σ Δy²/ℓ (mm, or in).
        Q_xy: Σ Δx*Δy/ℓ (mm, or in).

    Returns:
        ``(J_x, J_y, J_xy)`` (mm⁴, or in⁴).
    """
    through_depth = d**3 / 12
    return d * I_x + through_depth * Q_yy, d * I_y + through_depth * Q_xx, d * I_xy + through_depth * Q_xy


def polar_moments_projected(
    d: float, I_x: float, I_y: float, I_xy: float, proj_x: float, proj_y: float
) -> tuple[float, float, float]:
    """J_c with the d³ term on projected lengths — ACI 421.1R-92 Eq. (B-2), for ACI 318-19 R8.4.4.2.3.

    ACI 421.1R-92 App. B (p. 421.1R-11) gives the octagon beyond the shear
    reinforcement a d³ term ``ℓ_x2*d³/6``: (d³/12) times Σ|Δx|, the length the
    section runs along x. CRSI Table 5.13 does the same for circles:

        J_x  = d*I_x  + (d³/12)*Σ|Δy|
        J_y  = d*I_y  + (d³/12)*Σ|Δx|
        J_xy = d*I_xy

    Σ|Δx| is not a tensor: it holds only in the axes it was measured in, so
    an inclined side counts more here than in :func:`polar_moments_tensor`.

    Args:
        d: Effective depth (mm, or in).
        I_x: ∫(y - y_G)² dl along the section (mm³, or in³).
        I_y: ∫(x - x_G)² dl (mm³, or in³).
        I_xy: ∫(x - x_G)(y - y_G) dl (mm³, or in³).
        proj_x: Σ|Δx|, the length the section runs along x (mm, or in).
        proj_y: Σ|Δy|, the length it runs along y (mm, or in).

    Returns:
        ``(J_x, J_y, J_xy)`` (mm⁴, or in⁴).
    """
    through_depth = d**3 / 12
    return d * I_x + through_depth * proj_y, d * I_y + through_depth * proj_x, d * I_xy


def polar_moments_plan(d: float, I_x: float, I_y: float, I_xy: float) -> tuple[float, float, float]:
    """J_c without the d³ term — CRSI Eq. (5.16), for ACI 318-19 R8.4.4.2.3.

    CRSI (2020) Eq. (5.16), p. 5-23, takes ``(J_c)_x = d*Σ(ℓ/3)(y_i² + y_i*y_j + y_j²)``
    for polygonal sections, which is d times the line's second moment and
    nothing through the depth; it calls the result conservative (p. 5-24):

        J_x = d*I_x,   J_y = d*I_y,   J_xy = d*I_xy

    Args:
        d: Effective depth (mm, or in).
        I_x: ∫(y - y_G)² dl along the section (mm³, or in³).
        I_y: ∫(x - x_G)² dl (mm³, or in³).
        I_xy: ∫(x - x_G)(y - y_G) dl (mm³, or in³).

    Returns:
        ``(J_x, J_y, J_xy)`` (mm⁴, or in⁴).
    """
    return d * I_x, d * I_y, d * I_xy


def shear_stress_coupled(
    v_uv: float,
    gamma_v_x: float,
    M_sc_x: float,
    gamma_v_y: float,
    M_sc_y: float,
    J_x: float,
    J_y: float,
    J_xy: float,
    x: float,
    y: float,
) -> float:
    """Factored shear stress v_u at a point, both moments together — ACI 318-19 §8.4.4.2.3.

    The clause asks only that the stress from gamma_v*M_sc "vary linearly
    about the centroid of the critical section". Of all linear fields
    ``v = v_uv + g_x*x + g_y*y``, this is the one that solves the section's
    own J for both moments at once, also when there is a product term J_xy:

        [[J_y, J_xy], [J_xy, J_x]] * [g_x, g_y] = [gamma_v_y*M_sc_y, gamma_v_x*M_sc_x]

    Integrating vertical stress alone recovers the two prescribed moment
    shares for every load pair with the coupled plan rule (J = d*I).
    A depth term changes the recovered vector. Individual components can
    even increase or appear on an unloaded axis. For the tensor rule, a
    supplementary horizontal traction -z*(g dot t)*t closes the balance
    on each wall collectively, with z measured from mid-depth and t the
    unit tangent. This is a modelling hypothesis, not part of the vertical
    stress returned here. Projected lengths coincide with this tensor on
    axis-aligned sides only. All three rules recover the vertical force.

    With J_xy = 0 it is R8.4.4.2.3's ``v_uv + gamma_v*M_sc*c/J_c`` for each
    moment, summed. The moment about x takes its arm along y, and the one
    about y its arm along x.

    Args:
        v_uv: Stress without moment transfer, from :func:`direct_shear_stress`
            (MPa, or psi).
        gamma_v_x: gamma_v of the moment about x (its b_1 runs along y).
        M_sc_x: Moment about x at the centroid of the section (N·mm, or lb·in).
        gamma_v_y: gamma_v of the moment about y (its b_1 runs along x).
        M_sc_y: Moment about y at the centroid of the section (N·mm, or lb·in).
        J_x: J_c that pairs with the moment about x (mm⁴, or in⁴).
        J_y: J_c that pairs with the moment about y (mm⁴, or in⁴).
        J_xy: Product term (mm⁴, or in⁴). Which of the ``polar_moments_*``
            rules gives these three is the caller's choice.
        x: The point's coordinate along x, from the centroid (mm, or in).
        y: The point's coordinate along y, from the centroid (mm, or in).

    Returns:
        v_u at (x, y), with its sign (MPa, or psi). Same expression in both
        unit systems.

    Raises:
        ValueError: If the 2x2 system is singular or not positive definite,
            as for a section that is one straight line.
    """
    det = J_x * J_y - J_xy * J_xy
    if not (J_x > 0 and J_y > 0 and det > _SINGULAR * J_x * J_y):
        raise ValueError(
            f"The critical section's J matrix [[J_y, J_xy], [J_xy, J_x]] is singular or not positive "
            f"definite (J_x = {J_x!r}, J_y = {J_y!r}, J_xy = {J_xy!r}): the section has no lever for the "
            f"moment transfer of ACI 318-19 §8.4.4.2.3."
        )
    m_x = gamma_v_x * M_sc_x
    m_y = gamma_v_y * M_sc_y
    g_x = (m_y * J_x - m_x * J_xy) / det
    g_y = (m_x * J_y - m_y * J_xy) / det
    return v_uv + g_x * x + g_y * y


def shear_stress_uncoupled(
    v_uv: float,
    gamma_v_x: float,
    M_sc_x: float,
    gamma_v_y: float,
    M_sc_y: float,
    J_x: float,
    J_y: float,
    x: float,
    y: float,
) -> float:
    """Factored shear stress v_u at a point, each moment on its own axis — ACI 318-19 R8.4.4.2.3.

    ``v = v_uv + gamma_v_x*M_sc_x*y/J_x + gamma_v_y*M_sc_y*x/J_y``: R8.4.4.2.3
    applied about each axis and summed, which is :func:`shear_stress_coupled`
    with J_xy taken as 0. Where the section has a product term (an L at a
    corner) this field does not give back the moments it is loaded with.
    ETABS computes this one at corners, where it sets I23 = 0.

    Args:
        v_uv: Stress without moment transfer, from :func:`direct_shear_stress`
            (MPa, or psi).
        gamma_v_x: gamma_v of the moment about x (its b_1 runs along y).
        M_sc_x: Moment about x at the centroid of the section (N·mm, or lb·in).
        gamma_v_y: gamma_v of the moment about y (its b_1 runs along x).
        M_sc_y: Moment about y at the centroid of the section (N·mm, or lb·in).
        J_x: J_c that pairs with the moment about x (mm⁴, or in⁴).
        J_y: J_c that pairs with the moment about y (mm⁴, or in⁴).
        x: The point's coordinate along x, from the centroid (mm, or in).
        y: The point's coordinate along y, from the centroid (mm, or in).

    Returns:
        v_u at (x, y), with its sign (MPa, or psi).

    Raises:
        ValueError: If J_x or J_y is not positive.
    """
    return shear_stress_coupled(v_uv, gamma_v_x, M_sc_x, gamma_v_y, M_sc_y, J_x, J_y, 0.0, x, y)


def governing_shear_stress(stresses: Sequence[float]) -> float:
    """v_u of a critical section, the stress of largest magnitude — ACI 318-19 §8.4.4.2.1.

    Chapter 2 defines v_u as the "maximum factored two-way shear stress
    calculated around the perimeter of a given critical section". The field is
    linear along each straight side, so its extremes sit at the vertices: pass
    the stresses there. The largest |v| comes back with its sign, so a side
    where the stress reverses is not read as a positive one. On a tie the
    first in the list is kept.

    Args:
        stresses: v_u at each vertex (MPa, or psi).

    Returns:
        The governing v_u, signed (MPa, or psi).

    Raises:
        ValueError: If no stress is given.
    """
    if not stresses:
        raise ValueError("The governing v_u of ACI 318-19 §8.4.4.2.1 needs the stress at one vertex at least.")
    return max(stresses, key=abs)
