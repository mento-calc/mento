from __future__ import annotations

import math
from copy import copy, deepcopy
from collections.abc import Collection
from itertools import combinations
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Mapping, Optional, Tuple

from mento.units import Quantity

from mento.codes.registry import design_code
from mento.column import Column, WallSupport
from mento.forces import Forces
from mento.material import Concrete, SteelBar
from mento.plots.punching import plot_punching_node
from mento.punching_geometry import circular_opening_shadow_angles, plan_outline, rectangular_opening_shadow_angles
from mento.punching_perimeter import CriticalPerimeter, build_critical_perimeter
from mento.punching_placement import NodeGeometry
from mento.punching_rebar import PunchingReinforcement
from mento.punching_results import (
    PunchingCheck,
    PunchingCheckNotRunError,
    PunchingComparison,
    PunchingConnection,
    PunchingDesign,
    PunchingRequirement,
    envelope_punching,
    identify_checks,
)
from mento.reports import punching as punching_reports
from mento.units import MPa, cm, deg, inch, kNm, mm, ureg


if TYPE_CHECKING:
    from shapely.geometry import Polygon


#: Bar assumed in each direction when the user declares no reinforcement.
#: ``d_avg = h - c_c - d_b`` falls out of a two-mat layout of this diameter,
#: which is the estimate the class has always used.
_BAR_ESTIMATE_METRIC = 16 * mm
_BAR_ESTIMATE_IMPERIAL = 0.625 * inch  # ~#5 bar


