"""Generate an SI corner review with simultaneous moments. All inputs are synthetic."""

from pathlib import Path

from mento import Column, PunchingForces, PunchingNode, PunchingSlab
from mento.material import Concrete_ACI_318_19, SteelBar
from mento.units import MPa, kN, kNm, mm


def corner() -> PunchingNode:
    """Return a slab with two free edges flush with the column faces."""
    slab = PunchingSlab(
        concrete=Concrete_ACI_318_19(name="C25", f_c=25 * MPa),
        steel_bar=SteelBar(name="S420", f_y=420 * MPa),
        h=250 * mm,
        c_c=25 * mm,
    )
    slab.set_effective_depth(200 * mm, 200 * mm)
    return PunchingNode(
        slab,
        Column("rectangular", 400 * mm, 400 * mm),
        PunchingForces(label="E1", V_z=130 * kN, M_x=-46 * kNm, M_y=-44 * kNm),
        edges={"-x": 0 * mm, "+y": 0 * mm},
        corner_method="slab_axes_v11",
    )


def main() -> None:
    node = corner()
    cases = node.compare_corner_methods()
    for result in (cases.slab_axes, cases.principal_axes):
        assert result.section is not None
        print(result.section.method, f"DCR = {result.DCR:.5f}")
    folder = Path("punching_review")
    folder.mkdir(exist_ok=True)
    fig = node.plot_results(compare=True)
    fig.savefig(folder / "corner.png", dpi=160)
    node.punching_results_detailed_doc(folder / "corner.docx", title="Punzonado en esquina", compare=True)


if __name__ == "__main__":
    main()
