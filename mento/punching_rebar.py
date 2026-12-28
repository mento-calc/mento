"""Punching shear reinforcement around a column: where each leg goes.

Three arrangements, every one along the two directions of the slab's own mats::

    StudRails      headed studs on rails, perpendicular to the faces of the column
    StirrupStrips  hairpin stirrups in strips, perpendicular to the faces of the column
    StirrupGrid    hairpin stirrups in a square grid around the column

There is no circular or diagonal arrangement of stirrups: it is not something a
crew can tie. Around a circular column the three of them follow the square that
encloses it.

A node turns one of these into a :class:`PunchingLayout` with
:meth:`mento.punching.PunchingNode.reinforcement_layout`, which knows the column,
the free edges and the openings. Nothing here decides whether the arrangement is
enough or allowed: spacings, first row and leg area are rules of a design code.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import atan2, ceil, inf, isfinite, pi
from typing import Callable, List, Literal, Optional, Sequence, Tuple, Union

from mento.punching_geometry import XY, Segment
from mento.units import Quantity, mm

#: Whether some legs, and the steel that joins them, can stand in the slab.
Fits = Callable[[Sequence[XY]], bool]


def _mm(length: Quantity) -> float:
    return float(length.to(mm).magnitude)


def _check_length(name: str, value: object) -> None:
    if not isinstance(value, Quantity) or not value.check("[length]"):
        raise TypeError(f"{name} must be a length Quantity.")
    if not isfinite(value.magnitude) or value.magnitude <= 0:
        raise ValueError(f"{name} must be finite and greater than zero.")


def _check_count(name: str, value: object, least: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an integer.")
    if value < least:
        raise ValueError(f"{name} must be at least {least}.")


# ---------------------------------------------------------------------------
# What the user declares
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StudRails:
    """Headed studs welded to rails that leave the faces of the column.

    Parameters
    ----------
    d_b : Quantity — diameter of the stud shank
    s_0 : Quantity — from the face of the column to the first stud
    s : Quantity — between the studs of a rail
    n : int — studs on each rail
    rails_x : int — rails leaving each face at ±x, spread along y
    rails_y : int — rails leaving each face at ±y, spread along x
    width_x : Quantity — between the outer two of the ``rails_x``, centred on the
        column; its side along y by default, less the cover at a flush free edge
    width_y : Quantity — the same for the ``rails_y``, along x
    f_y : Quantity — yield strength of the studs; the one of the slab's bars by default
    """

    d_b: Quantity
    s_0: Quantity
    s: Quantity
    n: int
    rails_x: int
    rails_y: int
    width_x: Optional[Quantity] = None
    width_y: Optional[Quantity] = None
    f_y: Optional[Quantity] = None

    def __post_init__(self) -> None:
        _check_rows(self)
        _check_count("rails_x", self.rails_x, 1)
        _check_count("rails_y", self.rails_y, 1)
        _check_widths(self)


@dataclass(frozen=True)
class StirrupStrips:
    """Hairpin stirrups in strips that leave the faces of the column.

    Each row of a strip has ``legs_x / 2`` hairpins side by side. The rows run
    away from the column and the hairpins lie across the strip, one leg at each
    end, with a longitudinal bar in each of their corners.

    Parameters
    ----------
    d_b : Quantity — diameter of the stirrup
    s_0 : Quantity — from the face of the column to the first row
    s : Quantity — between rows
    n : int — rows
    legs_x : int — legs of a row in the strips at ±x, spread along y; even
    legs_y : int — legs of a row in the strips at ±y, spread along x; even
    width_x : Quantity — between the outer legs of the strips at ±x, centred on the
        column; its side along y by default, less the cover at a flush free edge
    width_y : Quantity — the same for the strips at ±y, along x
    d_b_long : Quantity — diameter of the longitudinal bars in the corners
    l_long : Quantity — how far the top ones go past the face of the column
    f_y : Quantity — yield strength of the stirrups; the one of the slab's bars by default
    """

    d_b: Quantity
    s_0: Quantity
    s: Quantity
    n: int
    legs_x: int
    legs_y: int
    width_x: Optional[Quantity] = None
    width_y: Optional[Quantity] = None
    d_b_long: Optional[Quantity] = None
    l_long: Optional[Quantity] = None
    f_y: Optional[Quantity] = None

    def __post_init__(self) -> None:
        _check_rows(self)
        for name, legs in (("legs_x", self.legs_x), ("legs_y", self.legs_y)):
            _check_count(name, legs, 2)
            if legs % 2:
                raise ValueError(f"{name} must be even: a hairpin has two legs.")
        _check_widths(self)
        _check_longitudinal(self)


@dataclass(frozen=True)
class StirrupGrid:
    """Hairpin stirrups in a square grid around the column.

    The lines past the first row are ``s`` apart. Along the column, between the
    first rows of two opposite faces, they are spread evenly at ``s`` or a
    little less, so the grid closes. The hairpins lie along y and the
    longitudinal bars of their corners along x.

    Parameters
    ----------
    d_b : Quantity — diameter of the stirrup
    s_0 : Quantity — from the face of the column to the first row
    s : Quantity — between lines, in both directions
    n : int — rows, two or more
    d_b_long : Quantity — diameter of the longitudinal bars in the corners
    l_long : Quantity — how far the top ones go past the face of the column
    f_y : Quantity — yield strength of the stirrups; the one of the slab's bars by default
    """

    d_b: Quantity
    s_0: Quantity
    s: Quantity
    n: int
    d_b_long: Optional[Quantity] = None
    l_long: Optional[Quantity] = None
    f_y: Optional[Quantity] = None

    def __post_init__(self) -> None:
        _check_rows(self)
        _check_count("n", self.n, 2)  # in front of a face the two legs of a hairpin are on two rows
        _check_longitudinal(self)


PunchingReinforcement = Union[StudRails, StirrupStrips, StirrupGrid]


def _check_rows(rebar: PunchingReinforcement) -> None:
    for name in ("d_b", "s_0", "s"):
        _check_length(name, getattr(rebar, name))
    if rebar.f_y is not None:
        if not isinstance(rebar.f_y, Quantity) or not rebar.f_y.check("[pressure]"):
            raise TypeError("f_y must be a stress Quantity.")
        if not isfinite(rebar.f_y.magnitude) or rebar.f_y.magnitude <= 0:
            raise ValueError("f_y must be finite and greater than zero.")
    _check_count("n", rebar.n, 1)
    if _mm(rebar.s) < _mm(rebar.d_b):
        raise ValueError("s must be at least d_b: the legs of two rows would overlap.")


def _check_widths(rebar: Union[StudRails, StirrupStrips]) -> None:
    for name in ("width_x", "width_y"):
        if getattr(rebar, name) is not None:
            _check_length(name, getattr(rebar, name))


def _check_longitudinal(rebar: Union[StirrupStrips, StirrupGrid]) -> None:
    if (rebar.d_b_long is None) != (rebar.l_long is None):
        raise ValueError("d_b_long and l_long go together: the longitudinal bars need a diameter and a length.")
    if rebar.d_b_long is None or rebar.l_long is None:
        return
    _check_length("d_b_long", rebar.d_b_long)
    _check_length("l_long", rebar.l_long)
    if _mm(rebar.l_long) < _last_row(rebar) * (1 - 1e-9):
        raise ValueError("l_long must reach the last row of stirrups: the bars are what their corners hold on to.")


def _last_row(rebar: PunchingReinforcement) -> float:
    """From the face of the column to the last row, in mm."""
    return _mm(rebar.s_0) + (rebar.n - 1) * _mm(rebar.s)


# ---------------------------------------------------------------------------
# Where it ends up
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LongitudinalBar:
    """One longitudinal bar of the stirrups, from ``start`` to ``end`` in mm."""

    start: XY
    end: XY
    d_b: float
    direction: Literal["x", "y"]
    layer: Literal["top", "bottom"]


@dataclass(frozen=True)
class PunchingLayout:
    """The reinforcement of a node placed in plan.

    Plain floats in mm, coordinates from the axis of the column. ``rows`` are
    the legs of each row, the closest to the column first; ``effective`` the
    ones of them outside the shadow of the openings. ``links`` join the two
    legs of each hairpin and ``rails`` the two ends of each rail.
    """

    d_b: float
    rows: Tuple[Tuple[XY, ...], ...]
    effective: Tuple[Tuple[XY, ...], ...]
    links: Tuple[Segment, ...] = ()
    rails: Tuple[Segment, ...] = ()
    bars: Tuple[LongitudinalBar, ...] = ()

    def row_area(self, row: int, *, effective: bool = True) -> float:
        """Area of the legs of a row in mm², counted from 0."""
        legs = (self.effective if effective else self.rows)[row]
        return len(legs) * pi * self.d_b**2 / 4

    def top_bars_area(
        self, direction: Literal["x", "y"], within: Tuple[float, float], past: Tuple[float, float]
    ) -> float:
        """Area in mm² of the top longitudinal bars along ``direction`` that cross a strip of slab whole.

        ``within`` are the two sides of the strip and ``past`` the two
        coordinates along the bar it has to reach, so a bar that stops short
        of a critical section is not counted as reinforcement there.
        """
        along, across = (0, 1) if direction == "x" else (1, 0)
        low, high = sorted(within)
        first, last = sorted(past)
        return sum(
            pi * bar.d_b**2 / 4
            for bar in self.bars
            if bar.layer == "top"
            and bar.direction == direction
            and low - _TOUCH <= bar.start[across] <= high + _TOUCH
            and bar.start[along] <= first + _TOUCH
            and bar.end[along] >= last - _TOUCH
        )


#: Two coordinates closer than this are one, in mm.
_TOUCH = 1e-6


def in_shadow(point: XY, shadows: Sequence[Tuple[float, float]]) -> bool:
    """Whether a point is inside the angles hidden by some opening, seen from the axis of the column."""
    angle = atan2(point[1], point[0])
    return any(0 < (angle - start) % (2 * pi) < end - start for start, end in shadows)


def place(
    rebar: PunchingReinforcement,
    half: XY,
    fits: Fits,
    bar_ends: Callable[[Segment], List[Segment]],
    shadows: Sequence[Tuple[float, float]] = (),
    last: Tuple[XY, XY] = ((inf, inf), (inf, inf)),
) -> PunchingLayout:
    """Place an arrangement around a column of half sides ``half``.

    ``fits`` says whether some legs and what joins them can stand somewhere;
    ``bar_ends`` cuts a longitudinal bar to the pieces that stay in the slab.
    ``last`` says how far from the axis a leg can be by the free edges, as
    ``((-x, +x), (-y, +y))``.
    """
    rows, links, rails = (
        _place_grid(rebar, half, fits) if isinstance(rebar, StirrupGrid) else _place_strips(rebar, half, fits, last)
    )
    while rows and not rows[-1]:
        rows.pop()
    if not rows:
        raise ValueError(
            "No leg of the punching reinforcement fits between the column, the free edges and the openings."
        )
    return PunchingLayout(
        d_b=_mm(rebar.d_b),
        rows=tuple(tuple(row) for row in rows),
        effective=tuple(tuple(leg for leg in row if not in_shadow(leg, shadows)) for row in rows),
        links=tuple(links),
        rails=tuple(rails),
        bars=() if isinstance(rebar, StudRails) else tuple(_longitudinal_bars(rebar, half, rows, bar_ends)),
    )


_Placed = Tuple[List[List[XY]], List[Segment], List[Segment]]


def _spread(count: int, width: Optional[Quantity], side: float, last: XY) -> List[float]:
    """The lines of a strip across it: ``count`` positions, evenly over ``width`` and centred.

    Without a width they take the side of the column, up to where a free edge
    lets a leg stand.
    """
    if count == 1:
        return [0.0]
    low, high = (-min(side, last[0]), min(side, last[1])) if width is None else (-_mm(width) / 2, _mm(width) / 2)
    pitch = (high - low) / (count - 1)
    # The outer two exactly where they were asked for: a round-off would put one past the cover.
    return [low, *(low + pitch * i for i in range(1, count - 1)), high]


def _place_strips(rebar: Union[StudRails, StirrupStrips], half: XY, fits: Fits, last: Tuple[XY, XY]) -> _Placed:
    """Lines perpendicular to the four faces. A line stops at the first leg that does not fit.

    The two legs of a hairpin stop together, and also where only what joins
    them does not fit. The first half of the lines of a
    strip pairs with the second half, so hairpins side by side overlap and
    every one is as wide as the strip allows.
    """
    studs = isinstance(rebar, StudRails)
    counts = (rebar.rails_x, rebar.rails_y) if isinstance(rebar, StudRails) else (rebar.legs_x, rebar.legs_y)
    widths = (rebar.width_x, rebar.width_y)
    s_0, s = _mm(rebar.s_0), _mm(rebar.s)
    rows: List[List[XY]] = [[] for _ in range(rebar.n)]
    links: List[Segment] = []
    rails: List[Segment] = []
    for axis in (0, 1):
        side_of_strip, name = half[1 - axis], ("width_x", "width_y")[axis]
        across = _spread(counts[axis], widths[axis], side_of_strip, last[1 - axis])
        if across[-1] > side_of_strip + s_0 - _TOUCH:
            raise ValueError(f"{name} is too wide: the strips of two faces would cross at the corner of the column.")
        if len(across) > 1 and across[1] - across[0] < _mm(rebar.d_b):
            raise ValueError(f"{name} is too narrow: the legs of two lines would overlap.")
        if studs:
            groups = [(position,) for position in across]
        else:
            pairs = len(across) // 2
            groups = [(across[i], across[i + pairs]) for i in range(pairs)]  # type: ignore[misc]
        for side in (1, -1):
            for group in groups:
                line: List[XY] = []
                for k in range(rebar.n):
                    along = side * (half[axis] + s_0 + k * s)
                    legs = [(along, w) if axis == 0 else (w, along) for w in group]
                    if not fits([*line[-1:], *legs] if studs else legs):
                        break
                    rows[k].extend(legs)
                    line.append(legs[0])
                    if not studs:
                        links.append((legs[0], legs[1]))
                if studs and line:
                    rails.append((line[0], line[-1]))
    return rows, links, rails


def _place_grid(rebar: StirrupGrid, half: XY, fits: Fits) -> _Placed:
    """A square grid; the row of a leg is the square ring it falls on."""
    s_0, s, n = _mm(rebar.s_0), _mm(rebar.s), rebar.n
    lines = []
    for side in half:
        first = side + s_0
        parts = max(1, ceil(2 * first / s - 1e-6))
        if 2 * first / parts < _mm(rebar.d_b):
            raise ValueError("s is too small for this column: the legs of two lines of the grid would overlap.")
        outside = [first + k * s for k in range(1, n)]
        inside = [-first + 2 * first * i / parts for i in range(parts + 1)]
        lines.append([-x for x in reversed(outside)] + inside + outside)

    rows: List[List[XY]] = [[] for _ in range(n)]
    links: List[Segment] = []
    for x in lines[0]:
        # Legs next to each other along y, with nothing in between.
        runs: List[List[Tuple[XY, int]]] = [[]]
        for y in lines[1]:
            ring = max(abs(x) - half[0], abs(y) - half[1])
            if ring < s_0 - _TOUCH or not fits([(x, y)]):
                runs.append([])
                continue
            if runs[-1] and not fits([runs[-1][-1][0], (x, y)]):
                runs.append([])
            runs[-1].append(((x, y), round((ring - s_0) / s)))
        for run in runs:
            if len(run) < 2:
                continue  # one leg alone is not a hairpin
            for leg, row in run:
                rows[row].append(leg)
            for i in range(0, len(run), 2):
                first_leg = i if i + 1 < len(run) else i - 1  # an odd run ends on a hairpin that overlaps
                links.append((run[first_leg][0], run[first_leg + 1][0]))
    return rows, links, []


def _longitudinal_bars(
    rebar: Union[StirrupStrips, StirrupGrid],
    half: XY,
    rows: Sequence[Sequence[XY]],
    bar_ends: Callable[[Segment], List[Segment]],
) -> List[LongitudinalBar]:
    """A top and a bottom bar through every line of legs, along the strips or along x in a grid.

    A bar runs through the column from one side to the other. The top ones go
    ``l_long`` past its faces; the bottom ones stop half a spacing past the last
    row. A piece that holds no leg is not placed.
    """
    if rebar.d_b_long is None or rebar.l_long is None:
        return []
    legs = [leg for row in rows for leg in row]
    top, bottom = _mm(rebar.l_long), _last_row(rebar) + _mm(rebar.s) / 2
    bars: List[LongitudinalBar] = []
    directions: Tuple[Literal["x", "y"], ...] = ("x",) if isinstance(rebar, StirrupGrid) else ("x", "y")
    for direction in directions:
        along, across = (0, 1) if direction == "x" else (1, 0)
        # The strips along x start past the ±x faces, the ones along y past the ±y faces.
        first = half[along] + _mm(rebar.s_0) - _TOUCH
        mine = [leg for leg in legs if isinstance(rebar, StirrupGrid) or abs(leg[along]) >= first]
        for position in sorted({round(leg[across], 6) for leg in mine}):
            holds = [leg[along] for leg in mine if abs(leg[across] - position) < 1e-5]
            for layer, reach in (("top", top), ("bottom", bottom)):
                end = half[along] + reach
                whole = ((-end, position), (end, position)) if along == 0 else ((position, -end), (position, end))
                for start, stop in bar_ends(whole):
                    if any(start[along] - _TOUCH <= leg <= stop[along] + _TOUCH for leg in holds):
                        bars.append(LongitudinalBar(start, stop, _mm(rebar.d_b_long), direction, layer))  # type: ignore[arg-type]
    return bars
