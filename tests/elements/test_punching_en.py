"""Punching to EN 1992-1-1, checked against values worked by hand.

The two cases of another program are in ``tests/validation/test_punching_validated.py``.

A 290 mm slab of C30/37 with Ø12/150 both ways, d = 245 mm, unless a test says
otherwise. Contours with round corners are polylines: a length is good to 1e-4.
"""

from __future__ import annotations

from math import hypot, pi, sqrt
from typing import Any

import matplotlib.pyplot as plt
import pytest

import mento
from mento import (
    Capital,
    Column,
    Concrete_EN_1992_2004,
    MPa,
    Opening,
    PunchingForces,
    PunchingNode,
    PunchingSlab,
    SteelBar,
    StirrupGrid,
    StirrupStrips,
    StudRails,
    WallSupport,
    kN,
    kNm,
    mm,
)
from mento.codes.EN_1992_2004_punching import check_punching_EN_1992_2004
from mento.punching_results import PunchingConnection, PunchingSectionCheck
from mento.reports import punching as reports

D = 245.0
V_RD_C = 0.50345  # v_min, over the 0.479 of Eq. (6.47)
F_YWD_EF = 250 + 0.25 * D


def slab(**options: Any) -> PunchingSlab:
    found = PunchingSlab(
        concrete=Concrete_EN_1992_2004(name="C30/37", f_c=30 * MPa),
        steel_bar=SteelBar(name="B500", f_y=500 * MPa),
        h=options.get("h", 290) * mm,
        c_c=30 * mm,
    )
    found.set_rebar_x(d_b1=12 * mm, s_b1=150 * mm)
    found.set_rebar_y(d_b1=12 * mm, s_b1=150 * mm)
    found.set_effective_depth(d_x=options.get("d_x", 250) * mm, d_y=options.get("d_y", 240) * mm)
    return found


def rectangle(b: float, h: float) -> Column:
    return Column("rectangular", b=b * mm, h=h * mm)


def load(V: float, M_x: float = 0, M_y: float = 0, **options: Any) -> PunchingForces:
    return PunchingForces(label=options.pop("label", "U"), V_z=V * kN, M_x=M_x * kNm, M_y=M_y * kNm, **options)


def node(support: Any = None, forces: Any = None, *sides: str, **options: Any) -> PunchingNode:
    """A node, with the free edges named flush with the column."""
    edges = {side: 0 * mm for side in sides}
    on = options.pop("slab", None) or slab()
    return PunchingNode(on, support or rectangle(500, 500), forces or load(800, M_y=100), edges=edges, **options)


def grid(n: int = 5, s: float = 125, s_0: float = 110, d_b: float = 10, **options: Any) -> StirrupGrid:
    return StirrupGrid(d_b=d_b * mm, s_0=s_0 * mm, s=s * mm, n=n, **options)


def strips(n: int = 4, legs: int = 4, s: float = 150, s_0: float = 110, **options: Any) -> StirrupStrips:
    return StirrupStrips(d_b=10 * mm, s_0=s_0 * mm, s=s * mm, n=n, legs_x=legs, legs_y=legs, **options)


def grid_of_studs(rails: int) -> StudRails:
    return StudRails(d_b=12 * mm, s_0=110 * mm, s=150 * mm, n=2, rails_x=rails, rails_y=rails)


def number(value: Any) -> float:
    """A quantity in N, mm and MPa, or a plain number."""
    if isinstance(value, (int, float)):
        return float(value)
    unit = "MPa" if value.check("[pressure]") else "mm" if value.check("[length]") else "mm**2"
    return float(value.to(unit).magnitude)


def sections(result: PunchingConnection) -> tuple[PunchingSectionCheck, ...]:
    assert result.shear is not None
    return result.shear.sections


def status(result: PunchingConnection) -> dict[str, str]:
    return {item.name: item.status for item in result.requirements if item.load_index is None}


# --- β -----------------------------------------------------------------------


