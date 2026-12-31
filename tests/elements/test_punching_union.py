"""The two punching geometries of mento against each other, and what joins them on the node.

``check()`` integrates its contours in closed form (:mod:`mento._geometry`) and
``critical_section()`` cuts polygons with shapely. They were written apart, so
agreeing on length, centroid and J is a check on both.
"""

from __future__ import annotations

from math import cos, pi, sin
from typing import Any

import matplotlib.pyplot as plt
import pytest

from mento import (
    Capital,
    Column,
    Concrete_ACI_318_19,
    MPa,
    Opening,
    PunchingForces,
    PunchingNode,
    PunchingSlab,
    SteelBar,
    StudRails,
    WallSupport,
    kN,
    kNm,
    mm,
)
from mento._geometry.openings import Void, void_integrals
from mento.codes.aci_318_19.punching_sections import special_sections
from mento.punching_results import PunchingCheckNotRunError
from mento.units import deg


def make(edges: dict[str, float] | None = None, forces: Any = None, **options: Any) -> PunchingNode:
    """A 300 x 500 column under a 250 mm slab with d = 200 mm. Edges from the faces, in mm."""
    slab = PunchingSlab(
        concrete=Concrete_ACI_318_19(name="C30", f_c=30 * MPa),
        steel_bar=SteelBar(name="ADN 420", f_y=420 * MPa),
        h=250 * mm,
        c_c=20 * mm,
    )
    slab.set_effective_depth(d_x=200 * mm, d_y=200 * mm)
    column = options.pop("column", Column(shape="rectangular", b=300 * mm, h=500 * mm))
    forces = forces or PunchingForces(label="U", V_z=300 * kN)
    given = {side: value * mm for side, value in (edges or {}).items()}
    return PunchingNode(slab, column, forces, edges=given, **options)


def hole(x: float, y: float, b: float, h: float, turn: float = 0) -> Opening:
    return Opening(shape="rectangular", x=x * mm, y=y * mm, b=b * mm, h=h * mm, rotation=turn * deg)


def disc(x: float, y: float, diameter: float) -> Opening:
    return Opening(shape="circular", x=x * mm, y=y * mm, diameter=diameter * mm)


def rails(**changes: Any) -> StudRails:
    values: dict[str, Any] = dict(d_b=10 * mm, s_0=80 * mm, s=100 * mm, n=4, rails_x=3, rails_y=2)
    return StudRails(**{**values, **changes})


CASES: dict[str, dict[str, Any]] = {
    "interior": {},
    **{f"flush {side}": dict(edges={side: 0}) for side in ("+x", "-x", "+y", "-y")},
    **{f"corner {x}{y}": dict(edges={x: 50, y: 120}) for x in ("+x", "-x") for y in ("+y", "-y")},
    "edge before d/2": dict(edges={"-x": 60}),
    "edge that still governs": dict(edges={"-y": 300}),
    "edge too far": dict(edges={"+x": 2000}),
    "opening": dict(openings=[hole(500, 100, 200, 300)]),
    "disc": dict(openings=[disc(0, -600, 250)]),
    "two openings": dict(openings=[hole(450, 250, 150, 150), disc(-500, 0, 200)]),
    "opening out of reach": dict(openings=[hole(1500, 0, 200, 200)]),
    "corner and opening": dict(edges={"-x": 0, "-y": 0}, openings=[hole(500, 100, 200, 200)]),
    "opening at 30°": dict(openings=[hole(500, 100, 200, 300, 30)]),
    "opening at 90°": dict(openings=[hole(500, 100, 200, 300, 90)]),
    "opening at -45° behind": dict(openings=[hole(-600, 20, 300, 100, -45)]),
    "edge and turned opening": dict(edges={"+y": 0}, openings=[hole(500, 0, 200, 100, 20)]),
}


@pytest.mark.parametrize("case", CASES.values(), ids=CASES)
def test_both_geometries_give_the_same_section(case: dict[str, Any]) -> None:
    node = make(**case)
    (((ours,), *_),) = special_sections(node, "mm")
    p, d = ours.perimeter, ours.d
    other = node.critical_section(d / 2 * mm, opening_reach=4 * node.slab.h)

    assert other.b_0 == pytest.approx(p.length, rel=1e-9)
    assert (other.x_g, other.y_g) == pytest.approx((p.x_G, p.y_G), abs=1e-6)
    assert other.J_x == pytest.approx(d * p.I_x + d**3 / 12 * p.proj_y, rel=1e-9)
    assert other.J_y == pytest.approx(d * p.I_y + d**3 / 12 * p.proj_x, rel=1e-9)
    assert other.J_xy == pytest.approx(d * p.I_xy, rel=1e-9, abs=1e-6 * other.J_x)


