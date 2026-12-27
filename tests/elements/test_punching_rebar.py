"""Where the punching reinforcement goes and the section past it, worked out by hand.

A 250 mm slab with 20 mm of cover and d = 200 mm. Lengths in mm unless the name
says so.
"""

from __future__ import annotations

from math import hypot, pi
from typing import Any, NamedTuple

import matplotlib.pyplot as plt
import pytest
from shapely.geometry import LineString

from mento import (
    Capital,
    Column,
    Concrete_ACI_318_19,
    Concrete_EN_1992_2004,
    PunchingForces,
    MPa,
    Opening,
    PunchingNode,
    PunchingSlab,
    SteelBar,
    StirrupGrid,
    StirrupStrips,
    StudRails,
    WallSupport,
    inch,
    kN,
    mm,
)
from mento.reports import punching as reports
from mento.units import Quantity


class Placed(NamedTuple):
    """A column with its free edges as the node takes them, from the faces."""

    column: Column | WallSupport
    edges: dict[str, Quantity]


def placed(
    shape: str,
    b: Quantity,
    h: Quantity | None = None,
    edge_distance_x: Quantity | None = None,
    edge_distance_y: Quantity | None = None,
) -> Placed:
    """The column and its edges at +x and +y, each one given from the axis of the column."""
    h = b if h is None else h
    edges: dict[str, Quantity] = {}
    for side, axis, size in (("+x", edge_distance_x, b), ("+y", edge_distance_y, h)):
        if axis is not None:
            gap = axis.to("mm").magnitude - size.to("mm").magnitude / 2
            edges[side] = (0.0 if abs(gap) < 1e-9 else gap) * mm
    return Placed(Column(shape=shape, b=b, h=h), edges)  # type: ignore[arg-type]


def node(
    support: Placed | WallSupport, reinforcement: Any = None, concrete: Any = None, **options: Any
) -> PunchingNode:
    slab = PunchingSlab(
        concrete=concrete or Concrete_ACI_318_19(name="C30", f_c=30 * MPa),
        steel_bar=SteelBar(name="ADN 420", f_y=420 * MPa),
        h=250 * mm,
        c_c=20 * mm,
    )
    slab.set_effective_depth(d_x=200 * mm, d_y=200 * mm)
    column, edges = support if isinstance(support, Placed) else (support, {})
    actions = PunchingForces(label="U", V_z=500 * kN)
    return PunchingNode(slab, column, actions, reinforcement=reinforcement, edges=edges, **options)


def column(**edges: float) -> Placed:
    """A 300 x 500 column."""
    return placed(
        shape="rectangular",
        b=300 * mm,
        h=500 * mm,
        **{name: value * mm for name, value in edges.items()},  # type: ignore[arg-type]
    )


def studs(**changes: Any) -> StudRails:
    """Three rails on the faces of 500, two on the faces of 300, four studs each."""
    values: dict[str, Any] = dict(d_b=10 * mm, s_0=80 * mm, s=100 * mm, n=4, rails_x=3, rails_y=2)
    return StudRails(**{**values, **changes})


def strips(**changes: Any) -> StirrupStrips:
    values: dict[str, Any] = dict(d_b=8 * mm, s_0=80 * mm, s=100 * mm, n=4, legs_x=4, legs_y=2)
    return StirrupStrips(**{**values, **changes})


def grid(**changes: Any) -> StirrupGrid:
    values: dict[str, Any] = dict(d_b=8 * mm, s_0=80 * mm, s=100 * mm, n=3)
    return StirrupGrid(**{**values, **changes})


#: The cut corner around a leg, 100 from it along x and along y.
CORNER = 100 * 2**0.5

LONG = dict(d_b_long=10 * mm, l_long=600 * mm)


# --- Studs on rails ----------------------------------------------------------


def test_rails_leave_the_four_faces() -> None:
    layout = node(column(), studs()).reinforcement_layout()
    assert [len(row) for row in layout.rows] == [10, 10, 10, 10]
    assert sorted(layout.rows[0]) == sorted(
        [(sign * 230.0, y) for sign in (1, -1) for y in (-250.0, 0.0, 250.0)]
        + [(x, sign * 330.0) for sign in (1, -1) for x in (-150.0, 150.0)]
    )
    assert len(layout.rails) == 10
    assert ((230.0, 0.0), (530.0, 0.0)) in layout.rails
    assert layout.links == () and layout.bars == ()
    assert layout.row_area(0) == pytest.approx(10 * pi * 25)


