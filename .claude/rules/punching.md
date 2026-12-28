---
paths:
  - "mento/punching*.py"
  - "mento/column.py"
  - "mento/codes/**/*punching*"
  - "mento/reports/punching.py"
  - "mento/plots/punching.py"
  - "tests/**/*punching*"
  - "docs/architecture/punching-roadmap.md"
---

# punching

- `PunchingSlab` takes `(concrete, steel_bar, h, c_c, outer_direction="x")`. Plan and status: [docs/architecture/punching-roadmap.md](docs/architecture/punching-roadmap.md).
- The top reinforcement is declared as bars, and `d` and ρ are **derived** from it — position 1 is the base mat, position 3 the extra bars over the column:
  ```python
  slab.set_rebar_x(d_b1=12*mm, s_b1=15*cm, d_b3=16*mm, s_b3=15*cm)
  slab.set_rebar_y(d_b1=12*mm, s_b1=15*cm)
  slab.d_x, slab.d_y, slab.d_avg, slab.rho_x, slab.rho_y, slab.rho_l, slab.A_s_x
  ```
- `rho_x` / `rho_y` / `d_avg` are read-only. `slab.d_avg = ...` raises; use `slab.set_effective_depth(d_x=..., d_y=...)`, which re-derives ρ against the depths it sets.
- With no bars declared, the depths fall back to a two-mat Ø16 / #5 layout (so `d_avg = h - c_c - 16 mm`) and `rho_x`/`rho_y` are `None`, not zero.
- `slab.data` / `node.data` render the inputs as Markdown (delegate to `mento/reports/punching.py`), like `beam.data`.
- The slab is checked through `PunchingNode(slab, column, forces, openings=None, capital=None, *, edges=None, column_model=None, corner_method=None, reinforcement=None)`. `Column` describes the shape only (`"rectangular"`, `"circular"`, `"regular_polygon"`). Free edges are on the node: `edges={"+x": 0*cm, "-y": 20*cm}`, distances from the **face** of the column, on any side.
- The support can also be a `WallSupport(kind="end" | "corner", b, l)`: the end or outer corner of a long wall. Its coordinates start at the middle of the end face (wall towards -x) or at the outer vertex (walls towards -x and -y). Without `l` the stretch is the design code's. EN checks it; ACI refuses it, and so does `design()`.
- Actions are `PunchingForces(label, V_z, M_x, M_y, q_u)` at the axis of the column: `M_x > 0` loads the +y side and `M_y > 0` the +x side. The check carries them to the centroid of each section. See `docs/source/user_guide/local_axes.rst`.
- `node.check()` returns a frozen `PunchingConnection`: shear, flexural transfer and minimum reinforcement, each with its status. Under EN it returns the shear and, with a declared `reinforcement`, the detailing of §9.4.3 (`load_index` is `None` there, and `reason` `detailing` or `one_row`). At a corner under ACI without a `corner_method`, `check()` solves the connection by both (`by_method`, and the shear in `comparison`): their common status, or `incomplete` with reason `corner_methods_differ`.
- **EN 1992-1-1** (`mento/codes/EN_1992_2004_punching.py`, `..._design.py`): shapely contours with round corners, one stress per perimeter, so `PunchingCheck.section` is `None` and the result comes in `details`, a `PunchingSectionCheck` with `J_x` to `J_xy` as `None` and its own `symbols`. The ACI-shaped views (`plot_results`, `punching_results_detailed_doc`) refuse it. How it reads the code is in `docs/source/theory/punching_en_1992_2004.rst`: keep the two together. Its `design()` also takes `system="stirrup_grid"` and circular columns and openings, and gives `reinforcement` and `reinforced`.
- `DesignCode.punching_scope` says whether a code checks `"walls"` and a declared `"reinforcement"`.
- Under ACI, `node.design()` sizes studs or stirrups for a rectangular column without openings or capital. By a free edge the legs need `edge_cover` (the slab's `c_c` by default, 20.5.1.3.6) from the widest of shank, `head` and `rail_width`: issue `edge_cover`, or status `incomplete` with the undeclared sizes in `missing`. An undeclared head counts as a round one of 10 times the shank area, only to refuse. With the sizes known the outer legs move in from the edge (`layout.spans`), at the same places as `reinforcement_layout()`; without them they stay flush with the column. It refuses a node with a declared `reinforcement`.
- `node.results`, `results_detailed(force=None)` and `results_detailed_doc(force=None)` read `PunchingCheck.sections`, one `PunchingSectionCheck` per critical section (built from the `PunchingSection` of the checker), and close with what flexure and minimum steel give. Labels are English and need an entry in `mento/i18n.py`.
- Results belong to the node as it was: `node.is_checked` turns `False` when anything the check read changes, and `punching_checks` then raises `PunchingCheckNotRunError`.
- **Two geometries, on purpose.** `mento/_geometry/` is closed form and is what `check()` uses. `mento/punching_geometry.py` (shapely) serves the placement of reinforcement, the section past it and the walls, through `mento/punching_placement.py`. `tests/elements/test_punching_union.py` holds them to the same numbers: add a case there when either changes.
- `node.critical_section(offset, around="support" | "capital", corner_style, opening_reach)` returns the shortest contour's properties in plain mm floats, coordinates from the column axis. The offset, the corner style and the reach are the code's, so the caller passes them; `node.section_depth(around)` is the depth of each section and `node.critical_sections(offset)` all of them.
- `reinforcement=StudRails | StirrupStrips | StirrupGrid` (`mento/punching_rebar.py`): pint in, mm floats out. `node.reinforcement_layout()` places the legs, `node.outer_section(offset, rows=None)` is the section past them. `gap` breaks the round contour between legs that are far apart. EN checks it; ACI's `check()` refuses the node. No circular or diagonal stirrups.
