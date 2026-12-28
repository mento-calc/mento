"""Punching checked against runs of another program.

Marked ``published_example``, with a ``Source:`` paragraph in each docstring; see
``tests/architecture/test_published_examples.py``.
"""

from typing import Any

import pytest

from mento import (
    Column,
    Concrete_EN_1992_2004,
    MPa,
    PunchingForces,
    PunchingNode,
    PunchingSlab,
    SteelBar,
    StirrupGrid,
    kN,
    kNm,
    mm,
)

SQUARE = Column("rectangular", b=500 * mm, h=500 * mm)
ROUND = Column("circular", b=565 * mm)
D = 245.0


def interior(column: Column, V: float, **options: Any) -> PunchingNode:
    """The slab of both runs: 290 mm of C30/37 and B500, 7.54 cm²/m each way at 250 and 240 mm."""
    slab = PunchingSlab(
        concrete=Concrete_EN_1992_2004(name="C30/37", f_c=30 * MPa),
        steel_bar=SteelBar(name="B500", f_y=500 * MPa),
        h=290 * mm,
        c_c=30 * mm,
    )
    slab.set_rebar_x(d_b1=12 * mm, s_b1=150 * mm)
    slab.set_rebar_y(d_b1=12 * mm, s_b1=150 * mm)
    slab.set_effective_depth(d_x=250 * mm, d_y=240 * mm)
    return PunchingNode(slab, column, PunchingForces(label="U", V_z=V * kN, M_y=100 * kNm), **options)


@pytest.mark.published_example
@pytest.mark.parametrize(
    ("column", "V", "u_0", "u_1", "beta", "v_Ed", "ratio"),
    [(SQUARE, 800, 2000, 5079, 1.147, 0.737, 1.464), (ROUND, 750, 1775, 4854, 1.163, 0.733, 1.457)],
    ids=["rectangular", "circular"],
)
def test_an_interior_column_without_reinforcement(
    column: Column, V: float, u_0: float, u_1: float, beta: float, v_Ed: float, ratio: float
) -> None:
    """u0, u1, β of Eqs. (6.41) and (6.42), v_Ed, v_Rd,c, v_Rd,max and the ratio at u1.

    At the face of the column the program works out a β of its own, 1.400 and
    1.445, from a modulus of u0. mento takes there the β of u1, as Eq. (6.53)
    writes it, so that stress is not compared.

    Source: EurocodeApplied.com, "Punching shear design", Eurocode 2, detailed
    reports "Internal rectangular column support" and "Internal circular column
    support" (2026).
    """
    result = interior(column, V).check()
    assert result.shear is not None
    face, basic = result.shear.sections
    assert face.b_0.to("mm").magnitude == pytest.approx(u_0, abs=0.5)
    assert face.v_c.to("MPa").magnitude == pytest.approx(4.224, abs=5e-4)
    assert basic.b_0.to("mm").magnitude == pytest.approx(u_1, abs=1)
    assert basic.factor("beta").value == pytest.approx(beta, abs=6e-4)
    assert basic.factor("k").value == pytest.approx(1.90, abs=5e-3)
    assert basic.factor("rho_l").value == pytest.approx(0.0031, abs=5e-5)
    assert basic.v_u.to("MPa").magnitude == pytest.approx(v_Ed, abs=6e-4)
    assert basic.v_c.to("MPa").magnitude == pytest.approx(0.503, abs=6e-4)
    assert result.shear.DCR == pytest.approx(ratio, rel=1e-3)


@pytest.mark.published_example
@pytest.mark.parametrize(
    ("column", "V", "A_sw", "u_out", "ratio"),
    [(SQUARE, 800, 587, 7440, 0.976), (ROUND, 750, 555, 7070, 0.971)],
    ids=["rectangular", "circular"],
)
def test_the_reinforcement_an_interior_column_asks_for(
    column: Column, V: float, A_sw: float, u_out: float, ratio: float
) -> None:
    """A_sw of a perimeter at 150 mm, f_ywd,ef, u_out and the ratio to 1.5·v_Rd,c.

    Source: EurocodeApplied.com, "Punching shear design", Eurocode 2, detailed
    reports "Internal rectangular column support" and "Internal circular column
    support" (2026).
    """
    rebar = StirrupGrid(d_b=10 * mm, s_0=110 * mm, s=150 * mm, n=4)
    result = interior(column, V, reinforcement=rebar).check()
    assert result.shear is not None
    _, basic, outer = result.shear.sections
    assert basic.factor("A_sw_req").value.to("mm**2").magnitude == pytest.approx(A_sw, abs=0.6)  # type: ignore[union-attr]
    assert basic.factor("f_ywd_ef").value.to("MPa").magnitude == pytest.approx(311.25)  # type: ignore[union-attr]
    assert outer.factor("u_out").value.to("mm").magnitude == pytest.approx(u_out, abs=6)  # type: ignore[union-attr]
    # The steel is past what the cap lets in, so the ratio is the one to 1.5·v_Rd,c.
    assert basic.DCR == pytest.approx(ratio, rel=1e-3)