def test_one_rail_runs_on_the_axis() -> None:
    layout = node(column(), studs(rails_x=1, rails_y=1)).reinforcement_layout()
    assert sorted(layout.rows[0]) == [(-230, 0), (0, -330), (0, 330), (230, 0)]


def test_a_flush_edge_takes_one_strip_away() -> None:
    """Nothing past x = 150. Rails told to stand at x = 150 have no cover to the edge."""
    layout = node(column(edge_distance_x=150), studs(width_y=200 * mm)).reinforcement_layout()
    assert max(x for row in layout.rows for x, _ in row) == pytest.approx(100)
    assert [len(row) for row in layout.rows] == [7] * 4
    tight = node(column(edge_distance_x=150), studs(width_y=300 * mm)).reinforcement_layout()
    assert [len(row) for row in tight.rows] == [5] * 4


def test_the_default_width_leaves_the_cover_of_a_flush_edge() -> None:
    """From the side of the column at -150 to 150 less 20 of cover and half a Ø10."""
    layout = node(column(edge_distance_x=150), studs(rails_y=3)).reinforcement_layout()
    assert sorted({x for x, y in layout.rows[0] if y > 300}) == pytest.approx([-150, -12.5, 125])


def test_a_round_off_does_not_lose_the_strips_of_a_flush_edge() -> None:
    """12.2 in of column, 0.7 of cover and #0.3 legs: the last line lands exactly on its limit."""
    slab = PunchingSlab(
        concrete=Concrete_ACI_318_19(name="C30", f_c=30 * MPa),
        steel_bar=SteelBar(name="ADN 420", f_y=420 * MPa),
        h=10 * inch,
        c_c=0.7 * inch,
    )
    support = placed(shape="rectangular", b=12.2 * inch, h=20 * inch, edge_distance_x=6.1 * inch)
    rebar = StirrupStrips(d_b=0.3 * inch, s_0=3 * inch, s=4 * inch, n=3, legs_x=2, legs_y=2)
    case = PunchingNode(
        slab, support.column, PunchingForces(label="U", V_z=500 * kN), edges=support.edges, reinforcement=rebar
    )
    assert [len(row) for row in case.reinforcement_layout().rows] == [6, 6, 6]


def test_an_edge_further_away_cuts_the_rails_there() -> None:
    """A stud at x = 330 with 20 of cover and half a Ø10 needs the edge at 355."""
    for edge, legs in ((355, [4, 4, 3, 3]), (354, [4, 3, 3, 3])):
        layout = node(column(edge_distance_x=edge), studs(rails_x=1, rails_y=1)).reinforcement_layout()
        assert [len(row) for row in layout.rows] == legs


def test_a_rail_stops_at_an_opening_and_its_studs_are_hidden() -> None:
    """The opening starts at x = 400 with 20 mm of cover: only the studs at 230 and 330 fit."""
    opening = Opening(shape="rectangular", x=500 * mm, y=0 * mm, b=200 * mm, h=200 * mm)
    case = node(column(), studs(), openings=[opening])
    layout = case.reinforcement_layout()
    assert [len(row) for row in layout.rows] == [10, 10, 9, 9]
    assert (230.0, 0.0) in layout.rows[0] and (230.0, 0.0) not in layout.effective[0]
    assert [len(row) for row in layout.effective] == [9, 9, 9, 9]
    assert layout.row_area(0, effective=False) - layout.row_area(0) == pytest.approx(pi * 25)
    # Out of reach the opening hides nothing, but it is still a hole.
    near = case.reinforcement_layout(opening_reach=100 * mm)
    assert near.effective == near.rows
    assert [len(row) for row in near.rows] == [10, 10, 9, 9]


def test_nothing_goes_through_a_small_opening() -> None:
    """The legs would fit on both sides of it; what joins them does not."""
    between_studs = Opening(shape="circular", x=280 * mm, y=0 * mm, diameter=40 * mm)
    rails = node(column(), studs(), openings=[between_studs]).reinforcement_layout()
    assert [len(row) for row in rails.rows] == [10, 9, 9, 9]

    in_a_strip = Opening(shape="circular", x=330 * mm, y=60 * mm, diameter=30 * mm)
    hairpins = node(column(), strips(), openings=[in_a_strip]).reinforcement_layout()
    assert sorted(y for x, y in hairpins.rows[1] if x == 330) == []
    assert len([y for x, y in hairpins.rows[1] if x == -330]) == 4

    in_the_grid = Opening(shape="circular", x=330 * mm, y=-94.3 * mm, diameter=30 * mm)
    square = node(column(), grid(), openings=[in_the_grid])
    hole = square.openings[0].outline()
    assert not any(LineString(link).intersects(hole) for link in square.reinforcement_layout().links)


