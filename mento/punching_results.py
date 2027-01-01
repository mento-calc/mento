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

===========  ===============================  ==============================
This module  ACI 318-19 / CIRSOC 201-25       EN 1992-1-1:2004
===========  ===============================  ==============================
``b_0``      ``b_o``, at ``d/2`` (§22.6.4)    ``u_1``, at ``2d`` (§6.4.2)
``d``        ``d`` (§22.6.4.1)                ``d_eff`` (eq. 6.32)
``v_u``      ``v_u`` (§8.4.4.2.3)             ``v_Ed`` (eq. 6.38)
``v_c``      ``φv_c`` (§22.6.5)               ``v_Rd,c`` (eq. 6.47)
===========  ===============================  ==============================

"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import TYPE_CHECKING, Iterator, Literal, Mapping, Optional, Sequence, Tuple, Union

from mento.units import Quantity

if TYPE_CHECKING:
    from mento.punching_rebar import PunchingReinforcement


class PunchingCheckNotRunError(RuntimeError):
    """Raised when a punching result is read before ``check()`` has been run."""


@dataclass(frozen=True)
class PunchingFactor:
    """One value the check read or worked out on its way to ``v_u`` and ``v_c``.

    ``key`` names it in the API (``"beta"``), ``symbol`` as the code writes it
    (``"β"``), ``clause`` says where the code gives it. The two codes read
    different things, so they travel as a list instead of as fields that
    would be empty under one of them.
    """

    key: str
    name: str
    symbol: str
    value: Union[float, Quantity]
    clause: str


@dataclass(frozen=True)
class PunchingPoint:
    """The stress at one vertex of a critical section, coordinates from the column axis.

    ``v`` is positive where the slab is pushed the way ``V_z`` pushes it. A
    moment can turn it negative on the side it unloads.
    """

    x: Quantity
    y: Quantity
    v: Quantity


@dataclass(frozen=True)
class PunchingSectionCheck:
    """One critical section under one combination.

    ``around`` is what the section goes around -- the support, its capital or the
    last row of the shear reinforcement -- and ``offset`` how far from it. ``b_x`` and ``b_y`` are its overall widths with
    the openings ignored, and ``free_edges`` how many free edges of the slab it
    runs to. ``x_g`` and ``y_g`` place its centroid from the axis of the
    column. ``J_x`` belongs to ``M_x`` and ``J_y`` to ``M_y``; ``J_xy`` is zero
    where the section has an axis of symmetry.

    ``V`` is the punching load and ``M_x``, ``M_y`` the moments carried from
    the axis of the column to the centroid of this section: ``M_x - V*y_g`` and
    ``M_y - V*x_g``. ``v_u`` is the largest stress on the contour, taken
    without its sign, and ``v_c`` the resistance its ``DCR`` was formed from.

    ``contour`` is the section as polylines, one for each part the openings
    leave, with the stress at every vertex; the stress is linear in between.

    EN 1992-1-1 spreads one stress over the whole contour, raised by β. Its
    sections have no inertias, ``J_x`` to ``J_xy`` are ``None``, and their
    ``M_x`` and ``M_y`` are the moments β was worked out with. ``symbols`` are
    the names this section gives to its perimeter and its resistance where
    they are not those of the code's basic one.
    """

    around: Literal["support", "capital", "reinforcement"]
    offset: Quantity
    d: Quantity
    b_0: Quantity
    b_x: Quantity
    b_y: Quantity
    free_edges: int
    x_g: Quantity
    y_g: Quantity
    J_x: Optional[Quantity]
    J_y: Optional[Quantity]
    J_xy: Optional[Quantity]
    V: Quantity
    M_x: Quantity
    M_y: Quantity
    v_u: Quantity
    v_c: Quantity
    DCR: float
    contour: Tuple[Tuple[PunchingPoint, ...], ...]
    factors: Tuple[PunchingFactor, ...] = ()
    #: How a section at a corner was solved: ``slab_axes_v11`` or ``principal_axes_421_20``.
    corner_method: Optional[str] = None
    #: Openings taken as a free edge and, among them, those the section does not touch. From 1.
    openings_as_edge: Tuple[int, ...] = ()
    openings_beyond: Tuple[int, ...] = ()
    symbols: Mapping[str, str] = field(default_factory=dict)

    @property
    def critical_point(self) -> PunchingPoint:
        """The vertex where the stress is the largest."""
        return max((point for line in self.contour for point in line), key=lambda point: abs(point.v.magnitude))

    def factor(self, key: str) -> PunchingFactor:
        """One of ``factors``, by its ``key``."""
        for item in self.factors:
            if item.key == key:
                return item
        raise KeyError(f"No factor {key!r} here; there are {[item.key for item in self.factors]}.")


