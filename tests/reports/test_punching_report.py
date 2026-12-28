"""Regression checks for plotted demand, labels and the editable calculation note."""

from dataclasses import replace
import math
from zipfile import ZipFile

import numpy as np
import pytest
from docx import Document
from matplotlib.figure import Figure

from mento import Capital, Column, Opening, PunchingNode, PunchingSlab, PunchingForces
from mento.material import Concrete_ACI_318_19, Concrete_CIRSOC_201_25
from mento.plots.punching_check import _paths, _signed, plot_check
from mento.punching_results import PunchingCheckNotRunError
from mento.units import MPa, mm, cm, kN, kNm, inch, psi, kip


def node(steel, *, circular=False, metric=True, cirsoc=False, forces=None, **options):
    concrete = Concrete_CIRSOC_201_25 if cirsoc else Concrete_ACI_318_19
    unit = mm if metric else inch
    slab = PunchingSlab(
        concrete=concrete(name="C", f_c=25 * MPa if metric else 4000 * psi),
        steel_bar=steel,
        h=(250 if metric else 10) * unit,
        c_c=(25 if metric else 1) * unit,
    )
    d = (200 if metric else 8) * unit
    slab.set_effective_depth(d, d)
    width = 40 * cm if metric else 16 * inch
    if circular:
        options["column_model"] = "circular_arc"
    return PunchingNode(
        slab,
        Column("circular", width) if circular else Column("rectangular", width, width),
        forces or PunchingForces(label="E1", V_z=300 * kN if metric else 65 * kip, M_x=-30 * kNm, M_y=15 * kNm),
        corner_method="slab_axes_v11",
        **options,
    )


@pytest.mark.parametrize("x,y", [("+x", "+y"), ("-x", "+y"), ("+x", "-y"), ("-x", "-y")])
def test_corner_lines_include_both_extrema(steel, x, y):
    n = node(steel, edges={x: 0 * mm, y: 0 * mm})
    pair = n.compare_corner_methods()
    fig = n.plot_results(compare=True)
    assert isinstance(fig, Figure)
    with pytest.raises(PunchingCheckNotRunError):
        _ = n.punching_checks
    plan, chart = fig.axes
    assert {"A", "B", "C"} <= {t.get_text() for t in plan.texts}
    assert [t.get_text()[0] for t in chart.get_xticklabels()] == list("ABC")
    for check, color in [(pair.slab_axes, "#00796f"), (pair.principal_axes, "#365fa8")]:
        lines = [line for line in chart.lines if line.get_color() == color and len(line.get_xdata()) > 1]
        assert len(lines) == 2
        assert max(abs(v) for line in lines for v in line.get_ydata()) == pytest.approx(check.v_u.magnitude)
        assert lines[-1].get_xdata()[-1] == pytest.approx(check.b_0.magnitude)


@pytest.mark.parametrize("edges", [None, {"+y": 0 * mm}, {"-x": 0 * mm, "+y": 0 * mm}])
def test_arc_length_and_oblique_maximum(steel, edges):
    n = node(steel, circular=True, edges=edges)
    r = n.check().shear
    parts = _paths(r)
    assert parts[-1][2][-1] == pytest.approx(r.b_0.magnitude)
    if not edges:
        assert r.b_0.magnitude == pytest.approx(math.tau * 300)
    assert max(np.max(abs(y)) for y in _signed(r, parts)) == pytest.approx(r.v_u.magnitude)
    assert n.plot_results().axes[1].get_xlabel().endswith("(mm)")


def test_holes_do_not_bridge_gaps(steel):
    holes = [Opening("rectangular", x * cm, 0 * mm, b=40 * cm, h=20 * cm) for x in (-80, 80)]
    n = node(steel, openings=holes)
    r = n.check().shear
    assert len(_paths(r)) == 6
    curves = [
        line for line in n.plot_results().axes[1].lines if line.get_color() == "#00796f" and len(line.get_xdata()) > 1
    ]
    assert len(curves) == 6
    assert sum(np.ptp(line.get_xdata()) for line in curves) == pytest.approx(2200)


def test_inconsistent_results_are_rejected(steel):
    n = node(steel)
    r = n.check().shear
    with pytest.raises(ValueError, match="length"):
        plot_check(n, replace(r, b_0=r.b_0 * 1.05))
    damaged = replace(r.section, stress_gradient=(0 * r.section.stress_gradient[0], 0 * r.section.stress_gradient[1]))
    with pytest.raises(ValueError, match="checked field"):
        plot_check(n, replace(r, section=damaged))
    with pytest.raises(ValueError, match="Peak"):
        plot_check(n, replace(r, v_u=r.v_u * 0.5))
    with pytest.raises(ValueError, match="different governing sections"):
        plot_check(n, r, other=node(steel, edges={"+x": 0 * mm}).check().shear)
    with pytest.raises(ValueError, match="comparison or"):
        n.plot_results(compare=True, design_options={})


@pytest.mark.parametrize("metric,cirsoc,unit", [(False, False, "psi"), (True, False, "MPa"), (True, True, "MPa")])
def test_word_equations_tables_and_figures(steel, tmp_path, metric, cirsoc, unit):
    n = node(steel, metric=metric, cirsoc=cirsoc, edges={"-x": 0 * mm, "+y": 0 * mm})
    r = n.check().shear
    original = n.punching_checks
    path = n.punching_results_detailed_doc(tmp_path / "memo.docx", title="Revisión", compare=True)
    assert n.punching_checks is original
    doc = Document(path)
    assert doc.core_properties.title == "Revisión"
    assert len(doc.inline_shapes) == 1
    assert len(doc.tables) == 7
    assert unit in doc.tables[0].cell(0, 2).text
    assert doc.tables[0].cell(1, 4).text == f"{r.DCR:.5f}".replace(".", ",")
    assert [row.cells[0].text for row in doc.tables[-1].rows[1:]] == list("ABC")
    with ZipFile(path) as z:
        xml = z.read("word/document.xml").decode()
        assert xml.count("<m:oMath>") >= 5
        assert "NUMPAGES" in z.read("word/footer1.xml").decode()
        assert "CIRSOC 201-25" in xml if cirsoc else "ACI 318-19" in xml


