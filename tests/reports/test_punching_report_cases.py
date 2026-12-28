"""Lines of the punching reports that only some nodes have: pressure, round and polygonal columns, two methods."""

from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

import matplotlib.pyplot as plt
import pytest
from docx import Document
from matplotlib.patches import Polygon, Rectangle

from mento import Capital, Column, PunchingForces, PunchingNode, PunchingSlab
from mento.material import Concrete_ACI_318_19, SteelBar
from mento.plots import punching_check as plots
from mento.reports import punching as views
from mento.reports.punching_doc import PunchingReport, _reason
from mento.units import MPa, cm, ft, kip, kN, kNm, lbf, mm

STUDS = {"system": "studs", "diameter": 10 * mm, "f_yt": 420 * MPa}


def node(steel: SteelBar, column: Any = None, fc: float = 25, V: float = 300, **options: Any) -> PunchingNode:
    force = options.pop("force", None) or PunchingForces(label="U", V_z=V * kN, M_y=15 * kNm)
    slab = PunchingSlab(concrete=Concrete_ACI_318_19(name="C", f_c=fc * MPa), steel_bar=steel, h=250 * mm, c_c=25 * mm)
    slab.set_effective_depth(200 * mm, 200 * mm)
    return PunchingNode(slab, column or Column("rectangular", 40 * cm, 40 * cm), force, **options)


def corner(steel: SteelBar, V: float = 120, M: float = -25) -> PunchingNode:
    """Without a corner method: solved by both."""
    force = PunchingForces(label="U", V_z=V * kN, M_x=M * kNm, M_y=M * kNm)
    return node(steel, force=force, edges={"+x": 0 * mm, "+y": 0 * mm})


def text_of(path: Path) -> str:
    doc = Document(str(path))
    cells = [cell.text for table in doc.tables for row in table.rows for cell in row.cells]
    return "\n".join([p.text for p in doc.paragraphs] + cells)


HEXAGON = Column("regular_polygon", 40 * cm, sides=6)
ROUND = Column("circular", 40 * cm)