@dataclass
class PunchingSlab:
    """
    Two-way slab at a column, for punching shear analysis.

    The top (tension) reinforcement over the column is declared as bars, and the
    effective depths and reinforcement ratios are *derived* from them::

        slab = PunchingSlab(concrete=conc, steel_bar=steel, h=25*cm, c_c=25*mm)
        slab.set_rebar_x(d_b1=12*mm, s_b1=15*cm,    # base mat, x
                         d_b3=16*mm, s_b3=15*cm)    # extra bars over the column
        slab.set_rebar_y(d_b1=12*mm, s_b1=15*cm)
        slab.d_x, slab.d_y, slab.d_avg
        slab.rho_x, slab.rho_y, slab.rho_l

    Position 1 is the base mat and position 3 a second, interleaved set, the
    same convention as ``OneWaySlab.set_slab_longitudinal_rebar_top``.

    ρ and *d* are not independent — ρ = A_s/(b·d) — so neither can be set on its
    own. ``rho_x`` / ``rho_y`` / ``rho_l`` and ``d_x`` / ``d_y`` / ``d_avg`` are
    read-only; :meth:`set_effective_depth` is the escape hatch for a layout the
    bar declaration cannot express, and it re-derives ρ from the depths it sets.

    Parameters
    ----------
    concrete : Concrete
    steel_bar : SteelBar
    h : Quantity — slab thickness
    c_c : Quantity — clear cover to the outermost bar
    outer_direction : "x" | "y" — which top mat sits closest to the slab face.
        It moves each effective depth by one bar diameter, so it is a real
        detailing input rather than a convention.

    Notes
    -----
    With no reinforcement declared, the effective depths fall back to a two-mat
    Ø16 (metric) / #5 (imperial) layout, which reproduces the historical
    ``d_avg = h - c_c - 16 mm`` estimate. That is enough for an ACI 318-19
    punching check, whose ``v_c`` does not use ρ at all; an EN 1992 check needs
    ρ and has none, so ``rho_x`` / ``rho_y`` are ``None`` rather than zero —
    ρ = 0 would silently collapse ``v_Rd,c`` to ``v_min``.
    """

    concrete: Concrete
    steel_bar: SteelBar
    h: Quantity
    c_c: Quantity
    outer_direction: Literal["x", "y"] = "x"

    def _validate_geometry(self) -> None:
        # Slab thickness must be a physical length.
        if not isinstance(self.h, Quantity) or not self.h.check("[length]"):
            raise TypeError("h must be a length Quantity.")

        h_mm = self.h.to("mm").magnitude
        if not math.isfinite(h_mm) or h_mm <= 0:
            raise ValueError("h must be greater than zero.")

        # Cover must be a physical length.
        if not isinstance(self.c_c, Quantity) or not self.c_c.check("[length]"):
            raise TypeError("c_c must be a length Quantity.")

        cover_mm = self.c_c.to("mm").magnitude
        if not math.isfinite(cover_mm) or cover_mm < 0:
            raise ValueError("c_c must be greater than or equal to zero.")

        if self.outer_direction not in ("x", "y"):
            raise ValueError(f"outer_direction must be 'x' or 'y', got {self.outer_direction!r}")

    def __post_init__(self) -> None:
        zero = self._zero_diameter()
        # Two interleaved bar sets per direction: position 1 (base mat) and
        # position 3 (the extra bars over the column).
        self._d_b1_x, self._s_b1_x = zero, 0 * cm
        self._d_b3_x, self._s_b3_x = zero, 0 * cm
        self._d_b1_y, self._s_b1_y = zero, 0 * cm
        self._d_b3_y, self._s_b3_y = zero, 0 * cm

        # Set by set_effective_depth; None means "derive from the bars".
        self._d_x_override: Optional[Quantity] = None
        self._d_y_override: Optional[Quantity] = None

        # Filled by the Markdown view, as on every other element.
        self._md_data: str = ""

        self._depths()

    # ------------------------------------------------------------------
    # Reinforcement
    # ------------------------------------------------------------------

    def set_rebar_x(
        self,
        d_b1: Quantity = 0 * mm,
        s_b1: Quantity = 0 * cm,
        d_b3: Quantity = 0 * mm,
        s_b3: Quantity = 0 * cm,
    ) -> None:
        """Declare the top reinforcement spanning in x, and re-derive *d* and ρ.

        Args:
            d_b1: Diameter of the position 1 bars — the base mat.
            s_b1: Spacing of the position 1 bars.
            d_b3: Diameter of the position 3 bars — the extra bars over the column.
            s_b3: Spacing of the position 3 bars.

        The call replaces whatever was declared in x, so omitting position 3
        clears it rather than keeping a previous value.
        """
        self._set_rebar("x", d_b1, s_b1, d_b3, s_b3)

    def set_rebar_y(
        self,
        d_b1: Quantity = 0 * mm,
        s_b1: Quantity = 0 * cm,
        d_b3: Quantity = 0 * mm,
        s_b3: Quantity = 0 * cm,
    ) -> None:
        """Declare the top reinforcement spanning in y, and re-derive *d* and ρ.

        See :meth:`set_rebar_x`; the two directions are independent.
        """
        self._set_rebar("y", d_b1, s_b1, d_b3, s_b3)

    def set_effective_depth(self, d_x: Optional[Quantity] = None, d_y: Optional[Quantity] = None) -> None:
        """Override the derived effective depths, one direction or both.

        For a layout the bar declaration cannot express — a mat at a varying
        depth, a depth read off a drawing. ρ is re-derived from the declared
        bars against the depth given here, so the two stay consistent, which is
        exactly what assigning to ``d_avg`` used to break.

        Omitted directions retain their current setting. Use clear_effective_depth to derive again.
        """
        if d_x is None and d_y is None:
            raise ValueError("set_effective_depth needs d_x, d_y, or both.")
        for name, value in (("d_x", d_x), ("d_y", d_y)):
            if value is None:
                continue
            if not isinstance(value, Quantity) or not value.check("[length]"):
                raise TypeError(f"{name} must be a length Quantity.")
            if not math.isfinite(value.to("mm").magnitude) or value.magnitude <= 0:
                raise ValueError(f"{name} must be greater than zero.")
        candidate = copy(self)
        if d_x is not None:
            candidate._d_x_override = d_x
        if d_y is not None:
            candidate._d_y_override = d_y
        self._accept_depths(candidate)

    def clear_effective_depth(self, direction: Literal["x", "y", "both"] = "both") -> None:
        """Return selected directions to the depths derived from the bars."""
        if direction not in ("x", "y", "both"):
            raise ValueError("Choose x, y or both.")
        candidate = copy(self)
        if direction != "y":
            candidate._d_x_override = None
        if direction != "x":
            candidate._d_y_override = None
        self._accept_depths(candidate)

    def _accept_depths(self, candidate: PunchingSlab) -> None:
        candidate._depths()
        self._d_x_override = candidate._d_x_override
        self._d_y_override = candidate._d_y_override

    def _set_rebar(
        self,
        direction: str,
        d_b1: Quantity,
        s_b1: Quantity,
        d_b3: Quantity,
        s_b3: Quantity,
    ) -> None:
        for position, d_b, s_b in ((1, d_b1, s_b1), (3, d_b3, s_b3)):
            self._validate_bar_set(direction, position, d_b, s_b)
        candidate = copy(self)
        changes = {
            f"_d_b1_{direction}": d_b1,
            f"_s_b1_{direction}": s_b1,
            f"_d_b3_{direction}": d_b3,
            f"_s_b3_{direction}": s_b3,
        }
        for key, value in changes.items():
            setattr(candidate, key, value)
        candidate._depths()
        for key, value in changes.items():
            setattr(self, key, value)

    @staticmethod
    def _validate_bar_set(direction: str, position: int, d_b: Quantity, s_b: Quantity) -> None:
        """A diameter and a spacing are meaningless without each other."""
        label = f"position {position} in {direction}"
        for name, value in ((f"d_b{position}", d_b), (f"s_b{position}", s_b)):
            if not isinstance(value, Quantity) or not value.check("[length]"):
                raise TypeError(f"{name} must be a length Quantity.")
            if not math.isfinite(value.magnitude):
                raise ValueError(f"{name} must be finite.")
            if value.magnitude < 0:
                raise ValueError(f"{name} must be greater than or equal to zero.")
        has_bar = d_b.magnitude > 0
        has_spacing = s_b.magnitude > 0
        if has_bar != has_spacing:
            missing = "a spacing" if has_bar else "a diameter"
            raise ValueError(f"The bars at {label} need {missing} as well.")

    # ------------------------------------------------------------------
    # Derived geometry
    # ------------------------------------------------------------------

    def _zero_diameter(self) -> Quantity:
        return 0 * mm if self.concrete.unit_system == "metric" else 0 * inch

    def _bar_estimate(self) -> Quantity:
        if self.concrete.unit_system == "metric":
            return _BAR_ESTIMATE_METRIC
        return _BAR_ESTIMATE_IMPERIAL

    def _governing_diameter(self, direction: str) -> Quantity:
        """The bar that sets the depth of a mat: the largest one declared in it.

        Two interleaved sets of different diameters do not sit at one depth. The
        larger one governs, which is the conservative reading of the pair and
        the one a drawing dimensions to.
        """
        d_b1 = getattr(self, f"_d_b1_{direction}")
        d_b3 = getattr(self, f"_d_b3_{direction}")
        largest = max((d_b1, d_b3), key=lambda d_b: d_b.to("mm").magnitude)
        if largest.magnitude <= 0:
            return self._bar_estimate()
        return largest

    def _depths(self) -> tuple[Quantity, Quantity]:
        """Stack the two mats under the cover and record where each one sits."""
        self._validate_geometry()
        d_b_x = self._governing_diameter("x")
        d_b_y = self._governing_diameter("y")
        free: Quantity = self.h - self.c_c

        if self.outer_direction == "x":
            d_x: Quantity = free - d_b_x / 2
            d_y: Quantity = free - d_b_x - d_b_y / 2
        else:
            d_y = free - d_b_y / 2
            d_x = free - d_b_y - d_b_x / 2

        d_x = self._d_x_override if self._d_x_override is not None else d_x
        d_y = self._d_y_override if self._d_y_override is not None else d_y

        if not all(0 < depth.to("mm").magnitude < math.inf for depth in (d_x, d_y)):
            raise ValueError("d_avg must be greater than zero: h is too small for the given c_c and bar layout.")
        return d_x, d_y

    @property
    def d_x(self) -> Quantity:
        """Effective depth of the reinforcement spanning in x."""
        return self._depths()[0]

    @property
    def d_y(self) -> Quantity:
        """Effective depth of the reinforcement spanning in y."""
        return self._depths()[1]

    @property
    def d_avg(self) -> Quantity:
        """Mean effective depth, ``(d_x + d_y)/2`` — EN 1992-1-1 eq. (6.32)."""
        dx, dy = self._depths()
        return (dx + dy) / 2

    @d_avg.setter
    def d_avg(self, value: Quantity) -> None:
        raise AttributeError(
            "d_avg is derived from d_x and d_y and cannot be assigned: it would leave "
            "rho_x and rho_y computed against a different depth. Declare the bars with "
            "set_rebar_x() / set_rebar_y(), or set the depths directly with "
            "set_effective_depth(d_x=..., d_y=...), which re-derives rho with them."
        )

    # ------------------------------------------------------------------
    # Derived reinforcement ratios
    # ------------------------------------------------------------------

    def _bar_sets(self, direction: str) -> Tuple[Tuple[Quantity, Quantity], ...]:
        return (
            (getattr(self, f"_d_b1_{direction}"), getattr(self, f"_s_b1_{direction}")),
            (getattr(self, f"_d_b3_{direction}"), getattr(self, f"_s_b3_{direction}")),
        )

    def _A_s(self, direction: str) -> Optional[Quantity]:
        """Top steel per unit width in one direction, base mat plus extra bars."""
        total: Quantity = 0 * mm**2 / mm
        declared = False
        for d_b, s_b in self._bar_sets(direction):
            if d_b.magnitude <= 0:
                continue
            declared = True
            total = total + (math.pi * d_b**2 / 4) / s_b
        if not declared:
            return None
        return total

    @property
    def A_s_x(self) -> Optional[Quantity]:
        """Top steel per unit width spanning in x; ``None`` if none declared."""
        return self._A_s("x")

    @property
    def A_s_y(self) -> Optional[Quantity]:
        """Top steel per unit width spanning in y; ``None`` if none declared."""
        return self._A_s("y")

    def _rho(self, direction: str) -> Optional[float]:
        A_s = self._A_s(direction)
        if A_s is None:
            return None
        d = self.d_x if direction == "x" else self.d_y
        return float((A_s / d).to("").magnitude)

    @property
    def rho_x(self) -> Optional[float]:
        """Top reinforcement ratio spanning in x; ``None`` if no bars declared.

        ``A_s,x / d_x`` per unit width. EN 1992-1-1 §6.4.4(1) averages ρ over
        the column width plus 3·d each side; the extra bars over the column are
        assumed to span that band, so the width cancels out of the ratio.
        The code's ρ ≤ 0.02 cap belongs to the check, not to the geometry, and
        is not applied here.
        """
        return self._rho("x")

    @property
    def rho_y(self) -> Optional[float]:
        """Top reinforcement ratio spanning in y; ``None`` if no bars declared."""
        return self._rho("y")

    @property
    def rho_l(self) -> Optional[float]:
        """``√(ρ_x·ρ_y)`` — EN 1992-1-1 §6.4.4(1). ``None`` unless both are known."""
        rho_x, rho_y = self.rho_x, self.rho_y
        if rho_x is None or rho_y is None:
            return None
        return math.sqrt(rho_x * rho_y)

    @property
    def has_rebar(self) -> bool:
        """Whether enough bars are declared for ρ to exist in both directions."""
        return self.rho_l is not None

    @property
    def unit_system(self) -> str:
        return self.concrete.unit_system

    # ------------------------------------------------------------------
    # Presentation — delegates, as on every other element
    # ------------------------------------------------------------------

    @property
    def data(self) -> None:
        """Show the slab's geometry, reinforcement and materials as Markdown."""
        return punching_reports.slab_data(self)


