from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

from mento.units import Quantity, cm


@dataclass
class Column:
    """
    Column cross-section at a punching node: its shape and its dimensions.

    Where the column sits in the slab is not a property of the column. The free
    edges are declared on the node, ``PunchingNode(..., edges={"+x": 0 * cm})``,
    and whether the connection works as interior, edge or corner follows from
    which of those edges the governing critical section reaches.

    Parameters
    ----------
    shape : "rectangular" | "circular" | "regular_polygon"
    b : column width in x-direction (diameter for circles or circumdiameter for polygons)
    h : column width in y-direction (rectangles only)
    sides : vertex count for regular polygons. First vertex on positive x.
    """

    shape: Literal["rectangular", "circular", "regular_polygon"]
    b: Quantity = field(default=0 * cm)
    h: Quantity = field(default=0 * cm)

    sides: int | None = None

    def __post_init__(self) -> None:
        if self.shape not in ("rectangular", "circular", "regular_polygon"):
            raise ValueError(f"shape must be 'rectangular', 'circular' or 'regular_polygon', got {self.shape!r}")
        if self.shape == "regular_polygon":
            if not isinstance(self.sides, int) or self.sides < 3:
                raise ValueError("A regular polygon needs an integer sides >= 3.")
        elif self.sides is not None:
            raise ValueError("sides applies only to a regular polygon.")
        for name in ("b", "h"):
            value = getattr(self, name)
            if not isinstance(value, Quantity) or not value.check("[length]"):
                raise TypeError(
                    f"Column {name} must be a length Quantity, got {value!r}. "
                    "The free edges are declared on the node, PunchingNode(..., edges={...})."
                )
            if name == "b" or self.shape == "rectangular":
                length = value.to("mm").magnitude
                if not math.isfinite(length) or length <= 0:
                    raise ValueError(f"Column {name} must be finite and positive, got {value!r}.")

    def polygon_vertices(self, unit: str) -> tuple[tuple[float, float], ...]:
        """Regular polygon, centred at the origin, in counterclockwise order."""
        if self.shape != "regular_polygon" or self.sides is None:
            raise ValueError("Expected a regular polygon.")
        r = float(self.b.to(unit).magnitude) / 2
        step = math.tau / self.sides
        return tuple((r * math.cos(i * step), r * math.sin(i * step)) for i in range(self.sides))

    def face_distances(self, unit: str) -> dict[str, float]:
        """Positive distances from O to the four actual support lines in slab axes."""
        if self.shape == "regular_polygon":
            xs, ys = zip(*self.polygon_vertices(unit))
            return {"+x": max(xs), "-x": -min(xs), "+y": max(ys), "-y": -min(ys)}
        rx = float(self.b.to(unit).magnitude) / 2
        ry = float(self.h.to(unit).magnitude) / 2 if self.shape == "rectangular" else rx
        return {"+x": rx, "-x": rx, "+y": ry, "-y": ry}

    def __repr__(self) -> str:
        shape_str = self.shape.capitalize()
        b_cm = self.b.to("cm").magnitude
        if self.shape == "rectangular":
            h_cm = self.h.to("cm").magnitude
            dims = f"b={b_cm:.1f} cm, h={h_cm:.1f} cm"
        else:
            dims = f"d={b_cm:.1f} cm"
        if self.shape == "regular_polygon":
            dims += f", sides={self.sides}"
        return f"Column({shape_str}, {dims})"


@dataclass
class WallSupport:
    """
    The end or the outer corner of a long wall, as a punching support.

    A long wall does not punch along its whole length: the load concentrates at
    its end, or at the outer vertex where two walls meet, and the critical
    perimeter goes around that place only.

    Parameters
    ----------
    kind : "end" | "corner"
    b : wall thickness
    l : stretch of wall that takes part, measured on each face from the end
        or from the outer vertex. Left out, the rule of the design code sets it

    Notes
    -----
    The coordinates of a node on a wall start at the middle of the end face,
    with the wall running towards -x, or at the outer vertex, with the walls
    running towards -x and -y. ``PunchingNode`` measures its openings from there.

    How much of the wall counts is a design rule, not a measure of the wall:
    EN 1992-1-1 checks have one, of Jiménez Montoya, and the others ask for ``l``.
    """

    kind: Literal["end", "corner"]
    b: Quantity
    l: Quantity | None = None  # noqa: E741

    def __post_init__(self) -> None:
        if self.kind not in ("end", "corner"):
            raise ValueError(f"kind must be 'end' or 'corner', got {self.kind!r}")
        for name, value in (("b", self.b), ("l", self.l)) if self.l is not None else (("b", self.b),):
            if not isinstance(value, Quantity) or not value.check("[length]"):
                raise TypeError(f"{name} must be a length Quantity.")
            if not value.to("mm").magnitude > 0:
                raise ValueError(f"{name} must be greater than zero.")

    def __repr__(self) -> str:
        b_cm = self.b.to("cm").magnitude
        stretch = "" if self.l is None else f", l={self.l.to('cm').magnitude:.1f} cm"
        return f"WallSupport({self.kind.capitalize()}, b={b_cm:.1f} cm{stretch})"