class TestInterior:
    def test_two_moments_add_up_by_the_root_of_the_squares(self) -> None:
        one, two = (sections(node(None, load(800, M_x, 100)).check())[1] for M_x in (0, 75))
        assert two.factor("beta").value - 1 == pytest.approx(1.25 * (one.factor("beta").value - 1))

    def test_each_moment_takes_the_side_along_its_eccentricity(self) -> None:
        """M_x moves the load along y: c1 is the side along y."""
        basic = sections(node(rectangle(600, 400), load(500, 40, 40)).check())[1]
        assert basic.factor("k_x").value == pytest.approx(0.45 + 0.15 * (400 / 600 - 0.5) / 0.5)
        assert basic.factor("k_y").value == pytest.approx(0.65)
        # Eq. (6.41): c1²/2 + c1·c2 + 4·c2·d + 16·d² + 2π·d·c1.
        for key, c_1, c_2 in (("W_x", 400, 600), ("W_y", 600, 400)):
            W = c_1**2 / 2 + c_1 * c_2 + 4 * c_2 * D + 16 * D**2 + 2 * pi * D * c_1
            assert number(basic.factor(key).value) == pytest.approx(W, rel=2e-4)

    def test_without_moments_it_takes_the_approximate_factor(self) -> None:
        basic = sections(node(None, load(500)).check())[1]
        factor = basic.factor("beta")
        assert (factor.value, factor.clause) == (1.15, "Fig. 6.21N")
        assert "k_x" not in {item.key for item in basic.factors}

    def test_an_opening_shortens_the_perimeter_and_moves_its_centroid(self) -> None:
        hole = Opening("rectangular", x=700 * mm, y=0 * mm, b=300 * mm, h=300 * mm)
        whole, cut = (
            sections(node(rectangle(400, 400), load(500, 0, 1), openings=found).check()) for found in ([], [hole])
        )
        # The tangents go through the corners (550, ±150): 2·200·150/550 at the face and 2·690·150/550 at u1.
        assert number(whole[0].b_0) - number(cut[0].b_0) == pytest.approx(2 * 200 * 150 / 550, rel=1e-3)
        lost = 2 * 690 * 150 / 550
        assert number(whole[1].b_0) - number(cut[1].b_0) == pytest.approx(lost, rel=1e-3)
        x_g = -690 * lost / number(cut[1].b_0)
        assert number(cut[1].x_g) == pytest.approx(x_g, rel=1e-3)
        W = number(cut[1].factor("W_y").value)
        # The load stays at the axis of the column and the moment moves it 2 mm more.
        beta = 1 + 0.6 * (2 - x_g) * number(cut[1].b_0) / W
        assert cut[1].factor("beta").value == pytest.approx(beta, rel=1e-3)

    def test_an_opening_past_6d_does_not_count(self) -> None:
        def cut(face: float) -> float:
            hole = Opening("rectangular", x=(200 + face + 150) * mm, y=0 * mm, b=300 * mm, h=300 * mm)
            return number(sections(node(rectangle(400, 400), load(500), openings=[hole]).check())[1].b_0)

        assert cut(6 * D - 1) < cut(6 * D + 1) == pytest.approx(1600 + 4 * pi * D, rel=1e-4)

    def test_the_pressure_inside_u_1_is_taken_off_there_only(self) -> None:
        q = 0.05
        face, basic = sections(node(None, load(800, q_u=q * MPa)).check())
        enclosed = 500**2 + 4 * 500 * 2 * D + pi * (2 * D) ** 2
        assert basic.V.to("kN").magnitude == pytest.approx(800 - q * enclosed / 1e3, rel=1e-4)
        assert face.V.to("kN").magnitude == 800
        with pytest.raises(ValueError, match="takes the whole punching load"):
            node(None, load(80, q_u=0.5 * MPa)).check()

    def test_an_opening_can_ask_for_more_than_the_approximate_factor(self) -> None:
        holes = [Opening("rectangular", x=500 * mm, y=y * mm, b=200 * mm, h=300 * mm) for y in (-300, 0, 300)]
        factor = sections(node(rectangle(400, 400), load(300), openings=holes).check())[1].factor("beta")
        assert factor.value > 1.15 and factor.clause == "§6.4.3"

    @pytest.mark.parametrize("M_y", [-100, 100])
    def test_an_opening_never_lowers_the_eccentricity(self, M_y: float) -> None:
        """It moves the centroid away from itself: where that helps, the whole perimeter's centroid counts."""
        hole = Opening("rectangular", x=900 * mm, y=0 * mm, b=300 * mm, h=300 * mm)
        basic = sections(node(None, load(800, 0, M_y), openings=[hole]).check())[1]
        x_g, e = number(basic.x_g), M_y * 1e3 / 800
        assert x_g < 0
        counted = max(abs(e), abs(e - x_g))
        W = number(basic.factor("W_y").value)
        assert basic.factor("beta").value == pytest.approx(1 + 0.6 * counted * number(basic.b_0) / W)


class TestBases:
    """§6.4.4(2): under the pressure of the soil a perimeter closer than 2d can govern."""

    @pytest.mark.parametrize(
        ("side", "h", "d_x", "V"), [(2300, 500, 442, 1500), (2800, 700, 642, 2500), (3500, 600, 542, 3000)]
    )
    def test_the_worst_perimeter_from_the_face_to_2d(self, side: float, h: float, d_x: float, V: float) -> None:
        q, d = V * 1e3 / side**2, d_x - 8
        case = node(rectangle(400, 400), load(V, 0, 60, q_u=q * MPa), slab=slab(h=h, d_x=d_x, d_y=d_x - 16))
        control = sections(case.check())[1]
        assert control.symbols == {"perimeter": "u", "capacity": "vRd"}
        assert D < number(control.offset) < 2 * d

        rho = pi * 36 / 150 / sqrt(d_x * (d_x - 16))
        k = 1 + sqrt(200 / d)
        v_Rd_c = max(0.12 * k * (100 * rho * 30) ** (1 / 3), 0.035 * k**1.5 * sqrt(30))

        def ratio(a: float) -> float:
            """Eqs. (6.50) and (6.51), with W of Eq. (6.41) for a perimeter at a."""
            u = 1600 + 2 * pi * a
            net = V * 1e3 - q * (400**2 + 1600 * a + pi * a**2)
            W = 400**2 / 2 + 400**2 + 2 * 400 * a + 4 * a**2 + pi * a * 400
            return (1 + 0.6 * 60e6 / net * u / W) * net / (u * d) / (v_Rd_c * 2 * d / a)

        worst = max(ratio(2 * d * n / 500) for n in range(1, 501))
        assert control.DCR == pytest.approx(worst, rel=2e-3)
        assert control.factor("closeness").value == pytest.approx(2 * d / number(control.offset))

    def test_the_load_on_a_slab_leaves_the_basic_one(self) -> None:
        control = sections(node(None, load(800, M_y=100, q_u=0.015 * MPa)).check())[1]
        assert number(control.offset) == 2 * D and control.symbols == {}

    def test_no_resistance_with_reinforcement_closer_than_2d(self) -> None:
        with pytest.raises(NotImplementedError, match="closer than 2d"):
            node(None, load(1500, 0, 50, q_u=0.3 * MPa), reinforcement=grid(5)).check()

    def test_past_the_reinforcement_the_pressure_can_take_it_all(self) -> None:
        outer = sections(node(None, load(700, q_u=0.02 * MPa), reinforcement=grid(30)).check())[2]
        assert number(outer.v_u) == outer.DCR == 0