@dataclass
class Opening:
    """
    Slab opening near a column, for punching shear perimeter reduction.

    Parameters
    ----------
    shape : "rectangular" | "circular"
    x : Quantity — x-offset of opening centre from column centroid (+ = right)
    y : Quantity — y-offset of opening centre from column centroid (+ = up)
    b : Quantity — opening width along its local x-axis (rectangular only)
    h : Quantity — opening height along its local y-axis (rectangular only)
    diameter : Quantity — opening diameter (circular only)
    rotation : Quantity — counterclockwise rotation of the opening's local axes
        relative to the global axes, about its own centre. Defaults to 0 degrees.
        Has no geometric effect on circular openings.
    """

    shape: Literal["rectangular", "circular"]
    x: Quantity
    y: Quantity
    b: Quantity = field(default=0 * cm)
    h: Quantity = field(default=0 * cm)
    diameter: Quantity = field(default=0 * cm)
    rotation: Quantity = field(default_factory=lambda: 0 * deg)

    def __post_init__(self) -> None:
        if self.shape not in ("rectangular", "circular"):
            raise ValueError(f"Opening shape must be 'rectangular' or 'circular', got {self.shape!r}")

        if not isinstance(self.rotation, Quantity):
            raise TypeError("Opening rotation must be an angular Quantity.")

        if not math.isfinite(self.rotation.to("radian").magnitude):
            raise ValueError("Opening rotation must be finite.")

    def shadow_angles(self) -> Tuple[float, float]:
        """Return the opening's geometric shadow angles in global radians.

        Convert all lengths to millimetres before calling the float geometry.
        This does not decide design-code applicability, check overlap with
        the complete column footprint, or modify any perimeter.
        """
        x = float(self.x.to(mm).magnitude)
        y = float(self.y.to(mm).magnitude)

        if self.shape == "rectangular":
            return rectangular_opening_shadow_angles(
                x=x,
                y=y,
                b=float(self.b.to(mm).magnitude),
                h=float(self.h.to(mm).magnitude),
                rotation=float(self.rotation.to(ureg.radian).magnitude),
            )

        if self.shape == "circular":
            return circular_opening_shadow_angles(
                x=x,
                y=y,
                radius=float(self.diameter.to(mm).magnitude) / 2,
            )

        raise ValueError(f"Unsupported opening shape: {self.shape!r}")

    def outline(self) -> Polygon:
        """The area the opening takes out of the slab in plan, in millimetres."""
        size = self.b if self.shape == "rectangular" else self.diameter
        return plan_outline(
            self.shape,
            float(self.x.to(mm).magnitude),
            float(self.y.to(mm).magnitude),
            float(size.to(mm).magnitude),
            float(self.h.to(mm).magnitude),
            rotation=float(self.rotation.to(ureg.radian).magnitude),
        )


