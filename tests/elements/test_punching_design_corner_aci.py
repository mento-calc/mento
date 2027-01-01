"""Shear reinforcement of a corner column with no corner method chosen, ACI 318-19."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from docx import Document

from mento import Column, Concrete_ACI_318_19, MPa, PunchingForces, PunchingNode, PunchingSlab, SteelBar, kN, kNm, mm
from mento.punching_results import PunchingDesign
from mento.reports.punching import show_design

SLAB, PRINCIPAL = "slab_axes_v11", "principal_axes_421_20"
STUDS: dict[str, Any] = dict(system="studs", diameter=10 * mm, f_yt=420 * MPa, head=32 * mm, rail_width=25 * mm)


def corner(method: Any = None, *, V: float = 230, M: float = -50, gap: float = 0) -> PunchingNode:
    slab = PunchingSlab(
        concrete=Concrete_ACI_318_19(name="C30", f_c=30 * MPa),
        steel_bar=SteelBar(name="ADN 420", f_y=420 * MPa),
        h=250 * mm,
        c_c=25 * mm,
    )
    return PunchingNode(
        slab,
        Column(shape="rectangular", b=400 * mm, h=400 * mm),
        [
            PunchingForces(label="U1", V_z=V * kN, M_x=M * kNm, M_y=M * kNm),
            PunchingForces(label="U2", V_z=0.5 * V * kN, M_x=0.5 * M * kNm, M_y=0.5 * M * kNm),
        ],
        edges={"+x": gap * mm, "+y": gap * mm},
        corner_method=method,
    )


def same_layout(method: str, design: PunchingDesign) -> PunchingDesign:
    layout = design.layout
    assert layout is not None
    fixed: dict[str, Any] = dict(legs_x=layout.legs_x, legs_y=layout.legs_y, first=layout.first, spacing=layout.spacing)
    return corner(method).design(**STUDS, **fixed, lines=layout.lines)


def test_the_layout_satisfies_both_methods() -> None:
    design = corner().design(**STUDS)
    assert design.status == "sized"
    both = [same_layout(method, design) for method in (SLAB, PRINCIPAL)]
    assert [one.status for one in both] == ["sized", "sized"]
    assert design.bare.DCR == max(one.bare.DCR for one in both)
    assert design.inner_DCR == pytest.approx(max(one.inner_DCR or 0 for one in both))
    assert design.outer is not None and design.corner_bare is not None and design.corner_outer is not None
    assert design.outer.DCR == max(one.outer.DCR for one in both if one.outer)
    for pair, checks in (
        (design.corner_bare, [one.bare for one in both]),
        (design.corner_outer, [one.outer for one in both if one.outer]),
    ):
        assert [pair.slab_axes.DCR, pair.principal_axes.DCR] == [check.DCR for check in checks]


def test_the_worse_method_of_one_section_is_not_enough() -> None:
    """The bare section is worse in the principal axes and the outer one in the slab axes."""
    design, alone = corner().design(**STUDS), corner(PRINCIPAL).design(**STUDS)
    assert corner(SLAB).design(**STUDS).status == "not_required"
    assert design.layout is not None and alone.layout is not None
    assert design.layout.lines > alone.layout.lines
    assert "outer_strength" in same_layout(SLAB, alone).issues
    assert design.bare.section is not None and design.outer is not None and design.outer.section is not None
    assert (design.bare.section.method, design.outer.section.method) == (PRINCIPAL, SLAB)


def test_no_reinforcement_only_where_neither_asks_for_it() -> None:
    design = corner(V=120, M=-20).design(**STUDS)
    assert design.status == "not_required" and design.layout is None
    assert design.corner_bare is not None and not design.corner_bare.different_outcome
    # Sized for one alone, and refused where one is past the stress ceiling.
    assert corner(SLAB, M=50).design(**STUDS).status == "sized"
    refused = corner(M=50).design(**STUDS)
    assert refused.status == "rejected" and "stress_ceiling" in refused.issues
    assert refused.corner_bare is not None and refused.corner_outer is None


def test_a_chosen_method_or_far_edges_compare_nothing() -> None:
    chosen = corner(SLAB, M=50).design(**STUDS)
    assert chosen.corner_bare is None and chosen.corner_outer is None
    far, interior = corner(V=800, M=0, gap=6000).design(**STUDS), corner(SLAB, V=800, M=0, gap=6000).design(**STUDS)
    assert far.corner_bare is None and far.corner_outer is None
    assert far.status == "sized" and far.layout == interior.layout


def test_the_reports_show_both(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    node = corner()
    shown: list[str] = []
    monkeypatch.setattr("mento.reports.punching._show", shown.append)
    show_design(node.design(**STUDS))
    assert "Bare corner by both methods. Slab axes DCR 0.91634, principal axes DCR 1.00427." in shown[0]
    assert "Outer corner by both methods." in shown[0]
    assert node.plot_results(design_options=STUDS) is not None
    document = Document(str(node.punching_results_detailed_doc(tmp_path / "corner.docx", design_options=STUDS)))
    text = "\n".join(p.text for p in document.paragraphs)
    assert "La armadura se dimensiona para cumplir con los dos" in text
    assert "los dos métodos de esquina. Se estudian 6 líneas" in text
    rows = [[cell.text for cell in row.cells] for table in document.tables for row in table.rows]
    assert ["DCR por método", "Ejes de losa", "Ejes principales"] in rows
    assert ["Sin armadura", "0,91634", "1,00427"] in rows