def _note(n, path):
    doc = Document(n.punching_results_detailed_doc(path))
    found = [t for t in doc.tables if t.cell(0, len(t.columns) - 1).text == "Dictamen"]
    return "\n".join(p.text for p in doc.paragraphs), [[c.text for c in row.cells] for t in found for row in t.rows[1:]]


def _with_bars(n, spacing):
    n.slab.set_rebar_x(d_b1=16 * mm, s_b1=spacing)
    n.slab.set_rebar_y(d_b1=16 * mm, s_b1=spacing)
    return n


def test_note_opens_with_a_connection_that_fails_in_flexure_only(steel, tmp_path):
    n = _with_bars(node(steel, forces=PunchingForces(label="U1", V_z=200 * kN, M_x=90 * kNm)), 40 * cm)
    result = n.check()
    assert result.shear.DCR < 1 < result.governing.DCR
    assert result.governing.name == "moment_flexure"
    text, rows = _note(n, tmp_path / "flexure.docx")
    assert "El nudo no cumple" in text
    assert text.index("El nudo no cumple") < text.index("A corte, la combinación U1 queda dentro")
    row = next(r for r in rows if r[0].startswith("Flexión de la franja, Mx"))
    assert row[4] == f"{result.governing.DCR:.3f}".replace(".", ",")
    assert row[5] == "No cumple"
    assert next(r for r in rows if r[0].startswith("Corte"))[5] == "Cumple"


def test_note_of_a_connection_that_complies(steel, tmp_path):
    n = _with_bars(node(steel, forces=PunchingForces(label="U1", V_z=200 * kN, M_x=20 * kNm)), 15 * cm)
    assert n.check().status == "pass"
    text, rows = _note(n, tmp_path / "pass.docx")
    assert "El nudo cumple a corte sin armadura, a flexión y en armadura mínima" in text
    assert {r[5] for r in rows} == {"Cumple"}


def test_note_says_what_is_missing(steel, tmp_path):
    n = node(steel, forces=PunchingForces(label="U1", V_z=200 * kN))
    assert n.check().status == "incomplete"
    text, rows = _note(n, tmp_path / "missing.docx")
    assert "Dictamen incompleto" in text and "Falta declarar la armadura superior" in text
    assert "El nudo cumple" not in text
    assert "Incompleto" in {r[5] for r in rows}


def test_note_keeps_the_worst_combination_of_each_requirement(steel, tmp_path):
    forces = [PunchingForces(label=f"U{i}", V_z=200 * kN, M_x=m * kNm) for i, m in enumerate((10, 40, 25), 1)]
    n = _with_bars(node(steel, forces=forces), 15 * cm)
    _, rows = _note(n, tmp_path / "worst.docx")
    flexure = [r for r in rows if r[0].startswith("Flexión de la franja, Mx")]
    assert [r[1] for r in flexure] == ["U2"]


def test_note_shows_the_connection_by_both_corner_methods(steel, tmp_path):
    n = _with_bars(
        node(
            steel,
            edges={"-x": 0 * mm, "+y": 0 * mm},
            forces=PunchingForces(label="U", V_z=130 * kN, M_x=-46 * kNm, M_y=44 * kNm),
        ),
        15 * cm,
    )
    n._corner_method = None
    assert n.check().governing.reason == "corner_methods_differ"
    text, rows = _note(n, tmp_path / "corner.docx")
    assert "hay que elegir uno con corner_method" in text
    assert "\nEjes de losa\n" in text and "\nEjes principales\n" in text
    assert [r[5] for r in rows if r[0].startswith("Corte")] == ["Cumple", "No cumple"]


def test_capital_combinations_and_openings(steel, tmp_path):
    n = node(
        steel,
        capital=Capital(1000 * mm, 1000 * mm, 200 * mm),
        openings=[Opening("rectangular", 88 * cm, 0 * cm, b=20 * cm, h=20 * cm)],
        forces=[PunchingForces(label=str(i), V_z=i * kN) for i in (220, 310)],
    )
    doc = Document(n.punching_results_detailed_doc(tmp_path / "cap.docx"))
    assert len(doc.tables[-2].rows) == 5
    assert doc.tables[-1].cell(1, 1).text == "Rectangular"
    assert doc.tables[0].cell(1, 1).text == "310"


def test_fixed_studs_and_report(steel, tmp_path):
    n = node(steel)
    spec = dict(system="studs", diameter=10 * mm, f_yt=420 * MPa, lines=3)
    layout = n.design(**spec).layout
    assert len(n.plot_results(design_options=spec).axes[0].patches) == 2 + layout.lines * layout.legs_per_line
    doc = Document(n.punching_results_detailed_doc(tmp_path / "stud.docx", design_options=spec))
    assert len(doc.inline_shapes) == 2
    assert doc.tables[-1].cell(3, 0).text == "Exterior"
    with pytest.raises(ValueError, match="docx"):
        n.punching_results_detailed_doc(tmp_path / "stud.pdf")
