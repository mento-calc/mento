"""The critical section of a punching node, support by support.

Every expected value is worked out by hand from the drawing: lengths of straight
legs and arcs, and the centroid as the length-weighted mean of their midpoints.
Lengths in mm unless the name says otherwise.
"""

from __future__ import annotations

from math import pi, sqrt
from typing import NamedTuple

import matplotlib.pyplot as plt
import pytest

from mento import (
    Column,
    Concrete_ACI_318_19,
    MPa,
    PunchingForces,
    PunchingNode,
    PunchingSlab,
    SteelBar,
    cm,
    inch,
    kN,
    mm,
)
from mento import Capital, Opening, WallSupport, psi
from mento.punching_geometry import PunchingSectionProperties
from mento.units import Quantity, deg, ft, m

#: Thirty-two segments per quarter circle span 2x = pi/64 each: the length of an
#: arc falls x**2/6 = 1e-4 short, and the J of a ring that plus (2/3)*x**2 = 4e-4.
ARC = 2e-4
RING_J = 6e-4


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


def make_node(
    support: Placed | WallSupport,
    openings: list[Opening] | None = None,
    capital: Capital | None = None,
) -> PunchingNode:
    """A 250 mm slab with d = 200 mm in both directions."""
    slab = PunchingSlab(
        concrete=Concrete_ACI_318_19(name="C30", f_c=30 * MPa),
        steel_bar=SteelBar(name="ADN 420", f_y=420 * MPa),
        h=250 * mm,
        c_c=20 * mm,
    )
    slab.set_effective_depth(d_x=200 * mm, d_y=200 * mm)
    column, edges = support if isinstance(support, Placed) else (support, {})
    actions = PunchingForces(label="1.2D+1.6L", V_z=500 * kN)
    return PunchingNode(slab, column, actions, openings=openings, capital=capital, edges=edges)


def column(**edges: float) -> Placed:
    """A 300 x 500 column with its free edges, in mm from the axis."""
    return placed(
        shape="rectangular",
        b=300 * mm,
        h=500 * mm,
        **{name: value * mm for name, value in edges.items()},  # type: ignore[arg-type]
    )


def round_column(**edges: float) -> Placed:
    """A 400 mm circular column."""
    return placed(
        shape="circular",
        b=400 * mm,
        **{name: value * mm for name, value in edges.items()},  # type: ignore[arg-type]
    )


def centroid(section: PunchingSectionProperties) -> tuple[float, float]:
    return section.x_g, section.y_g


# --- Columns -----------------------------------------------------------------


def test_edge_column_matches_the_code_expressions() -> None:
    """A 300 x 500 column flush with the edge, section at d/2 = 100.

    b1 = 300 + 100 = 400 and b2 = 500 + 200 = 700. The J about the axis parallel
    to the edge is the one ACI 421.1R and every textbook print for an edge column.
    """
    section = make_node(column(edge_distance_x=150)).critical_section(100 * mm)
    b1, b2, d = 400.0, 700.0, 200.0
    c_ab = b1**2 / (2 * b1 + b2)
    J = d * (2 * b1**3 / 3 - (2 * b1 + b2) * c_ab**2) + b1 * d**3 / 6

    assert section.b_0 == pytest.approx(2 * b1 + b2)
    assert section.A_c == pytest.approx((2 * b1 + b2) * d)
    # The inner face of the section is at x = -250.
    assert centroid(section) == pytest.approx((-250 + c_ab, 0.0))
    assert section.J_y == pytest.approx(J)


def test_corner_column_centroid() -> None:
    """Legs of 400 and 600 from the inner vertex (-250, -350) to the two edges."""
    section = make_node(column(edge_distance_x=150, edge_distance_y=250)).critical_section(100 * mm)

    assert section.b_0 == pytest.approx(1000.0)
    assert section.x_g == pytest.approx((400 * -50 + 600 * -250) / 1000)
    assert section.y_g == pytest.approx((400 * -350 + 600 * -50) / 1000)


