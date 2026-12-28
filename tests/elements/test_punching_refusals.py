"""What the punching check says of data it cannot use, and the small rules around it."""

import math
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest

from mento import Capital, Column, Opening, PunchingForces, PunchingNode, PunchingSlab
from mento._geometry.circles import Quadrants, round_contour
from mento._geometry.contours import rectangle_offset
from mento._geometry.openings import Void
from mento._geometry.regions import region_properties
from mento.codes import ACI_318_19_punching as checker
from mento.codes.aci_318_19 import punching_connection, punching_rules, punching_sections
from mento.codes.aci_318_19.equations.punching import corner_axes_421
from mento.material import Concrete_ACI_318_19, SteelBar
from mento.punching_perimeter import PerimeterFloats
from mento.punching_results import PunchingConnection, _section_check
from mento.units import MPa, cm, kN, mm


def node(steel: SteelBar, column: Any = None, V: float = 300, **options: Any) -> PunchingNode:
    slab = PunchingSlab(
        concrete=Concrete_ACI_318_19(name="H25", f_c=25 * MPa), steel_bar=steel, h=250 * mm, c_c=25 * mm
    )
    slab.set_effective_depth(200 * mm, 200 * mm)
    return PunchingNode(
        slab,
        column or Column("rectangular", b=400 * mm, h=400 * mm),
        PunchingForces(label="U", V_z=V * kN),
        **options,
    )


def shear(n: PunchingNode) -> Any:
    return n.check().shear


class TestGeometry:
    def test_round_contour(self) -> None:
        with pytest.raises(ValueError, match="positive radius"):
            round_contour(300, {"+x": 0})
        with pytest.raises(ValueError, match="Opposite edges"):
            round_contour(300, {"+x": 200, "-x": 200})

    def test_an_arc_projects_on_a_direction(self) -> None:
        arcs = Quadrants(300, (0, 1, 2, 3))
        assert arcs.absolute_moment((1, 0), (0, 0)) == pytest.approx(4 * 300**2)
        with pytest.raises(ValueError, match="nonzero direction"):
            arcs.absolute_moment((0, 0), (0, 0))

    def test_chamfer(self) -> None:
        with pytest.raises(ValueError, match="Chamfer"):
            rectangle_offset(400, 400, 100, corners="round", chamfer=20)
        with pytest.raises(ValueError, match="Chamfer"):
            rectangle_offset(400, 400, 100, corners="straight", chamfer=120)

    def test_an_opening_over_the_centre_casts_no_shadow(self) -> None:
        with pytest.raises(ValueError, match="touches the origin"):
            Void(50, 0, 60, 60).tangents()

    def test_a_region_needs_three_vertices(self) -> None:
        with pytest.raises(ValueError, match="three vertices"):
            region_properties(((0, 0), (1, 0)))


class TestInputs:
    def test_column(self) -> None:
        with pytest.raises(ValueError, match="only to a regular polygon"):
            Column("circular", 40 * cm, sides=6)
        with pytest.raises(ValueError, match="Expected a regular polygon"):
            Column("circular", 40 * cm).polygon_vertices("mm")
        assert repr(Column("regular_polygon", 40 * cm, sides=6)) == "Column(Regular_polygon, d=40.0 cm, sides=6)"

    def test_capital(self) -> None:
        with pytest.raises(ValueError, match="shear_cap or drop_panel"):
            Capital(1 * cm, 1 * cm, 1 * cm, kind="cone")  # type: ignore[arg-type]

    def test_column_model(self, steel: SteelBar) -> None:
        with pytest.raises(ValueError, match="Unknown column_model"):
            node(steel, Column("circular", 40 * cm), column_model="square")

    def test_each_effective_depth_goes_back_to_the_bars_on_its_own(self, steel: SteelBar) -> None:
        slab = node(steel).slab
        slab.set_rebar_x(d_b1=16 * mm, s_b1=150 * mm)
        slab.set_rebar_y(d_b1=16 * mm, s_b1=150 * mm)
        slab.clear_effective_depth("x")
        x, y = slab.d_x.to(mm).magnitude, slab.d_y.to(mm).magnitude
        assert x != 200 and y == 200
        slab.set_effective_depth(200 * mm, 200 * mm)
        slab.clear_effective_depth("y")
        assert slab.d_x.to(mm).magnitude == 200 and slab.d_y.to(mm).magnitude != 200
        with pytest.raises(ValueError, match="x, y or both"):
            slab.clear_effective_depth("z")  # type: ignore[arg-type]

    def test_perimeters_of_a_node_with_a_capital(self, steel: SteelBar) -> None:
        with pytest.raises(NotImplementedError, match="changes of depth"):
            node(steel, capital=Capital(1 * cm, 1 * cm, 1 * cm)).fitting_perimeters(100 * mm)


