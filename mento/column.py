from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional

from mento.units import Quantity, cm


@dataclass
class Column:
    """
    Column geometry for punching shear analysis.

    Parameters
    ----------
    shape : "rectangular" | "circular"
    position : "interior" | "edge" | "corner"
    b : column width in x-direction (or diameter for circular)
    h : column width in y-direction (ignored for circular)
    edge_distance_x : distance from column centroid to free slab edge in x
        Required for edge and corner columns.
    edge_distance_y : distance from column centroid to free slab edge in y
        Required for corner columns.
    """

    shape: Literal["rectangular", "circular"]
    position: Literal["interior", "edge", "corner"]
    b: Quantity = field(default=0 * cm)
    h: Quantity = field(default=0 * cm)
    edge_distance_x: Optional[Quantity] = field(default=None)
    edge_distance_y: Optional[Quantity] = field(default=None)

    def __post_init__(self) -> None:
        if self.shape not in ("rectangular", "circular"):
            raise ValueError(f"shape must be 'rectangular' or 'circular', got {self.shape!r}")
        if self.position not in ("interior", "edge", "corner"):
            raise ValueError(f"position must be 'interior', 'edge', or 'corner', got {self.position!r}")
        if self.position in ("edge", "corner") and self.edge_distance_x is None:
            raise ValueError(f"edge_distance_x is required for '{self.position}' columns")
        if self.position == "corner" and self.edge_distance_y is None:
            raise ValueError("edge_distance_y is required for corner columns")

    def __repr__(self) -> str:
        shape_str = self.shape.capitalize()
        pos_str = self.position.capitalize()
        b_cm = self.b.to("cm").magnitude
        if self.shape == "rectangular":
            h_cm = self.h.to("cm").magnitude
            dims = f"b={b_cm:.1f} cm, h={h_cm:.1f} cm"
        else:
            dims = f"d={b_cm:.1f} cm"
        return f"Column({shape_str}, {pos_str}, {dims})"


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
        or from the outer vertex

    Notes
    -----
    The coordinates of a node on a wall start at the middle of the end face,
    with the wall running towards -x, or at the outer vertex, with the walls
    running towards -x and -y. ``PunchingNode`` measures its openings from there.

    ``l`` has no default: how much of the wall counts is a design rule, not a
    measure of the wall, and mento does not carry one yet.
    """

    kind: Literal["end", "corner"]
    b: Quantity
    l: Quantity  # noqa: E741

    def __post_init__(self) -> None:
        if self.kind not in ("end", "corner"):
            raise ValueError(f"kind must be 'end' or 'corner', got {self.kind!r}")
        for name, value in (("b", self.b), ("l", self.l)):
            if not isinstance(value, Quantity) or not value.check("[length]"):
                raise TypeError(f"{name} must be a length Quantity.")
            if not value.to("mm").magnitude > 0:
                raise ValueError(f"{name} must be greater than zero.")

    def __repr__(self) -> str:
        b_cm = self.b.to("cm").magnitude
        l_cm = self.l.to("cm").magnitude
        return f"WallSupport({self.kind.capitalize()}, b={b_cm:.1f} cm, l={l_cm:.1f} cm)"
