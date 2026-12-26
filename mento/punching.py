from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field, replace
from math import inf
from typing import TYPE_CHECKING, Callable, Literal, Optional, Sequence, Tuple

from shapely.affinity import translate
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union
from shapely.prepared import prep

from mento.units import Quantity

from mento.codes.registry import design_code
from mento.column import Column, WallSupport
from mento.material import Concrete, SteelBar
from mento.plots.punching import plot_punching_node
from mento.punching_results import PunchingCheck, PunchingCheckNotRunError, envelope_punching
from mento.reports import punching as punching_reports
from mento.punching_rebar import PunchingLayout, PunchingReinforcement, StudRails, place
from mento.punching_geometry import (
    NodeSection,
    PunchingPerimeterCandidate,
    PunchingSectionProperties,
    Segment,
    circular_opening_shadow_angles,
    enclosing_perimeter_candidates,
    perimeter_candidates_near_edges,
    plan_outline,
    rectangular_opening_shadow_angles,
    section_properties,
    segments_of,
    shortest_perimeter,
    wall_corner_perimeter,
    wall_end_perimeter,
)
from mento.units import cm, deg, inch, mm, ureg

if TYPE_CHECKING:
    from mento.forces import Forces


#: Bar assumed in each direction when the user declares no reinforcement.
#: ``d_avg = h - c_c - d_b`` falls out of a two-mat layout of this diameter,
#: which is the estimate the class has always used.
_BAR_ESTIMATE_METRIC = 16 * mm
_BAR_ESTIMATE_IMPERIAL = 0.625 * inch  # ~#5 bar


def _mm(length: Quantity) -> float:
    return float(length.to(mm).magnitude)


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

    # Derived; never passed in.
    _d_x: Quantity = field(init=False, repr=False)
    _d_y: Quantity = field(init=False, repr=False)

    def __post_init__(self) -> None:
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

        self._update_effective_depths()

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

        Passing ``None`` for a direction leaves it derived from the bars.
        """
        if d_x is None and d_y is None:
            raise ValueError("set_effective_depth needs d_x, d_y, or both.")
        for name, value in (("d_x", d_x), ("d_y", d_y)):
            if value is None:
                continue
            if not isinstance(value, Quantity) or not value.check("[length]"):
                raise TypeError(f"{name} must be a length Quantity.")
            if value.to("mm").magnitude <= 0:
                raise ValueError(f"{name} must be greater than zero.")
        if d_x is not None:
            self._d_x_override = d_x
        if d_y is not None:
            self._d_y_override = d_y
        self._update_effective_depths()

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
        setattr(self, f"_d_b1_{direction}", d_b1)
        setattr(self, f"_s_b1_{direction}", s_b1)
        setattr(self, f"_d_b3_{direction}", d_b3)
        setattr(self, f"_s_b3_{direction}", s_b3)
        self._update_effective_depths()

    @staticmethod
    def _validate_bar_set(direction: str, position: int, d_b: Quantity, s_b: Quantity) -> None:
        """A diameter and a spacing are meaningless without each other."""
        label = f"position {position} in {direction}"
        for name, value in ((f"d_b{position}", d_b), (f"s_b{position}", s_b)):
            if not isinstance(value, Quantity) or not value.check("[length]"):
                raise TypeError(f"{name} must be a length Quantity.")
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

    def _update_effective_depths(self) -> None:
        """Stack the two mats under the cover and record where each one sits."""
        d_b_x = self._governing_diameter("x")
        d_b_y = self._governing_diameter("y")
        free: Quantity = self.h - self.c_c

        if self.outer_direction == "x":
            d_x: Quantity = free - d_b_x / 2
            d_y: Quantity = free - d_b_x - d_b_y / 2
        else:
            d_y = free - d_b_y / 2
            d_x = free - d_b_y - d_b_x / 2

        self._d_x = self._d_x_override if self._d_x_override is not None else d_x
        self._d_y = self._d_y_override if self._d_y_override is not None else d_y

        if self._d_x.to("mm").magnitude <= 0 or self._d_y.to("mm").magnitude <= 0:
            raise ValueError("d_avg must be greater than zero: h is too small for the given c_c and bar layout.")

    @property
    def d_x(self) -> Quantity:
        """Effective depth of the reinforcement spanning in x."""
        return self._d_x

    @property
    def d_y(self) -> Quantity:
        """Effective depth of the reinforcement spanning in y."""
        return self._d_y

    @property
    def d_avg(self) -> Quantity:
        """Mean effective depth, ``(d_x + d_y)/2`` — EN 1992-1-1 eq. (6.32)."""
        return (self._d_x + self._d_y) / 2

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
        d = self._d_x if direction == "x" else self._d_y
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
    Column capital (drop panel) for punching shear.

    Parameters
    ----------
    b : Quantity — capital width in x-direction
    h : Quantity — capital width in y-direction
    thickness : Quantity — capital depth below slab soffit
    """

    b: Quantity
    h: Quantity
    thickness: Quantity

    def __post_init__(self) -> None:
        if self.thickness.to("mm").magnitude <= 0:
            raise ValueError("Capital thickness must be positive")