def test_a_hairpin_does_not_go_through_the_column() -> None:
    """A thin column with the lines 300 apart: the legs at y = ±130 are neighbours with the column in between."""
    blade = placed(shape="rectangular", b=1000 * mm, h=100 * mm)
    case = node(blade, grid(s=300 * mm))
    layout = case.reinforcement_layout()
    support = case._support_outline()
    assert (0.0, 130.0) in layout.rows[0] and (0.0, -130.0) in layout.rows[0]
    assert not any(LineString(link).intersects(support) for link in layout.links)


def test_the_shadow_wraps_around_the_negative_x_axis() -> None:
    opening = Opening(shape="rectangular", x=-500 * mm, y=0 * mm, b=200 * mm, h=200 * mm)
    layout = node(column(), studs(), openings=[opening]).reinforcement_layout()
    assert set(layout.rows[0]) - set(layout.effective[0]) == {(-230.0, 0.0)}


# --- Stirrups in strips ------------------------------------------------------


def test_hairpins_side_by_side_overlap() -> None:
    """Four legs at -210, -70, 70 and 210: the first with the third, the second with the fourth."""
    layout = node(column(), strips(width_x=420 * mm, width_y=220 * mm)).reinforcement_layout()
    assert [len(row) for row in layout.rows] == [12] * 4
    first = sorted((round(a[1], 6), round(b[1], 6)) for a, b in layout.links if a[0] == b[0] == 230)
    assert first == [(-210, 70), (-70, 210)]
    assert len(layout.links) == 4 * 6


def test_a_hairpin_goes_whole_or_not_at_all() -> None:
    """The opening reaches the leg at y = -210 only, and takes the one at y = 70 it is tied to with it."""
    opening = Opening(shape="rectangular", x=500 * mm, y=-210 * mm, b=200 * mm, h=60 * mm)
    layout = node(column(), strips(width_x=420 * mm, width_y=220 * mm), openings=[opening]).reinforcement_layout()
    last = [y for x, y in layout.rows[3] if x == 530]
    assert sorted(last) == pytest.approx([-70, 210])
    legs = {leg for row in layout.rows for leg in row}
    assert all(a in legs and b in legs for a, b in layout.links)


def test_strips_have_a_bar_in_every_corner() -> None:
    """Four lines along x and two along y, a top and a bottom bar in each, through the column."""
    layout = node(column(), strips(**LONG)).reinforcement_layout()
    top = [bar for bar in layout.bars if bar.layer == "top"]
    bottom = [bar for bar in layout.bars if bar.layer == "bottom"]
    assert len(top) == len(bottom) == 6
    along_x = next(bar for bar in top if bar.direction == "x")
    assert (along_x.start[0], along_x.end[0]) == pytest.approx((-750, 750))
    # The bottom ones stop at 80 + 3*100 + 100/2 = 430 from the face.
    assert next(bar for bar in bottom if bar.direction == "x").end[0] == pytest.approx(580)


def test_top_bars_count_only_where_they_go_through() -> None:
    layout = node(column(), strips(**LONG)).reinforcement_layout()
    one = pi * 25
    assert layout.top_bars_area("x", (-250, 250), (-400, 400)) == pytest.approx(4 * one)
    assert layout.top_bars_area("x", (-100, 100), (-400, 400)) == pytest.approx(2 * one)
    assert layout.top_bars_area("y", (-150, 150), (-850, 850)) == pytest.approx(2 * one)
    assert layout.top_bars_area("x", (-250, 250), (-800, 800)) == 0


def test_bars_end_with_cover_at_a_free_edge() -> None:
    layout = node(column(edge_distance_x=150), strips(width_y=200 * mm, **LONG)).reinforcement_layout()
    along_x = [bar for bar in layout.bars if bar.direction == "x" and bar.layer == "top"]
    assert {(bar.start[0], bar.end[0]) for bar in along_x} == {(-750.0, 130.0)}


