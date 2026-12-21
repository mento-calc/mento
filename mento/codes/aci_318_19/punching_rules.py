"""Data selected by the registry for the two-way shear calculation."""

from __future__ import annotations
from dataclasses import dataclass
from functools import partial
from math import isclose
from typing import Callable

from mento.codes.aci_318_19.equations.punching import ACI_SI, ACI_US, CIRSOC_SI


@dataclass(frozen=True)
class PunchingRules:
    edition: str
    coefficients: tuple[float, float, float, float, float]
    minimum_fc: float
    steel: Callable[[bool, float, float, str | None], tuple[float, str, tuple[str, ...]]]


def _aci_steel(
    imperial: bool, studs: bool, fy: float, db: float, grade: str | None
) -> tuple[float, str, tuple[str, ...]]:
    if grade is not None:
        raise ValueError("steel_grade is only available for the CIRSOC punching model.")
    # Existing conservative scope. Higher-strength welded wire is not credited.
    return min(fy, 60000.0 if imperial else 420.0), "", ()


def _cirsoc_steel(studs: bool, fy: float, db: float, grade: str | None) -> tuple[float, str, tuple[str, ...]]:
    """SI only. No implicit upgrade of a bar or a stud to high-strength wire."""
    if studs:
        if grade is not None:
            raise ValueError("steel_grade describes stirrups only. Verify stud assemblies separately.")
        if fy > 420.0 + 1e-9:
            raise NotImplementedError("Stud f_yt above 420 MPa is outside this preliminary model. Review §20.4.1.")
        return min(fy, 420.0), "stud", ("verify_stud_assembly_20_4_1",)

    # Tables 20.2.1 and 20.2.2. The name specifies the material being modelled,
    # not a certificate of conformity, anchorage or weld quality.
    if grade is None:
        if isclose(fy, 420.0):
            grade = "ADN 420"
        elif isclose(fy, 220.0):
            grade = "AL 220"
        else:
            raise ValueError("Select steel_grade explicitly for 500 MPa wire or use nominal 220/420 MPa bars.")
    if grade in ("ATR 500 N", "AM 500 N"):
        if not isclose(fy, 500.0) or not 5.0 - 1e-9 <= db <= 12.0 + 1e-9:
            raise ValueError("Table 20.2.2 requires 500 MPa and 5 to 12 mm for structural wire.")
        return 500.0, grade, ("verify_wire_detailing_and_anchorage",)
    bars: tuple[int, ...] = (6, 8, 10, 12, 16, 20, 25)
    if grade in ("ADN 420", "ADN 420 S"):
        bars += (32, 40)
        nominal = 420.0
    elif grade in ("AL 220", "AL 220 S"):
        nominal = 220.0
    else:
        raise ValueError("Unknown CIRSOC steel_grade for a stirrup.")
    if not isclose(fy, nominal) or not any(isclose(db, dia) for dia in bars):
        raise ValueError("Bar diameter or f_yt inconsistent with CIRSOC Table 20.2.1.")
    return nominal, grade, ("verify_stirrup_material_20_2_1",)


def aci_rules(imperial: bool) -> PunchingRules:
    return PunchingRules(
        "ACI 318-19 in-lb" if imperial else "ACI 318-19 SI",
        ACI_US if imperial else ACI_SI,
        2500.0 if imperial else 17.0,
        partial(_aci_steel, imperial),
    )


def cirsoc_rules(imperial: bool) -> PunchingRules:
    if imperial:
        raise ValueError("CIRSOC 201-25 punching requires metric concrete properties.")
    return PunchingRules("CIRSOC 201-25", CIRSOC_SI, 20.0, _cirsoc_steel)