C_1, C_2 = 400.0, 600.0  # square to the free edge and along it
U_EDGE = C_2 + 2 * C_1 + 2 * pi * D
U_EDGE_RED = C_2 + C_1 + 2 * pi * D  # half of C_1 is under 1.5d


class TestFreeEdges:
    def test_a_load_toward_the_slab(self) -> None:
        """Eq. (6.44): u1/u1* and only the moment along the edge."""
        face, basic = sections(node(rectangle(C_1, C_2), load(300, 30, -50), "+x").check())
        assert number(face.b_0) == pytest.approx(C_2 + 3 * D)
        assert number(basic.b_0) == pytest.approx(U_EDGE, rel=1e-4)
        assert number(basic.factor("u_red").value) == pytest.approx(U_EDGE_RED, rel=1e-4)
        # Eq. (6.45).
        W = C_2**2 / 4 + C_1 * C_2 + 4 * C_1 * D + 8 * D**2 + pi * D * C_2
        assert number(basic.factor("W_x").value) == pytest.approx(W, rel=2e-4)
        beta = U_EDGE / U_EDGE_RED + 0.525 * (30e6 / 300e3) * U_EDGE / W
        assert basic.factor("beta").value == pytest.approx(beta, rel=2e-4)
        assert "k_y" not in {item.key for item in basic.factors}

    def test_how_far_inward_it_leans_does_not_matter(self) -> None:
        betas = [
            sections(node(rectangle(C_1, C_2), load(300, 1, M_y), "+x").check())[1].factor("beta").value
            for M_y in (0, -5, -80)
        ]
        assert betas == pytest.approx([betas[0]] * 3)

    def test_a_load_toward_the_outside(self) -> None:
        """Eq. (6.39), with the moment about the centroid of the open perimeter."""
        r = 2 * D
        x_g = (pi * r * -(C_1 / 2 + 2 * r / pi) + C_2 * -(C_1 / 2 + r)) / U_EDGE
        basic = sections(node(rectangle(C_1, C_2), load(300, 0, 60), "+x").check())[1]
        assert number(basic.x_g) == pytest.approx(x_g, rel=1e-3)
        e = 60e6 / 300e3 - x_g
        assert basic.M_y.to("kN*m").magnitude == pytest.approx(300 * e / 1e3, rel=1e-3)
        beta = 1 + 0.5 * e * U_EDGE / number(basic.factor("W_y").value)
        assert basic.factor("beta").value == pytest.approx(beta, rel=1e-3)
        assert beta > 2

    @pytest.mark.parametrize("side", ["+x", "-x", "+y", "-y"])
    @pytest.mark.parametrize("outward", [40, -40])
    def test_every_edge_reads_the_same(self, side: str, outward: float) -> None:
        sign = 1 if side[0] == "+" else -1
        if side[1] == "x":
            case = node(rectangle(C_1, C_2), load(300, 20, sign * outward), side)
        else:
            case = node(rectangle(C_2, C_1), load(300, sign * outward, 20), side)
        first = node(rectangle(C_1, C_2), load(300, 20, outward), "+x")
        assert case.check().shear.DCR == pytest.approx(first.check().shear.DCR)  # type: ignore[union-attr]

    def test_a_corner(self) -> None:
        """Eq. (6.46): u1/u1*, whatever the moments toward the slab."""
        face, basic = sections(node(rectangle(C_1, C_2), load(200, 40, -40), "+x", "-y").check())
        assert number(face.b_0) == pytest.approx(3 * D)
        u_1, u_red = C_1 + C_2 + pi * D, C_1 / 2 + C_2 / 2 + pi * D
        assert number(basic.b_0) == pytest.approx(u_1, rel=1e-4)
        assert basic.factor("beta").value == pytest.approx(u_1 / u_red, rel=1e-4)
        one_out = sections(node(rectangle(C_1, C_2), load(200, -40, -40), "+x", "-y").check())[1]
        assert one_out.factor("beta").value > 2
        assert {"k_x", "k_y"} <= {item.key for item in one_out.factors}

    @pytest.mark.parametrize(("sides", "beta"), [(("+x",), 1.4), (("+x", "+y"), 1.5)])
    def test_the_approximate_factor_when_no_moments_are_given(self, sides: tuple[str, ...], beta: float) -> None:
        assert sections(node(rectangle(400, 400), load(200), *sides).check())[1].factor("beta").value == beta

    def test_a_circle_at_an_edge_counts_at_its_face_as_the_square_of_its_perimeter(self) -> None:
        face, _ = sections(node(Column("circular", b=300 * mm), load(200, 0, -20), "+x").check())
        a = pi * 300 / 4
        assert number(face.b_0) == pytest.approx(a + min(3 * D, 2 * a), rel=1e-4)

    def test_openings_that_leave_no_reduced_perimeter(self) -> None:
        holes = [
            Opening("rectangular", x=x * mm, y=y * mm, b=b * mm, h=h * mm)
            for x, y, b, h in ((-450, 0, 300, 5000), (-100, 900, 400, 300), (-100, -900, 400, 300))
        ]
        with pytest.raises(ValueError, match="u1\\*"):
            node(rectangle(400, 400), load(200, 0, -20), "+x", openings=holes).check()

    def test_openings_take_out_of_the_face_only_what_counts(self) -> None:
        """Two openings hide both sides up to the edge, and 50 mm at each end of the back."""
        holes = [Opening("rectangular", x=0 * mm, y=y * mm, b=800 * mm, h=100 * mm) for y in (-350, 350)]
        face = sections(node(rectangle(400, 400), load(100), "+x", openings=holes).check())[0]
        assert number(face.b_0) == pytest.approx(300)

    def test_nothing_left_at_the_face(self) -> None:
        holes = [
            Opening("rectangular", x=-900 * mm, y=0 * mm, b=100 * mm, h=1500 * mm),
            Opening("rectangular", x=0 * mm, y=900 * mm, b=1500 * mm, h=100 * mm),
        ]
        column = Column("circular", b=1600 * mm)
        with pytest.raises(ValueError, match="nothing of the perimeter at the face"):
            node(column, load(100), "+x", openings=holes).check()


