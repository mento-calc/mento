"""Openings next to a column under ACI 318-19 and CIRSOC 201-25, against lengths worked out by hand.

The column is 300 × 500 and d = 200, so the ring at d/2 is 500 × 700 and measures 2400.
"""

from __future__ import annotations

from typing import Any

import pytest

from mento import (
    Column,
    Concrete_CIRSOC_201_25,
    MPa,
    Opening,
    PunchingForces,
    PunchingNode,
    PunchingSlab,
    SteelBar,
    kN,
    kNm,
    mm,
)
from mento.i18n import translate
from mento.punching_results import PunchingCheck, PunchingSection
from mento.reports.punching import _BEYOND, _closing, section_table


def hole(x: float, y: float, b: float, h: float) -> Opening:
    return Opening("rectangular", x=x * mm, y=y * mm, b=b * mm, h=h * mm)


def make(
    openings: list[Opening],
    edges: dict[str, float] | None = None,
    moments: tuple[float, float] = (0, 0),
    **options: Any,
) -> PunchingNode:
    slab = PunchingSlab(
        concrete=Concrete_CIRSOC_201_25(name="H-30", f_c=30 * MPa),
        steel_bar=SteelBar(name="ADN 420", f_y=420 * MPa),
        h=250 * mm,
        c_c=25 * mm,
    )
    slab.set_effective_depth(d_x=200 * mm, d_y=200 * mm)
    return PunchingNode(
        slab,
        Column(shape="rectangular", b=300 * mm, h=500 * mm),
        PunchingForces(label="U", V_z=300 * kN, M_x=moments[0] * kNm, M_y=moments[1] * kNm),
        openings=openings,
        edges={side: gap * mm for side, gap in (edges or {}).items()},
        **options,
    )


def solved(node: PunchingNode) -> tuple[PunchingCheck, PunchingSection]:
    node.check()
    check = node.punching_checks[0]
    assert check.section is not None
    return check, check.section


def length(check: PunchingCheck) -> float:
    return float(check.b_0.to("mm").magnitude)


def test_a_narrow_opening_keeps_its_tangents() -> None:
    """Tangents to (450, ±100) take 2·250·100/450 of the side at x = 250."""
    check, section = solved(make([hole(550, 0, 200, 200)]))
    assert length(check) == pytest.approx(2400 - 500 * 100 / 450)
    assert section.active_openings == (1,) and section.openings_as_edge == ()
    assert section.alpha_s == 40


def test_a_wide_opening_on_the_section_is_a_free_edge() -> None:
    """60 past the face: the back, 700, and two legs of 100 + 300 + 60."""
    check, section = solved(make([hole(360, 0, 300, 3000)]))
    assert length(check) == pytest.approx(700 + 2 * 460)
    assert section.openings_as_edge == (1,) and section.openings_beyond == ()
    assert section.alpha_s == 30 and section.edges == ()
    edge, _ = solved(make([], {"+x": 60}))
    assert check.DCR == pytest.approx(edge.DCR, rel=1e-12)


@pytest.mark.parametrize("gap", [101, 400, 999])
def test_a_wide_opening_farther_away_takes_the_side_facing_it(gap: float) -> None:
    check, section = solved(make([hole(150 + gap + 150, 0, 300, 8000)]))
    assert length(check) == pytest.approx(700 + 2 * 500)
    assert section.openings_as_edge == section.openings_beyond == (1,)


def test_nothing_jumps_when_the_opening_leaves_the_section() -> None:
    touching, _ = solved(make([hole(150 + 100 + 150, 0, 300, 3000)]))
    leaving, _ = solved(make([hole(150 + 100.001 + 150, 0, 300, 3000)]))
    assert leaving.DCR == pytest.approx(touching.DCR, rel=1e-5)


def test_beyond_4h_an_opening_does_not_count() -> None:
    check, section = solved(make([hole(150 + 1000 + 150, 0, 300, 8000)]))
    assert length(check) == pytest.approx(2400) and section.active_openings == ()