@pytest.mark.parametrize(
    "edge, expected",
    [
        (599.0, 2 * (250 + 599) + 700),  # open: two legs to the edge
        (601.0, 2400.0),  # closed: 2 * (500 + 700)
    ],
)
def test_the_shorter_of_open_and_closed_governs(edge: float, expected: float) -> None:
    """Open is 2*(250 + e) + 700 and closed 2400: they cross at e = 600."""
    assert make_node(column(edge_distance_x=edge)).critical_section(100 * mm).b_0 == pytest.approx(expected)


def test_a_section_that_does_not_fit_before_the_edge_is_open() -> None:
    """The edge is 50 from the face, closer than d/2: no closed contour exists."""
    section = make_node(column(edge_distance_x=200)).critical_section(100 * mm)
    assert section.b_0 == pytest.approx(2 * (250 + 200) + 700)


def test_an_edge_in_y_alone_counts_too() -> None:
    section = make_node(column(edge_distance_y=250)).critical_section(100 * mm)
    assert section.b_0 == pytest.approx(2 * (350 + 250) + 500)
    assert section.x_g == pytest.approx(0.0)
    assert section.y_g < 0


def test_circular_interior() -> None:
    """A ring of radius 300: length 2*pi*R, J = d*pi*R**3 plus d**3/12 of its projection 4R."""
    section = make_node(round_column()).critical_section(100 * mm)
    R, d = 300.0, 200.0

    assert section.b_0 == pytest.approx(2 * pi * R, rel=ARC)
    assert centroid(section) == pytest.approx((0.0, 0.0), abs=1e-6)
    assert section.J_x == pytest.approx(d * pi * R**3 + d**3 / 12 * 4 * R, rel=RING_J)
    assert section.J_y == pytest.approx(section.J_x)


def test_circular_edge() -> None:
    """Half a ring and two legs of 250 from the axis to the edge."""
    section = make_node(round_column(edge_distance_x=250)).critical_section(100 * mm)
    R, leg = 300.0, 250.0
    length = pi * R + 2 * leg

    assert section.b_0 == pytest.approx(length, rel=ARC)
    # The centroid of half a ring is 2R/pi from its center.
    assert section.x_g == pytest.approx((-2 * R**2 + 2 * leg * leg / 2) / length, rel=1e-3)
    assert section.y_g == pytest.approx(0.0, abs=1e-6)


def test_circular_corner() -> None:
    section = make_node(round_column(edge_distance_x=250, edge_distance_y=350)).critical_section(100 * mm)
    assert section.b_0 == pytest.approx(pi * 300 / 2 + 250 + 350, rel=ARC)
    assert section.x_g < 0 and section.y_g < 0


def test_control_perimeter_with_round_corners() -> None:
    """At 2d = 400: the column perimeter plus a full circle, as EN 1992-1-1 figure 6.13 draws it."""
    section = make_node(column()).critical_section(400 * mm, corner_style="round")
    assert section.b_0 == pytest.approx(2 * (300 + 500) + 2 * pi * 400, rel=ARC)


# --- Openings ----------------------------------------------------------------

#: 200 x 200, its near face 500 from the axis: tangents through (500, +-100).
NEAR = Opening(shape="rectangular", x=600 * mm, y=0 * mm, b=200 * mm, h=200 * mm)


def test_an_opening_takes_its_shadow_out() -> None:
    """At x = 250 the tangents are 2*250*100/500 = 100 apart."""
    whole = make_node(column()).critical_section(100 * mm)
    section = make_node(column(), openings=[NEAR]).critical_section(100 * mm)

    assert section.b_0 == pytest.approx(whole.b_0 - 100)
    assert section.parts == 1
    # The centroid moves away from the length lost at x = 250.
    assert section.x_g == pytest.approx(-100 * 250 / 2300)