def test_an_opening_cuts_the_bars_it_meets() -> None:
    opening = Opening(shape="rectangular", x=500 * mm, y=0 * mm, b=200 * mm, h=100 * mm)
    layout = node(column(), strips(legs_x=2, width_x=60 * mm, **LONG), openings=[opening]).reinforcement_layout()
    ends = {(bar.start[0], bar.end[0]) for bar in layout.bars if bar.direction == "x" and bar.layer == "top"}
    # 400 less 20 of cover and half a Ø10; the piece beyond the opening holds no leg.
    assert ends == {(-750.0, 375.0)}


# --- Stirrups in a grid ------------------------------------------------------


def test_the_grid_closes_around_the_column() -> None:
    """First lines at x = ±230 and y = ±330: 460 in five parts of 92 and 660 in seven of 94.3."""
    layout = node(column(), grid()).reinforcement_layout()
    xs = sorted({round(x, 6) for row in layout.rows for x, _ in row})
    ys = sorted({round(y, 6) for row in layout.rows for _, y in row})
    assert xs == pytest.approx([-430, -330, -230, -138, -46, 46, 138, 230, 330, 430])
    assert len(ys) == 8 + 4
    assert max(b - a for a, b in zip(xs, xs[1:])) <= 100
    assert max(b - a for a, b in zip(ys, ys[1:])) <= 100
    # The rings of 6 x 8, 8 x 10 and 10 x 12 lines, without what is inside each.
    assert [len(row) for row in layout.rows] == [6 * 8 - 4 * 6, 8 * 10 - 6 * 8, 10 * 12 - 8 * 10]


def test_no_leg_of_a_grid_is_closer_than_the_first_row() -> None:
    layout = node(column(), grid()).reinforcement_layout()
    for row, legs in enumerate(layout.rows):
        for x, y in legs:
            assert max(abs(x) - 150, abs(y) - 250) == pytest.approx(80 + 100 * row)


def test_grid_hairpins_join_neighbours_along_y() -> None:
    layout = node(column(), grid()).reinforcement_layout()
    held = {leg for link in layout.links for leg in link}
    assert held == {leg for row in layout.rows for leg in row}
    assert all(a[0] == b[0] and 0 < b[1] - a[1] <= 100 + 1e-6 for a, b in layout.links)


def test_an_odd_run_ends_on_an_overlapping_hairpin() -> None:
    """Three rows in front of the ±y faces: two hairpins for three legs, counted once each."""
    layout = node(column(), grid()).reinforcement_layout()
    front = [(a[1], b[1]) for a, b in layout.links if a[0] == pytest.approx(46) and a[1] > 0]
    assert front == [(330, 430), (430, 530)]
    assert len(set(layout.rows[1])) == len(layout.rows[1])


def test_grid_bars_run_along_x_through_every_line() -> None:
    layout = node(column(), grid(**LONG)).reinforcement_layout()
    assert {bar.direction for bar in layout.bars} == {"x"}
    assert len([bar for bar in layout.bars if bar.layer == "top"]) == 12


def test_a_circle_takes_the_grid_of_the_square_around_it() -> None:
    round_column = placed(shape="circular", b=400 * mm)
    square = placed(shape="rectangular", b=400 * mm, h=400 * mm)
    assert node(round_column, grid()).reinforcement_layout().rows == node(square, grid()).reinforcement_layout().rows


# --- The section past the reinforcement --------------------------------------


def test_the_outer_section_of_rails_is_an_octagon() -> None:
    """Tips at (530, ±250) and (±150, 630): sides of 500 and 300, 100 further out, and four diagonals."""
    section = node(column(), studs()).outer_section(lambda d: d / 2)
    expected = 2 * 500 + 2 * 300 + 4 * hypot(630 - 150, 730 - 250)
    assert section.properties.b_0 == pytest.approx(expected)
    assert section.widths == pytest.approx((2 * 630, 2 * 730))
    assert (section.around, section.offset, section.d) == ("reinforcement", 100, 200)
    assert section.free_edges == 0


def test_one_rail_per_face_gives_almost_a_diamond() -> None:
    """From (630, 0) to (100, 630), 100 to the side of the last stud at (0, 630), and to (0, 730)."""
    section = node(column(), studs(rails_x=1, rails_y=1)).outer_section(lambda d: d / 2)
    assert section.properties.b_0 == pytest.approx(4 * (hypot(530, 630) + CORNER))


def test_round_corners_add_one_circle() -> None:
    """Diagonals of √(380² + 380²) between the tips, and the whole contour 100 from them."""
    section = node(column(), studs()).outer_section(lambda d: d / 2, corner_style="round")
    expected = 2 * 500 + 2 * 300 + 4 * hypot(380, 380) + 2 * pi * 100
    assert section.properties.b_0 == pytest.approx(expected, rel=1e-4)
    straight = node(column(), studs()).outer_section(lambda d: d / 2)
    assert straight.properties.b_0 < section.properties.b_0