class TestCheck:
    def test_one_combination(self, steel: SteelBar) -> None:
        n = node(steel)
        assert checker.check_punching(n, n.forces[0]).DCR == shear(n).DCR

    def test_a_code_without_capitals_or_openings_says_so(self, steel: SteelBar) -> None:
        assert checker.supported_geometry(plain := node(steel)) is plain
        with pytest.raises(NotImplementedError, match="capital"):
            checker.supported_geometry(node(steel, capital=Capital(100 * cm, 100 * cm, 10 * cm)))
        hole = Opening("circular", 100 * cm, 0 * cm, diameter=10 * cm)
        with pytest.raises(NotImplementedError, match="opening"):
            checker.supported_geometry(node(steel, openings=[hole]))

    def test_effective_depth_inside_the_slab(self, steel: SteelBar) -> None:
        n = node(steel)
        n.slab.h = 190 * mm
        with pytest.raises(ValueError, match="between zero and slab thickness"):
            n.check()

    def test_a_column_that_changes_shape_drops_its_model(self, steel: SteelBar) -> None:
        n = node(steel, Column("circular", 40 * cm), column_model="equivalent_square")
        n.column = Column("rectangular", 40 * cm, 40 * cm)
        with pytest.raises(ValueError, match="without a column_model"):
            n.check()

    def test_no_perimeter_fits(self, steel: SteelBar, monkeypatch: pytest.MonkeyPatch) -> None:
        n = node(steel)
        monkeypatch.setattr(PunchingNode, "fitting_perimeters", lambda self, offset: ())
        with pytest.raises(ValueError, match="No fitting perimeter"):
            n.check()

    def test_the_section_under_the_check(self, steel: SteelBar) -> None:
        n = node(steel)
        p: PerimeterFloats = n.fitting_perimeters(100 * mm)[0].floats("mm")
        with pytest.raises(ValueError, match="one continuous perimeter"):
            checker._section_check(n, n.forces[0], replace(p, pieces=2), (p.length,))
        with pytest.raises(ValueError, match="system's row"):
            checker._section_check(n, n.forces[0], p, (p.length,), outer_capacity=1.0, outer_row="b")
        with pytest.raises(ValueError, match="Non-finite"):
            checker._section_check(n, n.forces[0], replace(p, vertices=((math.nan, 0.0),)), (p.length,))

    def test_principal_axes_of_a_line(self) -> None:
        with pytest.raises(ValueError, match="Degenerate"):
            corner_axes_421(1.0, 0.0, 0.0, ((0, 0), (0, 1)))

    def test_steel_of_the_strip(self, steel: SteelBar) -> None:
        n = node(steel)
        check = shear(n)
        n.slab.steel_bar = SimpleNamespace(f_y=0 * MPa)  # type: ignore[assignment]
        with pytest.raises(ValueError, match="positive yield strength"):
            punching_connection._strip_checks(n, check, check.section, "x", 0 * kN * mm)

    def test_grades_of_stirrups(self) -> None:
        with pytest.raises(ValueError, match="only available for the CIRSOC"):
            punching_rules._aci_steel(False, False, 420.0, 10.0, "ADN 420")
        assert punching_rules._cirsoc_steel(False, 220.0, 10.0, None)[1] == "AL 220"

    def test_a_pitch_that_rounds_to_nothing(self, steel: SteelBar) -> None:
        """The thinnest bar there is would need its lines closer than the schedule can write them."""
        found = node(steel, V=700).design(system="stirrups", diameter=0.03 * mm, f_yt=420 * MPa, legs_x=2, legs_y=2)
        assert (found.status, found.issues) == ("rejected", ("shaft_interference",))
        assert found.s_max.to(mm).magnitude < 0.01