def test_a_patio_that_starts_at_the_axis_takes_a_quarter() -> None:
    """Endless towards +x and +y from (210, 0): the rays run along both axes."""
    check, section = solved(make([hole(210 + 5e5, 5e5, 1e6, 1e6)]))
    assert section.openings_as_edge == ()
    assert length(check) == pytest.approx(2400 - 350 - 250, abs=0.2)


def test_two_openings_behind_one_line() -> None:
    """Between them the tangents would leave a stub of the front."""
    check, section = solved(make([hole(360, -700, 300, 1300), hole(420, 700, 300, 1300)]))
    assert section.openings_as_edge == (1, 2) and section.openings_beyond == ()
    assert length(check) == pytest.approx(700 + 2 * 460)


def test_wide_openings_on_two_sides_leave_an_angle() -> None:
    check, section = solved(make([hole(360, 0, 300, 3000), hole(0, 460, 3000, 300)]))
    assert length(check) == pytest.approx(460 + 660)
    assert section.openings_as_edge == (1, 2) and section.alpha_s == 20 and section.edges == ()


def test_a_wide_opening_and_a_narrow_one() -> None:
    """The first is an edge at x = 210. The second keeps its tangents, 2·250·50/400 of the back."""
    check, section = solved(make([hole(360, 0, 300, 3000), hole(-500, 0, 200, 100)]))
    assert section.active_openings == (1, 2) and section.openings_as_edge == (1,)
    assert length(check) == pytest.approx(700 + 2 * 460 - 500 * 50 / 400)


def test_two_opposite_sides_are_never_given_up() -> None:
    """Without both of them there is no punching section left, only a strip."""
    _, section = solved(make([hole(360, 0, 300, 1200), hole(-360, 0, 300, 1200)]))
    assert len(section.openings_as_edge) <= 1


def test_an_opening_before_a_free_edge_makes_a_corner_of_it() -> None:
    """With the slab edge behind the opening, the section is the one of a corner column."""
    edges = {"+x": 700.0, "+y": 0.0}
    node = make([hole(360, -760, 300, 2000)], edges, corner_method="principal_axes_421_20")
    check, section = solved(node)
    near, _ = solved(make([], {"+x": 60, "+y": 0}, corner_method="principal_axes_421_20"))
    assert section.edges == ("+x", "+y") and section.method == "principal_axes_421_20"
    assert length(check) == pytest.approx(length(near))
    assert check.DCR == pytest.approx(near.DCR, rel=1e-9)


@pytest.mark.parametrize("moments", [(60, 0), (0, 60), (0, -60), (40, 40)])
def test_the_less_unfavourable_reading_is_chosen_by_its_ratio(moments: tuple[float, float]) -> None:
    from mento.codes.ACI_318_19_punching import _section_check
    from mento.codes.aci_318_19.punching_sections import special_sections

    node = make([hole(430, 0, 300, 700)], moments=moments)
    check, _ = solved(node)
    (readings,) = special_sections(node, "mm")
    ratios = [_section_check(node, node.forces[0], g.perimeter, g.lengths, geometry=g).DCR for (g,) in readings]
    assert len(ratios) == 2 and check.DCR == min(ratios)


def test_the_results_name_the_opening() -> None:
    near, far = make([hole(360, 0, 300, 3000)]), make([hole(700, 0, 300, 3000)])
    rows = []
    for node in (near, far):
        check, _ = solved(node)
        table = section_table(node, check.governing_section)
        rows.append(dict(zip(table["Critical section"], table["Value"], strict=True)))
    assert rows[0]["Openings taken as a free edge"] == "1"
    assert rows[1]["Openings that take the side facing them"] == "1"
    assert _BEYOND not in [text for text, _ in _closing(near)]
    assert _BEYOND in [text for text, _ in _closing(far)]
    assert "interpretación" in translate(_BEYOND, "es")
