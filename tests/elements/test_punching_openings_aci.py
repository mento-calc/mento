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
from mento.codes.ACI_318_19_punching import _section_check
from mento.codes.aci_318_19.punching_sections import special_sections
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
    node = make([hole(430, 0, 300, 700)], moments=moments)
    check, _ = solved(node)
    (readings,) = special_sections(node, "mm")
    ratios = [_section_check(node, node.forces[0], g.perimeter, g.lengths, geometry=g).DCR for (g,) in readings]
    assert len(ratios) == 2 and check.DCR == min(ratios)


# --- Openings on the column and across a free edge ---------------------------


def test_an_opening_may_touch_the_column() -> None:
    """Tangents to (150, ±100) take 2·250·100/150 of the side at x = 250."""
    check, section = solved(make([hole(250, 0, 200, 200)]))
    assert length(check) == pytest.approx(2400 - 500 * 100 / 150)
    assert section.active_openings == (1,) and section.openings_as_edge == ()
    with pytest.raises(ValueError, match="cannot overlap"):
        make([hole(249, 0, 200, 200)]).check()


def turn(point: tuple[float, float], quarters: int) -> tuple[float, float]:
    for _ in range(quarters):
        point = -point[1], point[0]
    return point


@pytest.mark.parametrize("mirrored", [False, True])
@pytest.mark.parametrize("quarters", range(4))
def test_each_leg_leaves_the_slab_by_its_shortest_way(quarters: int, mirrored: bool) -> None:
    """The edge is at x = 500 and the notch goes from (240, 0) to (520, 150).

    The upper leg turns at the corner and meets the shadow of the notch at y = 250·150/240, 193.75
    from it. The lower one would have 350 to go along the front, against 250 to the edge.
    """
    x, y = turn((380, -75 if mirrored else 75), quarters)
    b, h = (280, 150) if quarters % 2 == 0 else (150, 280)
    node = make([hole(x, y, b, h)], {("+x", "+y", "-x", "-y")[quarters]: 350})
    if quarters % 2:
        node.column = Column(shape="rectangular", b=500 * mm, h=300 * mm)
    check, section = solved(node)
    assert length(check) == pytest.approx(700 + 2 * 500 + 193.75 + 250)
    assert section.openings_as_edge == () and len(section.edges) == 1
    # Loaded inside: the box up to the front, the stretch beyond it under y = 150, less the notch.
    assert section.pressure_area is not None and section.pressure_centroid is not None
    area = 500 * 700 + 250 * 500 - 260 * 150
    assert section.pressure_area.to("mm**2").magnitude == pytest.approx(area)
    centre = (250 * 500 * 375 - 260 * 150 * 370) / area, (250 * 500 * -100 - 260 * 150 * 75) / area
    expected = turn((centre[0], -centre[1] if mirrored else centre[1]), quarters)
    assert [c.to("mm").magnitude for c in section.pressure_centroid] == pytest.approx(expected)


def test_a_centred_notch_leaves_both_legs_at_the_edge() -> None:
    check, section = solved(make([hole(410, 0, 340, 100)], {"+x": 350}))
    assert length(check) == pytest.approx(700 + 2 * 750)
    assert section.pressure_area is not None
    assert section.pressure_area.to("mm**2").magnitude == pytest.approx(750 * 700 - 260 * 100)


def test_both_legs_may_end_at_the_notch() -> None:
    """The edge is so far that following the front is shorter on both sides, 350 less 250·50/240."""
    check, section = solved(make([hole(600, 0, 720, 100)], {"+x": 780}))
    assert length(check) == pytest.approx(700 + 2 * 500 + 2 * (350 - 250 * 50 / 240))
    assert section.pressure_area is not None
    assert section.pressure_area.to("mm**2").magnitude == pytest.approx(500 * 700 - 10 * 100)


def test_the_length_does_not_jump_when_the_notch_leaves_the_front() -> None:
    touching, leaving = (solved(make([hole(x, 75, 280, 150)], {"+x": 350}))[0] for x in (389.99, 390.01))
    assert length(leaving) == pytest.approx(length(touching), abs=0.05)


def test_a_wide_notch_is_a_nearer_edge() -> None:
    check, section = solved(make([hole(380, 0, 280, 900)], {"+x": 350}))
    assert length(check) == pytest.approx(700 + 2 * 490)
    assert section.openings_as_edge == (1,) and section.edges == ("+x",)


def test_a_notch_by_a_corner() -> None:
    """With the slab also cut at y = 250, the only leg towards x follows the front from below."""
    lengths = []
    for y, side in ((-142, "+y"), (142, "-y")):
        node = make([hole(380, y, 280, 100)], {"+x": 350, side: 0}, corner_method="slab_axes_v11")
        (((section,), *_),) = special_sections(node, "mm")
        assert section.perimeter.edges_reached == ("+x", side)
        lengths.append(section.perimeter.length)
    # From y = -350 to the shadow of (240, -192), 150 along the front, and up the back to the edge.
    assert lengths == pytest.approx([500 + 600 + 350 - 250 * 192 / 240] * 2)


def test_notches_that_need_another_model() -> None:
    edges = {"+x": 350.0, "+y": 350.0}
    with pytest.raises(NotImplementedError, match="corner of two free edges"):
        make([hole(500, 600, 400, 400)], edges, corner_method="slab_axes_v11").check()
    with pytest.raises(NotImplementedError, match="Notches in two free edges"):
        make([hole(400, 0, 300, 60), hole(0, 500, 60, 300)], edges, corner_method="slab_axes_v11").check()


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