def rotated(x: float, y: float, angle: float) -> tuple[float, float]:
    """The vector (x, y) turned ``angle`` radians counterclockwise."""
    c, s = math.cos(angle), math.sin(angle)
    return c * x - s * y, s * x + c * y


@dataclass(frozen=True)
class PunchingSection:
    """Governing section. Positions from O, moments at G in slab axes.

    Stresses are signed. Angle in radians counterclockwise from slab x to
    calculation x. Fractions and J refer to calculation axes. J_xy_slab is the product
    before rotation. active_openings uses 1-based indices in node input order.
    J_xy goes with J, and is zero where the calculation leaves the product out.
    Those in openings_as_edge take a whole side of the section, as a free edge
    does, in place of the shadow between their tangents. openings_beyond are the
    ones among them that the section does not touch, where the code draws no edge.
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
    openings_as_edge: tuple[int, ...] = ()
    openings_beyond: tuple[int, ...] = ()
    gross_segments: tuple[tuple[tuple[Quantity, Quantity], tuple[Quantity, Quantity]], ...] = ()
    resisting_segments: tuple[tuple[tuple[Quantity, Quantity], tuple[Quantity, Quantity]], ...] = ()
    pressure_area: Quantity | None = None
    pressure_centroid: tuple[Quantity, Quantity] | None = None
    J_xy_slab: Quantity | None = None
    J_xy: Quantity | None = None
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
    phi_v: float | None = None
    # Signed stress derivatives in slab x and y about the centroid.
    stress_gradient: tuple[Quantity, Quantity] | None = None

    @property
    def flexural_moments(self) -> tuple[Quantity, Quantity]:
        """Signed M − M_shear about slab x and y, including transverse transfer.

        gamma_v acts in the calculation axes. Rotate the pair back *before*
        assigning it to the slab reinforcement. Equal shares need no rotation.
        """
        x, y = self.M_x_G, self.M_y_G
        gx, gy = self.gamma_v
        if self.angle == 0 or gx == gy:
            return (1 - gx) * x, (1 - gy) * y
        c, s = math.cos(self.angle), math.sin(self.angle)
        vx: Quantity = gx * (c * x - s * y)
        vy: Quantity = gy * (s * x + c * y)
        return x - (c * vx + s * vy), y - (-s * vx + c * vy)

    @property
    def J_slab(self) -> tuple[Quantity, Quantity, Quantity]:
        """J_x, J_y and J_xy about the slab axes, which are those of the moments."""
        assert self.J_xy_slab is not None
        if self.angle == 0:
            return (*self.J, self.J_xy_slab)
        c, s = math.cos(self.angle), math.sin(self.angle)
        cross: Quantity = 0 * self.J[0] if self.J_xy is None else 2 * c * s * self.J_xy
        j_x: Quantity = c * c * self.J[0] + s * s * self.J[1] + cross
        j_y: Quantity = s * s * self.J[0] + c * c * self.J[1] - cross
        return j_x, j_y, self.J_xy_slab

    def turned(self, angle: float) -> PunchingSection:
        """This section, solved in the axes of a column turned ``angle`` radians, in the axes of the slab."""
        c, s = math.cos(angle), math.sin(angle)

        def move(point: tuple[Quantity, Quantity]) -> tuple[Quantity, Quantity]:
            x, y = point
            return c * x - s * y, s * x + c * y

        def segments(
            given: tuple[tuple[tuple[Quantity, Quantity], tuple[Quantity, Quantity]], ...],
        ) -> tuple[tuple[tuple[Quantity, Quantity], tuple[Quantity, Quantity]], ...]:
            return tuple((move(a), move(b)) for a, b in given)

        assert self.J_xy_slab is not None and self.pressure_centroid is not None and self.stress_gradient is not None
        m_y, m_x = move((self.M_y_G, self.M_x_G))
        product: Quantity = c * s * (self.J[1] - self.J[0]) + (c * c - s * s) * self.J_xy_slab
        return replace(
            self,
            centroid=move(self.centroid),
            vertex=move(self.vertex),
            M_x_G=m_x,
            M_y_G=m_y,
            angle=self.angle + angle,
            vertex_stresses=tuple((*move((x, y)), v) for x, y, v in self.vertex_stresses),
            gross_segments=segments(self.gross_segments),
            resisting_segments=segments(self.resisting_segments),
            pressure_centroid=move(self.pressure_centroid),
            stress_gradient=move(self.stress_gradient),
            J_xy_slab=product,
        )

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
    # The section as reported, given by a code that does not go through ``section``.
    details: PunchingSectionCheck | None = None

    @cached_property
    def sections(self) -> Tuple[PunchingSectionCheck, ...]:
        """Every critical section of this combination, as the reports and the plan view read it."""
        return tuple(_section_check(case) for case in self.section_checks or (self,))

    @property
    def governing_section(self) -> PunchingSectionCheck:
        """The one of ``sections`` that governs."""
        return max(self.sections, key=lambda section: section.DCR)


def _contour(section: PunchingSection) -> Tuple[Tuple[PunchingPoint, ...], ...]:
    """The resisting stretches as polylines, with the linear stress of the section at each vertex."""
    x_g, y_g = section.centroid
    assert section.stress_gradient is not None
    slope_x, slope_y = section.stress_gradient

    def point(x: Quantity, y: Quantity) -> PunchingPoint:
        v: Quantity = section.direct + slope_x * (x - x_g) + slope_y * (y - y_g)
        return PunchingPoint(x=x, y=y, v=v)

    lines: list[list[tuple[Quantity, Quantity]]] = []
    for start, end in section.resisting_segments:
        if lines and lines[-1][-1] == start:
            lines[-1].append(end)
        else:
            lines.append([start, end])
    if len(lines) > 1 and lines[-1][-1] == lines[0][0]:
        lines[0] = lines.pop() + lines[0][1:]
    # The stress turns around inside an arc where its gradient points out.
    peak = math.atan2(float(slope_y.magnitude), float(slope_x.magnitude))
    for radius, first, last in section.arcs:
        angles = {first + (last - first) * k / 24 for k in range(25)}
        angles |= {t for k in range(-1, 4) if first < (t := peak + k * math.pi) < last}
        lines.append([(radius * math.cos(t), radius * math.sin(t)) for t in sorted(angles)])
    return tuple(tuple(point(x, y) for x, y in line) for line in lines)


def _widths(section: PunchingSection) -> Tuple[Quantity, Quantity]:
    """Overall widths of the section, with the openings ignored."""
    points = [point for segment in section.gross_segments for point in segment]
    points += [(r * math.cos(t), r * math.sin(t)) for r, *ends in section.arcs for t in ends]
    x, y = ([point[k] for point in points] for k in (0, 1))
    b_x: Quantity = max(x) - min(x)
    b_y: Quantity = max(y) - min(y)
    return b_x, b_y


def _section_check(check: PunchingCheck) -> PunchingSectionCheck:
    """One check of ours as the reports and the plan view read it."""
    if check.details is not None:
        return check.details
    section = check.section
    if section is None or section.J_xy_slab is None or section.phi_v is None or section.lambda_s is None:
        raise ValueError("The check has no section details.")
    around: Literal["support", "capital", "reinforcement"]
    if section.reference == "column":
        around = "support"
    else:
        around = "reinforcement" if section.reference == "reinforcement" else "capital"
    b_x, b_y = _widths(section)
    # The inertias go about the slab axes, which is where the moments are given.
    J_x, J_y, J_xy = section.J_slab
    v_c: Quantity = check.v_c / section.phi_v
    factors = [
        PunchingFactor("beta", "Long to short side of the loaded area", "β", section.beta, "Table 22.6.5.2"),
        PunchingFactor("alpha_s", "Location of the column", "αs", section.alpha_s, "§22.6.5.3"),
        PunchingFactor("lambda_s", "Size effect factor", "λs", section.lambda_s, "§22.5.5.1.3"),
        PunchingFactor("v_c", "Concrete shear stress", "vc", v_c, f"Table {section.strength_table}"),
    ]
    if section.angle == 0:
        names = ("Share of Mx carried by shear", "Share of My carried by shear")
    elif not section.edges:
        names = ("Share about the x axis of the column", "Share about the y axis of the column")
        factors.append(
            PunchingFactor("angle", "Turn of the column, degrees", "θ", math.degrees(section.angle), "§8.4.4.2.2")
        )
    else:
        names = ("Share about the first principal axis", "Share about the second principal axis")
        factors.append(
            PunchingFactor(
                "angle", "Turn of the principal axes, degrees", "θ", math.degrees(section.angle), "ACI 421.1R-20"
            )
        )
    for key, name, symbol, value in zip(("x", "y"), names, ("γv,x", "γv,y"), section.gamma_v, strict=True):
        factors.append(PunchingFactor(f"gamma_v_{key}", name, symbol, value, "§8.4.4.2.2"))
    return PunchingSectionCheck(
        around=around,
        offset=check.d / 2,
        d=check.d,
        b_0=check.b_0,
        b_x=b_x,
        b_y=b_y,
        free_edges=len(section.edges),
        x_g=section.centroid[0],
        y_g=section.centroid[1],
        J_x=J_x,
        J_y=J_y,
        J_xy=J_xy,
        V=section.V_net,
        M_x=section.M_x_G,
        M_y=section.M_y_G,
        v_u=check.v_u,
        v_c=check.v_c,
        DCR=check.DCR,
        contour=_contour(section),
        factors=tuple(factors),
        corner_method=section.method if len(section.edges) == 2 else None,
        openings_as_edge=section.openings_as_edge,
        openings_beyond=section.openings_beyond,
    )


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
    # Both checks of each combination, slab axes first, in input order.
    checks: tuple[tuple[PunchingCheck, PunchingCheck], ...] = ()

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
    """Local shear, transfer flexure and strip steel only, before shear reinforcement.

    At a corner checked without a ``corner_method``, ``comparison`` has the shear
    by both and ``by_method`` the whole connection by each, slab axes first.
    ``shear`` and ``requirements`` are then those of the method with the larger
    shear DCR, and ``method`` is ``None``.
    """

    status: RequirementStatus
    governing: PunchingRequirement
    requirements: tuple[PunchingRequirement, ...]
    shear: PunchingCheck | None
    method: str | None
    comparison: PunchingComparison | None = None
    by_method: tuple[PunchingConnection, ...] = ()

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

    @classmethod
    def from_methods(
        cls, first: PunchingConnection, second: PunchingConnection, comparison: PunchingComparison
    ) -> PunchingConnection:
        """One verdict where both corner methods reach it; otherwise the choice is what is missing."""
        worse = second if comparison.principal_axes.DCR > comparison.slab_axes.DCR else first
        result = replace(worse, method=None, comparison=comparison, by_method=(first, second))
        if first.status == second.status:
            return result
        choice = PunchingRequirement("corner_method", "", "incomplete", "corner_methods_differ")
        return replace(result, status="incomplete", governing=choice, requirements=(choice, *worse.requirements))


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
    # First and last leg of the faces normal to x, along y, and of those normal to y, along x.
    # None while they stay flush with the sides of the column.
    spans: tuple[tuple[Quantity, Quantity], tuple[Quantity, Quantity]] | None = None
    # Faces towards a free edge where fewer lines fit, and how many do.
    cut_short: tuple[tuple[str, int], ...] = ()

    def centers(self, line: int) -> Iterator[tuple[Quantity, Quantity]]:
        """Shaft centres on a zero-based peripheral line, measured from O."""
        if self.half_widths is None or not 0 <= line < self.lines:
            raise ValueError("Layout geometry and a valid line index are required.")
        offset: Quantity = self.first + line * self.spacing
        ended = {side for side, lines in self.cut_short if line >= lines}
        for axis, count in enumerate((self.legs_x, self.legs_y)):
            half = self.half_widths[1 - axis]
            low, high = (-half, half) if self.spans is None else self.spans[axis]
            for sign in (-1, 1):
                if ("+" if sign > 0 else "-") + "xy"[axis] in (*self.inactive, *ended):
                    continue
                t: Quantity = sign * (self.half_widths[axis] + offset)
                for i in range(count):
                    # Symmetric about the middle, so a flush layout stays exactly symmetric.
                    at = (2 * i - (count - 1)) / (count - 1)
                    coord: Quantity = (low + high) / 2 + (high - low) / 2 * at
                    yield (t, coord) if axis == 0 else (coord, t)

    def edge_distance(self, edges: Mapping[str, Quantity]) -> Quantity | None:
        """From the closest free edge to the axis of a leg, negative past the edge. None without edges."""
        if not edges:
            return None
        assert self.half_widths is not None
        room: list[Quantity] = []
        centers = [center for line in range(self.lines) for center in self.centers(line)]
        for face, gap in edges.items():
            axis = "xy".index(face[1])
            sign = 1 if face[0] == "+" else -1
            limit: Quantity = self.half_widths[axis] + gap
            room.extend(limit - sign * center[axis] for center in centers)
        return min(room)


@dataclass(frozen=True)
class PunchingDesign:
    """Preliminary shear sizing. Bare and outer checks retain their own combination.

    The reinforced inner DCR covers strength including the stress ceiling.
    Minimum steel and detailing are separate gates in issues. No certificate of
    anchorage, flexural reinforcement, stud height or actual constructibility.

    ``status`` is ``"not_required"``, ``"sized"``, ``"rejected"`` with the
    reasons in ``issues``, or ``"incomplete"``. ``missing`` names the data to
    declare: studs by a free edge need the size of their head and rail.

    At a corner without a ``corner_method`` the layout answers to both, and
    ``bare`` and ``outer`` are the worse of the two. ``corner_bare`` and
    ``corner_outer`` compare them.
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
    missing: tuple[str, ...] = ()
    corner_bare: PunchingComparison | None = None
    corner_outer: PunchingComparison | None = None
    #: Under EN 1992-1-1, the arrangement sized, to declare on a node, and its check.
    reinforcement: PunchingReinforcement | None = None
    reinforced: PunchingConnection | None = None


def governing_check(checks: Sequence[PunchingCheck]) -> Optional[PunchingCheck]:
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
    governing = governing_check(checks)
    if governing is None:
        raise ValueError("envelope_punching needs at least one checked combination.")
    return replace(governing, label="envelope", combination=governing.combination or governing.label)


def compare_methods(left: tuple[PunchingCheck, ...], right: tuple[PunchingCheck, ...]) -> PunchingComparison | None:
    """Both corner methods side by side, or ``None`` where no section is an L."""
    cases = (case for result in (*left, *right) for case in result.section_checks or (result,))
    if not any(case.section is not None and len(case.section.edges) == 2 for case in cases):
        return None
    pairs = tuple(zip(left, right, strict=True))
    crossings = tuple(x.combination for x, y in pairs if (x.DCR > 1) != (y.DCR > 1))
    return PunchingComparison(envelope_punching(left), envelope_punching(right), crossings, pairs)