def test_the_outer_section_of_a_grid_is_a_rectangle_with_cut_corners() -> None:
    section = node(column(), grid()).outer_section(lambda d: d / 2)
    assert section.widths == pytest.approx((2 * 530, 2 * 630))
    assert section.properties.b_0 == pytest.approx(4 * (430 + 530 + CORNER))


def test_the_outer_section_can_stop_at_an_earlier_row() -> None:
    case = node(column(), grid())
    assert case.outer_section(lambda d: d / 2, rows=1).widths == pytest.approx((2 * 330, 2 * 430))
    for rows in (0, 4):
        with pytest.raises(ValueError, match="rows must be between 1 and 3"):
            case.outer_section(lambda d: d / 2, rows=rows)


def test_the_outer_section_runs_square_to_a_free_edge() -> None:
    """Legs down to x = -430 and out to y = ±530, so 580 along x on two sides and 1060 along y."""
    case = node(column(edge_distance_x=150), grid())
    section = case.outer_section(lambda d: d / 2)
    assert section.free_edges == 1
    assert section.properties.b_0 == pytest.approx(1060 + 2 * CORNER + 2 * (430 + 150))
    assert section.properties.x_g < case.critical_section(100 * mm).x_g


def test_the_outer_section_of_a_corner_reaches_both_edges() -> None:
    case = node(column(edge_distance_x=150, edge_distance_y=250), grid())
    section = case.outer_section(lambda d: d / 2)
    assert section.free_edges == 2
    assert section.properties.b_0 == pytest.approx((430 + 150) + CORNER + (530 + 250))


def test_a_section_that_fits_before_the_edge_may_still_open() -> None:
    """Edge at 600 and closed contour out to 530: opening it saves the side there and its corners."""
    case = node(column(edge_distance_x=600), grid())
    section = case.outer_section(lambda d: d / 2)
    assert section.free_edges == 1
    assert section.properties.b_0 == pytest.approx(1060 + 2 * CORNER + 2 * (430 + 600))
    far = node(column(edge_distance_x=1500), grid()).outer_section(lambda d: d / 2)
    assert far.free_edges == 0


def test_the_outer_section_loses_the_shadow_of_an_opening() -> None:
    """Tangents to the near corners (400, ±100) cut 2*530*100/400 = 265 at x = 530."""
    opening = Opening(shape="rectangular", x=500 * mm, y=0 * mm, b=200 * mm, h=200 * mm)
    case = node(column(), grid(), openings=[opening])
    section = case.outer_section(lambda d: d / 2)
    assert section.properties.b_0 == pytest.approx(4 * (430 + 530 + CORNER) - 265)
    assert section.widths == pytest.approx((1060, 1260))


# --- What is refused ---------------------------------------------------------


@pytest.mark.parametrize(
    ("make", "error"),
    [
        (lambda: studs(d_b=10), TypeError),
        (lambda: studs(s=0 * mm), ValueError),
        (lambda: studs(s=9 * mm), ValueError),
        (lambda: studs(s_0=float("nan") * mm), ValueError),
        (lambda: studs(n=0), ValueError),
        (lambda: studs(n=2.0), TypeError),
        (lambda: studs(rails_x=0), ValueError),
        (lambda: studs(width_x=-1 * mm), ValueError),
        (lambda: strips(legs_x=3), ValueError),
        (lambda: strips(legs_y=1), ValueError),
        (lambda: strips(d_b_long=10 * mm), ValueError),
        (lambda: strips(d_b_long=10 * mm, l_long=300 * mm), ValueError),
        (lambda: grid(n=1), ValueError),
    ],
)
def test_an_arrangement_that_is_not_one(make: Any, error: type[Exception]) -> None:
    with pytest.raises(error):
        make()


def test_strips_that_would_cross_are_refused() -> None:
    with pytest.raises(ValueError, match="width_x is too wide"):
        node(column(), studs(width_x=700 * mm)).reinforcement_layout()


