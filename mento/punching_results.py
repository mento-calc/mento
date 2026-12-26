"""Public, read-only result of a punching shear check.

The counterpart of :mod:`mento.design_results` for a slab-column connection.
A check returns one of these per load combination and an envelope across them,
rather than a DataFrame: the tables are presentation and are built in
:mod:`mento.reports.punching` from these values (ADR-0001, ADR-0004)::

    governing = node.check()

    governing.DCR
    governing.v_u        # design shear stress on the critical perimeter
    governing.v_c        # the resistance it is compared against
    governing.b_0        # length of that perimeter

Every quantity is a pint ``Quantity`` in the unit system of the slab's concrete.

The two codes name these quantities differently and mento keeps its own names
here, once, rather than a union of both spellings:

===========  =============================  ==============================
This module  ACI 318-19 / CIRSOC 201-25     EN 1992-1-1:2004
===========  =============================  ==============================
``b_0``      ``b_o``, at ``d/2`` (§22.6.4)  ``u_1``, at ``2d`` (§6.4.2)
``d``        ``d`` (§22.6.4.1)              ``d_eff`` (eq. 6.32)
``v_u``      ``v_u`` (§8.4.4.2.3)           ``v_Ed`` (eq. 6.38)
``v_c``      ``φv_c`` (§22.6.5)             ``v_Rd,c`` (eq. 6.47)
===========  =============================  ==============================

Those are of the critical section that governs. ``sections`` holds every section
the check looked at -- two where there is a capital -- with where it runs, what
the combination puts on it and the stress at each vertex::

    section = governing.section
    section.around, section.b_0, section.free_edges
    section.M_x, section.M_y          # at its centroid
    section.critical_point.x          # where v_u is
    section.contour                   # polylines of (x, y, v)
    section.factor("beta").value      # what the code read on the way
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal, Optional, Sequence, Tuple, Union

from mento.units import Quantity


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
    J_x: Quantity
    J_y: Quantity
    J_xy: Quantity
    V: Quantity
    M_x: Quantity
    M_y: Quantity
    v_u: Quantity
    v_c: Quantity
    DCR: float
    contour: Tuple[Tuple[PunchingPoint, ...], ...]
    factors: Tuple[PunchingFactor, ...] = ()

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


@dataclass(frozen=True)
class PunchingCheck:
    """The punching result of one load combination.

    ``v_c`` is the resistance the ``DCR`` was formed from, so ``v_u / DCR``
    gives it back — the same contract the beam results keep (see
    :class:`mento.design_results.ShearCheck`). It, ``b_0``, ``d`` and ``v_u``
    are the ones of :attr:`section`, the critical section that governs.
    """

    label: Optional[str]
    b_0: Quantity
    d: Quantity
    v_u: Quantity
    v_c: Quantity
    DCR: float
    sections: Tuple[PunchingSectionCheck, ...] = ()

    @classmethod
    def from_sections(cls, label: Optional[str], sections: Sequence[PunchingSectionCheck]) -> "PunchingCheck":
        """The result of a combination from its critical sections: the worst one governs."""
        worst = _worst_section(sections)
        return cls(
            label=label,
            b_0=worst.b_0,
            d=worst.d,
            v_u=worst.v_u,
            v_c=worst.v_c,
            DCR=worst.DCR,
            sections=tuple(sections),
        )

    @property
    def section(self) -> PunchingSectionCheck:
        """The critical section that governs this combination."""
        return _worst_section(self.sections)


def _worst_section(sections: Sequence[PunchingSectionCheck]) -> PunchingSectionCheck:
    if not sections:
        raise ValueError("A punching check needs at least one critical section.")
    return max(sections, key=lambda section: section.DCR)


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
    return replace(governing, label="envelope")