class PunchingNode:
    """
    Associates a PunchingSlab with its support and one or more Forces objects.

    Parameters
    ----------
    slab : PunchingSlab
    column : Column or WallSupport
    forces : Forces or list[Forces]
    openings : list[Opening], optional
    capital : Capital, optional
    reinforcement : StudRails, StirrupStrips or StirrupGrid, optional
    """

    _last_id: int = 0

    def __init__(
        self,
        slab: PunchingSlab,
        column: Column | WallSupport,
        forces: Forces | list[Forces],
        openings: Optional[list[Opening]] = None,
        capital: Optional[Capital] = None,
        reinforcement: Optional[PunchingReinforcement] = None,
    ) -> None:
        PunchingNode._last_id += 1
        self._id = PunchingNode._last_id
        self.slab = slab
        self.column = column
        self.forces = forces if isinstance(forces, list) else [forces]
        self.openings = openings if openings is not None else []
        self.capital = capital
        self.reinforcement = reinforcement
        if reinforcement is not None:
            self._reinforceable()
        self._punching_checks: Tuple[PunchingCheck, ...] = ()
        self._checked_forces: Tuple[Forces, ...] = ()
        self._checked_inputs: Optional[Tuple[object, ...]] = None

    @property
    def id(self) -> int:
        return self._id

    def check(self) -> PunchingCheck:
        """Check every load combination and return the governing result.

        Dispatch goes through the registry, so the connection never names a
        design code and a code that has no punching check says so by name.

        The per-combination results stay on :attr:`punching_checks`; this
        returns their envelope, which for punching *is* one of them — a single
        stress against a single resistance on one perimeter, not a mixture.
        """
        self._punching_checks, self._checked_forces, self._checked_inputs = (), (), None
        if not self.forces:
            raise ValueError("check() requires at least one Forces object.")
        code = design_code(self.slab.concrete)
        checker = code.requires("check_punching")
        forces = tuple(self.forces)
        self._punching_checks = tuple(checker(self, force) for force in forces)
        self._checked_forces = forces
        self._checked_inputs = self._inputs()
        return envelope_punching(self._punching_checks)

    def _inputs(self) -> Tuple[object, ...]:
        """A copy of what a check reads, to tell whether a result is still the one of this node."""
        slab = self.slab
        return copy.deepcopy(
            (
                (vars(slab.concrete), vars(slab.steel_bar)),
                (slab.h, slab.c_c, slab.d_x, slab.d_y, slab.rho_x, slab.rho_y),
                (self.column, self.capital, list(self.openings), self.reinforcement),
                [(force.label, force.get_forces()) for force in self.forces],
            )
        )

    @property
    def is_checked(self) -> bool:
        """Whether ``check()`` has run and nothing it read has changed since."""
        return self._checked_inputs is not None and self._checked_inputs == self._inputs()

    @property
    def punching_checks(self) -> Tuple[PunchingCheck, ...]:
        """One result per load combination, in the order they were given."""
        if self._checked_inputs is None:
            raise PunchingCheckNotRunError("No punching results yet: call check() first.")
        if not self.is_checked:
            raise PunchingCheckNotRunError("The node changed since its last check: call check() again.")
        return self._punching_checks

    def design(self) -> None:
        """Size the punching shear reinforcement. (Phase 4.)"""
        design_code(self.slab.concrete).requires("design_punching")(self)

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

    def results_detailed(self, force: Optional[Forces] = None) -> None:
        """Print one combination section by section: the one that governs, or ``force``."""
        punching_reports.node_results_detailed(self, force)

    def results_detailed_doc(self, force: Optional[Forces] = None) -> None:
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
        return f"PunchingNode(id={self._id}, {self.column!r}, forces={n_forces}{op}{cap})"

    # ------------------------------------------------------------------
    # Critical section — geometry only, no design code
    # ------------------------------------------------------------------

    def _check_around(self, around: str) -> None:
        """Refuse a place this node has no section around."""
        if around not in ("support", "capital"):
            raise ValueError(f"around must be 'support' or 'capital', got {around!r}")
        if around == "capital" and self.capital is None:
            raise ValueError("This node has no capital to go around.")

    def section_depth(self, around: Literal["support", "capital"] = "support") -> Quantity:
        """Effective depth of the section around the support or around its capital.

        Next to a support with a capital the slab is thicker by the capital's
        own depth; past the edge of the capital it is the slab's.
        """
        self._check_around(around)
        if around == "support" and self.capital is not None:
            depth: Quantity = self.slab.d_avg + self.capital.thickness
            return depth
        return self.slab.d_avg

    def critical_section(
        self,
        offset: Quantity,
        *,
        around: Literal["support", "capital"] = "support",
        corner_style: Literal["sharp", "round"] = "sharp",
        quad_segs: int = 32,
        opening_reach: Optional[Quantity] = None,
    ) -> PunchingSectionProperties:
        """The critical section at a distance from the support, as the node is now.

        It is the shortest contour at that distance: closed, or open towards
        the free edges the column declares, whichever leaves less perimeter
        once the shadows of the openings are taken out. The edges are the ones
        with an ``edge_distance``, whatever the column's ``position`` says. A
        wall has one contour, around its end or its corner, and declares no
        free edge.

        Where the section goes, how its corners turn and which openings count
        are rules of a design code, so all three are arguments. This does not
        run or store a punching check.

        Args:
            offset: distance from the face of the support, or from the edge of
                the capital, to the contour.
            around: ``"support"`` for the section next to the column or wall,
                ``"capital"`` for the one past the edge of the capital. A node
                with a capital has both, each with its :meth:`section_depth`.
            corner_style: ``"sharp"`` for straight sides, ``"round"`` for arcs.
            quad_segs: straight segments per quarter circle.
            opening_reach: openings farther than this from the support or the
                capital are left out. ``None`` counts them all.

        Returns:
            Plain floats: lengths in mm, area in mm², J in mm⁴. Coordinates
            start where those of the openings do, the axis of the column, so
            ``x_g`` and ``y_g`` are the eccentricity of the section.

        Raises:
            ValueError: around a support whose contour leaves its capital. The
                slab is not that deep there, and only the section around the
                capital applies.
        """
        if not isinstance(offset, Quantity) or not offset.check("[length]"):
            raise TypeError("offset must be a length Quantity.")
        self._check_around(around)
        section = self._node_section(_mm(offset), around, corner_style, quad_segs, opening_reach)
        if section is None:
            raise ValueError(
                "The section around the column leaves the capital, where the slab is thinner: "
                "only the section around the capital applies."
            )
        return section.properties

    def critical_sections(
        self,
        offset: Callable[[float], float],
        *,
        corner_style: Literal["sharp", "round"] = "sharp",
        quad_segs: int = 32,
        opening_reach: Optional[Quantity] = None,
    ) -> Tuple[NodeSection, ...]:
        """Every section a check has to look at, as the node is now.

        One around the support. With a capital there are two, the one around
        the support first, unless it leaves the capital: past its edge the
        slab is thinner and only the section around the capital applies.

        Args:
            offset: distance from the support, or from the edge of the capital,
                for an effective depth. It takes and returns mm, whatever the
                units of the concrete. Each section has its own depth and so its
                own distance.
            corner_style, quad_segs, opening_reach: as in :meth:`critical_section`.

        Returns:
            Plain floats in mm, coordinates from the axis of the column.
        """
        places: Tuple[Literal["support", "capital"], ...] = ("support", "capital")
        found = []
        for around in places if self.capital is not None else places[:1]:
            distance = offset(_mm(self.section_depth(around)))
            section = self._node_section(distance, around, corner_style, quad_segs, opening_reach)
            if section is not None:
                found.append(section)
        return tuple(found)

    def _node_section(
        self,
        offset: float,
        around: Literal["support", "capital"],
        corner_style: Literal["sharp", "round"],
        quad_segs: int,
        opening_reach: Optional[Quantity],
    ) -> Optional[NodeSection]:
        """The governing contour in one place, or ``None`` where it leaves the capital."""
        if isinstance(self.column, WallSupport):
            origin, candidates = self._wall_contour(self.column, offset, corner_style, quad_segs)
        else:
            origin = (0.0, 0.0)
            candidates = self._column_contours(self.column, offset, around, corner_style, quad_segs)
            if not candidates:
                return None

        return self._governing_section(
            around, offset, _mm(self.section_depth(around)), candidates, origin, opening_reach
        )

    def _governing_section(
        self,
        around: Literal["support", "capital", "reinforcement"],
        offset: float,
        d: float,
        candidates: list[PunchingPerimeterCandidate],
        origin: Tuple[float, float],
        opening_reach: Optional[Quantity],
    ) -> NodeSection:
        """The shortest candidate once the openings are out, with its properties."""
        seen_from: Literal["support", "capital"] = "capital" if around == "capital" else "support"
        shadows = self._opening_shadows(origin, seen_from, opening_reach)
        contour, left = shortest_perimeter(candidates, shadows)
        xmin, ymin, xmax, ymax = contour.perimeter.bounds
        perimeter = translate(left, *origin)
        return NodeSection(
            around=around,
            offset=offset,
            d=d,
            properties=section_properties(
                segments=segments_of(perimeter),
                d=d,
                parts=1 if isinstance(perimeter, LineString) else len(perimeter.geoms),
            ),
            widths=(xmax - xmin, ymax - ymin),
            loaded=self._loaded_sides(seen_from),
            free_edges=len(contour.reached_edges),
        )

    # ------------------------------------------------------------------
    # Shear reinforcement — where it goes, no design code
    # ------------------------------------------------------------------

    def reinforcement_layout(self, *, opening_reach: Optional[Quantity] = None) -> PunchingLayout:
        """Where every leg of the declared reinforcement goes, as the node is now.

        A leg is left out where the slab ends or an opening is, with the cover
        of the slab around it, and its hairpin with it. So is a hairpin whose
        two legs fit with an opening in between.

        Args:
            opening_reach: as in :meth:`critical_section`; it decides which
                openings hide legs from the column, and so which are effective.

        Raises:
            ValueError: the node declares no reinforcement, or no leg fits.
            NotImplementedError: around a wall or a capital.
        """
        rebar = self.reinforcement
        if rebar is None:
            raise ValueError("This node has no punching reinforcement: pass reinforcement= to PunchingNode.")
        self._reinforceable()
        assert isinstance(self.column, Column)

        c_c, half_leg = _mm(self.slab.c_c), _mm(rebar.d_b) / 2
        d_b_long = None if isinstance(rebar, StudRails) else rebar.d_b_long
        half_bar = 0.0 if d_b_long is None else _mm(d_b_long) / 2
        # The cover is to the surface of the steel and the legs are placed by their axis.
        for_legs = prep(self._slab_outline(c_c + half_leg))
        for_bars = self._slab_outline(c_c)
        holes = unary_union([opening.outline() for opening in self.openings])
        no_legs = prep(unary_union([holes.buffer(c_c + half_leg), self._support_outline()]))
        no_bars = holes.buffer(c_c + half_bar)

        def fits(legs: Sequence[Tuple[float, float]]) -> bool:
            steel = Point(legs[0]) if len(legs) == 1 else LineString(legs)
            return bool(for_legs.covers(steel)) and not no_legs.intersects(steel)

        def bar_ends(bar: Segment) -> list[Segment]:
            left = LineString(bar).intersection(for_bars).difference(no_bars)
            pieces = [left] if isinstance(left, LineString) else list(left.geoms)
            ends = [sorted(piece.coords) for piece in pieces if not piece.is_empty]
            return [((start[0], start[1]), (end[0], end[1])) for start, *_, end in ends]

        c_x, c_y = self._column_size(self.column)
        shadows = self._opening_shadows((0.0, 0.0), "support", opening_reach)
        last_x, last_y = (inf if edge is None else edge - c_c - half_leg for edge in self._edges(self.column))
        return place(rebar, (c_x / 2, c_y / 2), fits, bar_ends, shadows, (last_x, last_y))

    def _reinforceable(self) -> None:
        """Refuse a support whose reinforcement has no arrangement yet."""
        if isinstance(self.column, WallSupport) or self.capital is not None:
            raise NotImplementedError("Punching reinforcement around a wall or a capital is not supported yet.")

    def outer_section(
        self,
        offset: Callable[[float], float],
        *,
        rows: Optional[int] = None,
        corner_style: Literal["straight", "round"] = "straight",
        quad_segs: int = 32,
        opening_reach: Optional[Quantity] = None,
    ) -> NodeSection:
        """The critical section past the shear reinforcement, as the node is now.

        Closed or open towards the free edges: the shortest once the shadows of
        the openings are out, as in :meth:`critical_section`.

        Args:
            offset: distance from the outermost legs for the effective depth of
                the slab. Floats in mm.
            rows: count only the first ``rows``; all of them by default.
            corner_style: ``"straight"`` for sides at the offset past the
                outermost legs along x and y, joined by straight lines;
                ``"round"`` for a contour at the offset from every leg, which
                is longer before the openings are taken out.
            quad_segs, opening_reach: as in :meth:`critical_section`.
        """
        layout = self.reinforcement_layout(opening_reach=opening_reach)
        if rows is not None and not 1 <= rows <= len(layout.rows):
            raise ValueError(f"rows must be between 1 and {len(layout.rows)}, got {rows}.")
        assert isinstance(self.column, Column)
        d = _mm(self.slab.d_avg)
        edge_x, edge_y = self._edges(self.column)
        candidates = enclosing_perimeter_candidates(
            [leg for row in layout.rows[:rows] for leg in row],
            self._support_outline(),
            offset(d),
            edge_x=edge_x,
            edge_y=edge_y,
            corner_style=corner_style,
            quad_segs=quad_segs,
        )
        return self._governing_section("reinforcement", offset(d), d, candidates, (0.0, 0.0), opening_reach)

    @staticmethod
    def _edges(column: Column) -> Tuple[Optional[float], Optional[float]]:
        """Coordinates of the free edges, ``None`` where the slab goes on."""
        x, y = column.edge_distance_x, column.edge_distance_y
        return None if x is None else _mm(x), None if y is None else _mm(y)

    def _slab_outline(self, inset: float) -> Polygon:
        """The slab in plan, ``inset`` from its free edges and without end elsewhere."""
        assert isinstance(self.column, Column)
        edge_x, edge_y = self._edges(self.column)
        far = 1e6
        return box(-far, -far, far if edge_x is None else edge_x - inset, far if edge_y is None else edge_y - inset)

    def _loaded_sides(self, around: Literal["support", "capital"]) -> Tuple[float, float]:
        """Sides along x and y of the area the slab sits on."""
        if around == "capital" and isinstance(self.column, Column):
            xmin, ymin, xmax, ymax = self._capital_bounds(self.column).bounds
            return xmax - xmin, ymax - ymin
        if isinstance(self.column, WallSupport):
            length = _mm(self.column.l)
            return (length, _mm(self.column.b)) if self.column.kind == "end" else (length, length)
        return self._column_size(self.column)

    def _wall_contour(
        self,
        wall: WallSupport,
        offset: float,
        corner_style: Literal["sharp", "round"],
        quad_segs: int,
    ) -> Tuple[Tuple[float, float], list[PunchingPerimeterCandidate]]:
        """The one contour of a wall, and the center it is drawn from."""
        if self.capital is not None:
            raise NotImplementedError("A capital on the end or the corner of a wall is not supported.")
        length = _mm(wall.l)
        if wall.kind == "end":
            origin = (-length / 2, 0.0)
            contour = wall_end_perimeter(_mm(wall.b), length, offset, corner_style=corner_style, quad_segs=quad_segs)
        else:
            origin = (-length / 2, -length / 2)
            contour = wall_corner_perimeter(length, offset, corner_style=corner_style, quad_segs=quad_segs)
        return origin, [PunchingPerimeterCandidate(perimeter=contour)]

    def _column_contours(
        self,
        column: Column,
        offset: float,
        around: Literal["support", "capital"],
        corner_style: Literal["sharp", "round"],
        quad_segs: int,
    ) -> list[PunchingPerimeterCandidate]:
        """The closed and open contours of a column or its capital, seen from the column axis.

        Empty when every contour around the column leaves its capital.
        """
        edge_x, edge_y = self._edges(column)
        x = y = 0.0
        c_x, c_y = self._column_size(column)
        shape = column.shape
        capital = self._capital_bounds(column) if self.capital is not None else None
        if around == "capital" and capital is not None:
            xmin, ymin, xmax, ymax = capital.bounds
            x, y, c_x, c_y, shape = (xmin + xmax) / 2, (ymin + ymax) / 2, xmax - xmin, ymax - ymin, "rectangular"

        candidates = perimeter_candidates_near_edges(
            c_x,
            c_y,
            offset,
            edge_x=None if edge_x is None else edge_x - x,
            edge_y=None if edge_y is None else edge_y - y,
            corner_style=corner_style,
            quad_segs=quad_segs,
            column_shape=shape,
        )
        placed = [replace(item, perimeter=translate(item.perimeter, x, y)) for item in candidates]
        if around == "support" and capital is not None:
            inside = capital.buffer(1e-6)
            placed = [item for item in placed if inside.covers(item.perimeter)]
        return placed

    @staticmethod
    def _column_size(column: Column) -> Tuple[float, float]:
        b = _mm(column.b)
        return b, b if column.shape == "circular" else _mm(column.h)

    def _capital_bounds(self, column: Column) -> Polygon:
        """The capital in plan, cut at the free edges of the slab."""
        assert self.capital is not None
        half_x, half_y = _mm(self.capital.b) / 2, _mm(self.capital.h) / 2
        c_x, c_y = self._column_size(column)
        # The margin is for one size typed in two units, which differ by a few ulps.
        if 2 * half_x < c_x * (1 - 1e-9) or 2 * half_y < c_y * (1 - 1e-9):
            raise ValueError("The capital must cover the column.")
        xmax = half_x if column.edge_distance_x is None else min(half_x, _mm(column.edge_distance_x))
        ymax = half_y if column.edge_distance_y is None else min(half_y, _mm(column.edge_distance_y))
        return plan_outline("rectangular", (xmax - half_x) / 2, (ymax - half_y) / 2, xmax + half_x, ymax + half_y)

    def _support_outline(self) -> Polygon:
        """The loaded area in plan. At a wall corner, the stretch of both walls."""
        if isinstance(self.column, WallSupport):
            b, length = _mm(self.column.b), _mm(self.column.l)
            if self.column.kind == "end":
                return plan_outline("rectangular", -length / 2, 0.0, length, b)
            b = min(b, length)
            along_x = plan_outline("rectangular", -length / 2, -b / 2, length, b)
            return along_x.union(plan_outline("rectangular", -b / 2, -length / 2, b, length))
        return plan_outline(self.column.shape, 0.0, 0.0, *self._column_size(self.column))

    def _opening_shadows(
        self,
        origin: Tuple[float, float],
        around: Literal["support", "capital"],
        reach: Optional[Quantity],
    ) -> list[Tuple[float, float]]:
        """The angles hidden by the openings near enough to count, seen from the origin."""
        if reach is not None:
            if not isinstance(reach, Quantity) or not reach.check("[length]"):
                raise TypeError("opening_reach must be a length Quantity.")
            if not _mm(reach) >= 0:
                raise ValueError("opening_reach must be greater than or equal to zero.")
        support = self._support_outline()
        area = support
        if around == "capital" and isinstance(self.column, Column):
            area = self._capital_bounds(self.column)
        shadows = []
        for number, opening in enumerate(self.openings, start=1):
            outline = opening.outline()
            if outline.intersection(support).area > 1e-6 * support.area:
                raise ValueError(f"Opening {number} overlaps the support.")
            seen = replace(opening, x=opening.x - origin[0] * mm, y=opening.y - origin[1] * mm)
            angles = seen.shadow_angles()
            if reach is None or outline.distance(area) <= _mm(reach):
                shadows.append(angles)
        return shadows