def test_lines_that_would_overlap_are_refused() -> None:
    with pytest.raises(ValueError, match="width_x is too narrow"):
        node(column(), studs(width_x=19 * mm)).reinforcement_layout()
    assert node(column(), studs(width_x=20 * mm)).reinforcement_layout().rows
    speck = placed(shape="rectangular", b=20 * mm, h=20 * mm)
    with pytest.raises(ValueError, match="s is too small"):
        node(speck, grid(d_b=10 * mm, s_0=1 * mm, s=10 * mm)).reinforcement_layout()
    # One rail has no width, whatever is declared.
    node(column(), studs(rails_x=1, width_x=700 * mm)).reinforcement_layout()


def test_bars_may_end_exactly_at_the_last_row() -> None:
    assert strips(d_b_long=10 * mm, l_long=380 * mm).l_long == 380 * mm


def test_no_room_for_any_leg() -> None:
    """A hole on each side, 30 mm off the faces: no stud keeps its 20 mm of cover at 80."""
    holes = [
        Opening(shape="rectangular", x=x * mm, y=y * mm, b=1000 * mm, h=1000 * mm)
        for x, y in ((680, 0), (-680, 0), (0, 780), (0, -780))
    ]
    with pytest.raises(ValueError, match="No leg"):
        node(column(), studs(rails_x=1, rails_y=1), openings=holes).reinforcement_layout()


def test_a_node_without_reinforcement_has_no_layout() -> None:
    with pytest.raises(ValueError, match="no punching reinforcement"):
        node(column()).reinforcement_layout()


@pytest.mark.parametrize(
    "case",
    [
        lambda: node(WallSupport(kind="end", b=250 * mm, l=250 * mm), grid()),
        lambda: node(column(), grid(), capital=Capital(b=900 * mm, h=900 * mm, thickness=100 * mm)),
    ],
    ids=["wall", "capital"],
)
def test_walls_and_capitals_wait(case: Any) -> None:
    with pytest.raises(NotImplementedError, match="wall or a capital"):
        case()


def test_a_capital_added_later_is_refused_too() -> None:
    case = node(column(), grid())
    case.capital = Capital(b=900 * mm, h=900 * mm, thickness=100 * mm)
    with pytest.raises(NotImplementedError, match="wall or a capital"):
        case.reinforcement_layout()


def test_an_outer_section_knows_two_corner_styles() -> None:
    with pytest.raises(ValueError, match="corner_style"):
        node(column(), grid()).outer_section(lambda d: d / 2, corner_style="sharp")  # type: ignore[arg-type]


@pytest.mark.parametrize("concrete", [Concrete_ACI_318_19, Concrete_EN_1992_2004])
def test_a_check_does_not_ignore_the_reinforcement(concrete: Any) -> None:
    with pytest.raises(NotImplementedError, match="punching reinforcement"):
        node(column(), grid(), concrete=concrete(name="C30", f_c=30 * MPa)).check()


# --- What the node shows -----------------------------------------------------


@pytest.mark.parametrize(
    ("rebar", "words"),
    [
        (studs(), ["studs Ø10 on rails", "3 at each face along x", "4 rows every 10.0 cm", "first at 8.0 cm"]),
        (strips(**LONG), ["in strips, 4 legs per row along x", "Longitudinal bars Ø10", "60.0 cm past the column"]),
        (grid(), ["stirrups Ø8 in a square grid; 3 rows"]),
    ],
)
def test_data_describes_the_reinforcement(rebar: Any, words: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    shown: list[str] = []
    monkeypatch.setattr(reports, "_show", shown.append)
    node(column(), rebar).data
    text = " ".join(shown)
    assert all(word in text for word in words)


@pytest.mark.parametrize(("rebar", "label"), [(studs(), "Studs"), (strips(**LONG), "Stirrup legs")])
def test_the_plot_draws_the_legs(rebar: Any, label: str, monkeypatch: pytest.MonkeyPatch) -> None:
    labels: list[str] = []
    monkeypatch.setattr(plt, "show", lambda: labels.extend(plt.gca().get_legend_handles_labels()[1]))
    node(column(), rebar).plot()
    assert label in labels
    assert ("Longitudinal bars" in labels) is (label == "Stirrup legs")


def test_inches_place_the_same_legs() -> None:
    in_inches = studs(d_b=(10 / 25.4) * inch, s_0=(80 / 25.4) * inch, s=(100 / 25.4) * inch)
    metric = node(column(), studs()).reinforcement_layout()
    imperial = node(column(), in_inches).reinforcement_layout()
    for a, b in zip(metric.rows, imperial.rows):
        assert [xy for leg in a for xy in leg] == pytest.approx([xy for leg in b for xy in leg])
