"""Integrals along a polyline in plan.

A critical section is a polyline in plan; this module integrates along it:
length, centroid, second moments, the tangent tensor and ``∫|e| dl``. It knows
nothing of design codes and takes no depth. Each code turns these integrals
into its own quantities: b_o and J_c in ACI 318, u_1 and W_1 in EN 1992-1-1.

Conventions
-----------
- Lengths in one consistent unit, mm or in; the caller picks.
- Origin at the column centroid; ``x`` and ``y`` are the slab's in-plane axes.
- ``I_x`` is the second moment about the centroidal axis parallel to ``x``, so
  it weighs distances along ``y``; ``I_y`` likewise about ``y``.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import hypot, isfinite
from typing import Sequence, Tuple

XY = Tuple[float, float]
Segment = Tuple[XY, XY]


@dataclass(frozen=True)
class LineProperties:
    """Integrals along a polyline of straight segments, per unit width.

    Attributes:
        length: ``∫dl``.
        x_g: Centroid of the line, ``∫x dl / ∫dl``.
        y_g: Centroid of the line, ``∫y dl / ∫dl``.
        I_x: ``∫(y - y_g)² dl``, about the centroidal axis parallel to x.
        I_y: ``∫(x - x_g)² dl``, about the centroidal axis parallel to y.
        I_xy: ``∫(x - x_g)(y - y_g) dl``.
        Q_xx: ``∫t_x² dl = Σ Δx²/ℓ``, with ``t`` the unit tangent.
        Q_yy: ``∫t_y² dl = Σ Δy²/ℓ``.
        Q_xy: ``∫t_x·t_y dl = Σ Δx·Δy/ℓ``. ``Q`` is a tensor: its trace is the
            length, and it turns with the axes like ``I`` does.
        proj_x: ``∫|dx|``, the length the line runs along x. Not a tensor: it
            holds only in the axes it was computed in.
        proj_y: ``∫|dy|``, the length the line runs along y.
    """

    length: float
    x_g: float
    y_g: float
    I_x: float
    I_y: float
    I_xy: float
    Q_xx: float
    Q_yy: float
    Q_xy: float
    proj_x: float
    proj_y: float


def _check_segments(segments: Sequence[Segment]) -> None:
    if not segments:
        raise ValueError("A line needs at least one segment.")
    for (x_1, y_1), (x_2, y_2) in segments:
        if not all(isfinite(value) for value in (x_1, y_1, x_2, y_2)):
            raise ValueError("Segment coordinates must be finite.")


def _unit(direction: XY) -> XY:
    norm = hypot(direction[0], direction[1])
    if not (isfinite(norm) and norm > 0):
        raise ValueError("The direction must be a finite, non-zero vector.")
    return direction[0] / norm, direction[1] / norm


def line_properties(segments: Sequence[Segment]) -> LineProperties:
    """Integrate along straight segments, exactly.

    On a straight segment every integrand here is a polynomial of degree two
    at most, so each integral has a closed form and no quadrature is needed.
    The second moments are taken about the centroid directly, not through
    the parallel-axis theorem, which would subtract two large numbers when
    the section sits far from the origin.

    Args:
        segments: Straight segments ``((x_1, y_1), (x_2, y_2))``, in any order
            and orientation. Segments of zero length contribute nothing.

    Raises:
        ValueError: With no segments, a coordinate that is not finite, or a
            total length of zero.
    """
    _check_segments(segments)

    length = s_x = s_y = 0.0
    for (x_1, y_1), (x_2, y_2) in segments:
        ell = hypot(x_2 - x_1, y_2 - y_1)
        length += ell
        s_y += ell * (x_1 + x_2) / 2
        s_x += ell * (y_1 + y_2) / 2
    if not length > 0:
        raise ValueError("A line must have a positive length.")
    x_g, y_g = s_y / length, s_x / length

    i_x = i_y = i_xy = q_xx = q_yy = q_xy = proj_x = proj_y = 0.0
    for (x_1, y_1), (x_2, y_2) in segments:
        dx, dy = x_2 - x_1, y_2 - y_1
        ell = hypot(dx, dy)
        if ell == 0.0:
            continue
        u_1, u_2 = x_1 - x_g, x_2 - x_g
        v_1, v_2 = y_1 - y_g, y_2 - y_g
        i_x += ell * (v_1 * v_1 + v_1 * v_2 + v_2 * v_2) / 3
        i_y += ell * (u_1 * u_1 + u_1 * u_2 + u_2 * u_2) / 3
        i_xy += ell * (2 * u_1 * v_1 + u_1 * v_2 + u_2 * v_1 + 2 * u_2 * v_2) / 6
        q_xx += dx * dx / ell
        q_yy += dy * dy / ell
        q_xy += dx * dy / ell
        proj_x += abs(dx)
        proj_y += abs(dy)

    return LineProperties(length, x_g, y_g, i_x, i_y, i_xy, q_xx, q_yy, q_xy, proj_x, proj_y)


def absolute_moment(segments: Sequence[Segment], direction: XY, point: XY) -> float:
    """``∫|e| dl``, with ``e`` the distance measured along ``direction`` from ``point``.

    This is EN 1992-1-1's ``W`` (Eq. 6.40) when ``direction`` is the direction
    of the eccentricity and ``point`` lies on the axis the moment acts about.
    ``e`` is linear along a straight segment, so the integral is exact: a
    segment that crosses the axis is split where ``e`` changes sign.

    Args:
        segments: Straight segments, as for :func:`line_properties`.
        direction: Any non-zero vector; it is normalised here.
        point: A point on the axis about which the moment acts.

    Raises:
        ValueError: For an invalid axis, non-finite coordinates or no positive length.
    """
    _check_segments(segments)
    if not all(isfinite(value) for value in point):
        raise ValueError("The point on the axis must be finite.")
    if not any(a != b for a, b in segments):
        raise ValueError("A line must have a positive length.")
    n_x, n_y = _unit(direction)
    total = 0.0
    for (x_1, y_1), (x_2, y_2) in segments:
        ell = hypot(x_2 - x_1, y_2 - y_1)
        e_1 = n_x * (x_1 - point[0]) + n_y * (y_1 - point[1])
        e_2 = n_x * (x_2 - point[0]) + n_y * (y_2 - point[1])
        if e_1 * e_2 >= 0:
            total += ell * (abs(e_1) + abs(e_2)) / 2
        else:
            total += ell * (e_1 * e_1 + e_2 * e_2) / (2 * (abs(e_1) + abs(e_2)))
    return total


def extents(segments: Sequence[Segment], direction: XY) -> Tuple[float, float]:
    """The lowest and the highest value of ``n·p`` over the line, ``n`` the unit ``direction``.

    ``n·p`` is linear along a straight segment, so its extremes are at the end
    points. Along ``(1, 0)`` this is the span of the line in x: a dimension
    of a critical section. Half the projection ``Σ|Δx|`` gives that span only
    where the line crosses every x value twice, as a closed ring does. A U
    open towards ``+x`` does cross twice along x, with its two legs, and there
    half the projection is right; across the legs it crosses once, on its back
    face, so ``Σ|Δy|`` is the y span itself and half of it is half the answer.

    Args:
        segments: Straight segments, as for :func:`line_properties`.
        direction: Any non-zero vector; it is normalised here.
    """
    _check_segments(segments)
    n_x, n_y = _unit(direction)
    values = [n_x * x + n_y * y for segment in segments for x, y in segment]
    return min(values), max(values)


def width(segments: Sequence[Segment], direction: XY) -> float:
    """The span of the line along ``direction``: the highest ``n·p`` less the lowest."""
    low, high = extents(segments, direction)
    return high - low


def vertices(segments: Sequence[Segment]) -> Tuple[XY, ...]:
    """The distinct end points of the segments, in the order they first appear.

    A linear field along the line, such as a shear stress, reaches its extremes
    at these points. Two points count as one only when their coordinates are
    equal: a construction that joins its segments end to end reuses the same
    point, so no tolerance is needed.
    """
    _check_segments(segments)
    return tuple(dict.fromkeys(point for segment in segments for point in segment))