@pytest.mark.parametrize("edges", [{}, {"-x": 0}, {"+x": 0, "-y": 0}], ids=str)
def test_both_geometries_agree_around_a_capital(edges: dict[str, float]) -> None:
    node = make(edges, capital=Capital(b=1200 * mm, h=1400 * mm, thickness=150 * mm))
    ours = [tangents[0] for tangents, *_ in special_sections(node, "mm")]
    other = node.critical_sections(lambda d: d / 2)
    assert [s.d for s in other] == pytest.approx([350, 200])
    for a, b in zip(ours, other, strict=True):
        assert b.properties.b_0 == pytest.approx(a.perimeter.length)
        assert (b.properties.x_g, b.properties.y_g) == pytest.approx((a.perimeter.x_G, a.perimeter.y_G), abs=1e-6)


# --- Turned openings ---------------------------------------------------------


def test_a_quarter_turn_is_the_same_opening_with_its_sides_swapped() -> None:
    turned = make(openings=[hole(500, 100, 200, 300, 90)]).check().shear
    swapped = make(openings=[hole(500, 100, 300, 200)]).check().shear
    assert turned is not None and swapped is not None
    assert turned.DCR == pytest.approx(swapped.DCR, rel=1e-12)


def test_a_turned_square_reaches_further() -> None:
    """A 200 square on its corner, centred at 600: tangents to (600, ±141.4), so 2·250·141.4/600 at x = 250."""
    result = make(openings=[hole(600, 0, 200, 200, 45)]).check().shear
    assert result is not None
    assert result.b_0.to("mm").magnitude == pytest.approx(2400 - 2 * 250 * 100 * 2**0.5 / 600)


def test_the_gap_to_a_turned_box() -> None:
    """The corner of the square points at the face: 600 - 141.4 - 150."""
    assert Void(600, 0, 100, 100, angle=pi / 4).gap(300, 500) == pytest.approx(450 - 100 * 2**0.5)
    assert Void(200, 0, 100, 100, angle=pi / 4).gap(300, 500) == 0
    # Past the corner (150, 250) along the diagonal, a side of the square faces it.
    away = 150 + 300 * cos(pi / 4), 250 + 300 * sin(pi / 4)
    assert Void(*away, 100, 100, angle=pi / 4).gap(300, 500) == pytest.approx(200)


def test_the_loaded_area_loses_a_turned_box() -> None:
    bounds = (-250.0, 250.0, -350.0, 350.0)
    whole = void_integrals([Void(100, 50, 40, 20, angle=0.3)], bounds)
    assert whole == pytest.approx((3200, 3200 * 100, 3200 * 50))
    half = void_integrals([Void(250, 0, 40, 40, angle=pi / 4)], bounds)
    assert half[0] == pytest.approx(3200)
    assert void_integrals([Void(900, 0, 40, 40, angle=pi / 4)], bounds) == (0, 0, 0)


def test_a_turned_opening_over_the_column_is_refused() -> None:
    with pytest.raises(ValueError, match="touching or intersecting"):
        make(openings=[hole(280, 0, 200, 200, 45)]).check()


# --- Edges on every side -----------------------------------------------------


@pytest.mark.parametrize("mirror", [(-1, 1), (1, -1), (-1, -1)])
def test_the_reinforcement_mirrors_with_the_edges(mirror: tuple[int, int]) -> None:
    def layout(sx: int, sy: int) -> tuple[Any, Any]:
        node = make({"+x" if sx > 0 else "-x": 0, "+y" if sy > 0 else "-y": 60}, reinforcement=rails(rails_y=3))
        return node.reinforcement_layout(), node.outer_section(lambda d: d / 2)

    (plain, outer), (turned, outer_turned) = layout(1, 1), layout(*mirror)
    for a, b in zip(plain.rows, turned.rows, strict=True):
        flipped = sorted((round(x * mirror[0], 6), round(y * mirror[1], 6)) for x, y in b)
        assert sorted((round(x, 6), round(y, 6)) for x, y in a) == flipped
    assert outer.free_edges == outer_turned.free_edges == 2
    assert outer_turned.properties.b_0 == pytest.approx(outer.properties.b_0)
    assert outer_turned.properties.x_g == pytest.approx(mirror[0] * outer.properties.x_g)
    assert outer_turned.properties.y_g == pytest.approx(mirror[1] * outer.properties.y_g)


def test_a_section_that_runs_to_opposite_edges_is_refused() -> None:
    """There the slab is a strip in one-way shear."""
    node = make({"+x": 0, "-x": 0}, reinforcement=rails())
    assert all(abs(x) <= 150 for row in node.reinforcement_layout().rows for x, _ in row)
    with pytest.raises(NotImplementedError, match="opposite free edges"):
        node.critical_section(100 * mm)
    with pytest.raises(NotImplementedError, match="opposite free edges"):
        node.outer_section(lambda d: d / 2)


