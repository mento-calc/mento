"""Nonprestressed two-way slabs. Use N/mm/MPa or lbf/in/psi consistently."""

from __future__ import annotations

import math

from mento.codes.aci_318_19.equations.punching import max_concrete_strength_for_two_way_shear, size_effect_factor

#: Least area of the head of a stud over that of its shank, ASTM A1044 by 20.4.1.
MIN_HEAD_AREA_RATIO = 10.0


def concrete_with_reinforcement(
    fc: float,
    beta: float,
    alpha: float,
    d: float,
    b0: float,
    lightweight: float,
    *,
    studs: bool,
    is_imperial: bool,
) -> tuple[float, float]:
    """Nominal inner and outer vc, ACI 318-19 Table 22.6.6.1 and §22.6.3.1.

    Retain the size effect even if the optional relief in §22.6.6.2 might apply.
    """
    root = math.sqrt(max_concrete_strength_for_two_way_shear(fc, is_imperial=is_imperial))
    scale = root * lightweight * size_effect_factor(d, is_imperial=is_imperial)
    outer = (2.0 if is_imperial else 0.17) * scale
    if not studs:
        return outer, outer
    limits = (3.0, 2.0, 1.0) if is_imperial else (0.25, 0.17, 0.083)
    return scale * min(limits[0], limits[1] * (1 + 2 / beta), limits[2] * (2 + alpha * d / b0)), outer


def maximum_demand(fc: float, phi: float, *, studs: bool, is_imperial: bool) -> float:
    """Factored inner stress ceiling, ACI 318-19 Table 22.6.6.3."""
    coefficient = (8 if studs else 6) if is_imperial else (0.66 if studs else 0.5)
    return coefficient * phi * math.sqrt(fc)


def peripheral_spacing(d: float, vu: float, fc: float, phi: float, *, studs: bool, is_imperial: bool) -> float:
    """ACI 318-19 Tables 8.7.6.3 and 8.7.7.1.2. First line separately limited to d/2."""
    threshold = maximum_demand(fc, phi, studs=False, is_imperial=is_imperial)
    return (0.75 if studs and vu <= threshold else 0.5) * d


def steel_per_spacing(
    vu: float, phi: float, vc: float, fc: float, b0: float, fyt: float, *, studs: bool, is_imperial: bool
) -> tuple[float, float]:
    """Av/s for demand and minimum, ACI 318-19 §§22.6.7.2, 22.6.8.2–3."""
    need = max(0.0, vu / phi - vc) * b0 / fyt
    minimum = (2.0 if is_imperial else 0.17) * math.sqrt(fc) * b0 / fyt if studs else 0.0
    return need, minimum


def outer_offset(radius: float, d: float) -> float:
    """Face offset of the section past a cruciform array, d/2 from its last line. ACI 318-19 §22.6.4.2."""
    return radius + d / 2


def outer_chamfer(offset: float, d: float) -> float:
    """Cut of the corners of that section along both sides.

    The diagonal is d/2 away, along its normal, from the line that joins the
    ends of adjacent rails, as in example D.3 of ACI 421.1R-20.
    """
    return offset - (math.sqrt(2) - 1) * d / 2