def test_an_opening_beyond_the_reach_is_left_out() -> None:
    """The opening is 500 - 150 = 350 from the face of the column."""
    node = make_node(column(), openings=[NEAR])
    assert node.critical_section(100 * mm, opening_reach=349 * mm).b_0 == pytest.approx(2400.0)
    assert node.critical_section(100 * mm, opening_reach=350 * mm).b_0 == pytest.approx(2300.0)


def test_two_openings_split_an_open_section() -> None:
    """One cut on the inner face leaves two parts; the far side has no perimeter to lose."""
    behind = Opening(shape="circular", x=-600 * mm, y=0 * mm, diameter=200 * mm)
    section = make_node(column(edge_distance_x=150), openings=[behind]).critical_section(100 * mm)
    lost = 2 * 250 * 100 / sqrt(600**2 - 100**2)  # tangent of asin(100/600)
    assert section.parts == 2
    assert section.b_0 == pytest.approx(1500 - lost)


def test_an_opening_can_make_the_open_section_govern() -> None:
    """At e = 610 the closed 2400 beats the open 2420, until an opening cuts both legs of the open one."""
    edge = column(edge_distance_x=610)
    assert make_node(edge).critical_section(100 * mm).b_0 == pytest.approx(2400.0)

    # Tangents through (500, +-450): they leave the closed section x = 250 from y = -225 to 225,
    # and the legs of the open one, at y = +-350, from x = 388.9 on.
    wide = Opening(shape="rectangular", x=550 * mm, y=0 * mm, b=100 * mm, h=900 * mm)
    section = make_node(edge, openings=[wide]).critical_section(100 * mm)
    closed, opened = 2400 - 450, 700 + 2 * (250 + 350 * 500 / 450)
    assert section.b_0 == pytest.approx(min(closed, opened))


def test_an_opening_over_the_support_is_refused() -> None:
    over = Opening(shape="rectangular", x=200 * mm, y=0 * mm, b=200 * mm, h=200 * mm)
    with pytest.raises(ValueError, match="Opening 1 overlaps the support"):
        make_node(column(), openings=[over]).critical_section(100 * mm)


def test_an_opening_against_the_support_is_allowed() -> None:
    touching = Opening(shape="rectangular", x=250 * mm, y=0 * mm, b=200 * mm, h=200 * mm)
    section = make_node(column(), openings=[touching]).critical_section(100 * mm, opening_reach=0 * mm)
    assert section.b_0 == pytest.approx(2400 - 2 * 250 * 100 / 150)


# --- Capital -----------------------------------------------------------------


def test_a_capital_gives_two_sections() -> None:
    """A 400 column on a 1100 x 1100 x 150 capital: 350 deep inside, 200 past its edge."""
    node = make_node(round_column(), capital=Capital(b=1100 * mm, h=1100 * mm, thickness=150 * mm))

    inside = node.critical_section(175 * mm)
    assert inside.b_0 == pytest.approx(2 * pi * 375, rel=ARC)
    assert inside.A_c / inside.b_0 == pytest.approx(350.0)

    past = node.critical_section(100 * mm, around="capital")
    assert past.b_0 == pytest.approx(4 * 1300)
    assert past.A_c / past.b_0 == pytest.approx(200.0)


def test_a_capital_cut_by_the_free_edge() -> None:
    """The edge at 150 leaves the capital from x = -400 to 150, 550 wide and 900 deep in y."""
    capital = Capital(b=800 * mm, h=900 * mm, thickness=150 * mm)
    node = make_node(column(edge_distance_x=150), capital=capital)

    section = node.critical_section(100 * mm, around="capital")
    leg, back = 550 + 100, 900 + 200
    assert section.b_0 == pytest.approx(2 * leg + back)
    assert section.x_g == pytest.approx((2 * leg * (150 - leg / 2) + back * -500) / (2 * leg + back))
    assert section.y_g == pytest.approx(0.0)