class TestCapital:
    def test_a_small_capital_leaves_only_its_own_perimeter(self) -> None:
        capital = Capital(b=900 * mm, h=900 * mm, thickness=150 * mm)
        found = sections(node(rectangle(400, 400), load(500, 0, 40), capital=capital).check())
        assert [(item.around, round(number(item.offset))) for item in found] == [
            ("support", 0),
            ("capital", 0),
            ("capital", 490),
        ]
        assert number(found[0].d) == D + 150
        assert found[0].factor("beta").value == found[2].factor("beta").value

    def test_a_wide_capital_is_checked_inside_too(self) -> None:
        capital = Capital(b=2400 * mm, h=2400 * mm, thickness=150 * mm)
        inside = sections(node(rectangle(400, 400), load(500, 0, 40), capital=capital).check())[1]
        d = D + 150
        assert (inside.around, number(inside.offset)) == ("support", 2 * d)
        assert number(inside.b_0) == pytest.approx(1600 + 4 * pi * d, rel=1e-4)
        rho = sqrt(12**2 * pi / 4 / 150 / (250 + 150) * 12**2 * pi / 4 / 150 / (240 + 150))
        assert inside.factor("rho_l").value == pytest.approx(rho)

    def test_a_thin_capital_is_checked_at_its_depth_even_past_its_end(self) -> None:
        """l_H = 500 mm, over 2·h_H and under 2(d + h_H)."""
        thin = Capital(b=1500 * mm, h=1500 * mm, thickness=50 * mm)
        inside = sections(node(None, load(900), capital=thin).check())[1]
        d = D + 50
        assert (inside.around, number(inside.offset), number(inside.d)) == ("support", 2 * d, d)
        assert number(inside.b_0) == pytest.approx(2000 + 4 * pi * d, rel=1e-4)
        assert inside.DCR > 1


class TestLongSupports:
    """Jiménez Montoya, Hormigón Armado, 15th ed., §22.13.1 c): the corners carry the shear."""

    def test_a_long_column_counts_from_its_corners(self) -> None:
        face, basic = sections(node(rectangle(1200, 300), load(500, 0, 40)).check())
        assert number(basic.b_0) == pytest.approx(4 * (300 + 150) + 4 * pi * D, rel=1e-4)
        assert len(basic.contour) == 2
        assert number(face.b_0) == pytest.approx(4 * (300 + 150))

    def test_its_reinforcement_counts_from_the_corners_too(self) -> None:
        """300 mm of each long side at every corner: 900 mm in the middle do not count."""
        long = rectangle(1500, 300)
        rebar = StirrupStrips(d_b=10 * mm, s_0=110 * mm, s=150 * mm, n=4, legs_x=4, legs_y=10)
        basic = sections(node(long, load(800, 0, 100), reinforcement=rebar).check())[1]
        # Of the ten legs of a long face, 750, 583, 417... from the axis, the four past 450.
        assert number(basic.factor("A_sw").value) == pytest.approx((2 * 4 + 2 * 4) * pi * 25)
        outer = sections(node(long, load(800, 0, 100), reinforcement=grid(2, s=180, s_0=120)).check())[2]
        whole = 2 * (1500 + 300) + 8 * 300 + 2 * pi * 1.5 * D
        assert number(outer.b_0) == pytest.approx(whole - 2 * 900, rel=1e-4)

    def test_twice_as_long_counts_whole(self) -> None:
        basic = sections(node(rectangle(600, 300), load(500, 0, 40)).check())[1]
        assert number(basic.b_0) == pytest.approx(1800 + 4 * pi * D, rel=1e-4)

    def test_both_directions_and_the_end_at_an_edge(self) -> None:
        lying, standing = (
            sections(node(column, load(500, *moments)).check())[1]
            for column, moments in ((rectangle(1200, 300), (0, 40)), (rectangle(300, 1200), (40, 0)))
        )
        assert lying.DCR == pytest.approx(standing.DCR)
        # The end by the edge has no corners there: the inner ones count what the four would.
        for side in ("+x", "-x"):
            basic = sections(node(rectangle(1200, 300), load(300), side).check())[1]
            assert number(basic.b_0) == pytest.approx(300 + 2 * 600 + 2 * pi * D, rel=1e-4)

    def test_the_end_of_a_wall(self) -> None:
        face, basic = sections(node(WallSupport("end", b=250 * mm), load(250)).check())
        assert number(face.b_0) == pytest.approx(250 + 2 * 250)
        assert number(basic.b_0) == pytest.approx(250 + 2 * 250 + 2 * pi * D, rel=1e-4)
        factor = basic.factor("beta")
        assert (factor.value, factor.clause) == (1.35, "Fig. 6.21N")

    def test_a_thick_wall_loses_the_middle_of_its_end(self) -> None:
        basic = sections(node(WallSupport("end", b=1000 * mm), load(250)).check())[1]
        assert number(basic.b_0) == pytest.approx(4 * 343 + 2 * pi * D, rel=1e-4)

    def test_the_corner_of_a_wall(self) -> None:
        face, basic = sections(node(WallSupport("corner", b=250 * mm), load(150)).check())
        assert number(face.b_0) == pytest.approx(2 * 250)
        assert number(basic.b_0) == pytest.approx(2 * 250 + pi * D, rel=1e-4)
        assert basic.factor("beta").value == 1.2

    def test_a_declared_stretch_is_kept(self) -> None:
        basic = sections(node(WallSupport("end", b=250 * mm, l=100 * mm), load(250)).check())[1]
        assert number(basic.b_0) == pytest.approx(250 + 2 * 100 + 2 * pi * D, rel=1e-4)

    def test_a_wall_takes_the_load_alone(self) -> None:
        for forces in (load(250, M_y=1), load(250, q_u=0.01 * MPa)):
            with pytest.raises(NotImplementedError, match="punching load alone"):
                node(WallSupport("end", b=250 * mm), forces).check()

    def test_a_wall_with_no_stretch_has_no_section_of_its_own(self) -> None:
        case = node(WallSupport("end", b=250 * mm), load(250))
        assert case.check().shear is not None
        assert case.column.l is None  # type: ignore[union-attr]
        with pytest.raises(ValueError, match="no l"):
            case.critical_section(490 * mm)


