"""An interior column turned from the axes of the slab, under ACI 318-19 and CIRSOC 201-25."""

from __future__ import annotations

from math import cos, radians, sin
from typing import Any

import matplotlib.pyplot as plt
import pytest

from mento import (
    Capital,
    Column,
    Concrete_ACI_318_19,
    Concrete_EN_1992_2004,
    MPa,
    Opening,
    PunchingForces,
    PunchingNode,
    PunchingSlab,
    SteelBar,
    StudRails,
    WallSupport,
    deg,
    kN,
    kNm,
    mm,
)
from mento.codes.aci_318_19.equations.punching import polar_moments_tensor
from mento.punching_results import PunchingCheck, PunchingSection
from mento._geometry.lines import line_properties
from mento.reports.punching import section_table, strength_table

HOLES = [(520.0, 90.0, 220.0, 260.0, 15.0), (-180.0, -640.0, 300.0, 150.0, 0.0)]


def make(
    turn: float = 0,
    holes: list[tuple[float, float, float, float, float]] | None = None,
    moments: tuple[float, float] = (0, 0),
    concrete: Any = None,
    column: Any = None,
    **options: Any,
) -> PunchingNode:
    slab = PunchingSlab(
        concrete=concrete or Concrete_ACI_318_19(name="C30", f_c=30 * MPa),
        steel_bar=SteelBar(name="ADN 420", f_y=420 * MPa),
        h=250 * mm,
        c_c=25 * mm,
    )
    slab.set_effective_depth(d_x=200 * mm, d_y=200 * mm)
    return PunchingNode(
        slab,
        column or Column(shape="rectangular", b=300 * mm, h=500 * mm),
        PunchingForces(label="U", V_z=300 * kN, M_x=moments[0] * kNm, M_y=moments[1] * kNm),
        openings=[
            Opening("rectangular", x=x * mm, y=y * mm, b=b * mm, h=h * mm, rotation=a * deg)
            for x, y, b, h, a in holes or []
        ],
        rotation=turn * deg,
        **options,
    )


def solved(node: PunchingNode) -> tuple[PunchingCheck, PunchingSection]:
    node.check()
    check = node.punching_checks[0]
    assert check.section is not None
    return check, check.section


def spin(x: float, y: float, turn: float) -> tuple[float, float]:
    c, s = cos(radians(turn)), sin(radians(turn))
    return c * x - s * y, s * x + c * y


@pytest.mark.parametrize("holes", [[], HOLES], ids=["plain", "openings"])
@pytest.mark.parametrize("turn", [30, 45, -70, 90, 200])
def test_turning_the_whole_connection_changes_nothing(turn: float, holes: list[Any]) -> None:
    """Column, openings and moments turned together: same ratio, and vectors that turn with them."""
    m_x, m_y = 45.0, -30.0
    straight, before = solved(make(0, holes, (m_x, m_y)))
    # (M_y, M_x) is the vector of the eccentricities.
    turned_y, turned_x = spin(m_y, m_x, turn)
    moved = [(*spin(x, y, turn), b, h, a + turn) for x, y, b, h, a in holes]
    result, after = solved(make(turn, moved, (turned_x, turned_y)))

    assert result.DCR == pytest.approx(straight.DCR, rel=1e-9)
    assert result.b_0.magnitude == pytest.approx(straight.b_0.magnitude)
    for name in ("centroid", "vertex", "stress_gradient"):
        x, y = (v.magnitude for v in getattr(before, name))
        assert [v.magnitude for v in getattr(after, name)] == pytest.approx(spin(x, y, turn), abs=1e-6)
    f_x, f_y = (v.to("kN*m").magnitude for v in before.flexural_moments)
    g_x, g_y = (v.to("kN*m").magnitude for v in after.flexural_moments)
    assert (g_y, g_x) == pytest.approx(spin(f_y, f_x, turn), abs=1e-9)


