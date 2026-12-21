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
    shape : "rectangular" | "circular"
    b : column width in x-direction (or diameter for circular)
    h : column width in y-direction (ignored for circular)
    """

    shape: Literal["rectangular", "circular"]
    b: Quantity = field(default=0 * cm)
    h: Quantity = field(default=0 * cm)

    def __post_init__(self) -> None:
        if self.shape not in ("rectangular", "circular"):
            raise ValueError(f"shape must be 'rectangular' or 'circular', got {self.shape!r}")
        for name in ("b", "h"):
            value = getattr(self, name)
            if not isinstance(value, Quantity) or not value.check("[length]"):
                raise TypeError(
                    f"Column {name} must be a length Quantity, got {value!r}. A Column takes shape, b and h "
                    "only: the free edges are declared on the node, PunchingNode(..., edges={...})."
                )
            if name == "b" or self.shape == "rectangular":
                length = value.to("mm").magnitude
                if not math.isfinite(length) or length <= 0:
                    raise ValueError(f"Column {name} must be finite and positive, got {value!r}.")

    def __repr__(self) -> str:
        shape_str = self.shape.capitalize()
        b_cm = self.b.to("cm").magnitude
        if self.shape == "rectangular":
            h_cm = self.h.to("cm").magnitude
            dims = f"b={b_cm:.1f} cm, h={h_cm:.1f} cm"
        else:
            dims = f"d={b_cm:.1f} cm"
        return f"Column({shape_str}, {dims})"