class TestRefusals:
    def test_loads_it_cannot_check(self) -> None:
        with pytest.raises(ValueError, match="carries no vertical load"):
            node(None, load(0, M_y=50)).check()
        with pytest.raises(NotImplementedError, match="Reversed punching"):
            node(None, load(-100)).check()

    def test_geometry_it_cannot_check(self) -> None:
        with pytest.raises(ValueError, match="column_model"):
            node(Column("circular", b=500 * mm), column_model="circular_arc").check()

    def test_a_slab_thinner_than_its_depth(self) -> None:
        case = node()
        case.slab.h = 240 * mm
        with pytest.raises(ValueError, match="less than the slab thickness"):
            case.check()

    def test_openings_that_take_the_whole_perimeter(self) -> None:
        holes = [
            Opening("rectangular", x=x * mm, y=y * mm, b=b * mm, h=h * mm)
            for x, y, b, h in ((-350, 0, 100, 800), (350, 0, 100, 800), (0, -350, 800, 100), (0, 350, 800, 100))
        ]
        with pytest.raises(ValueError, match="open"):
            node(rectangle(400, 400), load(200), openings=holes).check()

    @pytest.mark.parametrize(("f_y", "error"), [(500, TypeError), (500 * mm, TypeError), (0 * MPa, ValueError)])
    def test_a_strength_that_is_not_one(self, f_y: Any, error: type[Exception]) -> None:
        with pytest.raises(error, match="f_y"):
            grid(f_y=f_y)

    def test_a_gap_belongs_to_the_round_contour(self) -> None:
        with pytest.raises(ValueError, match="round contour"):
            node(reinforcement=grid()).outer_section(lambda d: 1.5 * d, gap=2 * D)

    def test_one_combination_by_itself(self) -> None:
        case = node(None, [load(800, M_y=100, label="A"), load(700, label="B")])
        case.check()
        alone = check_punching_EN_1992_2004(case, case.forces[1])  # type: ignore[index]
        assert (alone.label, alone.DCR) == ("B", case.punching_checks[1].DCR)

    def test_views_of_a_stress_that_changes_along_the_section(self) -> None:
        case = node()
        with pytest.raises(NotImplementedError, match="Use plot"):
            case.plot_results()
        with pytest.raises(NotImplementedError, match="results_detailed_doc"):
            case.punching_results_detailed_doc("note.docx")


# --- With reinforcement ------------------------------------------------------


