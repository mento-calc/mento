"""Plan view of a punching node.

The drawing used to sit next to :class:`~mento.punching.PunchingNode` itself,
which made the punching module part matplotlib. Phase 3 of the architecture
roadmap moves it here; ``PunchingNode.plot()`` stays as a one-line delegation,
so nothing calling it changes.

A module function taking the node, the same shape the design-code modules use.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.transforms import Affine2D

from mento.column import WallSupport
from mento.punching_results import envelope_punching

if TYPE_CHECKING:
    from mento.punching import PunchingNode


def _wall_rectangles(wall: WallSupport, extent: float) -> list[tuple[float, float, float, float]]:
    """The walls in plan as (x, y, width, height) in cm, cut at the edge of the drawing.

    An end faces +x; a corner has its outer vertex at the origin and its walls
    towards -x and -y.
    """
    b = wall.b.to("cm").magnitude
    if wall.kind == "end":
        return [(-extent, -b / 2, extent, b)]
    return [(-extent, -b, extent, b), (-b, -extent, b, extent - b)]


def _draw_reinforcement(node: "PunchingNode", ax: Any) -> None:
    """The legs, the hairpins or rails that join them and the longitudinal bars."""
    layout = node.reinforcement_layout()

    def line(a: tuple[float, float], b: tuple[float, float], **style: Any) -> None:
        ax.plot([a[0] / 10, b[0] / 10], [a[1] / 10, b[1] / 10], solid_capstyle="round", zorder=5, **style)

    for number, bar in enumerate(bar for bar in layout.bars if bar.layer == "top"):
        line(bar.start, bar.end, color="#6b8fb3", linewidth=0.8, label="Longitudinal bars" if number == 0 else None)
    for a, b in layout.links:
        line(a, b, color="#1f4e79", linewidth=2)
    for a, b in layout.rails:
        line(a, b, color="#8c8c8c", linewidth=4)
    legs = [leg for row in layout.rows for leg in row]
    ax.plot(
        [x / 10 for x, _ in legs],
        [y / 10 for _, y in legs],
        marker="o",
        markersize=4.5,
        color="#1f4e79",
        linestyle="none",
        label="Studs" if layout.rails else "Stirrup legs",
        zorder=6,
    )


def _draw_critical_sections(node: "PunchingNode", ax: Any) -> None:
    """The sections of the governing combination, the one that governs in red, as they were checked."""
    check = envelope_punching(node.punching_checks)
    for section in check.sections:
        governs = section is check.governing_section
        for number, line in enumerate(section.contour):
            ax.plot(
                [point.x.to("cm").magnitude for point in line],
                [point.y.to("cm").magnitude for point in line],
                color="#c00000" if governs else "#7f7f7f",
                linewidth=2 if governs else 1.5,
                linestyle="--",
                label="Critical section" if governs and number == 0 else None,
                zorder=7,
            )
    if check.governing_section.J_x is None:
        # One stress all along the section: the ratio goes with its name.
        ax.plot([], [], linestyle="none", label=f"DCR {check.governing_section.DCR:.2f}")
        return
    point = check.governing_section.critical_point
    ax.plot(
        point.x.to("cm").magnitude,
        point.y.to("cm").magnitude,
        marker="o",
        markersize=7,
        color="#c00000",
        linestyle="none",
        label=f"DCR {check.governing_section.DCR:.2f}",
        zorder=8,
    )


def plot_punching_node(self: "PunchingNode") -> None:
    """Plan view: column or wall, capital, openings, free edges and shear reinforcement."""
    d = self.slab.d_avg.to("cm").magnitude
    col = self.column

    b_col = col.b.to("cm").magnitude
    h_col = col.h.to("cm").magnitude if not isinstance(col, WallSupport) and col.shape == "rectangular" else b_col

    extent = max(5 * d, 3 * max(b_col, h_col), 30)

    # Slab boundary: a free edge sits at its distance from the column face;
    # a side with none runs on to the edge of the view.
    edges = {side: distance.to("cm").magnitude for side, distance in self.edges.items()}
    face = {} if isinstance(col, WallSupport) else col.face_distances("cm")
    x_slab_max = face["+x"] + edges["+x"] if "+x" in edges else extent
    x_slab_min = -(face["-x"] + edges["-x"]) if "-x" in edges else -extent
    y_slab_max = face["+y"] + edges["+y"] if "+y" in edges else extent
    y_slab_min = -(face["-y"] + edges["-y"]) if "-y" in edges else -extent

    fig, ax = plt.subplots(figsize=(7, 7))
    ax.set_facecolor("white")

    # Slab background — exact slab area only, RGB(227, 227, 227)
    slab_bg = mpatches.Rectangle(
        (x_slab_min, y_slab_min),
        x_slab_max - x_slab_min,
        y_slab_max - y_slab_min,
        linewidth=0,
        facecolor="#e3e3e3",
        zorder=1,
    )
    ax.add_patch(slab_bg)

    # Free edge lines — dark blue, drawn only along the slab boundary
    _EDGE_COLOR = "#003399"
    _EDGE_LW = 2.5
    edge_lines = {
        "+x": ([x_slab_max, x_slab_max], [y_slab_min, y_slab_max]),
        "-x": ([x_slab_min, x_slab_min], [y_slab_min, y_slab_max]),
        "+y": ([x_slab_min, x_slab_max], [y_slab_max, y_slab_max]),
        "-y": ([x_slab_min, x_slab_max], [y_slab_min, y_slab_min]),
    }
    for i, side in enumerate(edges):
        xs, ys = edge_lines[side]
        ax.plot(
            xs,
            ys,
            color=_EDGE_COLOR,
            linewidth=_EDGE_LW,
            solid_capstyle="butt",
            label="Free edge" if i == 0 else None,
            zorder=6,
        )

    # Capital — clipped to the actual slab boundary
    if self.capital is not None:
        cap_b = self.capital.b.to("cm").magnitude
        cap_h = self.capital.h.to("cm").magnitude
        cx0 = max(-cap_b / 2, x_slab_min)
        cy0 = max(-cap_h / 2, y_slab_min)
        cx1 = min(cap_b / 2, x_slab_max)
        cy1 = min(cap_h / 2, y_slab_max)
        if cx1 > cx0 and cy1 > cy0:
            cap_patch = mpatches.Rectangle(
                (cx0, cy0),
                cx1 - cx0,
                cy1 - cy0,
                linewidth=1.5,
                edgecolor="#555555",
                facecolor="#c0c0c0",
                linestyle="--",
                zorder=3,
                label="Capital",
            )
            ax.add_patch(cap_patch)

    # Column — medium gray (lighter than old #404040, darker than slab)
    style: dict[str, Any] = {"linewidth": 2, "edgecolor": "black", "facecolor": "#808080", "zorder": 4}
    patches: list[mpatches.Patch]
    if isinstance(col, WallSupport):
        patches = [
            mpatches.Rectangle((x, y), width, height, **style) for x, y, width, height in _wall_rectangles(col, extent)
        ]
    elif col.shape == "rectangular":
        turn = self.rotation.to("degree").magnitude
        patches = [
            mpatches.Rectangle((-b_col / 2, -h_col / 2), b_col, h_col, angle=turn, rotation_point="center", **style)
        ]
    elif col.shape == "regular_polygon":
        patches = [mpatches.Polygon(list(col.polygon_vertices("cm")), **style)]
    else:
        patches = [mpatches.Circle((0, 0), b_col / 2, **style)]
    for patch in patches:
        ax.add_patch(patch)

    # Openings — white fill + border + diagonal X (no hatch)
    _OP_COLOR = "#009431"
    for i, opening in enumerate(self.openings):
        ox = opening.x.to("cm").magnitude
        oy = opening.y.to("cm").magnitude
        label = "Opening" if i == 0 else None

        if opening.shape == "rectangular":
            ob = opening.b.to("cm").magnitude
            oh = opening.h.to("cm").magnitude
            turned = Affine2D().rotate_deg_around(ox, oy, opening.rotation.to("degree").magnitude) + ax.transData
            ax.add_patch(
                mpatches.Rectangle(
                    (ox - ob / 2, oy - oh / 2),
                    ob,
                    oh,
                    transform=turned,
                    linewidth=1.5,
                    edgecolor=_OP_COLOR,
                    facecolor="white",
                    zorder=5,
                    label=label,
                )
            )
            # X from corner to corner
            ax.plot(
                [ox - ob / 2, ox + ob / 2],
                [oy - oh / 2, oy + oh / 2],
                transform=turned,
                color=_OP_COLOR,
                linewidth=1.2,
                zorder=6,
            )
            ax.plot(
                [ox - ob / 2, ox + ob / 2],
                [oy + oh / 2, oy - oh / 2],
                transform=turned,
                color=_OP_COLOR,
                linewidth=1.2,
                zorder=6,
            )
        else:
            od = opening.diameter.to("cm").magnitude
            ax.add_patch(
                mpatches.Circle(
                    (ox, oy),
                    od / 2,
                    linewidth=1.5,
                    edgecolor=_OP_COLOR,
                    facecolor="white",
                    zorder=5,
                    label=label,
                )
            )
            # X spanning the bounding box of the circle
            r = od / 2
            ax.plot([ox - r, ox + r], [oy - r, oy + r], color=_OP_COLOR, linewidth=1.2, zorder=6)
            ax.plot([ox - r, ox + r], [oy + r, oy - r], color=_OP_COLOR, linewidth=1.2, zorder=6)

    if self.reinforcement is not None:
        _draw_reinforcement(self, ax)
    if self.is_checked:
        _draw_critical_sections(self, ax)

    ax.set_xlim(-extent * 1.1, extent * 1.1)
    ax.set_ylim(-extent * 1.1, extent * 1.1)
    ax.set_aspect("equal")
    ax.set_xlabel("x [cm]")
    ax.set_ylabel("y [cm]")
    free = f", free edges {', '.join(edges)}" if edges else ""
    support = f"{col.kind.capitalize()} of Wall" if isinstance(col, WallSupport) else f"{col.shape.capitalize()} Column"
    ax.set_title(f"Punching Node — {support}{free}")
    ax.grid(True, alpha=0.3, zorder=0)

    handles, labels = ax.get_legend_handles_labels()
    if handles:
        ax.legend(loc="upper right", fontsize=9)

    plt.tight_layout()
    plt.show()
    plt.close("all")
