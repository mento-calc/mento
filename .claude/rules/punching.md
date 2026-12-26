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
- The slab is checked through `PunchingNode(slab, column, forces, openings=None, capital=None)`. `Column` describes `shape` (`"rectangular"` / `"circular"`), `position` (`"interior"` / `"edge"` / `"corner"`), and edge distances when applicable.
- The support can also be a `WallSupport(kind="end" | "corner", b, l)`: the end or outer corner of a long wall. Its coordinates start at the middle of the end face (wall towards -x) or at the outer vertex (walls towards -x and -y).
- `node.critical_section(offset, around="support" | "capital", corner_style, opening_reach)` returns the shortest contour's properties in plain mm floats, coordinates from the column axis. The offset, the corner style and the reach are the code's, so the caller passes them; `node.section_depth(around)` is the depth of each section. The contours live in `mento/punching_geometry.py`, floats and shapely, no pint.
- Forces at a node: **`V_z`** is the punching load (`Vu` / `VEd`), plus `M_x` and `M_y`. `N_x` is not used — see `docs/source/user_guide/local_axes.rst`.
- `node.check()` is wired: it dispatches through the code registry and returns a frozen `PunchingCheck` (`mento/punching_results.py`), not a DataFrame, with one `PunchingSectionCheck` per critical section. The **equations are stubs that raise**, so `check()` raises too: the ACI ones (`codes/aci_318_19/equations/punching.py`) are being written by Juan Pablo Romaris, the EN ones come after. The ACI checker around them is complete and tested with stand-ins (`tests/elements/test_punching_check.py`); it refuses a wall and a section with no axis of symmetry. EN refuses a wall, a capital, an opening and a slab with no declared ρ. Both refuse a force whose `V_z` is not positive.
- Results belong to the node as it was: `node.is_checked` turns `False` when anything the check read changes, `punching_checks` and the reports then raise `PunchingCheckNotRunError`, and `plot()` leaves the sections out.
- `node.critical_sections(offset)` returns every section a check looks at as `NodeSection` floats in mm: one, or two with a capital, each with its own depth. `node.critical_section(...)` returns the properties of one.
- `M_y > 0` loads the +x side and `M_x > 0` the +y side, both at the axis of the column; the check carries them to the centroid of the section.
- `PunchingNode(..., reinforcement=StudRails | StirrupStrips | StirrupGrid)` (`mento/punching_rebar.py`): pint in, mm floats out. `node.reinforcement_layout()` places the legs, `node.outer_section(offset, rows=None)` is the section past them. Placement only: the limits on spacing are a code's. Both checkers refuse a node with reinforcement until its equations exist. No circular or diagonal stirrups.
- `node.design()` raises via the registry: `design_punching` is Phase 4.