def test_the_inertias_are_about_the_axes_of_the_slab() -> None:
    _, section = solved(make(35, HOLES, (20, 10)))
    assert section.method == "coupled_tensor"
    line = line_properties(
        [
            ((a[0].to("mm").magnitude, a[1].to("mm").magnitude), (b[0].to("mm").magnitude, b[1].to("mm").magnitude))
            for a, b in section.resisting_segments
        ]
    )
    expected = polar_moments_tensor(200, line.I_x, line.I_y, line.I_xy, line.Q_xx, line.Q_yy, line.Q_xy)
    assert [j.to("mm**4").magnitude for j in section.J_slab] == pytest.approx(expected)


def test_forces_and_openings_stay_in_the_axes_of_the_slab() -> None:
    """A square turned 45° shows a corner to an opening straight ahead of it."""
    column = Column(shape="rectangular", b=400 * mm, h=400 * mm)
    check, section = solved(make(45, [(0, 480, 300, 200, 0)], column=column))
    # The tangents go through (±150, 380). They meet the two sides that join at (0, 300·√2).
    slope = 150 / 380
    corner = 300 * 2**0.5
    lost = 2 * 2**0.5 * corner * slope / (1 + slope)
    assert check.b_0.to("mm").magnitude == pytest.approx(2400 - lost)
    assert section.centroid[0].to("mm").magnitude == pytest.approx(0, abs=1e-9)
    assert section.centroid[1].to("mm").magnitude < 0


def test_the_strip_of_a_turned_column_is_left_to_the_engineer() -> None:
    connection = make(30).check()
    assert connection.status == "incomplete"
    assert {r.reason for r in connection.requirements if r.name != "shear" and r.reason} == {"rotated_strip"}


def test_what_a_turned_column_cannot_have() -> None:
    with pytest.raises(NotImplementedError, match="interior one only"):
        make(30, edges={"+x": 100 * mm})
    with pytest.raises(NotImplementedError, match="interior one only"):
        make(30, capital=Capital(b=900 * mm, h=900 * mm, thickness=150 * mm))
    with pytest.raises(ValueError, match="Only a rectangular column"):
        make(30, column=Column("circular", 400 * mm), column_model="equivalent_square")
    with pytest.raises(ValueError, match="Only a rectangular column"):
        make(30, column=WallSupport("end", b=200 * mm))
    with pytest.raises(ValueError, match="finite"):
        make(float("nan"))
    with pytest.raises(NotImplementedError, match="axes of the slab"):
        make(30, reinforcement=StudRails(d_b=10 * mm, s_0=80 * mm, s=100 * mm, n=4, rails_x=3, rails_y=2))
    node = make(30)
    with pytest.raises(NotImplementedError, match="turned column"):
        node.design(system="studs", diameter=10 * mm, f_yt=420 * MPa)
    with pytest.raises(NotImplementedError, match="axes of the slab"):
        node.critical_section(100 * mm)
    # An edge added later is caught by the check.
    node.edges = {"+x": 100 * mm}
    with pytest.raises(NotImplementedError, match="interior one only"):
        node.check()
    node.edges, node.rotation = {}, 30 * mm
    with pytest.raises(TypeError, match="takes an angle"):
        node.check()


def test_the_other_code_says_it_does_not_take_it() -> None:
    with pytest.raises(NotImplementedError, match="turned column is not implemented yet for EN"):
        make(30, concrete=Concrete_EN_1992_2004(name="C30", f_c=30 * MPa)).check()


def test_a_turn_makes_the_results_stale() -> None:
    node = make()
    node.check()
    node.rotation = 20 * deg
    assert not node.is_checked


def test_the_results_show_the_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    node = make(30, moments=(20, 0))
    check, _ = solved(node)
    section = check.governing_section
    assert section.factor("angle").value == pytest.approx(30)
    assert "Turn of the column, degrees" in strength_table(node, section)["Punching strength"]
    assert section_table(node, section)["Value"][5] == 0
    assert "rotation=30°" in repr(node)
    angles: list[float] = []
    monkeypatch.setattr(plt, "show", lambda: angles.extend(getattr(p, "angle", 0.0) for p in plt.gca().patches))
    node.data
    node.plot()
    plt.close("all")
    assert max(angles) == pytest.approx(30)
    assert node.plot_results() is not None
