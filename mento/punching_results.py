"""Public, read-only results of the local slab-column connection check.

The counterpart of :mod:`mento.design_results` for a slab-column connection.
A connection collects the applicable requirements across load combinations.
The unreinforced shear envelope remains available separately::

    result = node.check()
    result.status, result.governing
    governing = result.shear

    governing.DCR
    governing.v_u        # design shear stress on the critical perimeter
    governing.v_c        # the resistance it is compared against
    governing.b_0        # length of that perimeter

Every quantity is a pint ``Quantity`` in the unit system of the slab's concrete.

The two codes name these quantities differently and mento keeps its own names
here, once, rather than a union of both spellings:

===========  ============================  ==============================
This module  ACI 318-19 / CIRSOC 201-25    EN 1992-1-1:2004
===========  ============================  ==============================
``b_0``      ``b_o``, at ``d/2`` (§22.6.4)  ``u_1``, at ``2d`` (§6.4.2)
``d``        ``d`` (§22.6.4.1)              ``d_eff`` (eq. 6.32)
``v_u``      ``v_u`` (§8.4.4.2.3)           ``v_Ed`` (eq. 6.38)
``v_c``      ``φv_c`` (§22.6.5)             ``v_Rd,c`` (eq. 6.47)
===========  ============================  ==============================

"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Literal, Optional, Sequence, Iterator, Mapping

from mento.units import Quantity


class PunchingCheckNotRunError(RuntimeError):
    """Raised when a punching result is read before ``check()`` has been run."""


@dataclass(frozen=True)
class PunchingSection:
    """Governing section. Positions from O, moments at G in slab axes.

    Stresses are signed. Angle in radians counterclockwise from slab x to
    calculation x. Fractions and J refer to calculation axes. J_xy_slab is the product
    before rotation. active_openings uses 1-based indices in node input order.
    The circular_arc model is exploratory. A vertex may be a stationary point
    on a curved segment. Include both arcs and resisting_segments in plots.
    """

    method: str
    edges: tuple[str, ...]
    centroid: tuple[Quantity, Quantity]
    vertex: tuple[Quantity, Quantity]
    signed_stress: Quantity
    V_net: Quantity
    M_x_G: Quantity
    M_y_G: Quantity
    angle: float
    gamma_v: tuple[float, float]
    J: tuple[Quantity, Quantity]
    alpha_s: float
    beta: float
    direct: Quantity
    candidate_lengths: tuple[Quantity, ...]
    vertex_stresses: tuple[tuple[Quantity, Quantity, Quantity], ...]
    reference: str = "column"
    gross_length: Quantity | None = None
    active_openings: tuple[int, ...] = ()
    gross_segments: tuple[tuple[tuple[Quantity, Quantity], tuple[Quantity, Quantity]], ...] = ()
    resisting_segments: tuple[tuple[tuple[Quantity, Quantity], tuple[Quantity, Quantity]], ...] = ()
    pressure_area: Quantity | None = None
    pressure_centroid: tuple[Quantity, Quantity] | None = None
    J_xy_slab: Quantity | None = None
    column_model: str = "rectangular"
    equivalent_side: Quantity | None = None
    # Straight legs are in resisting_segments. For curves, vertex_stresses
    # includes interior stationary points. Each arc is (radius, start, end)
    # about the column centre, in counterclockwise radians from +x.
    arcs: tuple[tuple[Quantity, float, float], ...] = ()
    # Published edition and factored stresses in table order. All ties are exposed.
    edition: str = ""
    strength_table: str = ""
    strength_rows: tuple[tuple[str, Quantity], ...] = ()
    governing_rows: tuple[str, ...] = ()
    lambda_s: float | None = None
    fc_for_vc: Quantity | None = None
    # Signed stress derivatives in slab x and y about the centroid.
    stress_gradient: tuple[Quantity, Quantity] | None = None

    @property
    def flexural_moments(self) -> tuple[Quantity, Quantity]:
        """Signed M − M_shear about slab x and y, including transverse transfer.

        gamma_v acts in the calculation axes. Rotate the vector back *before*
        assigning it to the slab reinforcement. Equal shares need no rotation.
        """
        x, y = self.M_x_G, self.M_y_G
        gx, gy = self.gamma_v
        if self.angle == 0 or gx == gy:
            return (1 - gx) * x, (1 - gy) * y
        c, s = math.cos(self.angle), math.sin(self.angle)
        vx: Quantity = gx * (c * x + s * y)
        vy: Quantity = gy * (-s * x + c * y)
        return x - (c * vx - s * vy), y - (s * vx + c * vy)

    @property
    def flexural_fractions(self) -> tuple[float | None, float | None]:
        """Component ratios in slab axes. Undefined for zero M and never clipped."""
        x, y = self.flexural_moments
        return (
            float(x / self.M_x_G) if self.M_x_G.magnitude else None,
            float(y / self.M_y_G) if self.M_y_G.magnitude else None,
        )


@dataclass(frozen=True)
class PunchingCheck:
    """The punching result of one load combination.

    ``v_c`` is the resistance the ``DCR`` was formed from, so ``v_u / DCR``
    gives it back — the same contract the beam results keep (see
    :class:`mento.design_results.ShearCheck`).
    """

    label: str
    b_0: Quantity
    d: Quantity
    v_u: Quantity
    v_c: Quantity
    DCR: float
    combination: str = ""
    section: PunchingSection | None = None
    # One level only. Individual checks for the same load, including the non-governing section.
    section_checks: tuple[PunchingCheck, ...] = ()
    # Position in the input sequence, independent of a possibly repeated label.
    load_index: int | None = None


def identify_checks(checks: Sequence[PunchingCheck]) -> tuple[PunchingCheck, ...]:
    """Preserve raw labels and disambiguate repeated or blank combinations."""
    from collections import Counter

    counts = Counter(check.label for check in checks)
    numbered = any(not name.strip() or count > 1 for name, count in counts.items())
    results = []
    for index, check in enumerate(checks):
        name = f"#{index + 1} {check.label}".strip() if numbered else check.label
        cases = tuple(replace(c, load_index=index, combination=name) for c in check.section_checks)
        results.append(replace(check, load_index=index, combination=name, section_checks=cases))
    return tuple(results)


@dataclass(frozen=True)
class PunchingComparison:
    """Independent envelopes and all combinations where the limit changes sides."""

    slab_axes: PunchingCheck
    principal_axes: PunchingCheck
    crossings: tuple[str, ...]

    @property
    def different_outcome(self) -> bool:
        """Compare full precision, even when both displayed ratios round to one."""
        return (self.slab_axes.DCR > 1.0) != (self.principal_axes.DCR > 1.0)


RequirementStatus = Literal["pass", "fail", "incomplete", "not_applicable"]


@dataclass(frozen=True)
class PunchingRequirement:
    """One local check. load_index is zero-based and independent of the label.

    Direction denotes the moment axis for signed flexural demand and the
    bar direction for steel areas. DCR compares magnitudes at full precision.
    """

    name: str
    clause: str
    status: RequirementStatus
    reason: str | None = None
    demand: Quantity | None = None
    capacity: Quantity | None = None
    DCR: float | None = None
    load_index: int | None = None
    direction: Literal["x", "y"] | None = None

    @classmethod
    def for_shear(cls, check: PunchingCheck, clause: str = "") -> PunchingRequirement:
        """Use the resistance and demand from the same shear check."""
        return cls(
            "shear_stress",
            clause,
            "fail" if check.DCR > 1 else "pass",
            demand=check.v_u,
            capacity=check.v_c,
            DCR=check.DCR,
            load_index=check.load_index,
        )


@dataclass(frozen=True)
class PunchingConnection:
    """Local shear, transfer flexure and strip steel only, before shear reinforcement."""

    status: RequirementStatus
    governing: PunchingRequirement
    requirements: tuple[PunchingRequirement, ...]
    shear: PunchingCheck | None
    method: str | None
    comparison: PunchingComparison | None = None

    @classmethod
    def from_checks(cls, shear: PunchingCheck, requirements: tuple[PunchingRequirement, ...]) -> PunchingConnection:
        """Failures outrank missing data. Equal ratios keep input order."""
        rank = {"fail": 2, "incomplete": 1, "pass": 0}
        applicable = [r for r in requirements if r.status != "not_applicable"]
        if not applicable:
            raise ValueError("A connection needs at least one applicable requirement.")
        governing = max(applicable, key=lambda r: (rank[r.status], r.DCR if r.DCR is not None else -1.0))
        method = shear.section.method if shear.section is not None else None
        return cls(governing.status, governing, requirements, shear, method)


@dataclass(frozen=True)
class PunchingLayout:
    """One peripheral line repeated at constant spacing. Counts per active face normal to x or y."""

    system: str
    diameter: Quantity
    f_yt: Quantity
    bar_area: Quantity
    legs_x: int
    legs_y: int
    legs_per_line: int
    first: Quantity
    spacing: Quantity
    lines: int
    steel_grade: str = ""
    # Column half widths and inactive faces in slab axes, fixed at design time.
    half_widths: tuple[Quantity, Quantity] | None = None
    inactive: tuple[str, ...] = ()

    def centers(self, line: int) -> Iterator[tuple[Quantity, Quantity]]:
        """Shaft centres on a zero-based peripheral line, measured from O."""
        if self.half_widths is None or not 0 <= line < self.lines:
            raise ValueError("Layout geometry and a valid line index are required.")
        offset: Quantity = self.first + line * self.spacing
        for axis, count in enumerate((self.legs_x, self.legs_y)):
            half = self.half_widths[1 - axis]
            for sign in (-1, 1):
                if ("+" if sign > 0 else "-") + "xy"[axis] in self.inactive:
                    continue
                t: Quantity = sign * (self.half_widths[axis] + offset)
                for i in range(count):
                    coord: Quantity = half * ((2 * i - (count - 1)) / (count - 1))
                    yield (t, coord) if axis == 0 else (coord, t)

    def crosses_edge(self, edges: Mapping[str, Quantity]) -> bool:
        """Only parallel rails can approach a free edge. Their clearance is constant on all lines."""
        if not edges:
            return False
        assert self.half_widths is not None
        for face, gap in edges.items():
            axis = "xy".index(face[1])
            sign = 1 if face[0] == "+" else -1
            limit: Quantity = self.half_widths[axis] + gap
            if any(sign * pt[axis] + self.diameter / 2 > limit for pt in self.centers(0)):
                return True
        return False


@dataclass(frozen=True)
class PunchingDesign:
    """Preliminary shear sizing. Bare and outer checks retain their own combination.

    The reinforced inner DCR covers strength including the stress ceiling.
    Minimum steel and detailing are separate gates in issues. No certificate of
    anchorage, flexural reinforcement, stud height or actual constructibility.
    """

    status: str
    bare: PunchingCheck
    issues: tuple[str, ...] = ()
    layout: PunchingLayout | None = None
    A_v_strength: Quantity | None = None
    A_v_min: Quantity | None = None
    A_v_required: Quantity | None = None
    A_v_provided: Quantity | None = None
    s_max: Quantity | None = None
    s_detail: Quantity | None = None
    phi_vc_inner: Quantity | None = None
    phi_vs: Quantity | None = None
    vu_limit: Quantity | None = None
    inner_DCR: float | None = None
    outer: PunchingCheck | None = None
    outer_checks: tuple[PunchingCheck, ...] = ()
    trials: tuple[tuple[int, str, float], ...] = ()
    outer_area: Quantity | None = None
    pressure_centroid: tuple[Quantity, Quantity] | None = None
    advisories: tuple[str, ...] = ()


def _governing(checks: Sequence[PunchingCheck]) -> Optional[PunchingCheck]:
    """The combination with the worst DCR; ties break to the lowest resistance.

    A punching resistance is not the connection's alone: it moves with the
    combination through the eccentricity of the load transfer, so the envelope
    has to carry the ``v_c`` that its own ``DCR`` was formed from rather than
    the largest or the smallest seen. Among combinations tied on DCR — every
    one of them when nothing is demanded — the lowest resistance is the safe
    reading.
    """
    if not checks:
        return None
    return min(checks, key=lambda check: (-check.DCR, check.v_c))


def envelope_punching(checks: Sequence[PunchingCheck]) -> PunchingCheck:
    """The governing combination, relabelled.

    A pure function of the results. Unlike flexure, where each face envelopes
    its quantities independently, a punching check is a single stress against a
    single resistance on one perimeter — so the envelope *is* one of the
    combinations, not a synthetic mixture of several.
    """
    governing = _governing(checks)
    if governing is None:
        raise ValueError("envelope_punching needs at least one checked combination.")
    return replace(governing, label="envelope", combination=governing.combination or governing.label)
