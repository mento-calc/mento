"""Straight-line shadows and actual void footprints. All coordinates in one length unit."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from math import asin, atan2, cos, hypot, isfinite, pi, sin, sqrt
from typing import Sequence

from mento._geometry.lines import XY, Segment


@dataclass(frozen=True)
class Void:
    """An axis-aligned box with half-widths a,b or a disc of radius a=b."""

    x: float
    y: float
    a: float
    b: float
    circle: bool = False

    def __post_init__(self) -> None:
        if (
            not all(map(isfinite, (self.x, self.y, self.a, self.b)))
            or min(self.a, self.b) <= 0
            or (self.circle and self.a != self.b)
        ):
            raise ValueError("Opening needs finite coordinates and positive dimensions, with equal radii for a disc.")

    def gap(self, width: float, height: float) -> float:
        """Shortest clearance to a rectangle centred at the origin. Zero includes contact."""
        dx, dy = abs(self.x) - width / 2, abs(self.y) - height / 2
        if self.circle:
            return max(0.0, hypot(max(dx, 0.0), max(dy, 0.0)) - self.a)
        return hypot(max(dx - self.a, 0.0), max(dy - self.b, 0.0))

    def tangents(self) -> tuple[XY, XY]:
        """Counterclockwise sector of rays from O. Unwrap relative to the centre, including at -x."""
        if self.gap(0, 0) <= 0:
            raise ValueError("Opening touches the origin.")
        t = atan2(self.y, self.x)
        if self.circle:
            angle = asin(min(1.0, self.a / hypot(self.x, self.y)))
            start, end = t - angle, t + angle
        else:
            offsets = [
                (atan2(self.y + j * self.b, self.x + i * self.a) - t + pi) % (2 * pi) - pi
                for i in (-1, 1)
                for j in (-1, 1)
            ]
            start, end = t + min(offsets), t + max(offsets)
        return ((cos(start), sin(start)), (cos(end), sin(end)))


def _intersection(a: XY, b: XY, rays: tuple[XY, XY]) -> tuple[float, float]:
    """Clip a+t(b-a) against two directed half planes, not the opposite rays."""
    lo, hi = 0.0, 1.0
    for (x, y), sign in zip(rays, (1, -1), strict=True):
        u = sign * (x * a[1] - y * a[0])
        v = sign * (x * b[1] - y * b[0])
        if u < 0 and v < 0:
            return 1.0, 0.0
        if u < 0:
            lo = max(lo, u / (u - v))
        elif v < 0:
            hi = min(hi, u / (u - v))
    return lo, hi


def subtract_shadows(segments: Sequence[Segment], holes: Sequence[Void]) -> tuple[Segment, ...]:
    """Subtract the union of angular shadows. Return surviving pieces in traversal order."""
    cones = [hole.tangents() for hole in holes]
    kept: list[Segment] = []
    for a, b in segments:
        intervals = sorted(_intersection(a, b, c) for c in cones)
        cursor = 0.0

        def at(t: float, p: XY = a, q: XY = b) -> XY:
            if t == 0 or t == 1:
                return p if t == 0 else q
            return (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))

        for lo, hi in intervals:
            if hi <= lo or hi <= cursor:
                continue
            if lo > cursor + 1e-13:
                kept.append((at(cursor), at(lo)))
            cursor = max(cursor, hi)
        if cursor < 1.0 - 1e-13:
            kept.append((at(cursor), b))
    if not kept:
        raise ValueError("Openings remove the entire resisting perimeter.")
    return tuple(kept)


@dataclass(frozen=True)
class _Bound:
    """Graph y = c + sign*sqrt(r²-(x-u)²), or constant c."""

    c: float
    u: float = 0.0
    r: float = 0.0
    sign: int = 0

    def value(self, x: float) -> float:
        return self.c + self.sign * sqrt(max(0.0, self.r**2 - (x - self.u) ** 2))

    def primitive(self, x: float) -> tuple[float, float, float]:
        """Primitives of y, x*y and y²/2 for a vertical slice."""
        z = x - self.u
        root = sqrt(max(0.0, self.r**2 - z * z))
        area = self.sign * (z * root + self.r**2 * asin(min(1.0, max(-1.0, z / self.r)))) / 2 if self.r else 0.0
        return (
            self.c * x + area,
            self.c * x * x / 2 + self.u * area - self.sign * root**3 / 3,
            self.c**2 * x / 2 + self.c * area + (self.r**2 * z - z**3 / 3) / 2 if self.r else self.c**2 * x / 2,
        )


def _breaks(holes: Sequence[Void], bottom: float, top: float) -> set[float]:
    """Split wherever the vertical order of endpoints can change."""
    cuts = {v.x + i * v.a for v in holes for i in (-1, 1)}
    levels = {bottom, top} | {v.y + i * v.b for v in holes if not v.circle for i in (-1, 1)}
    circles = [v for v in holes if v.circle]
    for v in circles:
        for y in levels:
            if abs(y - v.y) < v.a:
                dx = sqrt(max(0.0, v.a**2 - (y - v.y) ** 2))
                cuts.update((v.x - dx, v.x + dx))
    for p, q in combinations(circles, 2):
        dx, dy = q.x - p.x, q.y - p.y
        dist = hypot(dx, dy)
        if abs(p.a - q.a) < dist < p.a + q.a:
            t = (p.a**2 - q.a**2 + dist**2) / (2 * dist)
            centre = p.x + t * dx / dist
            half = dy / dist * sqrt(max(0.0, p.a**2 - t**2))
            cuts.update((centre - half, centre + half))
    return cuts


def void_integrals(holes: Sequence[Void], bounds: tuple[float, float, float, float]) -> tuple[float, float, float]:
    """Area, ∫x dA, ∫y dA of the union of holes inside a rectangle, including partial discs."""
    left, right, bottom, top = bounds
    relevant = [p for p in holes if p.x + p.a > left and p.x - p.a < right and p.y + p.b > bottom and p.y - p.b < top]
    cuts = sorted({left, right} | {x for x in _breaks(relevant, bottom, top) if left < x < right})
    sums = [0.0, 0.0, 0.0]
    for a, b in zip(cuts, cuts[1:]):
        mid = (a + b) / 2
        spans = []
        for p in relevant:
            if abs(mid - p.x) >= p.a:
                continue
            low, high = (_Bound(p.y, p.x, p.a, i) if p.circle else _Bound(p.y + i * p.b) for i in (-1, 1))
            if low.value(mid) < bottom:
                low = _Bound(bottom)
            if high.value(mid) > top:
                high = _Bound(top)
            if high.value(mid) > low.value(mid):
                spans.append((low, high))
        merged: list[tuple[_Bound, _Bound]] = []
        for low, high in sorted(spans, key=lambda pair: pair[0].value(mid)):
            if not merged or low.value(mid) > merged[-1][1].value(mid):
                merged.append((low, high))
            elif high.value(mid) > merged[-1][1].value(mid):
                merged[-1] = (merged[-1][0], high)
        for low, high in merged:
            for edge, sign in ((low, -1), (high, 1)):
                start, end = edge.primitive(a), edge.primitive(b)
                for j in range(3):
                    sums[j] += sign * (end[j] - start[j])
    return sums[0], sums[1], sums[2]