@dataclass
class Capital:
    """
    Rectangular thickening centred on the column and trimmed at free slab edges.

    Parameters
    ----------
    b : Quantity — capital width in x-direction
    h : Quantity — capital width in y-direction
    thickness : Quantity — additional depth below slab soffit
    kind : shear_cap or drop_panel. The latter also checks span and thickness criteria.
    span_x, span_y : governing centre-to-centre spans for a drop panel.
    """

    b: Quantity
    h: Quantity
    thickness: Quantity
    kind: Literal["shear_cap", "drop_panel"] = "shear_cap"
    span_x: Quantity | None = None
    span_y: Quantity | None = None

    def __post_init__(self) -> None:
        if self.kind not in ("shear_cap", "drop_panel"):
            raise ValueError("Choose shear_cap or drop_panel.")
        if self.thickness.to("mm").magnitude <= 0:
            raise ValueError("Capital thickness must be positive")


def _require_quantity(name: str, value: object, dimension: str, what: str) -> None:
    """Refuse, by the field's name, a value that is not a finite Quantity of ``dimension``."""
    if not isinstance(value, Quantity) or not value.check(dimension):
        raise TypeError(f"{name} must be {what} Quantity, got {value!r}.")
    if not math.isfinite(float(value.magnitude)):
        raise ValueError(f"{name} must be finite, got {value!r}.")


def _translated_coordinate(origin: Quantity, step: Quantity) -> Quantity:
    """Round only cancellation noise, in the units of the latest increment."""
    previous = origin.to(step.units)
    result: Quantity = step + previous
    a, b = float(previous.magnitude), float(step.magnitude)
    # Four representable steps allow for conversion and the preceding addition.
    # Never round a displacement from zero, however small.
    if (a < 0 < b or b < 0 < a) and abs(result.magnitude) <= 4 * math.ulp(max(abs(a), abs(b))):
        return 0 * step.units
    return result


@dataclass(frozen=True, kw_only=True)
class PunchingForces:
    """The actions the columns apply to the slab at a punching node, for one load combination.

    A punching node is a slab-column joint, not a member section, so its actions
    are not a :class:`~mento.forces.Forces`: there ``M_y`` is a member's sagging
    moment and ``V_z`` a magnitude, and ``N_x`` has no meaning at a node.

    **Frame.** x and y lie in the plane of the slab, parallel to its axes; z points
    up; the three are right-handed. The origin O is the centroid of the column
    cross-section at the joint.

    Parameters
    ----------
    label : str
        Name of the load combination.
    V_z : Quantity
        The vertical force the columns apply to the slab, signed, positive up.
        Positive: the columns push the slab up, as under a slab carrying gravity
        load on a column below. Negative: the columns pull the slab down, as with
        a column planted on the slab, a hanger or uplift; that is reversed
        punching, which mento does not check yet.
    M_x : Quantity, default 0
        The moment the columns apply to the slab about the x axis through O.
        Positive: the columns push the slab up harder on its +y side. Negative:
        harder on its -y side.
    M_y : Quantity, default 0
        The moment the columns apply to the slab about the y axis through O.
        Positive: harder on the +x side. Negative: harder on the -x side. Each
        sign is defined by the side loaded, so the pair does not follow the
        right-hand rule.
    q_u : Quantity, default 0
        Factored uniform downward pressure acting over the full area inside
        the perimeter. Give the gross actions at O when using this option.
        Leave zero for net actions already reduced to O.

    Notes
    -----
    The moments are given **at the joint**, about O, because that is what an
    analysis reports and what is the same for every critical section.

    ``moments_about`` is the point the moments are taken about, (x, y) measured
    from O. It is (0, 0) for actions as entered and cannot be declared: only
    :meth:`about` moves it, so actions moved to a section centroid say so and
    cannot pass for actions at the joint.

    From ETABS, for a column with no rotation, x is the column's local axis 2 and
    y its local axis 3. From the column forces, ``M_x`` is M2 and ``M_y`` is M3 at
    the top of the column below, minus those at the bottom of the column above.
    Two fields of the ETABS punching report are not joint moments: "Moment Mu2/Mu3" is already taken about the centroid of the critical
    section, with Mu3 of the opposite sign to ``M_y``, and "Unbalanced Moment" is
    γ_v times that one. Entering either here would move it twice.
    """

    label: str
    V_z: Quantity
    M_x: Quantity = 0 * kNm
    M_y: Quantity = 0 * kNm
    # Factored pressure acting downward over the full enclosed slab area.
    # V_z and moments at O must be gross if this is supplied.
    q_u: Quantity = 0 * MPa
    # An init field lets dataclasses.replace preserve the reference on relabel.
    _point: Tuple[Quantity, Quantity] = field(default_factory=lambda: (0 * mm, 0 * mm), repr=False)

    @property
    def moments_about(self) -> Tuple[Quantity, Quantity]:
        """Reference of both moments relative to the column centroid."""
        return self._point

    def __post_init__(self) -> None:
        if not isinstance(self.label, str):
            raise TypeError(f"label must be a string naming the load combination, got {self.label!r}.")
        _require_quantity("V_z", self.V_z, "[force]", "a force")
        _require_quantity("q_u", self.q_u, "[pressure]", "a uniform pressure")
        if self.q_u.magnitude < 0:
            raise ValueError("q_u must be nonnegative (downward).")
        _require_quantity("M_x", self.M_x, "[force] * [length]", "a moment (force × length)")
        _require_quantity("M_y", self.M_y, "[force] * [length]", "a moment (force × length)")

    def about(self, x: Quantity, y: Quantity) -> PunchingForces:
        """The same actions, with the moments taken about the point G = (x, y).

        (x, y) is measured from the point the moments are about now: the column
        centroid O for actions as entered. ``V_z`` does not change. Each moment
        loses the one of ``V_z`` applied at O::

            M_x(G) = M_x − V_z·y        M_y(G) = M_y − V_z·x

        Physically: with G on the +y side of O, an upward ``V_z`` at O lifts the
        −y side of G, a negative ``M_x`` about G; with G on the +x side, it lifts
        the −x side, a negative ``M_y``.

        The result records the point: its ``moments_about`` is this one's moved
        by (x, y). Moving it on by (x₂, y₂) is the same as moving by
        (x + x₂, y + y₂) at once, and ``about(-x, -y)`` brings it back.
        """
        _require_quantity("x", x, "[length]", "a length")
        _require_quantity("y", y, "[length]", "a length")
        x_0, y_0 = self.moments_about
        point = (_translated_coordinate(x_0, x), _translated_coordinate(y_0, y))
        return replace(self, M_x=self.M_x - self.V_z * y, M_y=self.M_y - self.V_z * x, _point=point)