@pytest.fixture
def said(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Callable[[], str]:
    """What the views have shown since the last call, Markdown included."""
    monkeypatch.setattr(views, "display", lambda markdown: print(markdown.data))
    return lambda: capsys.readouterr().out


class TestConsole:
    def test_pressure_inside_the_perimeter(self, steel: SteelBar, said: Callable[[], str]) -> None:
        n = node(steel, force=PunchingForces(label="U", V_z=300 * kN, q_u=0.02 * MPa))
        n.check()
        n.results_detailed()
        views.node_data(n)
        text = said()
        assert "$q_u$=20.000 kN/m²" in text
        assert "Pressure inside the perimeter" in text and "Load less the pressure" in text

    def test_pressure_in_imperial_units(self, steel: SteelBar) -> None:
        force = PunchingForces(label="U", V_z=65 * kip, q_u=200 * lbf / ft**2)
        assert views._pressure(force, True) == [("Pressure inside the perimeter", "qu", 200.0, "psf")]

    def test_polygonal_column(self, steel: SteelBar, said: Callable[[], str]) -> None:
        views.node_data(node(steel, HEXAGON, column_model="equivalent_square"))
        text = said()
        assert "6 sides, first vertex on +x" in text and "model `equivalent_square`" in text

    def test_equivalent_square(self, steel: SteelBar, said: Callable[[], str]) -> None:
        node(steel, HEXAGON, column_model="equivalent_square").show_results()
        # A hexagon of 400 mm across its vertices: 3·√3/2·200² = 103 923 mm², a square of 322.371 mm.
        assert "Equivalent square side 322.371 mm" in said()

    def test_round_contour(self, steel: SteelBar, said: Callable[[], str]) -> None:
        n = node(steel, ROUND, column_model="circular_arc")
        n.show_results()
        assert "Research only" in said()
        n.results_detailed()
        assert "exploratory model" in said()

    def test_both_corner_methods(self, steel: SteelBar, said: Callable[[], str]) -> None:
        n = corner(steel)
        n.show_results()
        text = said()
        assert "slab_axes_v11" in text and "principal_axes_421_20" in text
        n.check()
        views.node_results(n)
        text = said()
        assert "- In the slab axes: " in text and "- In the principal axes: " in text

    def test_word_report_of_both_corner_methods(
        self, steel: SteelBar, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        n = corner(steel)
        n.check()
        n.results_detailed_doc()
        (path,) = tmp_path.glob("*.docx")
        text = text_of(path)
        assert "Corner" in text and "In the principal axes" in text

    def test_a_check_without_its_section(self, steel: SteelBar) -> None:
        with pytest.raises(ValueError, match="no section details"):
            views.show_check(replace(node(steel).check().shear, section=None))


class TestFigures:
    def test_columns(self, steel: SteelBar) -> None:
        plan = node(steel, HEXAGON, column_model="equivalent_square").plot_results().axes[0]
        column = next(patch for patch in plan.patches if isinstance(patch, Polygon))
        assert len(column.get_xy()) == 6 + 1
        square = [p for p in plan.patches if isinstance(p, Rectangle) and p.get_width() == pytest.approx(322.371)]
        assert len(square) == 1

    def test_plan_of_the_node(self, steel: SteelBar, monkeypatch: pytest.MonkeyPatch) -> None:
        columns: list[Any] = []
        monkeypatch.setattr(plt, "show", lambda: columns.extend(plt.gca().patches))
        node(steel, HEXAGON, column_model="equivalent_square").plot()
        assert any(isinstance(patch, Polygon) and len(patch.get_xy()) == 6 + 1 for patch in columns)

    def test_what_cannot_be_drawn(self, steel: SteelBar) -> None:
        n = node(steel)
        r = n.check().shear
        bare = replace(r, section=None)
        with pytest.raises(ValueError, match="checked perimeter is required"):
            plots._paths(bare)
        with pytest.raises(ValueError, match="stress gradient is required"):
            plots._signed(bare, [])
        with pytest.raises(ValueError, match="without section data"):
            plots.plot_check(n, bare)
        with pytest.raises(ValueError, match="needs a calculated layout"):
            node(steel, V=100).plot_results(design_options=STUDS)

    def test_corner_labels_need_one_line(self) -> None:
        apart = [([0, 1], [0, 0], [0, 1]), ([2, 3], [0, 0], [1, 2])]
        assert plots._corner_labels(apart) == {}


class TestNote:
    def test_round_column(self, steel: SteelBar, tmp_path: Path) -> None:
        n = node(steel, ROUND, column_model="circular_arc")
        text = text_of(n.punching_results_detailed_doc(tmp_path / "round.docx"))
        assert "Ø 400" in text and "La extensión del método a arcos es experimental." in text

    def test_polygonal_column(self, steel: SteelBar, tmp_path: Path) -> None:
        n = node(steel, HEXAGON, column_model="equivalent_square")
        text = text_of(n.punching_results_detailed_doc(tmp_path / "hexagon.docx"))
        assert "(6 lados)" in text and "Cuadrado de igual área de lado 322,371 mm" in text

    def test_limit_on_the_strength_of_the_concrete(self, steel: SteelBar, tmp_path: Path) -> None:
        text = text_of(node(steel, fc=80).punching_results_detailed_doc(tmp_path / "high.docx"))
        assert "se limita f′c a 68,89 MPa" in text

    def test_corner_methods_that_govern_on_different_sections(self, steel: SteelBar, tmp_path: Path) -> None:
        """One around the capital and the other around the column: the figure can only show one."""
        force = PunchingForces(label="U", V_z=150 * kN, M_x=30 * kNm, M_y=30 * kNm)
        capital = Capital(750 * mm, 750 * mm, 50 * mm)
        n = node(steel, force=force, capital=capital, edges={"+x": 0 * mm, "+y": 0 * mm})
        both = n.check().comparison
        assert [c.section.reference for c in (both.slab_axes, both.principal_axes)] == ["shear_cap", "column"]
        report = PunchingReport("Esquina")
        report.check(n, source="Datos: planilla del proyecto.")
        text = text_of(report.save(tmp_path / "corner.docx"))
        assert "porque las secciones difieren" in text and "planilla del proyecto" in text

    def test_reinforcement_not_required(self, steel: SteelBar, tmp_path: Path) -> None:
        report = PunchingReport("Pernos")
        report.reinforcement(node(steel, V=100), STUDS, context="Losa de azotea.")
        text = text_of(report.save(tmp_path / "none.docx"))
        assert "Losa de azotea." in text and "no exige refuerzo de corte" in text

    def test_reinforcement_rejected(self, steel: SteelBar, tmp_path: Path) -> None:
        report = PunchingReport("Pernos")
        report.reinforcement(node(steel, V=2500), STUDS)
        text = text_of(report.save(tmp_path / "over.docx"))
        assert "Se rechazó la disposición antes del control exterior." in text and "Controles pendientes" in text

    def test_a_layout_with_its_faults(self, steel: SteelBar, tmp_path: Path) -> None:
        report = PunchingReport("Pernos")
        fixed = STUDS | {"lines": 2, "spacing": 150 * mm, "first": 60 * mm}
        report.reinforcement(node(steel, V=700), fixed)
        text = text_of(report.save(tmp_path / "fixed.docx"))
        assert "Detalle rechazado." in text and "Advertencias del cálculo" in text

    def test_tables_and_reasons(self, steel: SteelBar) -> None:
        with pytest.raises(ValueError, match="inconsistent table"):
            PunchingReport("x").table(["a", "b"], [["1"]], [1, 1])
        shear = next(item for item in node(steel).check().requirements if not item.reason)
        assert _reason(shear) == ""