class TestReinforcement:
    def test_strips_break_the_outer_perimeter(self) -> None:
        """Fig. 6.22 B: past 2d between the ends of two strips the contour goes on d beyond each."""
        outer = sections(node(reinforcement=strips(4)).check())[2]
        # Half a turn of two eighths and the front at each strip, plus d on each side.
        assert number(outer.b_0) == pytest.approx(4 * (500 + pi / 2 * 1.5 * D + 2 * D), rel=1e-4)
        assert len(outer.contour) == 4

    def test_short_strips_keep_it_whole(self) -> None:
        outer = sections(node(reinforcement=strips(2)).check())[2]
        diagonal = hypot(260, 260)
        assert diagonal < 2 * D
        assert number(outer.b_0) == pytest.approx(4 * (500 + diagonal) + 2 * pi * 1.5 * D, rel=1e-4)

    def test_more_rows_of_a_grid_lengthen_it(self) -> None:
        outer = sections(node(reinforcement=grid(5)).check())[2]
        assert number(outer.b_0) == pytest.approx(4 * 2 * (250 + 110 + 4 * 125) + 2 * pi * 1.5 * D, rel=1e-4)

    def test_strips_at_an_edge_and_a_corner(self) -> None:
        r = 1.5 * D
        for sides, moments, parts in ((("+x",), (0, -50), 3), (("+x", "-y"), (50, -50), 2)):
            case = node(rectangle(400, 400), load(200, *moments), *sides, reinforcement=strips(4))
            outer = sections(case.check())[2]
            ends = {3: 3 * 400 + 2 * pi * r / 2 + 4 * D, 2: 2 * 400 + pi * r / 2 + 2 * D}[parts]
            assert number(outer.b_0) == pytest.approx(ends, rel=2e-3)
            assert len(outer.contour) == parts

    def test_the_steel_of_a_row_and_what_it_resists(self) -> None:
        """Thin and wide apart, so that Eq. (6.52) is under its cap."""
        rebar = StudRails(d_b=6 * mm, s_0=100 * mm, s=180 * mm, n=3, rails_x=3, rails_y=3)
        basic = sections(node(None, load(650, 0, 50), reinforcement=rebar).check())[1]
        A_sw = 12 * pi * 36 / 4
        assert number(basic.factor("A_sw").value) == pytest.approx(A_sw)
        u_1 = 2000 + 4 * pi * D
        assert number(basic.v_c) == pytest.approx(0.75 * V_RD_C + 1.5 * A_sw * F_YWD_EF / (180 * u_1), rel=1e-4)
        assert basic.symbols["capacity"] == "vRd,cs"

    def test_the_steel_has_its_own_strength(self) -> None:
        basic = sections(node(reinforcement=grid(f_y=300 * MPa)).check())[1]
        assert number(basic.factor("f_ywd_ef").value) == pytest.approx(300 / 1.15)

    def test_the_bars_of_the_stirrups_count_as_flexural_steel(self) -> None:
        """Ø12 bars, four a direction, past u1 and anchored, over 500 + 6d."""
        bars = {"d_b_long": 12 * mm, "l_long": 1500 * mm}
        _, basic, outer = sections(node(reinforcement=strips(4, **bars)).check())
        extra = 4 * pi * 36 / (500 + 6 * D)
        base = pi * 36 / 150
        rho = sqrt((base + extra) / 250 * (base + extra) / 240)
        assert basic.factor("rho_l").value == pytest.approx(rho)
        assert basic.factor("rho_l").value >= outer.factor("rho_l").value

    def test_bars_too_short_to_anchor_past_u_1_do_not_count(self) -> None:
        bars = {"d_b_long": 12 * mm, "l_long": 750 * mm}
        _, basic, outer = sections(node(reinforcement=strips(4, **bars)).check())
        plain = pi * 36 / 150 / sqrt(250 * 240)
        assert basic.factor("rho_l").value == pytest.approx(plain)
        assert outer.factor("rho_l").value == pytest.approx(plain)

    def test_the_rules_of_9_4_3(self) -> None:
        good = node(reinforcement=grid(5)).check()
        assert good.status == "pass"
        assert set(status(good).values()) == {"pass"}
        assert set(status(good)) == {
            "slab_depth",
            "first_row_near",
            "first_row_far",
            "rows",
            "radial_spacing",
            "tangential_spacing",
            "tangential_spacing_outside",
            "leg_area",
        }

    @pytest.mark.parametrize(
        ("rebar", "name"),
        [
            (grid(3, s_0=60), "first_row_near"),
            (grid(3, s_0=140), "first_row_far"),
            (strips(1), "rows"),
            (grid(3, s=200, s_0=120), "radial_spacing"),
            (strips(3, legs=2), "tangential_spacing"),
            (strips(5, legs=2), "tangential_spacing_outside"),
            (grid(4, s=180, s_0=120, d_b=4), "leg_area"),
        ],
    )
    def test_each_rule_fails_by_itself(self, rebar: Any, name: str) -> None:
        result = node(None, load(200, 0, 10), reinforcement=rebar).check()
        failed = {key for key, value in status(result).items() if value == "fail"}
        assert name in failed and failed <= {name, "tangential_spacing"}
        assert result.status == "fail" and result.governing.name in failed

    @pytest.mark.parametrize(
        ("options", "corner"),
        [
            ({"rails_x": 1, "rails_y": 1}, (510, 510)),
            ({"rails_x": 2, "rails_y": 4, "width_x": 100 * mm}, (510 - 400, 510 - 50)),
        ],
    )
    def test_the_first_row_goes_all_around(self, options: dict[str, Any], corner: tuple[float, float]) -> None:
        """What is between the strips of two faces counts as well."""
        rebar = StudRails(d_b=20 * mm, s_0=110 * mm, s=150 * mm, n=2, **options)
        result = node(rectangle(800, 800), load(300), reinforcement=rebar).check()
        rule = next(item for item in result.requirements if item.name == "tangential_spacing")
        assert number(rule.demand) == pytest.approx(hypot(*corner))
        assert rule.status == "fail"

    def test_what_is_out_of_the_perimeter_needs_no_legs(self) -> None:
        """The way to a free edge, the shadow of an opening and the middle of a long column."""
        rebar = StudRails(d_b=12 * mm, s_0=110 * mm, s=150 * mm, n=2, rails_x=3, rails_y=3)
        edge = node(rectangle(400, 400), load(100, 0, -5), "+x", reinforcement=rebar).check()
        assert status(edge)["tangential_spacing"] == "pass"
        hole = Opening("rectangular", x=430 * mm, y=0 * mm, b=250 * mm, h=440 * mm)
        beside = node(None, load(300), openings=[hole], reinforcement=grid_of_studs(4)).check()
        assert status(beside)["tangential_spacing"] == "pass"
        ends = StudRails(d_b=12 * mm, s_0=110 * mm, s=150 * mm, n=2, rails_x=2, rails_y=5)
        assert status(node(rectangle(2000, 300), load(300), reinforcement=ends).check())["tangential_spacing"] == "pass"

    @pytest.mark.parametrize(("s", "across", "verdict"), [(180, 74, "fail"), (185, 0, "pass")])
    def test_around_a_circle_the_nearest_leg_counts(self, s: float, across: float, verdict: str) -> None:
        """The first square is 740 mm wide, in five parts with 180 mm and in four, one leg on each axis, with 185."""
        case = node(Column("circular", b=500 * mm), load(300), reinforcement=grid(2, s=s, s_0=120))
        rule = next(item for item in case.check().requirements if item.name == "first_row_far")
        assert number(rule.demand) == pytest.approx(hypot(370, across) - 250)
        assert rule.status == verdict

    def test_a_thin_slab_takes_no_reinforcement(self) -> None:
        thin = slab(h=190, d_x=150, d_y=140)
        rebar = grid(3, s=100, s_0=60)
        assert status(node(None, load(200), slab=thin, reinforcement=rebar).check())["slab_depth"] == "fail"