def test_the_inner_section_must_stay_inside_the_capital() -> None:
    """The capital sticks out 100 and the section is 175 away: the slab is not that deep there."""
    capital = Capital(b=500 * mm, h=700 * mm, thickness=150 * mm)
    node = make_node(column(), capital=capital)
    with pytest.raises(ValueError, match="only the section around the capital applies"):
        node.critical_section(175 * mm)
    assert node.critical_section(100 * mm).b_0 == pytest.approx(2400.0)


def test_a_capital_smaller_than_the_column_is_refused() -> None:
    capital = Capital(b=200 * mm, h=700 * mm, thickness=150 * mm)
    with pytest.raises(ValueError, match="must cover the column"):
        make_node(column(), capital=capital).critical_section(100 * mm)


def test_opening_reach_is_measured_from_the_capital() -> None:
    """600 from the axis is 100 past the face of a 1000 capital, and 450 past the column."""
    opening = Opening(shape="rectangular", x=700 * mm, y=0 * mm, b=200 * mm, h=200 * mm)
    capital = Capital(b=1000 * mm, h=1000 * mm, thickness=300 * mm)
    node = make_node(column(), openings=[opening], capital=capital)

    assert node.critical_section(100 * mm, opening_reach=200 * mm).b_0 == pytest.approx(2400.0)
    around = node.critical_section(100 * mm, around="capital", opening_reach=200 * mm)
    assert around.b_0 == pytest.approx(4800 - 2 * 600 * 100 / 600)


def test_there_is_no_section_around_a_missing_capital() -> None:
    with pytest.raises(ValueError, match="no capital"):
        make_node(column()).critical_section(100 * mm, around="capital")


# --- Walls -------------------------------------------------------------------


def test_wall_end_with_round_corners() -> None:
    """A 250 wall, 250 of each face: the end, two faces and half a turn of radius 400."""
    section = make_node(WallSupport(kind="end", b=250 * mm, l=250 * mm)).critical_section(
        400 * mm, corner_style="round"
    )
    length = 250 + 2 * 250 + pi * 400
    assert section.b_0 == pytest.approx(length, rel=ARC)
    assert section.parts == 1
    # Measured from the end face: the front at +400, two quarter turns around x = 0, two faces to -250.
    x_g = (250 * 400 + 2 * 400 * 400 + 2 * 250 * -125) / length
    assert centroid(section) == pytest.approx((x_g, 0.0), rel=1e-3, abs=1e-6)


def test_wall_end_with_straight_sides() -> None:
    """At 100 from a 250 wall: a front of 450 and two sides of 200 + 100."""
    section = make_node(WallSupport(kind="end", b=250 * mm, l=200 * mm)).critical_section(100 * mm)
    assert section.b_0 == pytest.approx(450 + 2 * 300)
    assert section.x_g == pytest.approx((450 * 100 + 2 * 300 * -50) / 1050)


def test_wall_corner() -> None:
    """280 of each outer face and a quarter turn of radius 400 around the vertex."""
    section = make_node(WallSupport(kind="corner", b=250 * mm, l=280 * mm)).critical_section(
        400 * mm, corner_style="round"
    )
    length = 2 * 280 + pi * 400 / 2
    assert section.b_0 == pytest.approx(length, rel=ARC)
    assert section.x_g == pytest.approx((280 * -140 + 280 * 400 + 400 * 400) / length, rel=1e-3)
    assert section.y_g == pytest.approx(section.x_g)


def test_an_opening_in_front_of_a_wall_end() -> None:
    """Coordinates start at the end face; the tangents, at the middle of the loaded 200."""
    front = Opening(shape="rectangular", x=500 * mm, y=0 * mm, b=200 * mm, h=100 * mm)
    node = make_node(WallSupport(kind="end", b=250 * mm, l=200 * mm), openings=[front])
    section = node.critical_section(100 * mm)
    # The near face is 500 from the origin of the tangents, and the front of the section 200.
    assert section.b_0 == pytest.approx(1050 - 2 * 200 * 50 / 500)


