"""Where things go around a punching node: critical sections and shear reinforcement in plan.

Geometry only, no design code. :class:`NodeGeometry` is the part of
:class:`~mento.punching.PunchingNode` that places the declared studs or
stirrups, builds the section past them and the sections around walls,
capitals and openings. It uses shapely; ``import mento`` does not load it.

The unreinforced ACI check integrates its own contours in
:mod:`mento._geometry`, in closed form. The two are independent, and
``tests/elements/test_punching_union.py`` holds them to the same numbers.
"""

from __future__ import annotations

from dataclasses import replace
from itertools import product
from math import inf
from typing import TYPE_CHECKING, Callable, Literal, Mapping, Optional, Sequence, Tuple

from shapely import line_merge
from shapely.affinity import translate
from shapely.geometry import LineString, MultiLineString, MultiPoint, Point, Polygon, box
from shapely.ops import unary_union
from shapely.prepared import prep

from mento._geometry.edges import refuse_strip
from mento.column import Column, WallSupport
from mento.punching_geometry import (
    NodeSection,
    PunchingPerimeterCandidate,
    PunchingSectionProperties,
    Segment,
    enclosing_perimeter_candidates,
    perimeter_candidates_near_edges,
    plan_outline,
    section_properties,
    segments_of,
    shortest_perimeter,
    wall_corner_perimeter,
    wall_end_perimeter,
)
from mento.punching_rebar import PunchingLayout, PunchingReinforcement, StudRails, place
from mento.units import Quantity, mm

if TYPE_CHECKING:
    from mento.punching import Capital, Opening, PunchingSlab


#: Sides of the loaded area along x and y and the effective depth, to the stretch of each side that counts.
CornerReach = Callable[[Tuple[float, float], float], Tuple[float, float]]


def _mm(length: Quantity) -> float:
    return float(length.to(mm).magnitude)


def _stretch(wall: WallSupport) -> float:
    """The stretch of wall that takes part, which a section has to know."""
    if wall.l is None:
        raise ValueError("This wall has no l, the stretch that takes part: declare it to ask for a section.")
    return _mm(wall.l)


def _side(edge: Segment) -> str:
    """The name of a free edge, ``"+x"`` or the like, from where it runs."""
    (x1, y1), (x2, _) = edge
    return f"{'+' if x1 > 0 else '-'}x" if x1 == x2 else f"{'+' if y1 > 0 else '-'}y"


def _to(contour: PunchingPerimeterCandidate, side: str) -> bool:
    """Whether a contour runs to the free edge on a side."""
    return side in [_side(edge) for edge in contour.reached_edges]


def idle_bands(
    bounds: Tuple[float, float, float, float], reach: Tuple[float, float], sides: Sequence[str]
) -> list[Polygon]:
    """What lies in front of the middle of the sides longer than what counts from their corners.

    ``bounds`` is the loaded area and ``sides`` the free edges, ``"+x"`` or the
    like, a contour runs to. A side that runs to a free edge has one corner
    only, the inner one, and counts from it what it would from the two.
    """
    far, bands = 1e6, []
    for axis, name in enumerate("xy"):
        low, high = bounds[axis], bounds[axis + 2]
        if 2 * reach[axis] >= high - low - 1e-6:
            continue
        first, last = low + reach[axis], high - reach[axis]
        if f"+{name}" in sides:
            first, last = low + 2 * reach[axis], far
        elif f"-{name}" in sides:
            first, last = -far, high - 2 * reach[axis]
        bands.append(box(*((first, -far, last, far) if axis == 0 else (-far, first, far, last))))
    return bands


def _corners_only(
    contour: PunchingPerimeterCandidate,
    bounds: Tuple[float, float, float, float],
    reach: Tuple[float, float],
    origin: Tuple[float, float],
) -> PunchingPerimeterCandidate:
    """The contour, drawn from an origin, without what the middle of the long sides takes out."""
    perimeter = contour.perimeter
    sides = [_side(edge) for edge in contour.reached_edges]
    if len({side[1] for side in sides}) != len(sides):
        return contour  # between two opposite edges it is only compared, never checked
    for band in idle_bands(bounds, reach, sides):
        perimeter = line_merge(perimeter.difference(translate(band, -origin[0], -origin[1])))
    return replace(contour, perimeter=perimeter, located=contour.located or contour.perimeter)