class TestDesign:
    def size(self, case: PunchingNode, system: Any = "stirrup_grid", **options: Any) -> Any:
        return case.design(system=system, diameter=10 * mm, f_yt=500 * MPa, **options)

    def test_nothing_to_size(self) -> None:
        found = self.size(node(None, load(300, 0, 10)))
        assert (found.status, found.reinforcement) == ("not_required", None)

    @pytest.mark.parametrize("system", ["stirrup_grid", "stirrups", "studs"])
    def test_what_it_sizes_passes_the_check(self, system: str) -> None:
        case = node(None, load(700, 0, 50))
        found = self.size(case, system)
        assert found.status == "sized" and found.issues == ()
        assert case.reinforcement is None
        again = node(None, load(700, 0, 50), reinforcement=found.reinforcement).check()
        assert again.status == found.reinforced.status == "pass"
        # One row less would leave the outer perimeter short, unless two are the least there can be.
        rows, _, ratio = found.trials[-1]
        assert rows == found.reinforcement.n and ratio == found.outer.DCR <= 1
        assert all(DCR > 1 for *_, DCR in found.trials[:-1])
        assert number(found.reinforcement.s) == 180 and number(found.reinforcement.s_0) == 120

    @pytest.mark.parametrize("system", ["stirrup_grid", "stirrups", "studs"])
    def test_around_a_circle_the_first_row_comes_closer(self, system: str) -> None:
        found = self.size(node(Column("circular", b=500 * mm), load(620, 0, 40)), system)
        assert found.status == "sized", found.issues
        assert number(found.reinforcement.s_0) in (100, 110, 120)

    def test_around_a_circle_a_first_row_asked_for_too_far(self) -> None:
        found = self.size(node(Column("circular", b=500 * mm), load(620, 0, 40)), first=120 * mm)
        assert (found.status, found.issues) == ("rejected", ("first_row_far",))

    def test_a_long_column(self) -> None:
        found = self.size(node(rectangle(1500, 300), load(750, 0, 60)))
        assert found.status == "sized" and found.reinforced.status == "pass"

    def test_a_thin_bar_closes_the_rows(self) -> None:
        found = node(None, load(700, 0, 50)).design(system="studs", diameter=6 * mm, f_yt=500 * MPa)
        assert found.status == "sized"
        assert found.A_v_provided >= found.A_v_required
        assert number(found.A_v_provided) > 12 * pi * 9  # more than three rails a face

    def test_strips_have_a_limit_that_the_grid_does_not(self) -> None:
        """Their outer perimeter stops growing once it breaks."""
        case = node()
        crossed, square = self.size(case, "stirrups"), self.size(case)
        assert (crossed.status, crossed.issues) == ("rejected", ("outer_strength",))
        assert len(crossed.trials) == 3
        assert square.status == "sized" and square.reinforcement.n == 3

    def test_what_no_reinforcement_can_carry(self) -> None:
        found = self.size(node(None, load(1000, 0, 100)))
        assert (found.status, found.issues) == ("rejected", ("reinforced_ceiling",))
        found = self.size(node(rectangle(200, 200), load(1200)))
        assert found.issues == ("stress_ceiling", "reinforced_ceiling")

    def test_the_users_own_choices(self) -> None:
        found = self.size(
            node(None, load(700, 0, 50)),
            "stirrups",
            legs_x=6,
            legs_y=4,
            first=100 * mm,
            spacing=150 * mm,
            lines=4,
        )
        rebar = found.reinforcement
        assert (rebar.legs_x, rebar.legs_y, rebar.n) == (6, 4, 4)
        assert (number(rebar.s_0), number(rebar.s)) == (100, 150)
        assert len(found.trials) == 1

    def test_a_choice_that_does_not_carry_the_load(self) -> None:
        found = node(None, load(780, 0, 100)).design(
            system="studs", diameter=6 * mm, f_yt=500 * MPa, legs_x=2, legs_y=2, spacing=180 * mm, lines=2
        )
        assert found.status == "rejected"
        assert {"insufficient_strength", "outer_strength", "tangential_spacing"} <= set(found.issues)

    def test_lines_are_sized_even_where_none_is_needed(self) -> None:
        assert self.size(node(None, load(300)), lines=2).status == "sized"

    @pytest.mark.parametrize(
        ("options", "error", "match"),
        [
            ({"system": "circles"}, ValueError, "stirrup_grid"),
            ({"legs_x": 4}, ValueError, "legs_x"),
            ({"head": 30 * mm}, ValueError, "head"),
            ({"lines": 1}, ValueError, "lines"),
            ({"max_lines": 1.5}, ValueError, "max_lines"),
            ({"system": "stirrups", "legs_x": 3}, ValueError, "even"),
            ({"system": "studs", "legs_y": 1}, ValueError, "2 or more"),
            ({"spacing": 100}, TypeError, "spacing"),
            ({"first": 5 * kN}, TypeError, "first"),
        ],
    )
    def test_what_it_refuses(self, options: dict[str, Any], error: type[Exception], match: str) -> None:
        options = {"system": "stirrup_grid", **options}
        with pytest.raises(error, match=match):
            self.size(node(), **options)