def test_an_opening_over_either_wall_of_a_corner_is_refused() -> None:
    corner = WallSupport(kind="corner", b=200 * mm, l=300 * mm)
    for x, y in ((-250, -100), (-100, -250)):
        over = Opening(shape="circular", x=x * mm, y=y * mm, diameter=50 * mm)
        with pytest.raises(ValueError, match="overlaps the support"):
            make_node(corner, openings=[over]).critical_section(100 * mm)


def test_a_capital_on_a_wall_is_refused() -> None:
    node = make_node(WallSupport(kind="end", b=250 * mm, l=250 * mm))
    node.capital = Capital(b=500 * mm, h=500 * mm, thickness=150 * mm)
    with pytest.raises(NotImplementedError, match="capital"):
        node.critical_section(100 * mm)


@pytest.mark.parametrize("bad, error", [(0 * mm, ValueError), (30 * MPa, TypeError)])
def test_wall_support_refuses_a_size_that_is_not_one(bad: object, error: type[Exception]) -> None:
    with pytest.raises(error):
        WallSupport(kind="end", b=250 * mm, l=bad)  # type: ignore[arg-type]
    with pytest.raises(error):
        WallSupport(kind="end", b=bad, l=250 * mm)  # type: ignore[arg-type]


def test_wall_support_refuses_another_kind() -> None:
    with pytest.raises(ValueError, match="kind must be"):
        WallSupport(kind="tee", b=250 * mm, l=250 * mm)  # type: ignore[arg-type]


def test_a_wall_node_can_be_read_back_and_drawn(capsys: pytest.CaptureFixture[str]) -> None:
    for kind in ("end", "corner"):
        node = make_node(WallSupport(kind=kind, b=25 * cm, l=28 * cm))  # type: ignore[arg-type]
        node.data
        node.plot()
        assert "WallSupport" in repr(node)
        with pytest.raises(NotImplementedError, match="corner of a wall"):
            node.check()


# --- Units -------------------------------------------------------------------


def test_an_imperial_node_answers_in_the_same_millimetres() -> None:
    """An 18 x 18 in column at d/2 = 4 in: 4 * 26 in of perimeter."""
    slab = PunchingSlab(
        concrete=Concrete_ACI_318_19(name="5000 psi", f_c=5000 * psi),
        steel_bar=SteelBar(name="Grade 60", f_y=60000 * psi),
        h=10 * inch,
        c_c=0.75 * inch,
    )
    slab.set_effective_depth(d_x=8 * inch, d_y=8 * inch)
    support = placed(shape="rectangular", b=18 * inch, h=18 * inch)
    section = PunchingNode(slab, support.column, PunchingForces(label="U", V_z=100 * kN)).critical_section(4 * inch)
    assert section.b_0 == pytest.approx(4 * 26 * 25.4)
    assert section.A_c == pytest.approx(4 * 26 * 8 * 25.4**2)


FLUSH = [(18 * inch, 0.75 * ft), (30 * inch, 1.25 * ft), (42 * inch, 1.75 * ft), (30 * cm, 0.15 * m)]


@pytest.mark.parametrize("shape", ["rectangular", "circular"])
@pytest.mark.parametrize("b, edge", FLUSH, ids=str)
def test_a_flush_column_may_mix_units(shape: str, b: Quantity, edge: Quantity) -> None:
    """9 in and 0.75 ft are one length, and pint puts them a few ulps apart in mm."""
    support = placed(shape=shape, b=b, h=b, edge_distance_x=edge, edge_distance_y=edge)  # type: ignore[arg-type]
    size = b.to("mm").magnitude
    section = make_node(support).critical_section(100 * mm)
    legs = 2 * (size + 100) if shape == "rectangular" else size + pi * (size / 2 + 100) / 2
    assert section.b_0 == pytest.approx(legs, rel=ARC)


