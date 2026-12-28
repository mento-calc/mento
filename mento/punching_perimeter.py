"""The critical perimeter of a slab-column connection, with units.

A critical perimeter is geometry a design code reads, the way it reads a
beam section's ``A_x`` or ``I_y``: its length, centroid, second moments and
the rest. The node builds it with the parameters the code passes (the
distance, the corner style, which free edges the legs run to) and the code
composes its own quantities from it: ``b_o`` and ``J_c`` in ACI 318, ``u_1``
and ``W_1`` in EN 1992-1-1. Nothing here knows a design code or a depth.

The maths lives in :mod:`mento._geometry`, in plain floats. This module adds
the units, and :meth:`CriticalPerimeter.floats` hands a checker the floats
back in the unit it works in, converted once.

Frame: origin at the column centroid, x and y along the column faces, which
are parallel to the slab's axes.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Collection, Mapping, Optional, Tuple

from mento._geometry.circles import Quadrants, round_contour
from mento._geometry.contours import OffsetContour, rectangle_offset
from mento._geometry.edges import FreeEdge
from mento._geometry.lines import XY, Segment, absolute_moment, line_properties, width
from mento._geometry.regions import region_properties
from mento.units import Quantity, ureg


@dataclass(frozen=True)
class PerimeterFloats:
    """A critical perimeter in plain floats, every length in ``unit``.

    What a checker reads after converting once. The fields mean what the
    properties of the same name on :class:`CriticalPerimeter` mean.
    """

    unit: str
    segments: Tuple[Segment, ...]
    length: float
    x_G: float
    y_G: float
    I_x: float
    I_y: float
    I_xy: float
    Q_xx: float
    Q_yy: float
    Q_xy: float
    proj_x: float
    proj_y: float
    width_x: float
    width_y: float
    vertices: Tuple[XY, ...]
    pieces: int
    edges_reached: Tuple[str, ...]
    fits: bool
    located_length: float
    enclosed_area: float
    enclosed_centroid: XY
    arcs: Quadrants | None = None

    @classmethod
    def round_section(cls, radius: float, stops: dict[str, float], unit: str) -> PerimeterFloats:
        """Exact round section. Only straight tangent legs appear in segments."""
        contour = round_contour(radius, stops)
        t = contour.lines
        xs, ys = zip(*contour.points)
        return cls(
            unit=unit,
            segments=contour.legs,
            length=t.length,
            x_G=t.x_g,
            y_G=t.y_g,
            I_x=t.I_x,
            I_y=t.I_y,
            I_xy=t.I_xy,
            Q_xx=t.Q_xx,
            Q_yy=t.Q_yy,
            Q_xy=t.Q_xy,
            proj_x=t.proj_x,
            proj_y=t.proj_y,
            width_x=max(xs) - min(xs),
            width_y=max(ys) - min(ys),
            vertices=contour.points,
            pieces=1,
            edges_reached=tuple(stops),
            fits=True,
            located_length=t.length,
            enclosed_area=contour.area,
            enclosed_centroid=contour.centroid,
            arcs=contour.arcs,
        )

    @classmethod
    def of(cls, contour: OffsetContour, unit: str) -> PerimeterFloats:
        """Integrate ``contour``, whose coordinates are in ``unit``."""
        lines = line_properties(contour.segments)
        region = region_properties(contour.region)
        return cls(
            unit=unit,
            segments=contour.segments,
            length=lines.length,
            x_G=lines.x_g,
            y_G=lines.y_g,
            I_x=lines.I_x,
            I_y=lines.I_y,
            I_xy=lines.I_xy,
            Q_xx=lines.Q_xx,
            Q_yy=lines.Q_yy,
            Q_xy=lines.Q_xy,
            proj_x=lines.proj_x,
            proj_y=lines.proj_y,
            width_x=width(contour.segments, (1.0, 0.0)),
            width_y=width(contour.segments, (0.0, 1.0)),
            vertices=contour.vertices,
            pieces=contour.pieces,
            edges_reached=contour.reached,
            fits=contour.fits,
            # no opening cuts a perimeter yet, so it is still as located
            located_length=lines.length,
            enclosed_area=region.area,
            enclosed_centroid=(region.x_c, region.y_c),
        )

    def W(self, direction: XY, point: XY) -> float:
        """``∫|e| dl``, ``e`` measured along ``direction`` from ``point``; see :meth:`CriticalPerimeter.W`."""
        if self.arcs is None:
            return absolute_moment(self.segments, direction, point)
        straight = absolute_moment(self.segments, direction, point) if self.segments else 0.0
        return straight + self.arcs.absolute_moment(direction, point)


@dataclass(frozen=True)
class CriticalPerimeter:
    """A critical perimeter around a column, as built; read-only, with units.

    Build it with :func:`build_critical_perimeter`. Lengths come back in the
    unit it was built in; ``.to()`` any of them as usual.

    Attributes:
        contour: The geometry, in plain floats.
        unit: The length unit of ``contour``, such as ``"centimeter"``.
    """

    contour: OffsetContour
    unit: str
    _floats: PerimeterFloats = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_floats", PerimeterFloats.of(self.contour, self.unit))

    def _q(self, value: float, power: int = 1) -> Quantity:
        return ureg.Quantity(value, ureg.Unit(self.unit) ** power)

    @property
    def length(self) -> Quantity:
        """``∫dl``: the length of the perimeter, every piece included."""
        return self._q(self._floats.length)

    @property
    def x_G(self) -> Quantity:
        """Centroid of the perimeter, ``∫x dl / ∫dl``, measured from the column centroid."""
        return self._q(self._floats.x_G)

    @property
    def y_G(self) -> Quantity:
        """Centroid of the perimeter, ``∫y dl / ∫dl``, measured from the column centroid."""
        return self._q(self._floats.y_G)

    @property
    def I_x(self) -> Quantity:
        """``∫(y − y_G)² dl``: second moment of the line about the axis through G along x."""
        return self._q(self._floats.I_x, 3)

    @property
    def I_y(self) -> Quantity:
        """``∫(x − x_G)² dl``: second moment of the line about the axis through G along y."""
        return self._q(self._floats.I_y, 3)

    @property
    def I_xy(self) -> Quantity:
        """``∫(x − x_G)(y − y_G) dl``: product moment of the line about G."""
        return self._q(self._floats.I_xy, 3)

    @property
    def Q_xx(self) -> Quantity:
        """``∫t_x² dl = Σ Δx²/ℓ``, ``t`` the unit tangent: how much of the line runs along x."""
        return self._q(self._floats.Q_xx)

    @property
    def Q_yy(self) -> Quantity:
        """``∫t_y² dl = Σ Δy²/ℓ``: how much of the line runs along y. ``Q_xx + Q_yy`` is the length."""
        return self._q(self._floats.Q_yy)

    @property
    def Q_xy(self) -> Quantity:
        """``∫t_x·t_y dl = Σ Δx·Δy/ℓ``; with ``Q_xx`` and ``Q_yy`` a tensor that turns with the axes."""
        return self._q(self._floats.Q_xy)

    @property
    def proj_x(self) -> Quantity:
        """``Σ|Δx|``: the projection of the line on x. Not a tensor; it holds in these axes only."""
        return self._q(self._floats.proj_x)

    @property
    def proj_y(self) -> Quantity:
        """``Σ|Δy|``: the projection of the line on y."""
        return self._q(self._floats.proj_y)

    @property
    def width_x(self) -> Quantity:
        """The span of the perimeter along x, highest x less lowest. Not ``proj_x``: a ring b wide projects 2b."""
        return self._q(self._floats.width_x)

    @property
    def width_y(self) -> Quantity:
        """The span of the perimeter along y."""
        return self._q(self._floats.width_y)

    @property
    def vertices(self) -> Tuple[Tuple[Quantity, Quantity], ...]:
        """Its distinct vertices ``(x, y)``, the ends of the legs included: where a linear stress peaks."""
        return tuple((self._q(x), self._q(y)) for x, y in self._floats.vertices)

    @property
    def pieces(self) -> int:
        """How many separate pieces it has: 2 when it runs to two opposite edges and no third, 1 otherwise."""
        return self._floats.pieces

    @property
    def edges_reached(self) -> Tuple[str, ...]:
        """The sides whose free edges its legs run to, such as ``("+x",)``; empty when it is closed."""
        return self._floats.edges_reached

    @property
    def fits(self) -> bool:
        """Whether it lies on the slab: ``False`` when it crosses a declared free edge it does not run to."""
        return self._floats.fits

    @property
    def located_length(self) -> Quantity:
        """Its length as located, before any opening cuts it; equal to :attr:`length` until openings exist."""
        return self._q(self._floats.located_length)

    @property
    def enclosed_area(self) -> Quantity:
        """Area of the slab inside it, closed along the edges it runs to (Green's theorem)."""
        return self._q(self._floats.enclosed_area, 2)

    @property
    def enclosed_centroid(self) -> Tuple[Quantity, Quantity]:
        """Centroid of that area, measured from the column centroid."""
        x_c, y_c = self._floats.enclosed_centroid
        return self._q(x_c), self._q(y_c)

    def W(self, direction: Tuple[float, float], point: Tuple[Quantity, Quantity]) -> Quantity:
        """``∫|e| dl``, ``e`` the distance of ``dl`` measured along ``direction`` from ``point``.

        EN 1992-1-1:2004 Eq. (6.40) is this with ``direction`` the direction of
        the eccentricity and ``point`` on the axis the moment acts about; its
        6.4.3(4) measures ``e`` from the centroid of the perimeter.

        Args:
            direction: Any non-zero vector ``(n_x, n_y)``; it is normalised.
            point: ``(x, y)`` from the column centroid, as lengths.
        """
        where = (_magnitude(point[0], "point x", self.unit), _magnitude(point[1], "point y", self.unit))
        return self._q(self._floats.W(direction, where), 2)

    def floats(self, unit: str) -> PerimeterFloats:
        """Every property in plain floats, lengths in ``unit`` (such as ``"mm"`` or ``"inch"``)."""
        _check_length(ureg.Quantity(1.0, unit), f"The unit {unit!r}")
        scale = _magnitude(ureg.Quantity(1.0, self.unit), "The unit", unit)
        if scale == 1.0:
            return replace(self._floats, unit=unit)

        def at(point: XY) -> XY:
            return point[0] * scale, point[1] * scale

        contour = self.contour
        scaled = OffsetContour(
            segments=tuple((at(a), at(b)) for a, b in contour.segments),
            vertices=tuple(at(point) for point in contour.vertices),
            pieces=contour.pieces,
            reached=contour.reached,
            fits=contour.fits,
            region=tuple(at(point) for point in contour.region),
        )
        return PerimeterFloats.of(scaled, unit)


def build_critical_perimeter(
    c_x: Quantity,
    c_y: Quantity,
    offset: Quantity,
    *,
    corners: str,
    chords: int = 32,
    edges: Optional[Mapping[str, Quantity]] = None,
    reach: Collection[str] = (),
    chamfer: Optional[Quantity] = None,
) -> CriticalPerimeter:
    """The perimeter ``offset`` away from a ``c_x × c_y`` rectangular column.

    The shape is :func:`mento._geometry.contours.rectangle_offset`'s: sides
    moved out by ``offset`` with ``"straight"`` or ``"round"`` corners, and
    legs that run straight on to the free edges in ``reach``.

    Args:
        c_x: Column side along x.
        c_y: Column side along y.
        offset: Distance from the column faces to the perimeter.
        corners: ``"straight"`` or ``"round"``; the design code chooses.
        chords: Chords per quarter circle, for round corners.
        edges: Every free edge declared on the node, by side, as the distance
            from the column face to the slab edge: ``{"+x": 0 * cm}`` is an
            edge flush with the +x face.
        reach: The sides whose edges the legs run to. The other declared
            edges only decide whether the perimeter fits on the slab.
        chamfer: Optional equal trim at unreached corners.

    Returns:
        The perimeter, in the length unit of ``c_x``.
    """
    _check_length(c_x, "c_x")
    unit = f"{c_x.units:D}"  # the unit's full name, whatever display format is set
    size_x, size_y = _magnitude(c_x, "c_x", unit), _magnitude(c_y, "c_y", unit)
    free_edges = [
        FreeEdge.from_face(side, _magnitude(distance, f"edges[{side!r}]", unit), size_x, size_y)
        for side, distance in (edges or {}).items()
    ]
    contour = rectangle_offset(
        size_x,
        size_y,
        _magnitude(offset, "offset", unit),
        corners=corners,
        chords=chords,
        edges=free_edges,
        reach=reach,
        chamfer=0.0 if chamfer is None else _magnitude(chamfer, "chamfer", unit),
    )
    return CriticalPerimeter(contour, unit)


def _check_length(value: Quantity, name: str) -> None:
    if not isinstance(value, Quantity):
        raise TypeError(f"{name} must be a length with units, such as 40 * cm; got {value!r}.")
    if not value.check("[length]"):
        raise ValueError(f"{name} must be a length; got {value} ({value.dimensionality}).")


def _magnitude(value: Quantity, name: str, unit: str) -> float:
    """``value`` in ``unit`` as a float, refusing anything that is not a length."""
    _check_length(value, name)
    return float(value.to(unit).magnitude)