# --- What the node shows -----------------------------------------------------


class TestReports:
    @pytest.fixture
    def shown(self, monkeypatch: pytest.MonkeyPatch) -> list[str]:
        texts: list[str] = []
        monkeypatch.setattr(reports, "_show", texts.append)
        return texts

    def test_the_names_of_each_perimeter(self, shown: list[str]) -> None:
        case = node(reinforcement=grid(3, s=180, s_0=120))
        case.check()
        case.results
        text = "\n".join(shown)
        for words in ("u0 = 200.0 cm: vEd = 1.87 MPa, vRd,max", "vRd,cs = 0.76 MPa", "uout = 814.9 cm", "complies"):
            assert words in text
        assert "Only punching is checked here" in text

    def test_show_results_has_no_stress_diagram_to_show(self, shown: list[str]) -> None:
        node().show_results()
        assert "vRd,c = 0.5 MPa" in "\n".join(shown)

    def test_the_tables(self, capsys: pytest.CaptureFixture[str]) -> None:
        case = node(reinforcement=grid(5))
        case.check()
        case.results_detailed()
        text = capsys.readouterr().out
        assert "Inertia" not in text and "Where it is" not in text and "Slab around the column" not in text
        for words in ("β (§6.4.3)", "W1,y (Eq. (6.40))   25947.2  cm²", "0.00308", "Spacing between legs, outer rows"):
            assert words in text
        assert "-0 " not in text

    def test_the_detailing_table(self) -> None:
        case = node(reinforcement=grid(3, s=180, s_0=125))
        case.check()
        table = reports.detailing_table(case)
        assert table is not None
        rows = {row[0]: row[1:] for row in zip(*table.values(), strict=True)}
        assert rows["First row from the face"] == ("§9.4.3(4)", "cm", 12.5, 7.35, 12.25, "❌")
        assert rows["Rows of reinforcement"] == ("§9.4.3(1)", "", 3, 2, "", "✅")
        assert rows["Spacing between rows"] == ("§9.4.3(1)", "cm", 18, "", 18.38, "✅")
        # The three rows are within 2d: there are no outer ones.
        assert "Spacing between legs, outer rows" not in rows

    def test_the_verdict_names_the_detailing(self, shown: list[str]) -> None:
        case = node(None, load(200, 0, 10), reinforcement=grid(3, s_0=140))
        case.check()
        case.results
        assert "the detailing of the reinforcement is out of its limits" in "\n".join(shown)

    def test_a_node_without_reinforcement_has_no_detailing(self) -> None:
        case = node()
        case.check()
        assert reports.detailing_table(case) is None

    def test_the_word_document_in_spanish(self, tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        from docx import Document

        monkeypatch.chdir(tmp_path)
        mento.set_language("es")
        case = node(reinforcement=grid(3, s=180, s_0=120))
        case.check()
        case.results_detailed_doc()
        (path,) = tmp_path.glob("*.docx")
        cells = [cell.text for table in Document(str(path)).tables for row in table.rows for cell in row.cells]
        for words in ("Primera fila desde la cara", "Artículo", "§9.4.3(4)", "Armadura que necesita una fila"):
            assert words in cells

    @pytest.mark.parametrize("stretch", [None, 300 * mm])
    def test_the_data_of_a_wall(self, shown: list[str], stretch: Any) -> None:
        node(WallSupport("end", b=250 * mm, l=stretch), load(250)).data
        assert ("rule of the design code" in shown[0]) == (stretch is None)

    def test_the_plan(self, monkeypatch: pytest.MonkeyPatch) -> None:
        seen: list[list[str]] = []
        monkeypatch.setattr(plt, "show", lambda: seen.append(plt.gca().get_legend_handles_labels()[1]))
        for case in (node(), node(WallSupport("corner", b=250 * mm), load(150))):
            case.check()
            case.plot()
        assert "DCR 1.46" in seen[0]
        assert "Critical section" in seen[1]

    def test_the_design(self, shown: list[str]) -> None:
        for V in (800, 1000):
            found = node(None, load(V, 0, 100)).design(system="stirrup_grid", diameter=10 * mm, f_yt=500 * MPa)
            reports.show_design(found)
        assert "stirrups Ø10 in a square grid; 3 rows every 18.0 cm" in shown[0]
        assert "reinforced_ceiling" in shown[1]


class TestFarFreeEdge:
    """An edge the slab reaches metres away changes nothing."""

    def test_long_column(self) -> None:
        alone = node(rectangle(400, 1200), load(500)).check().shear
        for distance in (1000, 6000):
            case = PunchingNode(slab(), rectangle(400, 1200), load(500), edges={"+y": distance * mm})
            assert case.check().shear.DCR == pytest.approx(alone.DCR, rel=1e-9)

    @pytest.mark.parametrize("rebar", [strips(), grid_of_studs(3)])
    def test_section_past_the_reinforcement(self, rebar: Any) -> None:
        def outer(distance: float | None) -> float:
            edges = None if distance is None else {"+x": distance * mm}
            case = PunchingNode(slab(), rectangle(400, 400), load(500), edges=edges, reinforcement=rebar)
            return case.outer_section(lambda d: 1.5 * d, corner_style="round", gap=2 * D).properties.b_0

        assert outer(6000) == pytest.approx(outer(None), rel=1e-9)
        assert outer(300) < outer(None)