@pytest.mark.parametrize("size", [24, 26, 30, 34, 38])
@pytest.mark.parametrize("edge", [8, 9, 10, 11])
def test_a_cut_capital_in_inches(size: int, edge: int) -> None:
    """The capital runs from -size/2 to the edge, and the section 4 in around it."""
    support = placed(shape="rectangular", b=16 * inch, h=16 * inch, edge_distance_x=edge * inch)
    node = make_node(support, capital=Capital(b=size * inch, h=size * inch, thickness=6 * inch))
    section = node.critical_section(4 * inch, around="capital")
    assert section.b_0 == pytest.approx((2 * (size / 2 + edge + 4) + size + 8) * 25.4)


@pytest.mark.parametrize("size", [9, 18, 22])
def test_a_capital_as_wide_as_the_column_in_other_units(size: int) -> None:
    support = placed(shape="rectangular", b=size * inch, h=size * inch)
    capital = Capital(b=54 * inch, h=size / 12 * ft, thickness=6 * inch)
    section = make_node(support, capital=capital).critical_section(4 * inch, around="capital")
    assert section.b_0 == pytest.approx(2 * (54 + size + 16) * 25.4)


# --- Arguments ---------------------------------------------------------------


def test_the_depth_follows_the_section() -> None:
    node = make_node(column(), capital=Capital(b=900 * mm, h=900 * mm, thickness=150 * mm))
    assert node.section_depth().to("mm").magnitude == pytest.approx(350.0)
    assert node.section_depth("capital").to("mm").magnitude == pytest.approx(200.0)
    with pytest.raises(ValueError, match="'support' or 'capital'"):
        node.section_depth("column")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="no capital"):
        make_node(column()).section_depth("capital")


@pytest.mark.parametrize(
    "reach, error", [(-1 * mm, ValueError), (float("nan") * mm, ValueError), (1000, TypeError), (30 * MPa, TypeError)]
)
def test_a_reach_that_is_not_a_distance_is_refused(reach: object, error: type[Exception]) -> None:
    """A negative reach would drop every opening, on the unsafe side."""
    node = make_node(column(), openings=[NEAR])
    with pytest.raises(error, match="opening_reach"):
        node.critical_section(100 * mm, opening_reach=reach)  # type: ignore[arg-type]


def test_the_plot_draws_every_declared_edge(monkeypatch: pytest.MonkeyPatch) -> None:
    """The section follows the edge distances, so the drawing does too."""
    monkeypatch.setattr(plt, "close", lambda *_: None)
    try:
        for support, edges in ((column(), 0), (column(edge_distance_y=250), 1), (column(edge_distance_x=150), 1)):
            make_node(support).plot()
            assert len(plt.gca().lines) == edges
    finally:
        monkeypatch.undo()
        plt.close("all")


def test_openings_all_around_leave_no_section() -> None:
    """Near faces at x = ±400 and y = ±500, 2400 wide: shadows of 143° and 135° on each side."""
    around = [
        Opening(shape="rectangular", x=x * mm, y=y * mm, b=b * mm, h=h * mm)
        for x, y, b, h in ((800, 0, 800, 2400), (-800, 0, 800, 2400), (0, 900, 2400, 800), (0, -900, 2400, 800))
    ]
    with pytest.raises(ValueError, match="leave no critical perimeter"):
        make_node(column(), around).critical_section(100 * mm)


def test_an_opening_turns_by_an_angle() -> None:
    size = dict(shape="rectangular", x=500 * mm, y=0 * mm, b=200 * mm, h=100 * mm)
    with pytest.raises(TypeError, match="angular Quantity"):
        Opening(**size, rotation=45)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="rotation must be finite"):
        Opening(**size, rotation=float("nan") * deg)  # type: ignore[arg-type]


def test_an_opening_given_another_shape_later_is_refused() -> None:
    opening = Opening(shape="circular", x=500 * mm, y=0 * mm, diameter=200 * mm)
    opening.shape = "oval"  # type: ignore[assignment]
    with pytest.raises(ValueError, match="Unsupported opening shape"):
        opening.shadow_angles()