@pytest.mark.parametrize("third", [{}, {"+y": 3000}])
def test_opposite_edges_count_where_they_cut_the_section(third: dict[str, float]) -> None:
    """Straight across the slab or closed around the column, whichever is shorter."""
    alone = make({}, reinforcement=rails())
    for gap in (3000,) if third else (3000, 1500):
        node = make({"+x": gap, "-x": gap, **third}, reinforcement=rails())
        for of in (lambda n: n.critical_section(100 * mm).b_0, lambda n: n.outer_section(lambda d: d / 2).widths):
            assert of(node) == pytest.approx(of(alone))
    # 300 wide, so 2 x 700 across the slab against 4 x 100 more than the outline of the column.
    with pytest.raises(NotImplementedError, match="opposite free edges"):
        make({"+x": 200, "-x": 200, **third}).critical_section(100 * mm)
    # One edge near and one far: open to the near one alone.
    one = make({"+x": 0, "-x": 3000}).critical_section(100 * mm)
    assert one.b_0 == pytest.approx(make({"+x": 0}).critical_section(100 * mm).b_0)


# --- The node ----------------------------------------------------------------


def test_the_side_each_moment_loads() -> None:
    """A positive M_x loads the +y side and a positive M_y the +x side."""

    def peak(**moments: Any) -> tuple[float, float]:
        shear = make(forces=PunchingForces(label="U", V_z=300 * kN, **moments)).check().shear
        assert shear is not None and shear.section is not None
        x, y = shear.section.vertex
        return x.to("mm").magnitude, y.to("mm").magnitude

    assert peak(M_x=40 * kNm)[1] == pytest.approx(350)
    assert peak(M_y=40 * kNm)[0] == pytest.approx(250)


def test_design_refuses_a_declared_reinforcement() -> None:
    with pytest.raises(ValueError, match="without reinforcement"):
        make(reinforcement=rails()).design(system="studs", diameter=10 * mm, f_yt=420 * MPa)


def test_a_wall_takes_no_column_options() -> None:
    wall = WallSupport(kind="end", b=200 * mm, l=300 * mm)
    for options in (dict(edges={"+x": 0}), dict(corner_method="slab_axes_v11"), dict(column_model="circular_arc")):
        with pytest.raises(ValueError, match="A wall takes no"):
            make(column=wall, **options)
    with pytest.raises(NotImplementedError, match="corner of a wall"):
        make(column=wall).design(system="studs", diameter=10 * mm, f_yt=420 * MPa)


def test_a_polygonal_column_has_no_section_here() -> None:
    column = Column(shape="regular_polygon", b=400 * mm, sides=6)
    with pytest.raises(NotImplementedError, match="polygonal"):
        make(column=column, column_model="equivalent_square").critical_section(100 * mm)


CHANGES: dict[str, Any] = {
    "force": lambda n: n.forces.append(PunchingForces(label="V", V_z=1 * kN)),
    "column": lambda n: setattr(n.column, "b", 350 * mm),
    "depth": lambda n: n.slab.set_effective_depth(180 * mm, 180 * mm),
    "bars": lambda n: n.slab.set_rebar_x(d_b1=12 * mm, s_b1=150 * mm),
    "opening": lambda n: n.openings.append(disc(500, 0, 100)),
    "concrete": lambda n: setattr(n.slab.concrete, "name", "other"),
}


@pytest.mark.parametrize("change", CHANGES.values(), ids=CHANGES)
def test_a_result_does_not_outlive_its_node(change: Any) -> None:
    node = make()
    assert not node.is_checked
    node.check()
    assert node.is_checked and len(node.punching_checks) == 1
    change(node)
    assert not node.is_checked
    with pytest.raises(PunchingCheckNotRunError, match="changed since"):
        node.punching_checks


def test_results_show_the_check_only_while_it_holds(monkeypatch: pytest.MonkeyPatch) -> None:
    from mento.reports import punching as reports

    shown: list[str] = []
    monkeypatch.setattr(reports, "_show", shown.append)
    node = make()
    node.results
    assert not any("DCR" in text for text in shown)
    node.check()
    node.results
    assert any("DCR" in text for text in shown)
    node.openings.append(disc(500, 0, 100))
    with pytest.raises(PunchingCheckNotRunError, match="changed since"):
        node.results


def test_a_turned_opening_is_drawn_and_reported(tmp_path: Any) -> None:
    from docx import Document

    node = make(openings=[hole(500, 100, 200, 300, 30)])
    figure = node.plot_results()
    assert any(getattr(patch, "angle", 0) == pytest.approx(30) for patch in figure.axes[0].patches)
    plt.close(figure)
    path = node.punching_results_detailed_doc(tmp_path / "nota.docx")
    cells = [cell.text for table in Document(str(path)).tables for row in table.rows for cell in row.cells]
    assert any("girada 30.0°" in text or "girada 30,0°" in text for text in cells)