class NodeGeometry:
    """The plan geometry of a punching node, read from the node as it is now."""

    slab: PunchingSlab
    column: Column | WallSupport
    openings: list[Opening]
    capital: Optional[Capital]
    edges: Mapping[str, Quantity]
    reinforcement: Optional[PunchingReinforcement]
    rotation: Quantity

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
        declared on the node. A wall has one contour, around its end or its corner, and declares no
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
        corner_reach: Optional[CornerReach] = None,
        past_capital: bool = False,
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
            corner_reach: how much of each side of the loaded area counts from
                the corners the contour turns around. It takes its sides along
                x and y and the effective depth, and gives the two stretches,
                all in mm; ``None`` counts the sides whole. What lies in
                between is taken out of the contour. A circle has no corners
                and is not asked.
            past_capital: keep the section around the support also where it
                leaves the capital.

        Returns:
            Plain floats in mm, coordinates from the axis of the column.
        """
        places: Tuple[Literal["support", "capital"], ...] = ("support", "capital")
        found = []
        for around in places if self.capital is not None else places[:1]:
            distance = offset(_mm(self.section_depth(around)))
            section = self._node_section(
                distance, around, corner_style, quad_segs, opening_reach, corner_reach, past_capital
            )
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
        corner_reach: Optional[CornerReach] = None,
        past_capital: bool = False,
    ) -> Optional[NodeSection]:
        """The governing contour in one place, or ``None`` where it leaves the capital."""
        if isinstance(self.column, WallSupport):
            origin, candidates = self._wall_contour(self.column, offset, corner_style, quad_segs)
        else:
            origin = (0.0, 0.0)
            candidates = self._column_contours(self.column, offset, around, corner_style, quad_segs, past_capital)
            if not candidates:
                return None

        if corner_reach is not None and (around == "capital" or getattr(self.column, "shape", "") != "circular"):
            reach = corner_reach(self._loaded_sides(around), _mm(self.section_depth(around)))
            bounds = self._loaded_bounds(around)
            candidates = [_corners_only(item, bounds, reach, origin) for item in candidates]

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
        refuse_strip([_side(edge) for edge in contour.reached_edges])
        xmin, ymin, xmax, ymax = contour.perimeter.bounds
        perimeter = translate(left, *origin)
        middle = contour.perimeter.centroid
        reached = tuple(_side(edge) for edge in contour.reached_edges)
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
            free_edges=len(reached),
            edges=reached,
            bounds=self._loaded_bounds(seen_from),
            whole_length=contour.perimeter.length,
            whole_centroid=(middle.x + origin[0], middle.y + origin[1]),
            enclosed=self._enclosed(contour),
        )

    @staticmethod
    def _enclosed(contour: PunchingPerimeterCandidate) -> float:
        """Area between a contour and the free edges it runs to. The contours of this module are convex."""
        points = [point for a, b in segments_of(contour.perimeter) for point in (a, b)]
        if len(contour.reached_edges) == 2:
            ends = dict(zip((_side(edge)[1] for edge in contour.reached_edges), contour.reached_edges, strict=True))
            points.append((ends["x"][0][0], ends["y"][0][1]))
        return float(MultiPoint(points).convex_hull.area)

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
        room = {side: distance - c_c - half_leg for side, distance in self._limits().items()}
        last = tuple((room.get(f"-{axis}", inf), room.get(f"+{axis}", inf)) for axis in "xy")
        return place(rebar, (c_x / 2, c_y / 2), fits, bar_ends, shadows, (last[0], last[1]))

    def _reinforceable(self) -> None:
        """Refuse a support whose reinforcement has no arrangement yet."""
        self._straight()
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
        gap: Optional[float] = None,
        corner_reach: Optional[CornerReach] = None,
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
            gap: with ``"round"``, how far apart in mm two neighbouring
                outermost legs can be for the contour to go on between them.
                Past it the contour stops half a gap beyond each. ``None``
                keeps it whole.
            corner_reach: as in :meth:`critical_sections`, for the sides of the column.
        """
        layout = self.reinforcement_layout(opening_reach=opening_reach)
        if rows is not None and not 1 <= rows <= len(layout.rows):
            raise ValueError(f"rows must be between 1 and {len(layout.rows)}, got {rows}.")
        d = _mm(self.slab.d_avg)
        candidates = self._between_edges(
            lambda edge_x, edge_y: enclosing_perimeter_candidates(
                [leg for row in layout.rows[:rows] for leg in row],
                self._support_outline(),
                offset(d),
                edge_x=edge_x,
                edge_y=edge_y,
                corner_style=corner_style,
                quad_segs=quad_segs,
                gap=gap,
            )
        )
        assert isinstance(self.column, Column)
        if corner_reach is not None and self.column.shape != "circular":
            reach, bounds = corner_reach(self._loaded_sides("support"), d), self._loaded_bounds("support")
            candidates = [_corners_only(item, bounds, reach, (0.0, 0.0)) for item in candidates]
        return self._governing_section("reinforcement", offset(d), d, candidates, (0.0, 0.0), opening_reach)

    def _limits(self) -> dict[str, float]:
        """How far each declared free edge is from the axis of the column, by side."""
        if not self.edges:
            return {}
        assert isinstance(self.column, Column)
        face = self.column.face_distances("mm")
        return {side: face[side] + _mm(distance) for side, distance in self.edges.items()}

    def _between_edges(
        self, build: Callable[[Optional[float], Optional[float]], list[PunchingPerimeterCandidate]]
    ) -> list[PunchingPerimeterCandidate]:
        """The contours on the slab, from a generator that takes one free edge per axis.

        ``build`` takes the signed coordinates of an edge along x and of one
        along y, ``None`` where the slab goes on. With an edge on each side of
        the column it is asked for one and for the other, and the contours that
        run to both, straight lines across the slab, are added.
        """
        limits = self._limits()
        choices: list[list[float]] = [
            [(-1 if s == "-" else 1) * limits[s + axis] for s in "-+" if s + axis in limits] for axis in "xy"
        ]
        open_ends: list[Sequence[Optional[float]]] = [ends or [None] for ends in choices]
        built = [item for x, y in product(*open_ends) for item in build(x, y)]
        if all(len(choice) < 2 for choice in choices):
            return built

        far = 1e6
        slab = self._cut_at_edges(far, far, -1e-6)
        found = [item for item in built if slab.covers(item.perimeter)]

        def line(axis: int, at: float, start: float, end: float) -> Segment:
            """A segment along an axis, at a coordinate of the other one."""
            return ((start, at), (end, at)) if axis == 0 else ((at, start), (at, end))

        for axis, ends in enumerate(choices):
            if len(ends) < 2:
                continue
            cross = 1 - axis
            both = tuple(line(cross, end, -far, far) for end in ends)
            across = {}
            for high, side in enumerate(("-" + "xy"[cross], "+" + "xy"[cross])):
                past = [(item.located or item.perimeter).bounds for item in built if not _to(item, side)]
                if past and abs(past[0][cross + 2 * high]) <= limits.get(side, far) + 1e-6:
                    across[side] = line(axis, past[0][cross + 2 * high], ends[0], ends[1])
            if len(across) == 2:
                found.append(PunchingPerimeterCandidate(MultiLineString(list(across.values())), both))
            # With a third edge one of the two lines is enough: the tip of a slab.
            for edge in choices[cross]:
                side = ("-" if edge > 0 else "+") + "xy"[cross]
                if side in across:
                    third = line(axis, edge, -far, far)
                    found.append(PunchingPerimeterCandidate(LineString(across[side]), (*both, third)))
        return found

    def _slab_outline(self, inset: float) -> Polygon:
        """The slab in plan, ``inset`` from its free edges and without end elsewhere."""
        return self._cut_at_edges(1e6, 1e6, inset)

    def _cut_at_edges(self, half_x: float, half_y: float, inset: float = 0.0) -> Polygon:
        """A rectangle centred on the column and cut ``inset`` before the free edges."""
        sides = {"+x": half_x, "-x": half_x, "+y": half_y, "-y": half_y}
        for side, distance in self._limits().items():
            sides[side] = min(sides[side], distance - inset)
        return box(-sides["-x"], -sides["-y"], sides["+x"], sides["+y"])

    def _loaded_sides(self, around: Literal["support", "capital"]) -> Tuple[float, float]:
        """Sides along x and y of the area the slab sits on."""
        if around == "capital" and isinstance(self.column, Column):
            xmin, ymin, xmax, ymax = self._capital_bounds(self.column).bounds
            return xmax - xmin, ymax - ymin
        if isinstance(self.column, WallSupport):
            length = _stretch(self.column)
            return (length, _mm(self.column.b)) if self.column.kind == "end" else (length, length)
        return self._column_size(self.column)

    def _loaded_bounds(self, around: Literal["support", "capital"]) -> Tuple[float, float, float, float]:
        """The area the slab sits on, from the lowest to the highest coordinates."""
        if around == "capital" and isinstance(self.column, Column):
            area = self._capital_bounds(self.column)
        else:
            area = self._support_outline()
        xmin, ymin, xmax, ymax = area.bounds
        return xmin, ymin, xmax, ymax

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
        length = _stretch(wall)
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
        past_capital: bool,
    ) -> list[PunchingPerimeterCandidate]:
        """The closed and open contours of a column or its capital, seen from the column axis.

        Empty when every contour around the column leaves its capital, unless ``past_capital`` keeps them.
        """
        self._straight()
        x = y = 0.0
        c_x, c_y = self._column_size(column)
        shape: Literal["rectangular", "circular"] = "circular" if column.shape == "circular" else "rectangular"
        capital = self._capital_bounds(column) if self.capital is not None else None
        if around == "capital" and capital is not None:
            xmin, ymin, xmax, ymax = capital.bounds
            x, y, c_x, c_y, shape = (xmin + xmax) / 2, (ymin + ymax) / 2, xmax - xmin, ymax - ymin, "rectangular"

        def build(edge_x: Optional[float], edge_y: Optional[float]) -> list[PunchingPerimeterCandidate]:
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
            return [
                replace(
                    item,
                    perimeter=translate(item.perimeter, x, y),
                    reached_edges=tuple(((a + x, b + y), (c + x, d + y)) for (a, b), (c, d) in item.reached_edges),
                )
                for item in candidates
            ]

        placed = self._between_edges(build)
        if around == "support" and capital is not None and not past_capital:
            inside = capital.buffer(1e-6)
            placed = [item for item in placed if inside.covers(item.perimeter)]
        return placed

    def _straight(self) -> None:
        """Refuse a turned column, whose section only the check knows how to place."""
        if self.rotation.magnitude:
            raise NotImplementedError("Around a turned column use check(): this geometry follows the axes of the slab.")

    @staticmethod
    def _column_size(column: Column) -> Tuple[float, float]:
        if column.shape == "regular_polygon":
            raise NotImplementedError(
                "Sections and reinforcement around a polygonal column are not supported here yet."
            )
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
        return self._cut_at_edges(half_x, half_y)

    def _support_outline(self) -> Polygon:
        """The loaded area in plan. At a wall corner, the stretch of both walls."""
        if isinstance(self.column, WallSupport):
            b, length = _mm(self.column.b), _stretch(self.column)
            if self.column.kind == "end":
                return plan_outline("rectangular", -length / 2, 0.0, length, b)
            b = min(b, length)
            along_x = plan_outline("rectangular", -length / 2, -b / 2, length, b)
            return along_x.union(plan_outline("rectangular", -b / 2, -length / 2, b, length))
        sides = self._column_size(self.column)
        shape: Literal["rectangular", "circular"] = "circular" if self.column.shape == "circular" else "rectangular"
        return plan_outline(shape, 0.0, 0.0, *sides)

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