def _punching_forces(forces: object) -> list[PunchingForces]:
    """The node's load combinations as a list, each one a :class:`PunchingForces` at the joint.

    A member's :class:`~mento.forces.Forces` is refused rather than converted:
    its signs mean something else, and guessing them at a node is exactly the
    silent error the separate class exists to prevent. So are actions whose
    moments are no longer about the column centroid: the node moves them to
    each critical section itself, and would move them a second time.
    """
    given = list(forces) if isinstance(forces, (list, tuple)) else [forces]
    if not given:
        raise ValueError("PunchingNode requires at least one PunchingForces combination.")
    items: list[PunchingForces] = []
    for item in given:
        if isinstance(item, Forces):
            raise TypeError(
                f"PunchingNode takes {PunchingForces.__name__}, not Forces. Forces describes a member section: "
                "its M_y is a beam's sagging moment, its V_z a shear magnitude, and its N_x, the axial "
                "force, has no meaning at a slab node. At a node the actions are the ones the columns apply "
                "to the slab, signed: V_z positive up, M_x positive if it loads the +y side and M_y the +x "
                f"side, both at the joint. Declare them with {PunchingForces.__name__}(label=..., V_z=..., M_x=..., M_y=...)."
            )
        if not isinstance(item, PunchingForces):
            raise TypeError(f"forces takes {PunchingForces.__name__}, one or a list, got {item!r}.")
        x, y = item.moments_about
        if x.magnitude != 0 or y.magnitude != 0:
            raise ValueError(
                f"Combination '{item.label}' has its moments taken about ({x:~P.6g}, {y:~P.6g}) from the "
                "column centroid, not at the joint. PunchingNode takes the actions at the joint and moves "
                "them to each critical section itself, so actions already moved with about() would be "
                "moved twice. Pass the actions as entered."
            )
        items.append(item)
    return items


#: The sides of the node a free edge can be declared on, in the node's axes.
#: Each one is, for now, an infinite straight edge parallel to a slab axis.
_EDGE_SIDES = ("+x", "-x", "+y", "-y")


def _free_edges(edges: object) -> Mapping[str, Quantity]:
    """The declared free edges, validated by side, in the order of ``_EDGE_SIDES``."""
    if edges is None:
        return MappingProxyType({})
    if not isinstance(edges, Mapping):
        raise TypeError(
            "edges must be a mapping from a side ('+x', '-x', '+y', '-y') to the distance from the "
            f"column face to the slab edge, e.g. edges={{'+x': 0 * cm}}; got {edges!r}."
        )
    for side, distance in edges.items():
        if side not in _EDGE_SIDES:
            raise ValueError(
                f"edges has a side {side!r}: a free edge is declared on one of {_EDGE_SIDES}, parallel to "
                "the slab axes. Skewed or finite edges are not supported yet."
            )
        _require_quantity(f"edges[{side!r}]", distance, "[length]", "a length")
        if distance.magnitude < 0:
            raise ValueError(
                f"edges[{side!r}] is the distance from the column face to the slab edge and cannot be "
                f"negative, got {distance!r}; 0 means the edge is flush with the face."
            )
    return MappingProxyType({side: edges[side] for side in _EDGE_SIDES if side in edges})


def _compare(left: tuple[PunchingCheck, ...], right: tuple[PunchingCheck, ...]) -> PunchingComparison | None:
    """Both corner methods side by side, or ``None`` where no section is an L."""
    cases = (case for result in (*left, *right) for case in result.section_checks or (result,))
    if not any(case.section is not None and len(case.section.edges) == 2 for case in cases):
        return None
    pairs = tuple(zip(left, right, strict=True))
    crossings = tuple(x.combination for x, y in pairs if (x.DCR > 1) != (y.DCR > 1))
    return PunchingComparison(envelope_punching(left), envelope_punching(right), crossings, pairs)