class TestSpecialSections:
    def test_lengths(self, steel: SteelBar) -> None:
        panel = Capital(200 * cm, 200 * cm, 10 * cm, kind="drop_panel")
        with pytest.raises(ValueError, match="required span"):
            node(steel, capital=panel).check()

    def test_opening_of_a_shape_it_does_not_know(self, steel: SteelBar) -> None:
        hole = Opening("circular", 100 * cm, 0 * cm, diameter=10 * cm)
        hole.shape = "oval"  # type: ignore[assignment]
        with pytest.raises(ValueError, match="Unknown opening shape"):
            node(steel, openings=[hole]).check()

    def test_thickening(self, steel: SteelBar) -> None:
        with pytest.raises(ValueError, match="beyond both column dimensions"):
            node(steel, capital=Capital(40 * cm, 80 * cm, 10 * cm)).check()
        cone = Capital(80 * cm, 80 * cm, 10 * cm)
        cone.kind = "cone"  # type: ignore[assignment]
        with pytest.raises(ValueError, match="Unknown thickening"):
            node(steel, capital=cone).check()
        panel = Capital(200 * cm, 200 * cm, 10 * cm, kind="drop_panel", span_x=500 * cm, span_y=500 * cm)
        with pytest.raises(NotImplementedError, match="clipped drop panel"):
            node(steel, capital=panel, edges={"+x": 10 * cm}).check()

    def test_a_perimeter_the_openings_undo(self, steel: SteelBar) -> None:
        p = node(steel).fitting_perimeters(100 * mm)[0].floats("mm")
        everything = Void(0, 0, 400, 400)
        with pytest.raises(ValueError, match="remaining loaded area"):
            punching_sections._effective(p, [everything], ())
        # Shadows from three sides leave the middle of one, which has no inertia across.
        sides = [Void(-300, 0, 20, 300), Void(0, 300, 290, 20), Void(0, -300, 290, 20)]
        with pytest.raises(ValueError, match="Degenerate resisting perimeter"):
            punching_sections._effective(p, sides, (1, 2, 3))

    def test_no_candidate_fits(self, steel: SteelBar) -> None:
        n = node(steel)
        n.free_edge_subsets = lambda: ()  # type: ignore[method-assign]
        with pytest.raises(ValueError, match="No fitting critical perimeter"):
            punching_sections._candidates(n, "mm", (400, 400), (0, 0), {}, 200)


class TestResults:
    def test_a_connection_without_requirements(self, steel: SteelBar) -> None:
        with pytest.raises(ValueError, match="at least one applicable"):
            PunchingConnection.from_checks(shear(node(steel)), ())

    def test_a_check_without_its_section(self, steel: SteelBar) -> None:
        with pytest.raises(ValueError, match="no section details"):
            _section_check(replace(shear(node(steel)), section=None, details=None))

    def test_lines_of_a_layout(self, steel: SteelBar) -> None:
        layout = node(steel).design(system="studs", diameter=10 * mm, f_yt=420 * MPa, lines=3).layout
        assert layout is not None and len(list(layout.centers(2))) == layout.legs_per_line
        with pytest.raises(ValueError, match="valid line index"):
            next(layout.centers(3))
