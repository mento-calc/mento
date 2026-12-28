"""Closed, U and L round contours. Exact circular quadrants with straight tangent legs."""

from __future__ import annotations

from dataclasses import dataclass
from math import acos, atan2, hypot, isfinite, pi, sin, tau

from mento._geometry.lines import LineProperties, Segment, XY, line_properties

_SIGNS = ((1, 1), (-1, 1), (-1, -1), (1, -1))


@dataclass(frozen=True)
class Quadrants:
    """Quarter arcs centred at O. Index zero starts at +x, increasing counterclockwise."""

    radius: float
    indices: tuple[int, ...]

    def extrema(self, direction: XY) -> tuple[XY, ...]:
        """Interior stationary points of a linear field. Endpoints are already vertices."""
        size = hypot(*direction)
        if not size or 0 in direction:
            return ()
        x, y = (a / size * self.radius for a in direction)
        return tuple(
            (u, v)
            for u, v in ((x, y), (-x, -y))
            if _SIGNS.index((1 if u > 0 else -1, 1 if v > 0 else -1)) in self.indices
        )

    def absolute_moment(self, direction: XY, point: XY) -> float:
        """Integrate absolute projection by splitting arcs at the axis crossings."""
        size = hypot(*direction)
        if not isfinite(size) or not size or not all(isfinite(a) for a in point):
            raise ValueError("Expected a finite nonzero direction and finite point.")
        r = self.radius
        phi = atan2(direction[1], direction[0])
        offset = (direction[0] * point[0] + direction[1] * point[1]) / size
        crossings: list[float] = []
        if abs(offset) < r:
            delta = acos(offset / r)
            crossings = [(phi + delta) % tau, (phi - delta) % tau]

        def primitive(theta: float) -> float:
            return r * (r * sin(theta - phi) - offset * theta)

        total = 0.0
        for i in self.indices:
            a, b = i * pi / 2, (i + 1) * pi / 2
            cuts = [a, *sorted(t for t in crossings if a < t < b), b]
            total += sum(abs(primitive(v) - primitive(u)) for u, v in zip(cuts, cuts[1:]))
        return total


@dataclass(frozen=True)
class RoundContour:
    arcs: Quadrants
    legs: tuple[Segment, ...]
    points: tuple[XY, ...]
    lines: LineProperties
    area: float
    centroid: XY


def round_contour(radius: float, stops: dict[str, float]) -> RoundContour:
    """Replace each reached half-disk with a strip ending at the free edge.

    Stops are positive distances from O. Split along x and y so that
    the pressure area contains each corner overlap exactly once.
    """
    if (
        not isfinite(radius)
        or radius <= 0
        or any(k not in ("+x", "-x", "+y", "-y") or not isfinite(v) or v <= 0 for k, v in stops.items())
    ):
        raise ValueError("Expected a positive radius and finite positive edge distances.")
    if len({k[1] for k in stops}) != len(stops):
        raise ValueError("Opposite edges are not supported.")
    r = radius
    parts: list[int] = []
    legs: list[Segment] = []
    points: list[XY] = []
    length = mx = my = ix = iy = ixy = qxx = qyy = qxy = px = py = 0.0
    area = ax = ay = 0.0
    for i, (sx, sy) in enumerate(_SIGNS):
        ex = stops.get("+x" if sx > 0 else "-x")
        ey = stops.get("+y" if sy > 0 else "-y")
        if ex is None and ey is None:
            parts.append(i)
            points.extend(((sx * r, 0.0), (0.0, sy * r)))
            length += pi * r / 2
            mx += sx * r**2
            my += sy * r**2
            ix += pi * r**3 / 4
            iy += pi * r**3 / 4
            ixy += sx * sy * r**3 / 2
            qxx += pi * r / 4
            qyy += pi * r / 4
            qxy -= sx * sy * r / 2
            px += r
            py += r
            area += pi * r**2 / 4
            ax += sx * r**3 / 3
            ay += sy * r**3 / 3
        else:
            x, y = sx * (ex or r), sy * (ey or r)
            if ey is None:
                legs.append(((0.0, y), (x, y)))
            elif ex is None:
                legs.append(((x, 0.0), (x, y)))
            cell = abs(x * y)
            area += cell
            ax += cell * x / 2
            ay += cell * y / 2
    if legs:
        for a, b in legs:
            points.extend((a, b))
        t = line_properties(legs)
        length += t.length
        mx += t.length * t.x_g
        my += t.length * t.y_g
        ix += t.I_x + t.length * t.y_g**2
        iy += t.I_y + t.length * t.x_g**2
        ixy += t.I_xy + t.length * t.x_g * t.y_g
        qxx += t.Q_xx
        qyy += t.Q_yy
        qxy += t.Q_xy
        px += t.proj_x
        py += t.proj_y
    xg, yg = mx / length, my / length
    lines = LineProperties(length, xg, yg, ix - my * yg, iy - mx * xg, ixy - mx * yg, qxx, qyy, qxy, px, py)
    return RoundContour(
        Quadrants(r, tuple(parts)), tuple(legs), tuple(dict.fromkeys(points)), lines, area, (ax / area, ay / area)
    )