class PunchingNode(NodeGeometry):
    """
    A slab-column connection: a PunchingSlab on its support, with the actions of
    one or more load combinations.

    Parameters
    ----------
    slab : PunchingSlab
    column : Column or WallSupport
        A wall has its geometry only: :meth:`critical_section` builds around its
        end or its corner, and :meth:`check` refuses it.
    forces : PunchingForces or list[PunchingForces]
        The actions the columns apply to the slab at the joint, one per load
        combination; :class:`PunchingForces` states the signs. A member's
        :class:`~mento.forces.Forces` is refused with a TypeError that says why,
        and so are actions already moved off the joint with
        :meth:`PunchingForces.about`.
    openings : list[Opening], optional
    capital : Capital, optional
    column_model : str, optional
        Choose "equivalent_square" for a circle or regular polygon, or
        "circular_arc" for an experimental round perimeter on a circle.
        Give edge distances from the actual support, before conversion.
    rotation : Quantity, optional, keyword only
        Counterclockwise turn of a rectangular column about its axis, from the
        axes of the slab. Forces and openings stay in the axes of the slab, and
        so do the results. For interior columns only: near a free edge or under
        a thickening the section of a turned column has no rule yet.
    corner_method : str, optional
        For a governing L choose "slab_axes_v11" or "principal_axes_421_20".
        The choice applies to all combinations. Closed and U sections use slab axes.
    edges : mapping of side to length, optional, keyword only
        The free edges of the slab near the column. The key is the side of the
        column the edge runs along, ``"+x"``, ``"-x"``, ``"+y"`` or ``"-y"``; the
        value is the distance from the column face to the slab edge, 0 when the
        edge is flush with the face: ``edges={"+x": 0 * cm, "-y": 15 * cm}``.
        With no edges the slab runs on past the column on every side. Kept on
        :attr:`edges` as given, in the order ``+x, -x, +y, -y``.
    reinforcement : StudRails, StirrupStrips or StirrupGrid, optional, keyword only
        Shear reinforcement to place in plan with :meth:`reinforcement_layout`.
        No code checks it yet, so :meth:`check` refuses a node that has it.
        :meth:`design` sizes a reinforcement for a node without one.
    """

    _last_id: int = 0

    def __init__(
        self,
        slab: PunchingSlab,
        column: Column | WallSupport,
        forces: PunchingForces | list[PunchingForces] | tuple[PunchingForces, ...],
        openings: Optional[list[Opening]] = None,
        capital: Optional[Capital] = None,
        *,
        edges: Optional[Mapping[str, Quantity]] = None,
        column_model: Literal["equivalent_square", "circular_arc"] | None = None,
        corner_method: Literal["slab_axes_v11", "principal_axes_421_20"] | None = None,
        reinforcement: Optional[PunchingReinforcement] = None,
        rotation: Optional[Quantity] = None,
    ) -> None:
        actions = _punching_forces(forces)
        free_edges = _free_edges(edges)
        if corner_method not in (None, "slab_axes_v11", "principal_axes_421_20"):
            raise ValueError("Unknown corner_method. Choose slab_axes_v11 or principal_axes_421_20.")
        if column_model not in (None, "equivalent_square", "circular_arc"):
            raise ValueError("Unknown column_model.")
        if isinstance(column, WallSupport):
            if free_edges or column_model is not None or corner_method is not None:
                raise ValueError("A wall takes no edges, column_model or corner_method.")
        elif column_model is not None and column.shape == "rectangular":
            raise ValueError("A rectangular column does not take a column_model.")
        elif column_model == "circular_arc" and column.shape != "circular":
            raise ValueError("circular_arc requires a circular column.")
        self._column_model = column_model
        self._corner_method = corner_method
        self.slab = slab
        self.column = column
        self.forces = actions
        self.openings = openings if openings is not None else []
        self.capital = capital
        self.edges = free_edges
        self.reinforcement = reinforcement
        self.rotation = 0 * deg if rotation is None else rotation
        self.turn()
        if reinforcement is not None:
            self._reinforceable()
        PunchingNode._last_id += 1
        self._id = PunchingNode._last_id
        self._punching_checks: Tuple[PunchingCheck, ...] = ()
        self._punching_checked = False
        self._checked_forces: Tuple[PunchingForces, ...] = ()
        self._connection: Optional[PunchingConnection] = None
        self._checked_inputs: Optional[Tuple[object, ...]] = None

    @property
    def id(self) -> int:
        return self._id

    @property
    def column_model(self) -> str | None:
        """Explicit support idealization used for circular or polygonal checks."""
        return self._column_model

    @property
    def corner_method(self) -> str | None:
        """Requested model for L sections, fixed for the node."""
        return self._corner_method

    @property
    def loaded_column(self) -> Column:
        """The column, for a check that has no rule for the end or the corner of a wall."""
        if isinstance(self.column, WallSupport):
            raise NotImplementedError(
                "The check at the end or the corner of a wall is not implemented yet; see "
                "docs/architecture/punching-roadmap.md. Its section is PunchingNode.critical_section()."
            )
        return self.column

    def turn(self) -> float:
        """The turn of the column in radians, refused where a turned column has no model."""
        if not isinstance(self.rotation, Quantity) or not self.rotation.check("[]"):
            raise TypeError("rotation takes an angle, such as 30 * deg.")
        angle = float(self.rotation.to("radian").magnitude)
        if not math.isfinite(angle):
            raise ValueError("The rotation of the column must be finite.")
        if angle:
            if isinstance(self.column, WallSupport) or self.column.shape != "rectangular":
                raise ValueError("Only a rectangular column takes a rotation.")
            if self.edges or self.capital is not None:
                raise NotImplementedError(
                    "A turned column is checked as an interior one only: near a free edge or under a thickening "
                    "its section has no rule yet."
                )
        return angle

    def critical_perimeter(
        self,
        offset: Quantity,
        *,
        corners: str = "straight",
        chords: int = 32,
        edges: Optional[Collection[str]] = None,
    ) -> CriticalPerimeter:
        """The perimeter ``offset`` away from the column faces.

        The node's counterpart of a section's ``A_x`` or ``I_y``: the design
        code passes the parameters and composes its own quantities from the
        result (``b_o`` and ``J_c``, ``u_1`` and ``W_1``). The node builds the
        one perimeter it is asked for and never picks among candidates. It
        runs around the column, not around a capital.

        Args:
            offset: Distance from the column faces to the perimeter, a length.
            corners: ``"straight"``, or ``"round"`` for quarter circles of
                radius ``offset`` around the column corners.
            chords: Chords per quarter circle, for round corners.
            edges: The declared free edges the legs run to, by side, such as
                ``("+x",)``; ``()`` is the closed ring. The declared edges
                left out still decide
                :attr:`~mento.punching_perimeter.CriticalPerimeter.fits`.
                :meth:`free_edge_subsets` lists every choice. Required on a
                node that declares free edges: which ones the governing
                section reaches is the design code's rule, and the ring is
                the longer, unsafe answer. A node with no free edge needs no
                ``edges``.

        Returns:
            The perimeter, its lengths in the unit of the column's ``b``.

        Raises:
            NotImplementedError: For a nonrectangular column, or a node with openings,
                whose effective perimeters are available via check().
            TypeError: For ``edges`` given as a single string.
            ValueError: For ``edges`` left out on a node that declares free
                edges, for a side in ``edges`` with no free edge declared on
                the node, or for all four sides at once.
        """
        column = self.loaded_column
        if column.shape != "rectangular":
            raise NotImplementedError(
                f"critical_perimeter builds around a rectangular column only; this node's column is "
                f"{column.shape}. Use check() with column_model and inspect shear.section_checks."
            )
        if self.openings:
            raise NotImplementedError(
                "For openings use check() and inspect shear.section_checks. A gross perimeter omits the opening reductions."
            )
        return build_critical_perimeter(
            column.b,
            column.h,
            offset,
            corners=corners,
            chords=chords,
            edges=self.edges,
            reach=self._selected_edges(edges),
        )

    def _selected_edges(self, edges: object) -> Tuple[str, ...]:
        """The sides in ``edges``, each one a free edge declared on this node.

        Leaving ``edges`` out is the closed ring, which on a node with free
        edges is longer than the perimeter that resists: the caller has to say
        which edges the legs reach, ``()`` included.
        """
        if edges is None:
            if self.edges:
                raise ValueError(
                    f"This node declares the free edges {tuple(self.edges)}: say which of them the legs of "
                    f"the perimeter run to, with edges=() for the closed ring. Left out, the ring comes back "
                    f"longer than the perimeter that resists, so b_o is too large and the stress too low. "
                    f"free_edge_subsets() lists every choice; which one governs is the design code's rule."
                )
            return ()
        if isinstance(edges, str) or not isinstance(edges, Collection):
            raise TypeError(f"edges takes a sequence of sides, such as ('+x',), got {edges!r}.")
        for side in edges:
            if side not in self.edges:
                raise ValueError(
                    f"edges selects among the free edges declared on the node, {tuple(self.edges)}; "
                    f"{side!r} is not one of them."
                )
        return tuple(edges)

    def free_edge_subsets(self) -> Tuple[Tuple[str, ...], ...]:
        """Every choice of declared free edges that a perimeter's legs can run to.

        From none, the closed ring, to all of them: fewer sides first, each
        choice in the order ``+x, -x, +y, -y``. Each one is an ``edges`` for
        :meth:`critical_perimeter`, which refuses only the four sides at once
        because they leave no perimeter. Which one governs is the design
        code's rule, not the node's.
        """
        sides = tuple(self.edges)
        return tuple(subset for size in range(len(sides) + 1) for subset in combinations(sides, size))

    def fitting_perimeters(
        self, offset: Quantity, *, corners: str = "straight", chords: int = 32
    ) -> Tuple[CriticalPerimeter, ...]:
        """All contours that fit in the slab at the given offset, in subset order.

        Reaching four edges leaves no line. An empty result means no contour
        fits. Separate pieces and one-leg contours are retained for inspection.
        This is a geometric filter only. It neither ranks candidates nor checks
        resistance. A capital needs separate perimeters at changes of depth.
        """
        if self.capital is not None:
            raise NotImplementedError("A capital needs separate perimeters at changes of depth.")
        candidates = (
            self.critical_perimeter(offset, corners=corners, chords=chords, edges=sides)
            for sides in self.free_edge_subsets()
            if len(sides) < 4
        )
        return tuple(candidate for candidate in candidates if candidate.fits)

    def _shear_checks(self) -> tuple[PunchingCheck, ...]:
        """Calculate one shear scenario without changing the saved run."""
        if not self.forces:
            raise ValueError(f"check() requires at least one {PunchingForces.__name__}.")
        code = design_code(self.slab.concrete)
        if "walls" not in code.punching_scope:
            self.loaded_column
        if self.turn() and "rotation" not in code.punching_scope:
            raise NotImplementedError(f"The check of a turned column is not implemented yet for {code.title}.")
        if self.reinforcement is not None and "reinforcement" not in code.punching_scope:
            raise NotImplementedError(
                f"The check of a declared punching reinforcement is not implemented yet for {code.title}. "
                "reinforcement_layout() places its legs, and design() sizes one for a node without reinforcement."
            )
        checker = code.requires("check_punching")
        forces = _punching_forces(self.forces)
        batch = getattr(code, "check_punching_many", None)
        checks = batch(self, forces) if batch else tuple(checker(self, force) for force in forces)
        return identify_checks(checks)

    def check(self) -> PunchingConnection:
        """Check local shear, strip transfer flexure and minimum steel for all loads.

        Read ``status`` and ``governing`` for the connection. The shear envelope
        is ``result.shear`` and individual shear checks stay on ``punching_checks``.
        Missing reinforcement can leave a connection incomplete even when
        shear is within its limit. EN 1992-1-1 checks punching alone, with the
        detailing of a declared ``reinforcement``. A corner without a ``corner_method`` is
        solved by both: the status is theirs where they agree, and incomplete
        until one is chosen where they do not. Declared top bars are assumed distributed
        and developed across the strip. Anchorage, span design and shear
        reinforcement design are outside this local check.
        """
        self._punching_checked = False
        self._punching_checks = ()
        self._checked_inputs = None
        checks, result = self._solve() if self._corner_method or len(self.edges) < 2 else self._solve_corner()
        self._punching_checks = checks
        self._punching_checked = True
        self._checked_inputs = self._inputs()
        self._checked_forces = tuple(_punching_forces(self.forces))
        self._connection = result
        return result

    def _solve(self) -> tuple[tuple[PunchingCheck, ...], PunchingConnection]:
        """The shear checks and the connection by one method, without saving them."""
        checks = self._shear_checks()
        evaluate = getattr(design_code(self.slab.concrete), "punching_requirements", None)
        shear = envelope_punching(checks)
        requirements: tuple[PunchingRequirement, ...]
        if evaluate is None:
            requirements = tuple(PunchingRequirement.for_shear(r) for r in checks)
            requirements += (PunchingRequirement("strip", "", "incomplete", "strip_checks_unavailable"),)
        else:
            requirements = evaluate(self, checks)
        return checks, PunchingConnection.from_checks(shear, requirements)

    def _by_corner_method(self) -> tuple[PunchingNode, PunchingNode]:
        """This node by each corner method, slab axes first."""
        first, second = copy(self), copy(self)
        first._corner_method = "slab_axes_v11"
        second._corner_method = "principal_axes_421_20"
        return first, second

    def _solve_corner(self) -> tuple[tuple[PunchingCheck, ...], PunchingConnection]:
        """Both corner methods, or a single run where the edges are too far for an L section."""
        (left, first), (right, second) = (node._solve() for node in self._by_corner_method())
        comparison = _compare(left, right)
        if comparison is None:
            return left, first
        result = PunchingConnection.from_methods(first, second, comparison)
        return (right if result.shear is second.shear else left), result

    def _inputs(self) -> Tuple[object, ...]:
        """A copy of what a check reads, to tell whether a result is still the one of this node."""
        slab = self.slab
        return deepcopy(
            (
                (vars(slab.concrete), vars(slab.steel_bar)),
                (slab.h, slab.c_c, slab.d_x, slab.d_y, slab.A_s_x, slab.A_s_y),
                (self.column, self.rotation, self.capital, list(self.openings), dict(self.edges), self.reinforcement),
                (self._column_model, self._corner_method, tuple(_punching_forces(self.forces))),
            )
        )

    @property
    def is_checked(self) -> bool:
        """Whether ``check()`` has run and nothing it read has changed since."""
        return self._checked_inputs is not None and self._checked_inputs == self._inputs()

    @property
    def punching_checks(self) -> Tuple[PunchingCheck, ...]:
        """The shear check of each combination, refused once the node has changed since."""
        if not self._punching_checked:
            raise PunchingCheckNotRunError("No punching results yet: call check() first.")
        if not self.is_checked:
            raise PunchingCheckNotRunError("The node changed since its last check: call check() again.")
        return self._punching_checks

    def compare_corner_methods(self) -> PunchingComparison:
        """Evaluate two independent envelopes without modifying the selected method or results."""
        left, right = (node._shear_checks() for node in self._by_corner_method())
        comparison = _compare(left, right)
        if comparison is None:
            raise ValueError("No governing L section for a corner comparison.")
        return comparison

    def show_results(self, *, compare: bool = False) -> None:
        """Recompute and show the selected check or both corner envelopes in a notebook."""
        if compare:
            punching_reports.show_comparison(self.compare_corner_methods())
        else:
            result = self.check()
            if result.comparison is not None:
                return punching_reports.show_comparison(result.comparison)
            assert result.shear is not None
            if result.shear.section is None:
                return punching_reports.node_results(self)
            punching_reports.show_check(result.shear)

    def design(
        self,
        *,
        system: Literal["studs", "stirrups", "stirrup_grid"],
        diameter: Quantity,
        f_yt: Quantity,
        legs_x: int | None = None,
        legs_y: int | None = None,
        first: Quantity | None = None,
        spacing: Quantity | None = None,
        lines: int | None = None,
        max_lines: int = 30,
        bar_area: Quantity | None = None,
        steel_grade: str | None = None,
        head: Quantity | None = None,
        rail_width: Quantity | None = None,
        edge_cover: Quantity | None = None,
    ) -> PunchingDesign:
        """Size a cruciform layout or assess fixed peripheral lines for every combination.

        Each active face normal to x receives legs_x vertical shafts distributed
        along y, and vice versa. Default to circular areas and computed counts.
        Set lines to assess that exact extent even if bare concrete suffices.
        Omit lines to search the first passing outer section up to max_lines.
        Always give gross actions at O and pressure as for check(). A result
        with status 'sized' is preliminary shear sizing only.
        For CIRSOC stirrups, nominal 420 or 220 MPa models ADN 420 or AL 220.
        Select steel_grade explicitly for ATR 500 N or AM 500 N wire.
        Stud assemblies require separate product and anchorage verification.

        By a free edge the steel needs its side cover, edge_cover, which is the
        slab's c_c unless given. Studs are measured at their widest part: declare
        head, its diameter or its larger side, and rail_width. The outer legs
        then move in from the edge as far as they need, and the others spread
        over what is left. Without those sizes nothing moves and the result is
        'incomplete', or 'rejected' where not even a round head of the least
        area would fit. Towards an edge farther away the lines stop where they
        no longer fit, and the outer section runs to that edge if it is the
        shorter. Openings past 4h and past the outer section change nothing.

        EN 1992-1-1 also sizes stirrups in a square grid, system="stirrup_grid".
        Its result carries the arrangement in ``reinforcement``, ready for a
        node of its own, and the check of it in ``reinforced``. It takes
        neither bar_area, steel_grade, head, rail_width nor edge_cover.
        """
        if self.reinforcement is not None:
            raise ValueError("design() sizes a new reinforcement: call it on a node built without reinforcement=.")
        if self.turn():
            raise NotImplementedError("design() does not place reinforcement around a turned column yet.")
        code = design_code(self.slab.concrete)
        if "walls" not in code.punching_scope:
            self.loaded_column
        design = code.requires("design_punching")
        return design(
            self,
            system=system,
            diameter=diameter,
            f_yt=f_yt,
            legs_x=legs_x,
            legs_y=legs_y,
            first=first,
            spacing=spacing,
            lines=lines,
            max_lines=max_lines,
            bar_area=bar_area,
            steel_grade=steel_grade,
            head=head,
            rail_width=rail_width,
            edge_cover=edge_cover,
        )

    def _stress_views(self, instead: str) -> None:
        """Refuse the views of the stress along the section, for a code that spreads it evenly."""
        code = design_code(self.slab.concrete)
        if code.punching_rules is None:
            raise NotImplementedError(
                f"{code.title} spreads one shear stress over the whole perimeter, with nothing to plot along it. "
                f"Use {instead}."
            )

    def plot_results(self, *, compare: bool = False, design_options: dict[str, Any] | None = None) -> Any:
        """Return a fresh plan and stress diagram without changing saved check results.

        Pass compare=True for both corner methods, or supply design() arguments
        to show the reinforced outer perimeter. The returned figure supports savefig().
        """
        self._stress_views("plot()")
        from mento.plots.punching_check import plot_results

        return plot_results(self, compare=compare, design_options=design_options)

    def punching_results_detailed_doc(
        self,
        filename: str | Path,
        *,
        title: str = "Verificación de punzonado",
        compare: bool = False,
        design_options: dict[str, Any] | None = None,
    ) -> Path:
        """Write a Spanish Word calculation note for this node, recomputed on a copy."""
        self._stress_views("results_detailed_doc()")
        from mento.reports.punching_doc import PunchingReport

        report = PunchingReport(title)
        report.check(self, compare=compare)
        if design_options is not None:
            report.reinforcement(self, design_options)
        return report.save(filename)

    def plot(self) -> None:
        """Display a plan-view of the punching node geometry.

        The drawing itself lives in :mod:`mento.plots.punching`.
        """
        plot_punching_node(self)

    @property
    def data(self) -> None:
        """Show the node's slab, column and forces as Markdown."""
        return punching_reports.node_data(self)

    @property
    def results(self) -> None:
        """Show the node's data and, once ``check()`` has run, the combination that governs."""
        punching_reports.node_data(self)
        if self._checked_inputs is not None:
            punching_reports.node_results(self)
        return None

    def results_detailed(self, force: Optional[PunchingForces] = None) -> None:
        """Print one combination section by section: the one that governs, or ``force``."""
        punching_reports.node_results_detailed(self, force)

    def results_detailed_doc(self, force: Optional[PunchingForces] = None) -> None:
        """The same as a Word document, saved in the working directory."""
        punching_reports.node_results_detailed_doc(self, force)

    def __repr__(self) -> str:
        n_forces = len(self.forces)
        n_openings = len(self.openings)
        if self.capital:
            b_cm = self.capital.b.to("cm").magnitude
            h_cm = self.capital.h.to("cm").magnitude
            cap = f", capital={b_cm:.1f}×{h_cm:.1f} cm"
        else:
            cap = ""
        op = f", openings={n_openings}" if n_openings else ""
        op += f", rotation={self.rotation.to('degree').magnitude:g}°" if self.rotation.magnitude else ""
        free = f", edges={'/'.join(self.edges)}" if self.edges else ""
        return f"PunchingNode(id={self._id}, {self.column!r}, forces={n_forces}{free}{op}{cap})"
