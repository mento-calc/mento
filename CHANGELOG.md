# Changelog

All notable changes to mento are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this
project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html). From 1.0.0
the public API is stable: breaking changes need a major release. Before 1.0.0 it could
change between minor releases, which is what ADR-0003 documented at the time.

Releases before 0.5.0 were not tracked in a changelog; the entries below were reconstructed
from the release history and are summaries rather than complete lists.

## [Unreleased]

### Added

- **Punching shear check to ACI 318-19 and CIRSOC 201-25.** `PunchingNode.check()` returns a
  `PunchingConnection` with the shear on the critical section, the moment transferred by
  flexure and the minimum reinforcement, and says what is missing when it cannot decide. It
  covers rectangular, circular and polygonal columns, interior, edge or corner, openings,
  capitals and drop panels.
- **Punching shear to EN 1992-1-1**, check and design. It covers rectangular and circular
  columns, interior, edge or corner, with openings and capitals; column bases, where a
  perimeter closer than 2d can govern; long columns; and the end and corner of a wall, whose
  stretch follows Jiménez Montoya when `WallSupport` has no `l`. `check()` takes a declared
  reinforcement and its detailing to §9.4.3, and `design()` sizes studs, stirrups in strips
  or stirrups in a square grid, `system="stirrup_grid"`. The theory page says how it reads
  the clauses that leave room.
- `PunchingForces`: the actions at a punching node, taken at the axis of the column.
- **Corner columns by two methods**, about the axes of the slab and about the principal axes
  of the section. `check()` solves both and gives a verdict when they agree. When they do
  not, the connection is incomplete until `corner_method` picks one. `design()` without a
  method sizes studs or stirrups that satisfy both.
- **Wide openings.** Under ACI 318-19 and CIRSOC 201-25 an opening is solved by its tangents and
  as a straight cut across the slab, and the less unfavourable counts. The results name the
  openings taken that way, and flag the ones the section does not touch as an interpretation.
- **Openings against the column and notches in a free edge**, under the same codes. Each leg of
  the section ends at the notch or at the edge, whichever is nearer along the section.
- `PunchingNode(rotation=...)` turns a rectangular interior column from the axes of the slab, in
  the check to ACI 318-19 and CIRSOC 201-25 and in the drawings.
- `PunchingNode.design()`: a first size of studs or stirrups. By a free edge it checks that the
  steel keeps its cover, `edge_cover` or the `c_c` of the slab. Studs are measured at their
  widest part, `head` or `rail_width`, and the outer ones move in from the edge as far as they
  need. Without those two sizes nothing moves and the design is `incomplete` or `rejected`.
  Towards an edge farther away the lines stop where they no longer fit, and an opening that
  weakens no section is passed over.
- **Free edges on opposite sides.** The node is checked as any other while its shortest section
  goes around the column. Where it runs straight from one edge to the other the slab is a strip,
  and `check()` asks for one-way shear instead.
- `PunchingNode.results`, `results_detailed()` and `results_detailed_doc()`: the combination
  that governs, or the one asked for, section by section on screen and as a Word document, in
  English and Spanish. `plot()` draws the critical sections once the node is checked.
- `PunchingNode.plot_results()` and `punching_results_detailed_doc()`: the stresses in plan and
  a longer calculation note, in Spanish. Results go stale, and say so, when the node
  changes: `is_checked`.
- **Punching reinforcement, placed around the column.** `PunchingNode(reinforcement=...)`
  takes `StudRails` (studs on rails), `StirrupStrips` or `StirrupGrid` (hairpin stirrups with
  longitudinal bars in their corners, in strips or in a square grid). `reinforcement_layout()`
  returns every leg by row, without the ones that do not fit by a free edge or an opening, and
  `outer_section()` the section past the last row. `data` and `plot()` show it. `check()`
  takes it under EN 1992-1-1 and still refuses it under ACI 318-19 and CIRSOC 201-25.
- `PunchingNode.critical_section(offset)` and `critical_sections(offset)`: length, area,
  centroid and `J_x`, `J_y`, `J_xy` of the section at any offset, around the support or its
  capital.
- `WallSupport`: the end or the outer corner of a long wall as a punching support.
- `Opening(rotation=...)` turns a rectangular opening, in the check and in the drawings.
- mento now depends on `shapely`. `import mento` does not load it.

### Changed

- `PunchingNode` takes `PunchingForces` instead of `Forces`, and its free edges as `edges`,
  measured from the face of the column. `Column` no longer has `position`, `edge_distance_x`
  or `edge_distance_y`.
- `M_x` and `M_y` at a punching node are signed by the side they load: `M_x > 0` the +y side
  and `M_y > 0` the +x side. See "Coordinate System" in the user guide.
- **`design()` no longer does the same work twice** (#237). 1.8.0 made 1.5 to 4.9 times the
  function calls of 1.7.0: a design round that would start where the one before it did is
  now skipped, the closest round is put back instead of designed again, and the area,
  centroid and clear spacing of the bars are worked out in floats. The bars, DCRs and
  warnings of `design()` do not change.
- A layer set by hand with a diameter and no bars no longer takes room in the clear spacing.

### Fixed

- **`design_flexure()` no longer warns `bars_do_not_fit` because of layouts it only tried**
  (#237) while looking for the closest pair of a section too small for its moment.
  `design()` usually ended without that warning already, when it repeated the round.

## [1.8.0] - 2026-12-01

### Added

- **Beams with three and four layers of longitudinal bars.** A transfer beam often needs
  more steel than two layers hold. `set_longitudinal_rebar_bot` / `_top` take `n5, d_b5 ...
  n8, d_b8` (the third layer is `n5/n6`, the fourth `n7/n8`), and the effective depth,
  the clear spacing, `section_geometry`, the cage detailing, the skin anchors, the plot,
  the reports and `BeamSummary` (optional columns `n5_top ... db8_bot`, written back only
  when used) all read them. Each layer sits `layers_spacing` behind the thickest bar of the
  one in front. The design reaches a third layer only when no layout in two carries the
  area, and a fourth only when three fall short; each further layer follows the rule of
  the second: two corner bars, no more bars than the layer in front, none thicker. A
  design that used to end without a layout, or with a fallback short of the area, now
  gets one. `BeamSettings(max_layers=...)`, 1 to 4 (default 4), bounds it for the project,
  and `RectangularBeam(..., max_layers=...)` for one beam; slab strips keep their own two,
  and footings their own `Footing.max_layers` (one by default).

- **Beam design options for continuous and foundation beams** (#227, #228, #229).
  `BeamSettings(symmetric_faces=True)` lays one layout on both faces, the first the search
  ranks that carries every combination with the compressed face counted as compression
  steel, under the layout rules of both faces. `BeamSettings(min_bars_per_face=n)` puts at
  least `n` bars of at least `minimum_longitudinal_diameter` on every face, whatever the
  moment (as many as fit the width when `n` do not), reported in `reinforcement` and
  credited in strength (a bottom no moment pulls still takes the 1.8‰ of b·h when that is
  more). `RectangularBeam(..., max_layers=1)` keeps every face of that beam in one layer,
  as `Footing.max_layers` does; left out (`None`), the beam takes `BeamSettings.max_layers`.
  All default to the behaviour before.
- **Warnings `axial_tension_not_in_flexure` / `axial_compression_not_in_flexure`** (#231): a
  beam, slab strip or footing combination with `N_x` ≠ 0 says that its flexure is designed
  and checked for simple flexure on `M_y`, not for combined axial force and bending (only
  the shear reads `N_x`). Informative, so no status changes: under tension it is the alert,
  since tension lowers the flexural capacity; under compression it is on the safe side for
  a tension-controlled section. N–M flexure for beams is not implemented.
- **`BeamSettings(target_DCR=0.95)`: a strength margin for the design** (#230). Every face
  is sized to a flexural DCR of at most the target, while A_s,min and its 4/3 relief
  (ACI 318-19 / CIRSOC 201-25 §9.6.1.3) read the real moments, so the margin adds no
  minimum steel; scaling the forces by hand did. A face no layout that fits brings to the
  target says so with the informative warning `target_DCR_not_met`. Default 1.0, as before.

### Changed

- **The shear design of a beam offers odd counts of legs** (#224): a perimeter stirrup and
  crossties where the spacing allowed across the width needs an odd number of gaps. Of the
  odd count and the even one above it, the design keeps the lighter: a 25x30 that needed
  three legs got four and a cage its own detailer rejected. Where the compression bars the
  flexure relies on need crossties (ACI 318-19 / CIRSOC 201-25 §9.7.6.4.3), the shear design
  lays the legs the cage detailer places for them, so A_v counts them. A design whose cage
  does not
  come out clean with one tries the other. Many designs that passed before keep their
  status with a different count of legs, and often different bars with it: re-run a
  design before comparing its bars with an earlier one.

- **`mounting_bar_diameter` follows `minimum_longitudinal_diameter` when not given** (#223),
  so raising that minimum alone no longer makes every cage fail. `skin_bar_diameter` keeps
  its 8 mm (No. 3) and is no longer held to `minimum_longitudinal_diameter`, a minimum of the
  flexural steel.

- **A beam combination with M_y = 0 asks no minimum of either face** (#226): ACI 318-19 /
  CIRSOC 201-25 §9.6.1.1 and EN 1992-1-1 §9.2.1.1(1) are minima on tension reinforcement.
  The check held a beam's bottom to 1.8‰ of b·h (EN: its §9.2.1.1(1) minimum), and a
  shear-only combination or the zero side of an envelope flagged `As_below_min`. The 1.8‰ a
  design lays on such a bottom stays, as detailing, in `A_s_req`. Slab strips and footings
  are unchanged.

### Fixed

- **A beam design no longer leaves a face below the A_s,min its own check applies** (#222).
  The cover iteration could exit on a cycle with a layout chosen at the depth the other one
  left, a hair under its minimum at its own; the final verification and the ranking of the
  design rounds now weigh the minimum.

- **EN 1992-1-1 with δ < 1: the design finds pairs within x_u/d when the stirrup allows
  them** (#225). The first round sizes the bars at the starter stirrup; a section left past
  the §5.5(4) limit is now designed again at the stirrup the shear design picks, where the
  bars that keep both faces within it can fit beside the vibrator.

## [1.7.0] - 2026-11-22

### Added

- **What the limits on moment redistribution read, on every flexure result.**
  `FlexureFaceCheck` and `beam.flexure_design.bottom` / `.top` carry `epsilon_t`, the
  net tensile strain of the face's tension steel at nominal strength (ACI 318-19 /
  CIRSOC 201-25 Table 21.2.2, read by §6.6.5: redistribution only from 0.0075, and at
  most 1000·εt %, capped at 20 %), and `x_u_d`, the neutral axis over the effective
  depth at the ULS with the steel the face carries (EN 1992-1-1 §5.5(4),
  δ ≥ k₁ + k₂·x_u/d). Both come from the equilibrium of the section as reinforced, every
  bar at the stress its strain gives it, the opposite face's included. Each is `None`
  under the codes that do not use it and on a face without steel; the design result
  gives the governing combination's.

- **`Concrete_EN_1992_2004(..., delta=0.85)`: the redistribution ratio δ the EN beams
  are designed for.** It was fixed at 0.85. The flexure design and check take the
  concrete to x_u/d = (δ − k₁)/k₂ (eq. (5.10a); (5.10b) above C50/60, still capped at
  0.45) and add compression steel past it; δ must lie between k₅ = 0.7 (Class B and C
  reinforcement) and 1.0.

### Fixed

- **An EN design no longer leaves the bars it places past the neutral axis its δ allows.**
  The design sized the steel for the moment with x_u/d at (δ − k₁)/k₂, then rounded the
  tension bars up past what the compression steel balanced: M_Rd gained nothing from the
  excess, but the neutral axis went past the limit, so the section did not allow the
  redistribution it was designed for (C25 25×50 under 180 kN·m: 0.368 against 0.328). The
  design now asks the opposite face for the compression steel the bars it places need, and
  prefers a layout within x_u/d ≤ (δ − k₁)/k₂ to one past it. Over 672 EN beams the share
  that ends past the limit went from 243 to 79. Those 79 cannot be brought within it by
  bars that fit -- a shallow section whose stirrup legs each want a bar is past it with the
  fewest it can take, and bars opposite below x_u,lim pull -- or are too small for the
  moment. They keep the design they had and say so with the new warning
  `x_u_above_redistribution_limit`, which names the face, its x_u/d and the least δ its
  bars allow (k₁ + k₂·x_u/d). δ = 1.0 redistributes nothing and is designed as before,
  with no such warning. A check reports `x_u_d` without holding a section to it. ACI
  318-19 and CIRSOC 201-25 designs are unchanged.

## [1.6.3] - 2026-11-04

### Added

- **`Footing(edge_cover=..., bend_clearance=...)`: the two lengths its bars are counted
  in.** `edge_cover` is the real cover at the sides of the footing, `c_c` by default; give
  it apart when `c_c` is there to reach a depth, as `cover + Ø` is with the top layer
  resting on the bottom one. `bend_clearance` is what the first bar keeps from that cover,
  per side, to stay clear of the bend of the bars crossing it: 4 cm, or 1.5 in.

- **`Footing(max_layers=1)` and `FlexureFaceDesign.d_b_above_max`.** How many layers a
  design may put on a face, 1 by default; 2 keeps the second layer, any other value raises
  `ValueError`. `d_b_above_max` is the bar a design adopted past
  `max_longitudinal_diameter`, `None` where it kept within it. Two new warnings:
  `bar_diameter_above_max` (`values`: `d_b`, `d_b_max`) and `depth_too_small_for_one_layer`
  (`values`: `d_b`, `h`).

### Changed

- **A `Footing` no longer takes a second layer unless asked; `OneWaySlab` and beams do not
  change.** When no mat resisted, the design went back to the per-face search, which could
  leave two layers on either face, the top included with no moment on it. A 2.6 m x 0.5 m
  EN footing at 2400 kN·m with Ø10 to Ø25 was Ø25/12 twice, 206 cm²; it is now Ø32/13,
  153 cm², and warns that Ø32 is above the maximum. Now the search of each face is held to
  one layer, every mat within the maximum is tried before leaving it (the budget of 12 stays
  only under `max_layers=2`), and past that the next bars of the catalogue are tried one at
  a time. If the largest does not resist, the footing keeps the single layer that comes
  closest, the DCR stays above 1, and it warns that it needs more depth.

  **Migration.** A footing that used two layers comes out with other bars, possibly above
  the `max_longitudinal_diameter` you set: read `d_b_above_max` or the warning, or pass
  `max_layers=2` to keep the previous behaviour. A section that cannot close takes 1 to 2 s
  longer to design, from about 0.5 s; one that closes does not.

- **A `Footing` works in whole bars; `OneWaySlab` does not change.** A strip goes on past
  its edges and counts `width / s` bars. A footing ends at its edges and is built with
  whole bars, and mento was crediting it with steel that does not exist or not crediting
  what is placed: 130 cm at 28 cm was 4.64 bars, 5.25 cm². The bars now lie in
  `span = width - 2·edge_cover - 2·bend_clearance`, a layer has
  `n = max(floor(span/s) + 1, 2)` of them and `A_s = n·A_b`: 5 bars and 5.65 cm² with 5 cm
  of side cover. That count is what goes into the capacity, the DCR and `layer.n`, which is
  an `int` on a footing, in a design and in a layer set by hand. The mat search keeps its
  rules (whole-centimetre modules within the code's limits, the top at `s` or `2s`, the
  lightest mat, the wider module among equals) and counts this way, so it may choose
  another bar; it offers no spacing wider than the span. `max_bars_per_layer` is
  `n(s_min)`. The spacing caps of the codes, Table 24.3.2 included, still read `c_c`.

  **Migration.** `width` is now the whole footing: a `Footing` 1 m wide is not a metre of a
  wider one, so a design that used a 1 m strip to read per-metre values should pass the real
  width and the moment across it, or use `OneWaySlab`. Existing footings can come out with
  other bars. Over 288 designs 1 to 4 m wide and 35 to 80 cm thick, with `edge_cover` at
  5 cm, the steel of a design moves between −5 % and +12 % (mean +2.0 % EN, −0.2 % ACI);
  it is the narrow ones that go up, about +5 % at 1 m.

## [1.6.2] - 2026-11-02

### Added

- **`RectangularColumn` and `CircularColumn`: the shear of a column section in both
  directions, under ACI 318-19 and CIRSOC 201-25.** The column carries its bars (corners
  and the bars between them on each face, or `n` round a circle) and its ties: a
  perimeter tie and crossties that may be thinner and still count as legs, each in the
  shear it crosses. `shear_check_results(forces)`, `check()` and `Node` return one
  `ColumnShearCheck` per combination and direction (`V_y`, `V_z`), with the axial load in
  V_c (Table 22.5.5.1). It has the column's own clauses: shear reinforcement where
  Vu > 0.5·ØVc (§10.6.2.1), A_v,min of §10.6.2.2 there, the spacings of Table 10.7.6.5.2,
  and the √f'c cap of §22.5.3.1 kept (§22.5.3.2 lifts it for beams only). A circle is
  checked with b_w = D and d = 0.8·D (§22.5.2.2), in compression or in tension. On the
  same rectangle and where the clauses agree, one direction gives the numbers of
  `RectangularBeam`. Its warnings (`column_ties_below_required`,
  `column_tie_spacing_exceeds_max`, `column_leg_spacing_exceeds_max`,
  `column_shear_exceeds_section_limit`, `column_force_component_not_checked`) are worded
  when read. The column checks shear only: flexure with axial load, tie design and EN
  1992-1-1 come later (`docs/architecture/column-shear-roadmap.md`, phase B). A new
  user-guide page, *Columns*.

- **The shear report of a column.** `shear_results_detailed()` prints, and
  `shear_results_detailed_doc()` saves as Word, the shear of the governing combination (or
  the one passed) in both directions: materials, geometry with the ties and crossties,
  forces, and per direction the limit checks of the ties and the resistances in the
  code's symbols (`DesignCode.column_shear_symbols`), ending on the DCR. `column.data` and
  `column.results` give one line each in a notebook. In English and Spanish. Built from
  the `ColumnShearCheck` results in `mento/reports/columns.py`, which checking a column
  does not import. Roadmap phase D.

- **Column shear under EN 1992-1-1, rectangles and circles.** A rectangle is checked as
  the EN beam of the same section (V_Rd,c with σ_cp, the truss at the angle the demand
  fixes, V_Rd,max), giving its numbers where the clauses agree. A column needs shear
  reinforcement only past V_Rd,c (§6.2.1(3)) and is not held to the beam minimum of
  §9.2.2(5): its ties are §9.5.3. α_cw follows Expression (6.11aN) with the axial
  compression of each combination (#210): up to 1.25 under moderate compression, below 1
  past 0.6·f_cd. `alpha_cw_from_axial_load=False` keeps α_cw = 1. A circle, which EN 1992-1-1 does
  not cover, is checked by Orr et al. (*The Structural Engineer* 88(23-24), 2010): the
  truss on the lever arm between the chords times the share of a circular link (λ1, no
  more than 0.85) or a spiral (λ2; `set_hoops(..., spiral=True)`), and V_Rd,max on the
  web of their equivalent rectangle. Its V_Rd,c follows §6.2.2(2): Expression (6.4)
  (Orr's Eq. (17)) only where the combination's moments leave it uncracked in bending,
  Expressions (6.2.a)/(6.2.b) on the equivalent rectangle elsewhere. d and z default to a
  neutral axis at the centre and z = 0.77·d; `CircularColumn.set_lever_arm(d, z)` takes
  those of a sectional analysis. Roadmap phase C.

- **`ShearCheck.V_concrete`: the share of the concrete under the combination's axial
  load.** ØVc of ACI 318-19 / CIRSOC 201-25 Table 22.5.5.1 (the row the stirrups
  provided select) and VRd,c of EN 1992-1-1 §6.2.2(1), with N_u/(6·A_g) and σ_cp. It is
  what a column compares the demand with to decide whether it needs shear reinforcement
  (ACI §10.6.2.1, 0.5·ØVc; EN §6.2.1(3)), which mako read off a second check with no
  stirrups. `None` on an envelope. First step of the column shear roadmap
  (`docs/architecture/column-shear-roadmap.md`, phase A).

- **`Concrete_EN_1992_2004(gamma_c=...)`: a partial factor for concrete other than 1.5
  (#214).** Table 2.1N's 1.5 stays the default. Give 1.2 for an accidental situation, a
  National Annex's value, or `1.1 * 1.5` for a pile cast without a permanent casing (k_f of
  §2.4.2.5(2)). Every EN check reads it: `f_cd`, `f_ctd` and C_Rd,c = 0.18/γ_c, so the shear
  of an uncased pile is no longer about 10 % on the unsafe side.

### Performance

- **`shear_check_results` words its warnings on the first read of `warnings`, not
  per combination.** Wording them was ~60 % of the check. A loop that never reads them,
  such as mako's column shear over thousands of spans, skips that cost: a 30x50 beam,
  10 combinations, goes from about 1,060 to 250 µs per check under ACI 318-19 and from
  660 to 220 µs under EN 1992-1-1. The warnings are the same as those of `check_shear`,
  and so are the compression faces they read: those of the check, kept with it, even
  when a later flexure check replaces them. `check_shear` and the designs word their
  warnings as before.

- **`import mento.beam` no longer loads seaborn and `scipy.stats`, about a second it spent
  on nothing** (#213): from ~2.7 to ~1.75 s warm on Windows. seaborn was only used for the
  three lines of theming in `configure_plot_settings()`, which now sets the same
  Matplotlib settings itself, all but seaborn's `rocket` colormap, so seaborn is no longer
  a dependency of mento (nor of its conda recipe). `CUSTOM_COLORS` moved to
  `mento.plots.colors`, so the section and wall drawings stop importing `mento.results`
  for it; `from mento.results import CUSTOM_COLORS` still works.

### Fixed

- **No warnings from pandas 3.1 in the bar searches.** pandas 3.1 deprecates the
  `inplace` keyword of `sort_values` and `reset_index` (PDEP-8), and the stirrup and
  bar searches of `mento/rebar.py` used it. Every design raised a `Pandas4Warning`, and
  that warning failed the slab summary's test of the warnings it emits. The searches now
  assign the sorted frame. The options and their order do not change.

- **EN 1992-1-1: the resistance credits compression steel at the stress its strain
  gives it, not at f_yd.** Past the ductility limit M_Rd held the neutral axis at
  x_u,lim and paired the tension steel past A_s,lim with the compression steel at
  f_yd, whatever its depth. The sizing reads the same bars at the strain-compatible
  f_sd of §6.1(2) / §3.2.7(2), so the check passed layouts the sizing could not
  produce. Bars at or below x_u,lim are in tension at the limit and were still
  credited in full. `moment_resistance_doubly_reinforced` now takes `f_sd_prime`. The
  couple is the smaller of `(A_s − A_s,lim)·f_yd` and `A_s'·max(f_sd', 0)`, as in
  Mosley, Bungey & Hulse, *Reinforced Concrete Design to Eurocode 2*, §4.5. With the
  areas the sizing asks for, M_Rd is M. A 100x15 footing, c_c 50 mm, Ø25/10 bottom
  and Ø20/10 top: 62.3 kN·m before, against the 53.1 kN·m that strain compatibility
  with no ductility limit gives that layout. Now 24.7 kN·m (M_lim). A 15x30 beam,
  C30, B420, 2Ø25 + 2Ø20 bottom and 2Ø25 top (f_sd' = 320 MPa): 113.2 → 103.9 kN·m.
  Where d' ≥ d (15 cm strips with 70 mm cover) the old couple had a negative lever
  arm and gave M_Rd below M_lim, sometimes below zero. It is M_lim now. The ACI 318-19
  and CIRSOC 201-25 resistances are unchanged.

  What moves, swept over EN beams 20–30 x 30–60 (c_c 25/40, 40–400 kN·m) and
  one-way slabs and footings 100 x 15–30 (c_c 20–70, 20–300 kN·m), 480 designs:

  | | main → this fix | #204 → #204 + this fix |
  |---|---|---|
  | pass → pass | 332 | 332 |
  | **pass → fail** | **38** | **35** |
  | fail → fail | 92 | 113 |
  | fail → pass | 0 | 0 |

  In every pass → fail case the layout the old design left fails the new check too.
  These are sections that carry their moment only with the neutral axis past
  x_u,lim: 20x30 beams with 40 mm cover at 80 kN·m, and 15–25 cm footings and
  slabs with 30–50 mm cover. Over 2112 fixed layouts the check gives 1269 the same
  M_Rd, 80 a higher one (d' ≥ d) and 763 a lower one (median −19 %). 124 of the
  lowered values were above what strain compatibility gives the layout, by up to
  33 %.

- **A design that fails because of its compression face says so.**
  `As_below_required` and `section_too_small_for_moment` were held back for a face
  whose own DCR is at most 1, and the compression face's is 0. A section whose
  tension face fails only because the bars opposite it fall short of what they were
  asked for left DCR > 1 with no warning: an EN 15x30 beam, C30, at 93.7 kN·m
  (2Ø25 on top against 11.16 cm² asked, DCR 1.086), and five of the designs above on
  main. When no face short of its own moment explains a failing section, the short
  faces are now named, the compression face among them. The rule is shared,
  so ACI 318-19 and CIRSOC 201-25 designs that failed this way gain the two warnings
  too: 4 of the same 480 cases for each code, DCR 1.33–1.59, among them an ACI 100x25
  slab at 300 kN·m that had no warning at all. Their layouts and DCRs do not change.

- **EN 1992-1-1: the doubly reinforced branch no longer reports negative areas (#203).**
  Past `M_lim` the tension steel of the steel couple was sized at the compression
  steel's stress `f_sd`. Once the compression bars sat past the limit neutral axis
  (`d' >= x_u,lim`), `f_sd` turned negative: `A_s_calc` fell as the moment grew,
  `A_s_req` of the tension face dropped to `A_s_min`, and the compression face asked
  for a negative area. The tension steel of the couple now works at `f_yd`, as it has
  yielded at `x_u <= x_u,lim` (Mosley, Bungey & Hulse, *Reinforced Concrete Design to
  Eurocode 2*, §4.5). The compression steel keeps the `f_sd` of plane sections. Where
  that is zero or negative, no area of it closes the couple and its `A_s_req` is
  infinite, the value the area tends to as `d'` nears `x_u,lim`. On the 100x25 cm
  footing of the issue (C25, B500S, Ø20 only):

  | c_c | M (kN·m) | `A_s_calc` before → after (cm²) | `A_s_req` bottom before → after | `A_s_req` top before → after |
  |---|---|---|---|---|
  | 70 mm | 100 | 10.81 → 16.07 | 10.81 → 16.07 | −3.73 → ∞ |
  | 70 mm | 110 | 5.21 → 18.37 | 5.21 → 18.37 | −9.32 → ∞ |
  | 70 mm | 125 | −3.18 → 21.82 | 2.95 → 21.82 | −17.71 → ∞ |
  | 70 mm | 300 | −101.07 → 62.07 | 2.95 → 62.07 | −115.61 → ∞ |
  | 30 mm | 300 | −1294.51 → 50.34 | 2.95 → 50.34 | −1310.54 → ∞ |

  `A_s_calc` is now the tension steel at which the check's `M_Rd` reaches the moment,
  provided the compression steel suffices. The DCR and `M_Rd` are unchanged.
  The design reads the same function, so EN designs that go past `M_lim` change.
  The tension request is smaller wherever `f_sd < f_yd`, and the design no longer asks
  for compression bars that `d' >= x_u,lim` leaves uncompressed. It also stops
  dividing by zero on thin strips with deep cover (a 15 cm `OneWaySlab` or `Footing`
  with 70 mm cover).

## [1.6.1] - 2026-10-13

### Fixed

- **A design no longer picks a bar count its own cage cannot hold.** Every stirrup leg
  holds a bar of a face in tension, and the design asked only that the first layer
  carry as many bars as the section has legs. Held at the legs, the bars can still
  pass the cap of ACI 318-19 / CIRSOC 201-25 §24.3.2 that they keep when spread
  evenly: a 120x70 CIRSOC beam with 4 legs 38 cm apart was given 6Ø25, which leave two
  legs with no bar between them, past the 29.75 cm of Table 24.3.2, and warned
  `cage_detailing_infeasible` on its own bars. The search and the alternatives it
  offers now put a layer to the test the cage is detailed with (`LegSeats` in
  `mento/cage_detailing.py`): that beam gets 9Ø20 and no warning. Where no layout
  that carries the moment sits on the legs, the design keeps one that carries it and
  the warning stays.

- **`cage_detailing_infeasible` tells bars too far apart from bars that do not fit.**
  Both read "the resistant bars cannot fit between the stirrup corners with the
  required spacing". Bars that fit, and are left further apart than their maximum
  centre spacing by sitting at the legs, now say that.

## [1.6.0] - 2026-10-10

### Added

- **`section_too_small_for_moment` warning** (#169). A design that finds no layout
  carrying the moment says so for the section, with the numbers that decide it: no
  layout that fits the width, with room for the vibrator between the top bars, and
  keeps within the code's limits on the reinforcement (tension-controlled under ACI
  318-19 / CIRSOC 201-25 §9.3.3.1, the 4 % of EN 1992-1-1) carries `M`; the closest
  carries `M_capacity`. It goes with `As_below_required`, which stays as it was.
- **`clear_spacing_below_vibrator` warning** (#169). The clear distance between the
  top bars of a beam that meets §25.2.1 but leaves no room for the vibrator is
  reported apart: it used to be `clear_spacing_below_min` with the vibrator's 30 mm as
  the minimum. `clear_spacing_below_min` now quotes the §25.2.1 minimum alone (bar
  diameter and 25 mm / 1 in.). A design still never leaves either; a slab, detailed
  centre to centre, keeps the two in `bar_spacing_below_min`.
- **Shear walls under EN 1992-1-1.** `ShearWall` with `Concrete_EN_1992_2004` checks and
  designs in-plane shear: V_Rd,c of Eq. (6.2.a/b), the truss of the horizontal bars,
  Eq. (6.8), and the strut, Eq. (6.9), as for an EN beam, written on d = 0.8 lw and
  z = 0.9 d, with no end bars (Eq. (6.2.b) gives V_Rd,c). The mesh is held to the limits
  of §9.6: the vertical between 0.002 and 0.04 A_c, the horizontal at least a quarter of it
  and 0.001 A_c, and their spacing; past V_Rd,c the horizontal bars also carry ρw,min of
  Eq. (9.5N). α_cw keeps only the reduction of §6.2.3(3) for a chord under high
  compression. The design places the vertical mesh first, at its minimum, since the
  horizontal minimum reads it, with the CIRSOC catalogue: Ø6 mm and up horizontal, Ø10 mm
  and up vertical. Report tables in EN notation (A_sh, A_sv in cm²/m, V_Rd,c, V_Rd,s,
  V_Rd,max), in English and Spanish; `ShearWallSummary` names its columns ρh, ρv,
  VEd,max and VRd. Theory page `shear_wall_en_1992_2004` and two example notebooks.
- `WallShearCheck.rho_l_max` and `WallShearDesign.rho_l_max`: the vertical maximum of the
  wall's code, 0.04 under EN 1992-1-1, `None` under ACI 318-19 / CIRSOC 201-25, which state
  none in Chapter 11.
- **`mesh_ratio_above_max` warning**: a vertical mesh past that maximum.

- `n_legs` input for beam transverse reinforcement and BeamSummary. Legacy
  `n_stirrups` and `ns` accept integer two-leg equivalents, not closed-piece counts.
  Counts must be whole, non-negative and consistent; one leg is rejected, odd counts >=3 are admitted.
- `SectionGeometry`, `beam.section_geometry` and `to_dict()` expose calculation
  geometry with bar layers and every shear leg. The default export unit follows
  the section (cm or in); callers can request another length unit explicitly.
- `beam.detailing_geometry` supplies a supported cage with separate
  `mounting_bars`. These supplementary bars receive no strength credit and do
  not replace resistant bars in tension-spacing checks. `mounting_bar_diameter`
  defaults to 10 mm or No. 3 and is configurable. Its incorporation into the
  strength model is outside this change and requires a separate proposal.
- `notation()` and `arrangement()` on transverse reinforcement, shear designs
  and stirrup options expose translated leg counts and cage descriptions.
  `cage_legs`, `describe_stirrup_cage` and `transverse_notation` provide the same
  data and presentation for consumers.

- **`OneWaySlabSummary`**, in `mento` and `mento.slab_summary`: the `BeamSummary`
  workflow — `check()`, `design()`, `flexure_results()`, `shear_results()`,
  `export_design()` / `import_design()` and `results_detailed_doc()` — on a list of
  one-way slab strips. Each face is a diameter and a spacing per layer
  (`db1, s1, db3, s3`), rows that share a `Label` are one slab designed for their
  envelope, and `design()` designs the flexure only: the shear is checked against the
  concrete, without stirrups.

- Skin-steel proposals for ACI/CIRSOC §9.7.2.3, anchored to the actual
  tension layer, and EN §7.3.3(3) pure rectangular bending. Skin bars remain
  separate from strength steel and mounting bars. Unsupported and pending
  cases are explicit, and infeasible detailing carries its cause.

- EN checks the minimum skin area in the tension zone of each face, with the service
  steel stress and neutral axis mento assumes (σ_s = 0.6 f_yk, x = 0.4 h): they are
  not inputs. Its conservative
  diameter interpretation is documented as a Mento project rule for review;
  sparse rows remain allowed with distribution warnings, not a w_k certificate.
  Annex J surface mesh is independently flagged and remains outside this proposal.

- **`OneWaySlabSummary`**, in `mento` and `mento.slab_summary`: the summary workflow on a
  list of one-way slab strips, each face a diameter and a spacing per layer
  (`db1_top, s1_top, db3_top, s3_top`, and `_bot`), without stirrups. `design()` is
  `Node.design()`; a strip that would need stirrups keeps the layers it was designed with,
  without them, and is named.

- **`from_excel()`, `to_excel()`, `tables()` and `from_nodes()`** on the three summaries:
  read and write the two sheets (a path or a buffer such as `io.BytesIO`; headers always in
  English), and write the tables of nodes built by hand — the format a program such as
  mento-web can write without copying it. `from_nodes` refuses a node a row cannot hold
  (settings other than the defaults, an out-of-plane `M_x`, other materials).

- **`results`, `warnings` and `input_warnings`**: the frozen record of the last `check()`
  (`SectionVerdict` per section, with the `GoverningDemand` of each face and of the shear),
  the warnings of each section, and what reading the tables warned about.

- **`split_single_table(table, "beam" | "wall")`**, **`SummaryInputError`** and
  **`SummaryInputWarning`** in `mento`. The errors and warnings carry a stable `code`; their
  `str()` is in English and their `.message` follows `set_language`.

- **Optional `Level` and `Notes` columns** in both tables of the three summaries. `Level`
  is part of a section's key, `(Level, Label)`; `Notes` is free text, kept and written
  back but not read.

- **The flexure and shear result of each combination carry its demand.**
  `FlexureCheck.M_demand` (with its sign) and `N_demand`, and `ShearCheck.V_demand` (the
  shear the DCR was formed from: `Vu`, or `VEd,2` at d under EN 1992-1-1) and `N_demand`,
  in the units results are shown in; `None` on an envelope. New fields with a default, so
  nothing that builds or reads these results changes. A table that shows a DCR next to the
  demand it came from reads both from one result.

- **The warning `axial_load_beyond_beam`** (ACI 318-19 and CIRSOC 201-25): a beam section
  under `Nx >= 0.10 f'c Ag` in compression, where §9.5.2.2 computes the moment strength
  with the axial load (§22.4) and mento checks bending alone. A `SummaryInputWarning`
  `no_axial_column` says that a forces table without `Nx` is read as `N = 0`.

### Changed

- **The design layout seats the corner bars in the stirrup bends, as the cage does.** A
  bar thinner than the stirrup's mandrel (ACI/CIRSOC Table 25.3.2, EN Table 8.1N)
  cannot sit in the square corner of the inner faces: it seats in the bend, on its 45°
  bisector, `D/2 - (D/2 - d_b/2)/√2` from each face (`section_geometry.seated_corner`)
  -- 11.5 mm for a Ø16 in the 40 mm bend of a Ø10, not 8. The rebar search, the clear
  spacing the checks report (`clear_spacing_below_min`, `clear_spacing_below_vibrator`,
  the §24.3.2 centre spacing), `section_geometry` and `detailing_geometry` now lay the
  layer nearest each face out at that distance from the legs, so a layout the design or
  the check accepts is one the cage can hold: a 20x40 with a Ø10 stirrup and 3Ø16 on
  top, which the check passed at 41 mm while the cage refused it, now reads 37.5 mm on
  both and is accepted. In a sweep of 3200 single-stirrup sections the check and the
  cage disagreed on 358 and now agree on all; of 360 designs, those ending on a
  single-stirrup cage the detailing refuses fell from 102 to 6, all of them for the
  support of compression bars.
  **The effective depth is not moved.** The checks keep the corner bar `d_b/2` from the
  branch, a few millimetres closer to the face than it is built (3.5 mm in the example;
  up to about 7.6 mm for a Ø12 in a Ø16 stirrup), on the unsafe side and well under 1 %
  of `d` in usual beams; this leaves the flexure engine as it was. `detailing_geometry`
  draws the corner bars seated -- and the layer behind them, which hangs from them, the
  same distance deeper in -- so it no longer keeps every calculated vertical coordinate.
  What the cage can still refuse on its own is outside the width rule: crossties for
  compression bars, inner stirrup corners, or mounting bars on an empty face too narrow
  for the vibrator. Very narrow webs fit fewer bars than before -- a 12 cm web with
  25 mm cover fits no pair of bars beside a Ø10 stirrup -- and a heavier stirrup
  alternative is dropped when its bends leave the longitudinal bars no room. Reported
  clear spacings and the corner positions of the calculation geometry change
  accordingly.
- **Skin reinforcement follows mento's criterion, the same under every code.** Every
  beam 60 cm (24 in.) deep or more gets skin on both side faces, spread over the whole
  height between the bottom and top layers -- so the same bars serve span and support of a
  continuous beam -- at most the code's spacing apart (ACI / CIRSOC §24.3.2; under EN
  1992-1-1 the new `BeamSettings.skin_bar_spacing`, 280 mm). Below 1 m its diameter is Ø8 up
  to a 40 cm web and Ø10 above; from 1 m it is the smallest that gives, in the tension zone,
  the minimum area of EN §7.3.3(3), under every code, and under EN within the Table 7.2N
  cap. The status is `required` where the code requires skin and the new `proposed` below
  that. EN reads the Table 7.2N cap and the tension zone with σ_s = 0.6 f_yk and
  x = 0.4 h, which mento assumes for every beam: there is no input for service data and
  no warning about it. `skin_bar_diameter` defaults to 8 mm and is the smallest diameter used. The skin
  bars are drawn in dark gray, like the other bars. A CIRSOC 30x120 under +700 / -500 kN·m
  takes three Ø10 per side over the whole height.

- **The beam section drawing shows the section, not its notes.** On the right, each layer,
  the skin per side and the stirrups as the section carries them (`1 stirrup Ø10 mm @ 22 cm`);
  under it, one line, the steel ratio in kg/m³ (lb/yd³ in US customary units). The spacing
  between legs, the arrangement of the cage and every caption about pending or failed
  checks are gone from the figure, and `plot()` no longer warns: those are read in
  `beam.warnings`, which already carried them (`cage_detailing_infeasible`,
  `skin_detailing_infeasible`, ...). Legs between the perimeter stirrup are drawn as ACI
  crossties, two lines with a 90° leg around the bottom bar and a 135° hook around the
  top one; mounting bars are drawn and labelled like the other bars, in dark gray, and
  fill any face of the cage that has no bars even when the drawing falls back to the
  calculation geometry. The figure is cropped to the drawing.
- **`str(beam.reinforcement)` and `reinforcement.transverse.notation()` leave out the
  spacing between legs**: `1 stirrup Ø10 mm @ 22 cm`. It is a result of the check, which
  `beam.shear_design.notation()` still prints with its maximum.
- **A design holds a bar at every stirrup leg.** The first layer of each face a
  combination puts in tension carries at least as many bars as the section has legs; a
  design that does not is redesigned with that minimum, as a hard constraint like the bars
  fitting the width. An ACI 60x40 under 250 kN·m and 300 kN went from 3Ø32 with four legs,
  two of them on no bar and a cage that could not be detailed, to 7Ø20; a 60x50 under
  150 kN·m from 3Ø20 to 5Ø16. Shear designs whose legs outnumber the bars of the tension
  face are no longer offered as alternatives.
- **`BeamSettings.mounting_bar_diameter` defaults to 8 mm** in metric units (No. 3 in US
  customary units, as before).

- **A design that does not close keeps the closest layout within the limits** (#169).
  Bars that fit the width, with room for the vibrator on top, and a tension-controlled
  section (§9.3.3.1 / §7.3.3.1; the 4 % under EN 1992-1-1) are never traded for
  strength: of the design rounds that fail, the one kept is the closest that meets
  them, then the smallest DCR. The tension-controlled limit used to be left out of
  that choice. And when the layouts the design visited do not close, it searches the
  layouts that fit for the one within the limits that comes closest: the cap it
  searched under is the tension-controlled area of a section without compression
  steel, which the bars of the other face extend. An ACI 40x25, f'c 25, c_c 40 mm
  under ±91.6 kN·m went from 2Ø10 + 5Ø10 in two layers on each face, DCR 1.466, to
  7Ø16 in one layer, DCR 1.088; an ACI 20x25 under 38.2 kN·m from 3Ø12 + 3Ø10 in two
  layers, DCR 1.166, to 2Ø20, DCR 1.010. Sections that used to end not
  tension-controlled end within the limit, with a larger DCR: a CIRSOC 12x30 under
  60 kN·m went from 2Ø16 + 2Ø16, DCR 1.137 and `not_tension_controlled`, to
  2Ø16 + 2Ø12, DCR 1.204; an ACI one-way slab 100x15 under 46.9 kN·m from Ø10/5,
  DCR 0.801 and `not_tension_controlled`, to Ø10/6, DCR 1.010. Designs that close
  do not change, and pay nothing for the search.

- **EN 1992-1-1 shear: the same A_sw,req with stirrups and without** (#170). Under
  V_Rd,c no calculated shear reinforcement is needed (§6.2.1(3)), so a section with
  stirrups is now asked for the minimum of §9.2.2 there, as a bare one already was,
  and not for the truss of §6.2.3. Its V_Rd follows the same clause: under V_Rd,c it
  is the larger of V_Rd,c and the truss its stirrups make, past it the truss alone,
  capped by V_Rd,max. Pass or fail changes only where the minimum stirrups give less
  than V_Rd,c, which happens in shallow, heavily reinforced beams: an EN 20x30, C20,
  3Ø20 under 37 kN with eØ6/37 asked 1.49 cm²/m and reported DCR 0.974; it asks
  1.43 and reports 0.955.
- **EN 1992-1-1 shear report** (#170): a section with stirrups shows its V_Rd,c, which
  was printed as 0, and a section without stirrups shows as V_Rd,max the strut limit of
  Eq. (6.9) at 45° (§6.2.1(6)), the one `shear_exceeds_section_limit` reads, where it
  repeated V_Rd,c. `VEd,1≤VRd,max` compares against that limit.
- The `mesh_spacing_exceeds_max` warning carries the clause its limit comes from in
  `values["clause"]`, so an EN wall quotes §9.6.2(3) / §9.6.3(2). The ACI 318-19 and
  CIRSOC 201-25 messages read as before.
- The bar search of the wall mesh moved to `mento/codes/wall_mesh_design.py`, shared by the
  codes; ACI 318-19 and CIRSOC 201-25 walls design the same mesh as before.

- Jaula mixta: un cerrado perimetral y trabas interiores de 135°/90° para sujeción de barras comprimidas (§25.3.5, Tabla 25.3.2). Se comprueban ambos órdenes de ganchos; alternar los extremos de 90° en piezas sucesivas es requisito de ejecución, sin certificación sísmica. Entrada `legs` impar admitida desde tres ramas; dibujo de piezas y conteo real, sin crédito resistente silencioso para ramas agregadas. Ganchos de patas abiertas fuera del modelo seccional.


- **Beam transverse reinforcement is written as one closed stirrup and the legs beyond
  it.** Two legs read `1 stirrup Ø10 mm @ 22 cm` (`1 estribo Ø10 mm c/22 cm`), three
  `1 stirrup + 1 leg`, four `1 stirrup + 2 legs`, ten
  `1 stirrup + 8 legs Ø12 mm @ 14 cm · 15.87 cm between legs (max 20 cm)`: the pieces of
  `arrangement()`, one perimeter stirrup and the rest as single legs, so an odd count
  needs no notation of its own. The compact form of a table cell is `1sØ10/22` and
  `1s+8lØ12/14` (`1eØ10/22` and `1e+8rØ12/14` in Spanish; `1s#3@6` in US customary
  units). 1.5.0 counted two-leg stirrups instead, `5sØ12/14cm` for ten legs
  (`5eØ12/14cm` in Spanish). `n_legs` is still the count the shear check uses.
  `notation()` follows the requested/current language; `str()` is English.
  The slab grid notation is preserved. English and Spanish labels are available.
- Section drawings show calculated bars and their layers, every stirrup leg,
  separate orange mounting bars, and labels that fit the figure. An infeasible
  supported layout produces a warning and a labelled calculation view. Rejected
  stirrup bends are omitted rather than drawn as constructible hairpins.
- Cross-section mandrel sizes are supplied by the design code: ACI/CIRSOC
  Table 25.3.2 (4 or 6 diameters) and EN Table 8.1N recommended values (4 or 7).
  CIRSOC 6/8 mm bends use a declared Mento extrapolation of 4 diameters.
  These rules do not verify hook anchorage, EN Eq. 8.1 concrete failure or
  seismic detailing. ACI/CIRSOC bars above their transverse-bar bend table
  range are rejected rather than assigned an unverified bend diameter.
- The Word shear appendix uses 2 cm top, 1.5 cm bottom and 1.6 cm side margins.
  Leg-spacing and compression-support rows name the applicable clauses;
  the support row is mandatory detailing, assessed separately from resistance.

- **`BeamSummary` designs a beam for the envelope of its combinations.** Rows that share a
  `Label` are now one beam: one node carrying every combination, as a `Node` built by hand,
  instead of one independent section per row. `check()` gives one row per beam with the
  largest demands and DCRs over its combinations (it read the last combination before),
  `design()` writes the same stirrups on every row of the beam and the bars of the face each
  row puts in tension, and `flexure_results()` / `shear_results()` keep one row per
  combination, with `index` counting beams. Rows of a beam that disagree on `b`, `h`, `cc`,
  the stirrups or the bars of a face raise a `ValueError` naming the beam. A list whose
  labels are all different, or empty, gives the same results as before.

- **`ShearWallSummary` reads the mesh of a wall from any of its rows.** It took the mesh
  of the first row of a (Level, Label) group only, so a mesh given on a later row was
  lost; now it may be given on any row, rows that give different meshes raise a
  `ValueError` naming the wall, and a row with no label is a wall of its own instead of
  joining every other unlabelled row.

- **`export_design()` writes each number in the unit its column declares.** It wrote the
  magnitude of whatever unit the design computed a value in.

- **The summaries read two tables, sections and forces** (see the migration notes), as
  `DataFrame`s with their unit row first or as the sheets `Sections` and `Forces` of a
  workbook (`from_excel`). Columns are read by name, in any order; the reinforcement
  columns may be left out to design from the geometry alone. A label repeated in the
  sections table, a forces row naming a section that is not there, or a combination given
  twice to one section are errors that name it; a section with no forces gives a warning
  and has its row, shown as not checked. Forces are in `kN` and `kNm`, or `kip` and
  `kip·ft`.

- **The beam stirrups are given by their legs.** The `legs` column of a beam's sections
  table is the number of stirrup legs, two per closed stirrup; an odd number from 3 adds
  crossties or open legs to the perimeter stirrup, as `set_transverse_rebar(legs=...)`
  does, a single leg is an error, and `legs = 0` leaves the beam without stirrups, with the starter stirrup in its effective
  depth as a `RectangularBeam` built by hand.

- **`check()` names the combination of each DCR and fails a section with warnings**, for
  the three summaries, read from frozen results (`summary.results`): a warning of the
  strength, or of a detailing limit the section misses, makes it ❌ (the categories of
  `mento.verification.warning_category`); a check left pending or a note is listed but
  does not fail it. The `Warnings` column lists mento's stable warning codes with the face
  they are read on (`As_below_min (bottom)`), the same in every language.

- **The Word report of a summary follows the two tables**: the sections (`Beam
  Sections`, `Slab Sections`, `Wall Sections`), the forces ("Solicitaciones" in Spanish)
  with their sign conventions, the results per combination, the check and a Warnings
  table with the section, the face, the combinations and the full message of each
  warning. Every table is sized to its content.

### Deprecated

- **The single table of `BeamSummary` and `ShearWallSummary`**, one row per combination
  with the section repeated on each. It is still read -- as the table argument,
  `beam_list=` / `wall_list=`, or a one-sheet file given to `from_excel()` /
  `import_design()` -- as `split_single_table` converts it, with a `DeprecationWarning`,
  and `beam_list` / `wall_list` return it the same way. mento 2.0 will read the two tables
  only. (`OneWaySlabSummary` is new and reads the two tables only.)

### Removed

- The internals of the single-table reading: the attributes `units_row`, `data` and
  `design_data`, and the methods `check_and_process_input()`, `convert_to_nodes()` and
  `convert_to_walls()`. The tables are `sections_table` and `forces_table`.

### Fixed

- BeamSummary Word reports accept input containing only `n_legs` and display
  the validated leg count, including blank paired count cells. Excel preserves
  the supplied count-column convention and the meaning of legacy files.
- Supported cage layouts require vibrator clearance on the upper face only,
  consistently with the existing selector and reports. Bottom clear spacing
  and bar-diameter constraints remain in force.
- Tension-bar spacing caps apply only to faces put in tension by checked
  combinations. Unchecked drawings mark this check pending. A single
  resistant tension bar is checked against the face width; mounting steel
  cannot substitute for this check.
- `format_transverse_rebar` keeps the published `bar` keyword. Invalid mounting
  diameter settings raise `ValueError` and are not swallowed by the plot fallback.
- Drawings and summaries use the element's transverse notation. Bar labels
  follow their actual layers, and report counts remain whole numbers.
- Guides describe `ns` as stirrups and `n_legs` as legs. ACI/CIRSOC shear-limit
  references and the EN 400 mm implementation cap are stated explicitly.

- A slab summary reads a second reinforcement layer given on its own, and rejects a
  layer with only its diameter or its spacing instead of silently ignoring it.

- Beam and slab summary Excel files retain both reinforcement faces, including
  compression steel when every combination has the same moment sign. Design
  tables add complete `*_bot` and `*_top` reinforcement blocks; these take
  precedence on import, while files without them keep the original sign-based
  interpretation. Partial explicit blocks are rejected.

- EN Table 3.1 tensile strength uses its logarithmic expression above C50/60.

- **`BeamSummary.design()` and `OneWaySlabSummary.design()` are `Node.design()`.** They
  designed the flexure and then the shear on their own, without the reset and the second
  round of `Node.design()`, and could leave a section that fails its own check: an ACI
  318-19 20x50 under 150 kN·m and 250 kN got 2Ø25 and 1eØ10/11, DCRb,bot 1.0005, where
  `Node.design()` gives 2Ø25 + 1Ø20, 0.787; an EN 30x80 under 30 kN·m got 3.047 cm² against
  A_s,min 3.054 cm². A slab is designed the same way (an ACI 100x15 under 20 kN·m and 50 kN
  takes Ø10/14 and passes its shear on the concrete alone, where it got Ø12/25 and DCRv
  1.058); one that still needs stirrups keeps its layers without them, and `design()` names
  it instead of saying it completed.
- **An exported design keeps its compression face.** `design()` writes both faces, so a
  20x40 designed for +170 kN·m reads back at DCR 0.934 (it read back at 1.263, with the 2Ø8
  of 1.4.0 instead of the 2Ø16 + 1Ø16 designed), and a slab designed for −90 kN·m at 0.877
  (it read back at 1.27).
- **`ShearWallSummary` keeps the units of the mesh through `design()` and the export.**
  Under columns in mm/mm a wall designed Ø10/30 (DCR 0.25) read back as Ø10/3, DCR 0.178,
  ten times its steel; in cm/m it read back as Ø100/3000.
- **`BeamSummary.check()` runs flexure, then shear, as `Node.check()` does, and the capacity
  check no longer clears the warnings.** Checking the shear first lost the warnings of the
  stirrups that brace compression bars (ACI 318-19 / CIRSOC 201-25 §9.7.6.4), which the
  flexure check is what finds: an ACI 25x70 with 4Ø25 ++ 2Ø20 at the bottom, 2Ø12 on top
  and 1eØ8/25 under 500 kN·m gave no warning, where `Node.check()` gives
  `stirrup_spacing_exceeds_compression_support` and
  `stirrup_diameter_below_compression_support`. `check(capacity_check=True)` and the
  capacity `flexure_results()` / `shear_results()` zeroed the forces of the nodes
  themselves; they now run on a copy.
- **Labels with spaces or written as numbers.** `"V4 "` and `"V4"` were two beams, and
  `101` read back as `101.0`.
- **The slab table is validated**: positions are preserved even for a lone second layer; a spacing without
  its bar, negative values, stirrup columns or a beam table given to the slab summary raise
  an error naming the column, where they were dropped or raised a `KeyError`.
- **Text in a numeric column is an error**, where it was read as 0 without a word.
- **The limit table of a slab in the summary report shows its bar spacing against its
  maximum** (ACI 318-19 §7.7.2.3), as the slab's own report does: it was labelled "Minimum
  spacing" with the maximum dropped, so a slab at Ø12/40 showed "400 ≥ 37 ❌".
- **The reason a cage or skin warning quotes follows the language.** `cage_detailing_infeasible`,
  `cage_detailing_pending`, `skin_detailing_infeasible`, `skin_detailing_invalid` and the
  compression-support warnings quote the text of the `CageDetailingError` that stopped the
  detailing, and under `set_language("es")` that text stayed English: "La jaula principal no
  puede detallarse: The stirrup is too narrow for its required bends." Every such text is
  now in the Spanish catalog; `str()` of the error itself stays English.
- **`skin_reinforcement_required` no longer names `detailing_geometry`.** A message is read
  by whoever reads the report, who has no `beam` to look into. It now ends "It is
  supplementary steel, excluded from resistance."
- **The example notebooks of the documentation show their results again.** The eight
  rectangular-beam notebooks had been left without outputs; all 21 are executed with this
  release. The beams guide is in English throughout and shorter in its plot, skin and
  stirrup-cage sections, with its figures and the README section redrawn.
- **Open legs and crossties raise no warning of their own.** The informative
  `open_leg_anchorage_outside_model` came with every cage that has a leg without modelled
  hooks, which is the usual cage of more than two legs, and `crosstie_alternation_required`
  with every cage the detailing gives 135°/90° crossties. Hooks, anchorage and seismic
  detailing are outside the sectional model for any cage, as the guides say; a note on each
  such section added nothing to check. Both codes are gone from `warnings`, from the
  detailing notes of the report and from the catalog. The §25.3.5 alternation stays where a
  program reads it: `alternate_hooks` of each crosstie in `detailing_geometry`.

### Performance

- **The skin pass of `detailing_geometry` runs once per state.** The cage search was
  already kept per state, but `beam.warnings`, `verification_status`,
  `skin_verification_status` and `plot()` each placed and checked the found cage again to
  add the skin bars. On a 150 cm beam with 22 bars a face, a second read of
  `verification_status` went from 0.85 s to 0.2 s; the first is unchanged. A change in
  the skin requirement (manual skin, service cases) runs it again.
- **The cage detailing converts to millimetres through the unit object, and less often.**
  Its helpers converted with `value.to("mm")`, a string that pint 0.25 parses on every
  call: about 60 µs against 10 µs with the `mm` of `mento.units`, for the same number
  (pint 0.26 no longer pays for it: 11 µs). The first read of `beam.verification_status`
  on a wide cage (150 cm × 60 cm, 22 bars per face, 6 legs, ACI 318-19) made 17,000 of
  those conversions. The clash checks at the end of the cage builder and the cover check of
  the crosstie hooks also convert the section's sides, the stirrup's and `clear_spacing`
  once, not per bar or per point. That read goes from 1.67 s to 0.61 s with pint 0.25.3
  and from 0.83 s to 0.64 s with pint 0.26.1; a 12-leg candidate of the support search,
  from 0.58 s and 0.25 s to 0.16 s. The cage is the same, bit for bit, over 2,448
  sections of the three codes with either pint; the search and its 2 s budget are
  untouched.

### Migration notes — jaula mixta

- `n_stirrups` en resultados es un equivalente de dos ramas: puede ser 3,5 para
  siete ramas. No representa piezas cerradas. La entrada heredada sigue entera.
- Excel exporta solo `legs`; lee los alias heredados sin duplicar columnas.
- `Crosstie.hooks=()` por defecto: se dibuja el tramo recto sin inventar ganchos.
- `arrangement()` genérico describe el perimetral y patas abiertas; la disposición
  dependiente de fuerzas es `detailing_geometry.arrangement()`. Esto también
  cambia las jaulas pares. Confirmar ramas adicionales propuestas antes de que
  el detallado cumpla; esas ramas no aumentan A_v ni resistencia.
- La tabla de corte muestra ramas, no el equivalente como número de estribos.
- La búsqueda reutiliza el estado, expande candidatos linealmente hasta la cota física y se limita a dos segundos;
  si se trunca, queda pendiente. No garantiza un óptimo global.

### Decisiones de entrega

- Estados independientes de resistencia y detallado modelado, visibles en
  reportes; un DCR favorable no aprueba el armado.
- Entrada preferida `legs`, con alias compatible `n_legs` y validación de
  contradicciones. Las ramas impares están admitidas; ganchos de patas abiertas quedan fuera del modelo.
- Ambas caras físicas en Word; cc en mm o pulgadas en la tabla Beam Data.
- Rechazo explícito de zapatas EN con axil, antes de modificar el armado:
  caso todavía no soportado por Mento, no prohibición normativa.


- Required compression bars expose cross-section support checks, failures and
  pending detailing, without changing strength or the global shear verdict.

- Geometry exports mark unsupported bend placeholders with `bend_supported=false`;
  the retained 4*d_st number is calculation geometry, not a normative mandrel.

- La tabla Sections usa `legs`. Los aliases `n_legs` y `ns` no se aceptan
  en esa tabla; `ns` se convierte desde el formato antiguo con `split_single_table()`. Las ramas impares desde 3 se admiten, como en `set_transverse_rebar`.
- Ambas caras físicas en Word; cc en mm o pulgadas en las tablas Beam Sections / Slab Sections.

### Audit corrections

- Unsupported stirrup-bend diameters no longer prevent calculation geometry
  or labelled plot fallback. Detailed cages still reject unsupported bends.
- Documentation builds explicitly disable notebook execution; cleared outputs
  are not regenerated by CI or Read the Docs.

- Equivalent reinforcement lengths declared in different units no longer
  conflict because of floating-point conversion. Counts remain exact.
- Complete physical-face input may omit the legacy active-face block;
  omitted legacy cells are empty and the caller's input table is preserved.

- Skin SLS inputs accept one-pass iterables without losing their cases.
  Skin and base-cage failures have distinct warning codes. A skin failure
  preserves a feasible base cage and mounting steel in the plot, without skin credit.

- `SkinDistributionReview` is exported at package level. Skin proposals and SLS
  reviews are available on individual beams; summary tables and Word annexes
  do not yet include them and do not certify skin detailing or crack width.

- Documentation builds explicitly disable notebook execution. Cleared example
  outputs are not regenerated by CI or Read the Docs.

- `from_nodes()` rejects unsupported nonzero Mx, Vy and Mz instead of dropping
  them, and validates labels, named combination uniqueness and bar groups.
  Isolated second beam layers retain their position through Excel round trips.
- Axial loads outside the beam's scope prevent a passing section verdict.
- Legacy wall conversion reads mesh from any row and rejects conflicting meshes.
  Material mismatch errors report the actual properties being compared.

### Migration notes

- EN footings with nonzero axial force now raise `NotImplementedError`: Mento does not model that scope; this is not a Eurocode prohibition. Version 1.5.0 accepted these cases.


- This proposal is based on 1.5.0. Published release entries below are preserved.
- Human-readable `str()` output and Word/Excel summary cells change. Consumers
  should use result fields rather than parse notation. Compared with 1.5.0,
  `str()` of transverse results is now always English; use `notation()` for
  language-dependent output. Word Beam Data shows both physical faces and transverse notation.
- Geometry exports without an explicit unit use the section's unit. Detail
  geometry is a cross-section proposal, not a construction-ready bar schedule.
- Reinforcement design and resistance results are unchanged by the drawing
  and input-alias changes. The bend-size hooks affect manual cage geometry.

- EN footings with nonzero axial force now raise `NotImplementedError`: Mento does not model that scope; this is not a Eurocode prohibition. Version 1.5.0 accepted these cases.


**The summaries read two tables; the single table is deprecated.** `BeamSummary`,
`OneWaySlabSummary` and `ShearWallSummary` read two
tables, the **sections** (one row per section: geometry, cover and the reinforcement of
both faces) and the **forces** (one row per load combination, naming the section by its
`Label`). The single table of 1.5.0 and before, one row per combination with the section
repeated on each, is still read by `BeamSummary` and `ShearWallSummary`, converted as
below, with a `DeprecationWarning`: mento 2.0 will stop reading it. Mixing both in a row had
two consequences the new format
removes: two different sections under one label merged silently (a 20×40 support with 3Ø16
at −60 kN·m and a midspan with 2Ø32 at +170 kN·m: the midspan fails at DCR 1.263 on its
own and passed at 0.934 merged, counting the support bars as compression steel), and a row
could only carry the face its moment pulls, so an exported design lost its compression
face (the same midspan designed at 0.934 read back at 1.263).

To convert a table of 1.5.0 once and for all:

```python
import pandas as pd
from mento import BeamSummary, split_single_table

old = pd.read_excel("Beams_1_4_0.xlsx")       # the 1.4.0 table, its unit row first
sections, forces = split_single_table(old, "beam")   # "wall" for ShearWallSummary
summary = BeamSummary(conc, steel, sections, forces)
summary.to_excel("Beams.xlsx")                 # sheets Sections and Forces
```

`split_single_table` makes each beam row a section of its own with its forces, which is
what 1.4.0 computed, so the DCRs of 1.4.0 come back. It writes explicitly what 1.4.0 did
without showing it: the bars of a row on the face its `My` pulls (the bottom for
`My >= 0`) and 2Ø8 (2 #3) on the other face. A label repeated on several rows becomes
`V1`, `V1-2`, `V1-3`...; cells 1.4.0 ignored (a diameter with no bars, stirrups with
`ns = 0`) are dropped; `ns` becomes `legs = 2·ns`. Each of these comes with a
`SummaryInputWarning` (`labels_renamed`, `dead_cells`). Walls keep one section per
`(Level, Label)`, with the geometry and mesh of its first row, and every row as a
combination; a row with no label becomes `row-<n>` instead of joining every unlabelled row.

**Check the second layer.** The 1.4.0 template drawing labels `n1`–`n2` "bottom" and
`n3`–`n4` "top", but 1.4.0 read `n3`/`n4` as a second layer of the face in tension.
`split_single_table` reproduces what 1.4.0 computed and warns
(`second_layer_same_face`) for every row with `n3` or `n4`: if you filled the template as
drawn, your top bars were a second bottom layer, and the converted table says so — correct
it against your drawings.

By hand: in `Sections`, one row per label with `b, h, cc`, the stirrups (`legs, dbs, sl`)
and the bars of both faces (`n1_top, db1_top ... n4_top, db4_top, n1_bot ... db4_bot`); in
`Forces`, one row per combination with `Label, Comb., Nx, Vz, My`. Several combinations
of one section are several rows of `Forces` with its label; a support and a midspan with
different bars are two sections with two labels.

What else changes for a program:

- `design()` returns the sections table as the file holds it (its unit row first, a
  number in each column's unit), with both faces written, not one row per input row with
  quantities.

- `BeamSummary.check()` / `OneWaySlabSummary.check()`: one row per section; `b` and `h`
  become one `b×h` column; each DCR comes with the combination that governs it and that
  combination's demand (`Comb.,top`, `Mu,top`, `Comb.,bot`, `Mu,bot`, `Comb.,v`, `Vu`,
  `Nu`); a `Warnings` column; and `Ok?` counts the section's warnings and passes a DCR of
  exactly 1. A section with warnings is not OK, so a verdict can change from ✅ to ❌ (EN
  1992-1-1 V101 of the documentation example: `stirrups_required`).

- `ShearWallSummary.check()`: `Vu,max` becomes `Vu`, the shear of the combination with the
  largest DCR, with `Comb.`, `Nu` and `Warnings` columns; the mesh headers read
  `Horiz. (each face)` / `Vert. (each face)`; a wall with no mesh has its own row instead
  of raising for the whole table.

- Labels are text everywhere (`101` reads back as `"101"`), stripped (`"V4 "` is `"V4"`).

- `index` (`flexure_results`, `shear_results`, `results_detailed_doc`) counts the rows of
  the sections table and also takes a label.

- What `design()`, `export_design()` and `import_design()` print follows
  `set_language`.

- A wall with no label is an error.

- `export_design()` no longer requires `design()` first: it writes the two sheets of the
  summary as it stands.

### Manual skin and its status

- `set_skin_rebar(d_b, n_per_side, position)` gives the skin by hand, the same on both
  side faces: `n_per_side` bars of `d_b`, over the whole height (`"total"`) or in the
  half next to one face (`"bottom"` / `"top"`). The count is kept as given.
  `BeamSummary` reads it from three optional columns, `db_skin`, `n_skin` and
  `pos_skin`, which the Excel export keeps.
- `skin_verification_status` checks the skin, proposed or given by hand, against the
  sectional criteria: a valid proposal passes, missing data or an unsupported case is
  pending, a concrete miss fails. Needing skin is not a failure. Skin is never credited
  to the resistance.
- Anchorage, splices and longitudinal details keep the general scope of the program;
  they add no pending item of their own to the sectional verification.

## [1.5.0] - 2026-10-05

### Added

- **`Forces` holds the complete demand of a section** (#186): `V_y` and `M_z` join `N_x`,
  `V_z`, `M_y` and `M_x`, so the six components are those of a frame model's member forces
  (FX, FY, FZ, MX, MY, MZ). On a member `M_x` is the torsion; at a punching node, whose axes
  are the slab's, it stays the in-plane unbalanced moment, so punching keeps its names. The
  sign convention is written in the docstring and fixed by tests: `N_x > 0` compression,
  `M_y > 0` compresses +z (sagging, z up), `M_z > 0` compresses −y. Beams read only `N_x`,
  `V_z` and `M_y`, as before; `get_forces()` and `compare_to()` cover the six, and `str()`
  shows `V_y`, `M_x` and `M_z` only when they are not zero.
- **EN 1992-1-1 concrete: `alpha_cc`, `f_cd` and the strains of Table 3.1** (#184).
  `Concrete_EN_1992_2004(name, f_c, alpha_cc=0.85)` takes α_cc between 0.8 and 1.0
  (§3.1.6(1); 1.0 is the recommended value). The default stays at 0.85, so no EN result
  moves. New properties: `f_cd`, `epsilon_c1`, `epsilon_cu1`, `epsilon_c2`,
  `epsilon_cu2`, `n_parabola`, `epsilon_c3`.
- **Steel design values** (#185): `Steel`, `SteelBar` and `SteelStrand` take and keep
  `gamma_s` (1.15 by default) and `epsilon_ud` (`None`, no limit, by default), and expose
  `f_yd = f_y/gamma_s` and `epsilon_yd = f_yd/E_s`.
- **`force_component_not_checked` warning.** A beam, slab, footing or wall given `V_y`,
  `M_z` or a torsion `M_x` reports it in `node.warnings`: its checks read `N_x`, `V_z` and
  `M_y` only, so a DCR below 1 says nothing about the rest. One warning per component,
  with the largest value given and the combinations that give it.

### Changed

- **EN 1992-1-1 reads γ_s from the steel.** The EN beam took it from the concrete, which
  fixed it at 1.15; it now uses `steel_bar.gamma_s`, so `SteelBar(gamma_s=1.0)` reaches the
  flexure and shear checks. With the default steel nothing moves.
- The README opens with a quick start that designs a beam and shows the result, a table of
  the elements each design code covers, the validation behind them, and a link to the
  calculators on [mentocalc.com](https://mentocalc.com). It no longer says mento does
  structural analysis or designs columns, which it does not yet. Its links are absolute, so
  they also work on PyPI, and the DOI badge points to the concept DOI that resolves to the
  latest release, as the citing guide does.

### Deprecated

- `Concrete_EN_1992_2004.gamma_s` warns and will be removed in 2.0: read `SteelBar.gamma_s`.
  The concrete's `str()` no longer prints γ_s.

## [1.4.0] - 2026-09-30

### Changed

- **A US customary section is shown in US customary units.** mento already designed a
  section whose `f_c` is in `psi` or `ksi` in those units, but it printed the result in SI:
  the beam and slab DataFrames, detailed printouts, Word reports and Markdown views wrote
  cm², kNm and MPa (As 8.55 cm², Mu 162.7 kNm, Vu 177.928865 kN for a 12×24 in beam under
  120 kip·ft and 40 kip), and the wall its geometry in cm and its bar spacings in mm. Now
  everything shown — the unit row and values of `check_flexure()` / `check_shear()`, the
  detailed printouts, the Word documents, `node.results`, `BeamSummary`,
  `ShearWallSummary`, the drawings and the `DesignWarning` messages — uses in, in², in²/ft,
  psi, ksi (fy), kip and kip·ft, and lb/ft³ for the density: As 1.33 in², Mu 120.0 kip·ft,
  ØMn 123.91 kip·ft, Vu 40.0 kip. A wall's length and height are in ft. The SI output is
  unchanged but for the stirrup mark below; snapshot tests of every SI output
  (`tests/reports/test_display_snapshots.py`) guard it. The DataFrames keep their columns,
  their order and their unit row first.
- **US bars are written by their ASTM size.** `3#6`, `2#6+1#5`, a slab or wall curtain
  `#4@12 in`, stirrups `1s#3@8 in` — the `@` because `#3/4 in` would read as three
  quarters of an inch. A bar diameter that is no ASTM size reads `Ø0.70"`.
- **The stirrup mark follows the report language.** `2sØ10 mm/15 cm` (*stirrup*) in
  English, `2eØ10 mm/15 cm` (*estribo*) in Spanish, in both unit systems. English is the
  default language, so the `str()` of `shear_design`, `reinforcement.transverse` and the
  stirrup options, the summaries and the drawings now write `s` unless
  `set_language("es")` is set.
- **`Forces` prints in the units it is given in.** Without `unit_system`, a force in kip,
  lbf or kip·ft is shown in kip and kip·ft (`Forces(V_z=12 * kip)` printed `53.38 kN`); one
  in kN, or none at all, stays metric. An explicit `unit_system` still wins.
- **CIRSOC 201-25 and EN 1992-1-1 refuse US customary units.** `Concrete_CIRSOC_201_25`
  and `Concrete_EN_1992_2004` with an `f_c` in `psi` or `ksi` raise a `ValueError`. Before,
  CIRSOC designed with ACI's US customary formulas under its own name, and EN failed with
  a `ZeroDivisionError` inside a check.

### Added

- **`bar_designation(d_b)` and `bar_diameter(number)`**, in `mento` and `mento.rebar`: the
  ASTM A615 size of a bar (`"#6"`) and its nominal diameter (`0.75 in`), from the one table
  (`mento.bar_sizes.ASTM_BAR_DIAMETERS`) the rebar search designs with.
- **US customary examples.** The single-element ACI 318-19 examples — beam check and design,
  one-way slab check, shear wall check and design — have US customary twins in the
  documentation (`*_imperial.ipynb`).
- **`BeamSummary` reads a US customary list**: its unit row accepts `kip`, `kip·ft`
  (or `kipft`), `psi` and `ksi`.

### Fixed

- **A `ShearWall` reads its own `V_c` and `f_yt`** (#171). Inherited from `RectangularBeam`,
  they stayed at the zeros a beam starts with; they now return the wall's V_c
  (ACI 318-19 §11.5.4.3) and the f_yt of its mesh from the last check, in the wall's units.
  The other half of #171, the detailed report of a US customary wall printing its geometry
  in cm, is the US customary output above.
- `BeamSummary.check(capacity_check=True)` printed ØMn,top / ØMn,bot in kN·m for a US
  customary beam.
- `BeamSummary.check()` showed `b` and `h` in the unit they were entered in under a `cm`
  heading; they are converted to the heading's unit now.
- The shear line of `node.results` / `shear_results` read the transverse reinforcement of a
  slab or footing as a beam's (count, diameter, spacing), so a footing with a Ø10 grid
  printed "10eØ21/43.0 cm". A slab strip now writes its grid as `format_transverse_rebar`
  does: `Ø10/21×43 cm`, `#3@8 in×12 in`. The beam label is unchanged.

## [1.3.1] - 2026-09-29

### Changed

- **A Calcpad sheet no longer counts as a validation source.** It reproduces a calculation,
  it does not publish one. The tests marked `published_example` — the number the release
  sends to mento-web — now reproduce only numbers printed outside mento: the worked
  examples of CRSI's *Design Guide on the ACI 318 Building Code Requirements for Structural
  Concrete* (§6.9, Examples 6.2, 6.3, 6.6, 6.7, 6.11, 6.12, 6.16, 6.17 and 6.18, flexure
  and shear), CSI's ETABS verification examples *ACI 318-19 Example 001* and *EN 2-2004
  Example 001*, the recorded ETABS runs of the flexure suite, The Concrete Centre and the
  eurocodeapplied.com calculators. The count goes from 39 to 58. The nine beam tests whose
  only reference was a Calcpad sheet, and the ρ_max test that read the ETABS workbook's
  own hand calculation, stay as regression tests at the end of `tests/elements/test_beam.py`,
  unmarked. `tests/architecture/test_published_examples.py` fails a `Source:` that names a
  Calcpad sheet.
- **The contribution guide asks for the published source itself.** A calculation is
  validated against a published example whose PDF or pages, with the page numbers, come
  with the pull request (or its full citation, when it cannot be redistributed); the
  Calcpad sheet that reproduces it is still included. The Validation tables of the Theory
  pages say which rows are published sources and which are Calcpad regression cases.

## [1.3.0] - 2026-09-27

### Migration notes

Nothing is removed, but four behaviours of 1.2.0 change in ways a program may notice:

- **Bars or stirrups set by hand drop the results.** `flexure_design`, `shear_design`, the
  per-combination checks and the warnings raise `DesignNotRunError` (or are empty) until the
  next `check()` or `design()`. Run a check after changing the reinforcement.
- **A slab layer counts its bars per width.** `RebarLayer.n` and `n_bars` are floats on a
  slab (`width / s`, 6.67 for Ø10/15 in a metre) and the steel follows from them; use
  `n_placed` / `n_bars_placed` for the whole bars to lay out. On a beam nothing changes.
- **A `ShearWall` no longer answers as a beam.** `reinforcement`, `flexure_design`,
  `flexure_checks` and `flexure_check_results` raise `NotABeamError` (an `AttributeError`);
  read `wall.mesh`, `wall.shear_design` and `wall.shear_checks`.
- **Some results move.** The one-way slab minimum is 0.0018·Ag; an over-reinforced section
  reports its strain-compatible capacity and does not comply past its tension-controlled
  limit (`complies`, `not_tension_controlled`); EN A_s,max is 0.04·b·h. The entries below
  give the numbers.

### Added

- **A design keeps its alternatives.** `beam.flexure_design.bottom.options` and
  `.top.options` are tuples of `RebarOption` — `layers` (the same `RebarLayer` objects the
  applied bars are read as), `A_s` and the `functional` the search ranks by — and
  `beam.shear_design.options` a tuple of `StirrupOption` (`n_stirrups`, `d_b`, `s_l`, `s_w`,
  `A_v`, `functional`). They come best first, and `options[0]` is the layout the section
  carries: the search's ranked table used to be dropped after its first row, and is now
  kept with the mechanical cover the design finished on. The stirrup alternatives are one
  layout per other bar diameter the code offers, lighter and heavier alike, each sized at
  its own depth; `functional` says what each one adds in steel, the excess of `A_v` over
  its own requirement plus one per extra stirrup. An alternative, longitudinal or
  transverse, is offered only if the finished section passes with it, and carries its
  `section_DCR`: the worst ratio of the section built with that option — flexure on both
  faces and the shear, under every combination — not the ratio of the result it hangs off
  (an ACI 20×50 under 100 kN·m and 120 kN has `shear_design.DCR` 0.748 and
  `shear_design.options[0].section_DCR` 0.993, the flexure's). A full `design()` verifies
  the alternatives once, on the section it finishes with. Which layout is built is
  unchanged: fewest stirrups first, least steel among those. How many options are kept is
  at most `BeamSettings(design_options=3)`. A check reports none, a footing offers none,
  and a face changed by hand after the design drops its own.

- **Detailing limits are reported as data.** `beam.warnings` and `node.warnings` are tuples
  of `DesignWarning` with a stable `code` (`As_below_min`, `As_above_max`,
  `not_tension_controlled`,
  `clear_spacing_below_min`, `bar_spacing_below_min`, `bar_spacing_exceeds_max`,
  `bars_do_not_fit`, `As_below_required`, `stirrups_required`, `Av_below_min`,
  `stirrup_spacing_exceeds_max`, `stirrup_spacing_exceeds_compression_support`,
  `stirrup_diameter_below_compression_support`,
  `stirrups_required_for_compression_support`, `shear_exceeds_section_limit`), a
  `message` in the language of `mento.set_language`, the `values` it quotes as quantities
  (and the `direction` of a limit that has two), the `face` and the `combinations` it
  occurs under. They are the limit rows the detailed reports mark with ❌, which until now
  were only text. A warning does not change a DCR. There is no code for the stirrup
  diameter alone: neither code states a minimum for a stirrup placed for shear only; the
  10 mm (6 mm under CIRSOC) the shear catalogue starts at is a preference, not a clause.
  The minimum §9.7.6.4.2 does state is for the stirrups that brace compression bars, which
  has its own code. `mento.design_warnings.combination_label(label, position)` gives the
  name a warning files a combination under: its label, or `#n` by its position (from 1)
  when it has none.

- **A wall's mesh and shear results are readable as data.** `wall.mesh` is a `WallMesh`
  with `.horizontal` and `.vertical` `MeshDirection`s (`d_b`, `s`, `rho`, `n_curtains`,
  `A_s` per unit length); `wall.shear_checks` holds one `WallShearCheck` per combination
  (`label`; `mesh`, the `WallMesh` it was checked with; `V_u`, `V_capacity` = ØVn,
  `V_max` = ØVn,max, `rho_t`, `rho_t_req`, `rho_l`, `rho_l_min`, `s_h_max`, `s_v_max`,
  `DCR`), and `wall.shear_design` a `WallShearDesign` with the mesh and the envelope;
  `mesh` is the second field of `WallShearCheck`, so build one by keyword.
  `wall.shear_check_results(forces)` returns the per-combination results without building
  the report, and `wall.warnings` reports the mesh limits missed with the new codes
  `mesh_ratio_below_min` and `mesh_spacing_exceeds_max`, plus `shear_exceeds_section_limit`
  against ØVn,max.

- **The minimum a face has to meet, `A_s_min_eff`.** `FlexureFaceCheck` and
  `FlexureFaceDesign` carry it next to `A_s_min`: under ACI 318-19 and CIRSOC 201-25 it is
  the smaller of `A_s_min` and 4/3·`A_s_calc`, the relief of §9.6.1.3; under EN 1992-1-1,
  and on a member on the ground, it is `A_s_min` itself. A designed face can sit below
  `A_s_min` and comply; it cannot sit below `A_s_min_eff`.

- **The maximum a face has to meet, `A_s_max_eff`.** `FlexureFaceCheck` and
  `FlexureFaceDesign` carry it next to `A_s_max`: under ACI 318-19 and CIRSOC 201-25 it is
  the tension steel the face can take and stay tension-controlled with the compression
  steel of the other face, `A_s_max + A_s'·f_s'/f_y` (§9.3.3.1, Table 21.2.2); under
  EN 1992-1-1 it is `A_s_max` itself. The detailed report's *Max.* column prints it, and a
  doubly reinforced face is checked against it instead of being excused (`✅ D.R.` now
  means "past `A_s_max`, within `A_s_max_eff`").

- **The release workflow publishes a test count.** After uploading to PyPI it attaches
  `stats.json` (`{"tests": N}`) to the GitHub Release and sends a `mento-release`
  `repository_dispatch` to `mento-calc/mento-web`. `N` counts the tests marked
  `published_example`: the 39 whose expected numbers come from a document outside mento —
  the Calcpad sheets of the ACI and EN beam cases (kept outside the repository), the EN
  1992-1-1 shear calculators of eurocodeapplied.com, The Concrete Centre's *How to design
  concrete structures using Eurocode 2*, 3. Slabs, and rows 27–49 of the ETABS/spreadsheet
  cross-check of the flexure suite. Each says where
  in that document the number is, in a `Source:` paragraph of its docstring, and
  `tests/architecture/test_published_examples.py` fails when one does not. 13 tests that pinned mento's
  own output — among them the 4/3 rule of §9.6.1.3 and the geometric floor where ETABS
  applies A_s,min, re-baselined EN checks, the slab tests whose Calcpad sheet still carries
  the beam minimum — are not marked. With nothing
  marked the workflow publishes 0 and warns; it never publishes the size of the whole
  suite. The dispatch needs the repository secret `MENTO_WEB_DISPATCH_TOKEN`, a token with
  `Contents: read and write` on mento-web; without it the step warns and the release goes
  on.

- **The crack-control cap of Table 24.3.2 on the bars nearest the tension face.**
  ACI 318-19 / CIRSOC 201-25 §7.7.2.2 (slabs) and §9.7.2.2 (beams) send them to
  Table 24.3.2, s ≤ min(380·(280/f_s) − 2.5·c_c, 300·(280/f_s)), with f_s = (2/3)·f_y as
  §24.3.2.1 permits: 300 mm with Grade 420 and 25 mm of cover. Slabs take it beside
  §7.7.2.3 in the design and the check (an ACI 12 cm slab under 7.5 kN·m goes from Ø10/34
  to Ø10/30; a footing with 50 mm of cover from 300 to 255 mm); beams get two
  `Maximum spacing` rows in the flexure report and `bar_spacing_exceeds_max` on the
  tension face (a 60×50 beam with 2Ø25 is 505 mm past a 292.5 mm cap), and the bar search
  lays a beam's tension face out within the cap (an ACI 40×50 beam under 80 kN·m goes from
  2Ø20, 310 mm apart, to 2Ø16 + 2Ø12 at 107 mm) and leaves a face no combination pulls --
  the compression steel of a doubly reinforced beam -- to its clear-spacing rules. EN
  1992-1-1 is unchanged: its slab cap stays
  §9.3.1.1(3) and its crack control needs the service stress mento does not have. New
  registry hook `max_bar_spacing_tension`. The beam computes the spacing
  (`RectangularBeam._tension_bar_spacing`), and the report row and the warning read it;
  the equation, `max_bar_spacing_crack_control`, takes `is_imperial` by keyword only.

- **Registry hooks for the alternatives and the compression bars.**
  `DesignCode.flexure_admissible` (tension-controlled under ACI 318-19 / CIRSOC 201-25,
  within the 0.04·b·h of §9.2.1.1(3) under EN 1992-1-1: the rule each flexure design
  already applied, now data of the registry), `DesignCode.stirrup_compression_support` and
  `DesignCode.min_stirrup_for_compression_bar`; `CompressionSupport` in
  `mento.codes.check_state`; `section_DCR` on `RebarOption` and `StirrupOption`. The new
  `DesignCode` fields default to `None` and sit beside the hooks they belong with
  (`min_stirrup_for_compression_bar` and `stirrup_compression_support` after
  `min_stirrup_diameter`, `max_bar_spacing_tension` after `min_bar_spacing_slab`,
  `flexure_admissible` last): build a `DesignCode` by keyword.

- **`stirrups_required_for_compression_support`.** A beam that relies on compression steel
  and carries no stirrups is told so, whatever the shear — ACI 318-19 / CIRSOC 201-25
  §9.7.6.4.1 — with the smallest stirrup §9.7.6.4.2 allows and the spacing §9.7.6.4.3
  gives it: an ACI 20×50 with 2Ø25 + 2Ø25 in two layers under 3Ø16 and no stirrups, at
  260 kN·m, is told No. 10 (9.5 mm) at 200 mm, where nothing was raised. A one-way slab is
  not held to it.

- **`tests/architecture/test_docs_references.py`** fails when a page under `docs/source` cites a
  `test_…` that `tests/` does not define.

### Performance

- **Word reports fill their tables in linear time.** `DocumentBuilder.add_table` wrote each
  cell through python-docx's `table.cell(i, j)`, which rebuilds the whole cell grid on every
  call, so a table cost the square of its cell count: 500 rows × 10 columns took 244 s and
  now take 0.7 s. The cells are read once per row, and the column widths and the verdict
  shading do the same. The `document.xml` written is byte for byte the one before.
- **The longitudinal bar search no longer hashes quantities.** The search dropped repeated
  layouts with `drop_duplicates` over the diameter columns, and hashing a pint `Quantity`
  converts it to base units: that was 42 % of the time of a one-way slab design. Repeats are
  now skipped inside the search on a key of bar counts and diameter indices, before their
  row is built. 200 `OneWaySlab` designs go from 20.2 s to 11.7 s; the combination table is
  the same, row for row and in the same order.

### Fixed

- **A beam's compression face is laid out without a cap an earlier check left.** With no
  negative moment the top is asked only for the compression the bottom needs, and nothing
  caps that; the design capped it with the `A_s_max` of the top that the last reporting
  check had left on the section (0 on a new beam). A design redone with its final stirrup
  searched the top under that cap: an ACI 20×25, f'c = 30 MPa, c_c = 40 mm, under
  45.19 kN·m ended on 2Ø12 + 1Ø12 in two layers under 2Ø25 (DCR 1.206) instead of 2Ø25
  with 2Ø32 above (DCR 0.879), and a design run after a check could differ from one run on
  a new beam.

- **A clear spacing equal to its limit is no longer lost to rounding.** The effective width
  came out of the unit conversions a hair short (12 cm − 2·(25 + 8) mm = 53.99999999999999
  mm), so two Ø12 bars sat 29.999999999999993 mm apart against the 30 mm vibrator limit and
  the selector dropped them: a 12×30 beam with 40 kN·m was designed with 4Ø10 = 3.14 cm²
  (DCR 1.53) instead of the 4Ø12 = 4.52 cm² that fit (DCR 1.13).

- **An over-reinforced section is no longer credited with strength it does not have.**
  Under ACI 318-19 and CIRSOC 201-25, a face past `A_s_max` had its tension steel cut back
  to `A_s_max + A_s'·f_s'/f_y` and kept at φ = 0.90, whatever the strain it reached. That
  overstated every section that is not tension-controlled: a CIRSOC 25×40 with 3Ø32 over
  4Ø16 at −206.90 kN·m read φMn = 213.4 kN·m (DCR 0.97) against the 196.2 it has
  (ε_t = 0.00252, φ = 0.685, DCR 1.055). The capacity now comes from strain
  compatibility with every bar at the stress its strain gives it and φ from ε_t
  (Table 21.2.2); nothing is capped. A tension-controlled doubly reinforced section reads
  exactly what it did. In a sweep of 960 ACI designs the old check had passed 32 whose real
  DCR reached 1.07.

- **A section that is not tension-controlled does not comply.** ACI 318-19 / CIRSOC
  201-25 §9.3.3.1 do not allow it in a beam (§7.3.3.1 in a one-way slab), but a doubly
  reinforced section was excused from the maximum altogether, and past it a section with
  DCR below 1 read as passing. The check now holds the face in tension to `A_s_max_eff`,
  and past it the section fails whatever its DCR: `FlexureFaceCheck.admissible` and
  `FlexureFaceDesign.admissible` are False, and `complies` on the face checks, the
  combination checks and `flexure_design` reads both the DCR and that; the detailed
  report marks the limit row and the DCR row of the face `❌ 9.3.3.1`; `BeamSummary`
  gives the beam ❌; and the new warning `not_tension_controlled` cites the article
  (`values["clause"]`). The DCR keeps its value, formed with the phi of the strain the
  section reaches. A 25×40 with 3Ø25 + 3Ø25 under 100 kN·m, DCR 0.640 against
  A_s = 29.45 > 14.07 cm², no longer passes. A design never accepts such a layout; it
  ends on one only when none closes, and says so. 195 of the 960 designs of that sweep
  had passed without any mark. Under EN 1992-1-1 the maximum is the 4 % of
  §9.2.1.1(3), a face past it is not `admissible` either, and the warning stays
  `As_above_max`.

- **A flexure design passes its own check.** The design accepts a layout only if it
  carries the moment and keeps within the code's limits — tension-controlled under
  ACI 318-19 / CIRSOC 201-25, within the 4 % of §9.2.1.1(3) on both faces under
  EN 1992-1-1 — and otherwise says it found none. To get there:
  - where no bars land between A_s,req and A_s,max (a narrow web jumps from 4Ø12 to 2Ø20)
    it takes the smallest layout past A_s,req instead of one below it;
  - it sizes the compression steel for the tension steel **placed**, not the area asked
    for, which the bars round up;
  - it chooses compression steel by the depth each candidate sits at, not by area alone:
    two layers of thin bars sit deeper, reach less stress and need more — a 15×30 section
    at 83 kN·m ran away to 2Ø25 + 2Ø25 on top and failed, where 2Ø25 in one layer works;
  - when its iteration ends on a layout that fails, it tries every pair of the layouts
    visited on the two faces, the faces being coupled, instead of repairing one face
    against whatever the other held.

  In the 960-design sweep every ACI design now either passes its check or warns
  `As_below_required`, and a brute-force search finds no valid layout for any of the
  ones that warn. `tests/design/test_flexure_design_properties.py` holds the property.

- **The vibrator size only spaces the top bars in a design.** The check and the warnings
  already held the bottom face to 25 mm (1 in.) and the bar diameter, but the bar search
  applied the 30 mm of `vibrator_size` to both faces, so it discarded bottom layouts the
  check would pass: a 15 cm web could not take three bars a layer. The bottom of a 15×30
  beam at 40 kN·m is now 2Ø12 + 1Ø10 over 2Ø10 + 1Ø10 = 5.40 cm² (DCR 0.92). The stirrup
  the flexure design assumes stays the `stirrup_diameter_ini` of the settings, even when
  the shear design later settles on a thinner one.

- **A design that cannot reach the steel it needs says so.** When no layout that fits the
  width carries the moment (tension-controlled, under ACI 318-19 / CIRSOC 201-25), the
  design leaves the closest it found — 4Ø12 in a 12 cm web asked for 5.18 cm² — and only
  the DCR used to show it. It now warns `As_below_required` on the face that fell short,
  quoting `A_s` and `A_s_req`, for as long as the face carries what the design left.

- **A moment no tension steel alone can carry is designed doubly reinforced.** Under ACI
  318-19 / CIRSOC 201-25, when the equation for singly reinforced steel had no solution
  (a negative discriminant) the requirement was set to A_s,max and the compression-steel
  branch never ran: a 15×30 beam at −80 kN·m reported A_s,req = 5.6 cm² on top and none
  below. It now reports the couple, 10.94 cm² above and 8.48 cm² below, and A_s,req no
  longer drops as the moment grows. Where the compression bars sit too close to the
  neutral axis to help (f_s' − 0.85·f'c ≤ 0, a shallow section) it no longer asks for a
  negative area of them — −39 cm² — but for none.

- **Under ACI 318-19 / CIRSOC 201-25, the maximum is only read on the face the
  combination puts in tension.** The bars a negative moment asks for on the bottom are
  compression steel, and a combination with no moment pulls neither face, yet both were
  held to A_s,max and warned. The detailed report skips the same check; it still prints the
  limit. EN 1992-1-1 keeps both faces: its 4 % caps "tension or compression
  reinforcement".

- **The flexure design loop no longer stops when only one face has settled.** It took a
  repeated layout on either face as a limit cycle, which is also what a face that has
  converged does while the other is still moving; it now waits for the pair of layouts to
  repeat.

- **`As_below_min` no longer fires on a face the 4/3 relief covers, and fires when it does
  not.** The warning read the flag that says the *requirement* adopted 4/3·A_s_calc, so it
  stayed silent on bars checked by hand between A_s_calc and 4/3·A_s_calc. It now compares
  the steel provided against `A_s_min_eff`, and quotes that minimum by its name,
  `A_s,min,eff`; `values` carries `A_s_min` as the clause writes it and `A_s_min_eff`, the
  minimum the face has to meet after the 4/3 relief of §9.6.1.3, which is the one it is
  compared against. The detailed flexure report marks a face the relief covers
  `✅ 9.6.1.3` instead of the bare article number.

- **`ShearWall` no longer answers as the beam it inherits from.** `shear_design`,
  `shear_checks` and `shear_check_results` described stirrups the wall does not have and
  DCRs that were not its own (7.37 and 15.6 for a wall whose check gives 0.58); they now
  return the wall's results. `reinforcement`, `flexure_design`, `flexure_checks` and
  `flexure_check_results` raise `mento.shear_wall.NotABeamError` pointing to `wall.mesh`
  — an `AttributeError` that is also a `NotImplementedError`, so
  `hasattr(wall, "reinforcement")` is False and `getattr(wall, "reinforcement", None)`
  takes its default, and a loop over beams and walls can ask for the member.

- **The stirrup spacing limit halves at 0.33√f'c·bw·d, not 0.083.** ACI 318-19 /
  CIRSOC 201-25 Table 9.7.6.2.2 halves the limits once the nominal `Vs,req = (Vu − φVc)/φ`
  passes `0.33·√f'c·bw·d` (4·√f'c·bw·d in psi), with no λ. 1.2.0 compared `Vu − φVc`
  against `0.083·λ·√f'c·bw·d`, the threshold of §9.6.3.1, so an ordinary beam was held to
  d/4: a 20×60 beam of f'c = 25 MPa under Vu = 120 kN now gets d/2 in the check and the
  design alike. (#161)

- **`design()` gives the same result every time.** It read the stirrup diameter the
  previous run had left on the section, so a second run on the same beam could detail
  1eØ10/27 after 1eØ10/28. A design now starts from the same state however it is called
  — the stirrup the settings assume and the placeholder bars — and every stirrup
  diameter is sized against the demand and the spacing limits of the section it would
  make, so the applied layout is read at the depth the finished beam has: the first
  design used to pick 28 cm at the depth of the 8 mm starter stirrup, past the 27.95 cm
  limit of the beam once its Ø10 was placed.

- **A full design passes its own check with the stirrups it ends with, or says what it
  misses.** `design()` designed the flexure at the depth of the starter stirrup and never
  looked at it again once the shear design chose another. A heavier stirrup sank the bars:
  an ACI 318-19 20×50 with f'c = 25 MPa under 150 kN·m got 2Ø25, φMn = 150.7 kN·m at the
  Ø8 depth and 149.9 at the 1eØ10 the shear design picked for 250 kN — DCR 1.0005 and no
  warning, since the search never saw a shortfall. A lighter one lifted them, and under
  EN 1992-1-1 lifted A_s,min with d (§9.2.1.1(1)) past the bars placed: a 30×80 under
  30 kN·m and 80 kN carried 2Ø12 + 1Ø10 = 3.047 cm² against 3.046 at the Ø8 depth and
  3.054 at the 1eØ6, and warned `As_below_min` on its own bars. It also narrowed or
  widened what the bars had between the legs: a CIRSOC 12×30 under 40 kN·m and 50 kN was
  declared short (2Ø12 + 2Ø12, DCR 1.129, `As_below_required`) because Ø16 did not fit
  beside an 8 mm stirrup, when the 1eØ6/12 it ends with leaves 58 mm and 2Ø16 + 2Ø12 carry
  it at DCR 0.80. When the section as the shear design left it fails its flexure check,
  `design()` now designs the flexure again with that stirrup on the section, and the
  stirrups again for the new bars, until the pair passes or repeats. When no round passes,
  the design ends on the one that came closest — bars that fit first, then the smallest
  flexure DCR — and warns what it is short of: a CIRSOC 20×25 with c_c = 40 mm under
  43.32 kN·m and 21.8 kN keeps the 2Ø16 + 1Ø16 under 2Ø32 of its first round at DCR 1.171
  with the 1eØ10/9 the shear design picks, against 1.340 from the round redone at the
  Ø10 depth, and warns `As_below_required` on the bottom. A one-way slab can have no such pair at all, since its depth jumps by
  a bar when the shear design adds or drops stirrups: an ACI 100×15 slab with f'c = 20 MPa
  under 46.9 kN·m and 60 kN needs stirrups with Ø10/6 and falls 1 % short over them, and
  needs none with Ø10/5, which is past A_s,max. It ended on Ø10/7 over a Ø10 grid at
  DCR 1.103 with no warning, and now ends on Ø10/5 with no stirrups, warning
  `As_above_max` and `As_below_required`. In a sweep of 480 ACI / CIRSOC / EN designs
  (b 20–60, h 40–80, 30–400 kN·m, 80 and 250 kN) 28 used to fail their own check without
  saying so — 24 past DCR 1 with no warning, 4 warning `As_below_min` on their own bars;
  with this and the stirrup fixes below none does, and every one of the 15 left past DCR 1
  carries `As_below_required`, `not_tension_controlled` or `shear_exceeds_section_limit`.
  `design_flexure()` and `design_shear()` on their own are unchanged, and a design still
  gives the same bars every time.

  A design starts at the smallest stirrup its code's shear design can pick, never below
  `stirrup_diameter_ini`: Ø10 under ACI 318-19 in metric units, whose catalogue starts
  there, where every beam used to start at Ø8, get a Ø10 and design its flexure a second
  time at a depth no ACI beam has. A design that passes is 12 % faster under ACI 318-19
  (0.25 → 0.22 s in a sweep of 216 beams), and 16 of those 216 came out with a different
  layout, all passing. A design that does not close is searched at the depth it will
  have: the 20×25 above ends on 3Ø12 + 3Ø10 under 2Ø25 at DCR 1.166, warning
  `As_below_required`, where the Ø8 round used to land on 2Ø20 over 2Ø10 at 1.010.

- **The stirrup design is sized at the depth of its own diameter.** Every bar the code
  offers is sized against the `A_v,req` and the Table 9.7.6.2.2 row read with that bar on
  the section, so the applied layout passes its own check by construction. The design
  used to repeat itself with the diameter it chose and, when two diameters kept trading
  places (8 → 10 → 8), applied a row sized at the other's depth: a CIRSOC 30×40 with
  f'c = 20 MPa under 60 kN·m and Vu = 180 kN got 1eØ10/15 against a limit of 8.9 cm, and a
  25×50 with f'c = 25 MPa under 60 kN·m and Vu = 300 kN got 1eØ10/10 with A_v =
  15.71 cm²/m against 15.78 required; they now get 1eØ8/9 and 1eØ8/6. The outer loop is
  gone. An alternative's `functional` is measured against its own demand.
  `Rebar.transverse_rebar` takes an optional `demand`, a callable that reads
  `(A_v_req, V_s_req)` off the section with each bar diameter on it; left out, the two
  values passed stand for every diameter.

- **Stirrup alternatives are built and checked on the finished section.**
  `shear_design.options[1:]` are one layout per other bar diameter, lighter and heavier
  alike; each is built on the section, checked for shear and flexure under every
  combination, and kept only if it passes. `StirrupOption.section_DCR` says at what
  ratio; `options[0]` is the applied layout with its own. They were described as "the
  same cage in a heavier bar" and never built: in the 480-design sweep above, 110 of the
  960 offered failed when they were (an ACI 25×50 under 150 kN·m and 350 kN offered
  1eØ16/11, which sits the bars 6 mm deeper and takes the section past its shear limit,
  DCR 1.007).

- **Longitudinal alternatives are verified on the finished beam.**
  `flexure_design.<face>.options[1:]` are rebuilt after the design ends — the stirrups it
  chose, the other face as applied — and kept only if the beam carries both moments and
  the shear with them, within the code's limits on its reinforcement (tension-controlled
  under ACI 318-19 / CIRSOC 201-25, 4 % under EN 1992-1-1) and its stirrups, and the bars
  fit; `RebarOption.section_DCR` says at what ratio. They came from the last Picard
  iteration with the 8 mm starter stirrup, ranked by area, and some failed when placed
  (ACI 20×60, Mu = 80 kN·m: the fourth row of the search, 3.93 cm², offered with
  `design_options=4` and at DCR 1.023 once built; EN 20×60 at 400 kN·m and 250 kN: 2Ø32
  on top took the bottom face to 1.001). The bars also set the depth the shear is read
  at: an ACI 12×25 under 8 kN·m and 78 kN offered 2Ø10 + 2Ø10 in two layers, at a flexure
  DCR of 0.404, and its shear DCR is 1.085 once built. Trying the alternatives leaves the
  design's `bars_do_not_fit` where it was.

- **A footing offers no alternatives.** Its mat is chosen as a whole; the per-face rows
  the mat replaced were listed after it and were not alternatives to it (in a sweep of
  288 footings — the three codes, 1 m × 15–80 cm, c_c = 50 mm, ±10 to ±250 kN·m — 273
  listed some, and some of those failed: an EN 1 m × 15 cm footing under −30 kN·m offered
  Ø12/15 on top, DCR 1.065 once built).

- **Stirrups that brace compression reinforcement.** A section whose flexure relies on
  compression steel now holds its stirrups to ACI 318-19 / CIRSOC 201-25 §9.7.6.4: spacing
  at most the least of 16 d_b of the compression bar, 48 d_b of the stirrup and the least
  dimension of the beam (§9.7.6.4.3), and a stirrup no thinner than §9.7.6.4.2 (ACI: No. 10
  up to a No. 32 bar, No. 13 above) / CIRSOC Tabla 9.7.6.4.2 (6 to 12 mm by bar) require.
  The shear design applies both, reading each stirrup diameter with the compression steel
  the section relies on at that diameter's depth; the check reports
  `stirrup_spacing_exceeds_compression_support` and
  `stirrup_diameter_below_compression_support`, read off the section and not a
  combination. mento's own designs broke both (ACI 20×50, Mu = 260 kN·m, Vu = 60 kN:
  1eØ10/21 against 200 mm; CIRSOC 20×40, Mu = 200 kN·m, Vu = 60 kN: Ø6 where the table
  asks Ø8; an ACI 15×50 with f'c = 40 MPa under 211.5 kN·m, singly reinforced at the depth
  of the 8 mm starter stirrup and doubly reinforced at that of the Ø10 it gets: 1eØ10/21
  against 150 mm). A one-way slab is not held to it: ACI 318-19 §7.7.5.1 / CIRSOC 201-25
  §7.7.5 send its transverse reinforcement to §9.7.6.2 alone. §9.7.6.4.4 — every corner
  and alternate compression bar in a stirrup corner, none farther than 150 mm clear from
  one that is — is not checked: mento does not know which bars the legs enclose. EN
  1992-1-1 §9.2.1.2(3) (15·φ) is not applied yet. A section relies on its compression steel
  when a combination's moment needs it, and also when the tension steel placed is past
  A_s,max and admissible only through it (A_s,max,eff, the face the report marks "D.R."):
  a CIRSOC 40×80 H30 under 1196.5 kN·m asks 51.90 cm², takes 11Ø25 = 54.00 cm² against
  A_s,max = 53.88 cm², and its 2Ø10 on top lift the limit to 55.36 cm²; set with 1eØ8/30 it
  now warns against 160 mm, and the design details 1eØ6/16 where it detailed 1eØ8/30.

- **A slab strip is counted as bars per metre.** `Ø10/12` on a metre is 8.33 bars,
  6.54 cm²/m, not the 9 bars (7.07 cm²) that covered the strip. The design rounds the
  spacing down to the whole centimetre, so the strip never carries less steel than the
  search chose; a CIRSOC 100×25 strip under 80 kN·m used to be reported at DCR 0.995 with a
  real DCR of 1.071 per metre, and a 100×30 strip designed to its 5.40 cm² minimum
  carried 5.24. The footing's mat search counted the same way and is read the same.
  `RebarLayer.n` and the `n_bars` properties are floats now (still whole on beams), and
  `format_longitudinal_rebar` takes a float count. What is placed is a whole number of
  bars: the new `RebarLayer.n_placed` and `n_bars_placed` give `ceil(width / s)` — 7 for
  Ø10/15 in a metre, laid at 15 cm, the last a little past the metre — and a section
  drawing shows those.

- **A bar count that comes in as a float prints whole.** `format_longitudinal_rebar(2.0,
  "16")` printed "2.0Ø16"; it prints "2Ø16". A beam given its bars as floats —
  `set_longitudinal_rebar_bot(2.0, 16 mm, 1.0, 12 mm)`, a spreadsheet cell, a numpy float —
  reads "2Ø16 mm + 1Ø12 mm" in `reinforcement` and `flexure_design` now that a slab's count
  is a float, and a slab keeps its fraction of a bar and its `Ø10 mm/12 cm`.

- **The slab minimum belongs to the face in tension.** ACI 318-19 §7.6.1.1 / CIRSOC 201-25
  §7.6.1 is a flexural minimum (R7.6.1.1 / C 7.6.1): under a combination with no moment
  both faces report `A_s,min = 0`, as a beam does, instead of 0.0018·Ag on each and an
  `As_below_min` on a face nothing pulls. The design still places the studio's 1.8‰ on a
  face with no moment.

- **ρl,min of a wall reads the horizontal mesh it carries.** ACI 318-19 / CIRSOC 201-25
  §11.6.2(a) put the plain ρt in Eq. (11.6.2) and cap ρl at the ρt required for strength by
  §11.5.4.3; mento fed the equation the required ratio, under which the cap could never
  bind. `WallShearCheck.rho_l_min`, `WallShearDesign.rho_l_min`, the report and the design
  now use max(0.0025, min(0.0025 + 0.5·(2.5 − hw/lw)·(ρt − 0.0025), ρt,req)) with the ρt
  provided: a 25×400 wall, hw = 3.5 m, with Ø12/15 E.F. under 2000 kN needs ρl,min =
  0.00337 (was 0.00321), and its design gives Ø10/17 E.F. vertical instead of Ø12/27.
  `min_vertical_reinforcement_ratio(hw_lw, rho_t, rho_t_req)` takes the provided ratio as
  its second argument and the required one as the cap.

- **`ShearWallSummary.check()` fails a wall that misses a limit under any combination.**
  The status came from the pass flag of the last combination checked; a wall that missed
  ρl,min under the governing one and met it under the last came out ✅. It is now DCR ≤ 1
  under every combination and no `wall.warnings`, so a mesh spacing past §11.7 fails the
  status as well.

- **`wall.shear_design` never pairs one mesh with another's DCR.** `WallShearCheck`
  carries the `mesh` it was checked with and the design is built from it; a mesh set by
  hand afterwards drops the results (`shear_checks` and `warnings` empty, `shear_design`
  raises `DesignNotRunError`) until the next check.

- **A wall's notebook summary no longer prints one mesh with another's results.** After a
  mesh set by hand, `wall.shear_results` showed the new mesh beside the ρt and DCR of the
  one checked: a 25×400 wall checked with Ø10/15 E.F. at 2000 kN and then given Ø6/45
  E.F. printed "Ø6/45 cm E.F., ρt=0.00419 … DCR=0.89", where Ø6/45 gives 0.0005 and 1.83.
  It now says the results are not available, and `results` shows the wall data alone,
  until the next check.

- **An imperial wall reports in kip.** `WallShearCheck.V_u`, `V_capacity` and `V_max`, the
  wall's attributes and the detailed strength table came in kN (the table labelled them
  kip).

- **`ShearWallSummary` writes an imperial wall in its own units**: t in in, lw and hw in
  ft, the mesh in in ("Ø0.5/8" for #4 @ 8 in, which printed "Ø13/20"), the forces in kip
  as before. The units row of the input accepts `in`, `kip` and `kipft`.

- **A wall at exactly ØVn,max is not past it.** Vu = ØVn,max worked out apart
  (0.75·0.66·√25·Acv = 2475.0000000000005 kN on a 25×400) raised
  `shear_exceeds_section_limit`, and a wall checked for that shear alone came out ❌ in
  `ShearWallSummary`, at DCR 1.0000000000000002; the wall now takes the rounding
  tolerance the beam already did.

- **`hw` is the height of the entire wall, or of the segment considered** (ACI 318-19 /
  CIRSOC 201-25 Chapter 2), not the storey height: the class docstring and the user guides
  said otherwise, and hw/lw sets αc and ρl,min. Wall clause numbers in the docs and the
  roadmap follow ACI 318-19 (§11.5.4.3 for αc and Vn, §11.5.4.2 for Vn,max, §11.6.2(b) for
  ρt,min, §11.7.2.1 / §11.7.3.1 for the spacing).

- **`shear_exceeds_section_limit` reads the limit of the section however it is
  reinforced:** under ACI 318-19 / CIRSOC 201-25 the Eq. (22.5.1.2) limit with the V_c of
  Table 22.5.5.1 for a section carrying A_v,min (V_c rises from row (c) to rows (a)/(b)
  once it does), under EN 1992-1-1 V_Rd,max of Eq. (6.9) at θ = 45°. A section that is
  only short of stirrups is no longer told to enlarge the section: a 20×60 with 2Ø12 and
  no stirrups under 320 kN was, at φV_max = 309 kN, while 2eØ10/10 on it carries the load
  at DCR 0.92 (its limit is 354 kN). `ShearCheckState` / `ENShearCheckState` carry it as
  `section_shear_limit`; `phi_V_max`, `V_Rd_max` and the report rows are unchanged.

- **An EN section with no stirrups is asked for the shear reinforcement the demand
  needs:** the minimum of §9.2.2 while V_Ed ≤ V_Rd,c (§6.2.1(3)–(4)), the truss of §6.2.3
  at the angle the demand fixes past it (§6.2.1(5)). `stirrups_required` quoted A_v,min
  whatever the shear: 2.40 cm²/m for a 30×50 under 150 kN, which needs 3.28.

- **The clear spacing between bars follows the stirrup.** `set_transverse_rebar`
  recomputes it, so `clear_spacing_below_min` no longer depends on whether the stirrups
  were set before or after the bars, nor waits for a reporting check.

- **`bars_do_not_fit` is cleared for a face given bars by hand** (beam and slab setters);
  it used to outlive the design that raised it.

- **`clear_spacing_below_min` is not reported for a face whose layers hold one bar
  each:** there is no pair to measure.

- **`DesignNotRunError` and `NotABeamError` are exported from `mento`**, so a program
  catches them without knowing which module raises them.

- **`mento.EN_1992_2004_beam`, `mento.ACI_318_19_beam` and `from mento import *` work in
  a fresh interpreter.** The lazy loader read the code modules off `mento.codes`, which
  only held them once something else had imported them.

- **Changing a beam's or slab's reinforcement by hand drops its results.** The setters
  (`set_longitudinal_rebar_bot/top`, `set_transverse_rebar` and the slab's) left
  `flexure_design`, `shear_design`, the per-combination checks and the warnings describing
  the section as it was checked: set a lighter stirrup after a design and `shear_design`
  still showed the old one. They now drop them, as the wall's setters do, until the next
  check or design, which raises `DesignNotRunError` meanwhile; the design's own placements
  keep them. The design's verdicts go with them: `As_below_required` and `bars_do_not_fit`
  used to clear face by face, and now clear with any change.

- **Two detailed-report rows no longer fail what no clause asks.** "Minimum rebar
  diameter" held every stirrup to the 10 mm (6 mm under CIRSOC) the shear catalogue starts
  at, a preference, and now holds only the stirrups that brace compression bars, to the
  minimum of ACI 318-19 / CIRSOC 201-25 §9.7.6.4.2; elsewhere it has no minimum. "Minimum
  spacing" failed a face whose layers hold one bar each, which has no clear distance
  between bars to measure. Both now read as the warnings do.

- **`As_below_required` is only raised on a face short of its moment** (DCR past 1). It
  used to land on the compression face of a doubly reinforced design, quoting the
  compression steel the other face would need — hundreds of cm² on a 40×25 — and on faces
  that carried their moment but were not tension-controlled, quoting an A_s above the one
  required. The first had nothing to add to the tension face's own warning; the second is
  what `not_tension_controlled` says.

- **A wall is held to lw/5 and lw/3 only where the concrete does not carry the shear.**
  ACI 318-19 / CIRSOC 201-25 §11.7.3.1 and §11.7.2.1 add those limits to 3h and 450 mm
  "if shear reinforcement is required for in-plane strength", which mento now reads as
  Vu > φVc for the combination; it applied them always. An ACI 20×100 wall under 100 kN,
  below φVc = 127.5 kN, is no longer ❌ for a 25 cm spacing against lw/5 = 20 cm. The wall
  design meshes to the tightest limit over its combinations, and
  `mesh_spacing_exceeds_max` quotes the clause and when lw/5 or lw/3 enters.

- **A combination with no label is named `#n` by its position** in `combinations`; an
  empty tuple now means a limit of the section alone, as documented.

- **`mesh_ratio_below_min`, `mesh_spacing_exceeds_max` and `stirrup_spacing_exceeds_max`
  carry their `direction` in `values`** (`"h"`/`"v"` for a wall mesh, `"l"`/`"w"` for
  stirrups), as the module documented; it only survived in the text, which changes with
  `set_language`.

- **Warning messages print as many significant figures as it takes to tell a value from
  its limit** (`13 cm exceeds the maximum 12.95 cm`, not `13 cm … 13 cm`).

- **The slab minimum is documented as what it is.** `OneWaySlab` no longer says its
  minimum is sized with the beam rule of §9.6.1.2 "as a known open point";
  `Section.support` cites §13.3.2.1 → §7.6.1.1 instead of a "§9.6.1.1(b)" that does not
  exist; and the footing theory page and docstrings quote §8.6.1.1 as printed —
  "0.0018Ag, or as defined in 8.6.1.2" — noting that the minimum over the punching
  critical section of 8.6.1.2 is not implemented.

- **The foundation minimum mento applies under EN 1992-1-1 is cited to its source,
  EHE-08 Tabla 42.3.5 note (1)** (1.0‰ / 0.9‰ of the gross section per direction, at
  f_yk = 400 / 500 MPa); EN §9.8.1 and §9.8.2.1 state only a minimum bar diameter. The
  300 mm footing cap is EHE-08 art. 58.8.2, not EN §9.8.2.1. The rule is unchanged.

### Changed

- **`tests/` is organised in folders, and the validated cases have their own.** The
  suite follows the package — `architecture/`, `equations/`, `materials/`, `sections/`,
  `elements/`, `design/`, `reports/` — and `tests/validation/` holds exactly the 39 tests
  marked `published_example`, the ones whose numbers come from a Calcpad sheet, the
  ETABS/spreadsheet cross-check, The Concrete Centre's guide or eurocodeapplied.com.
  `tests/architecture/test_published_examples.py` fails if a marked test lives elsewhere or
  an unmarked one lives there. The beam examples both folders use moved to `conftest.py`,
  and the pint adapters of the ACI flexure functions to `tests/helpers.py`.

- **A one-way slab takes the slab minimum, 0.0018·Ag, under ACI 318-19 and CIRSOC 201-25.**
  `OneWaySlab` used the beam minimum of §9.6.1.2, ρmin·b·d, and the 4/3 relief of
  §9.6.1.3 that goes with it. A one-way slab is designed under Chapter 7, and its minimum
  is §7.6.1.1 (CIRSOC §7.6.1): 0.0018·b·h on the gross section, which §9.6.1.3 does not
  relieve — the same clause a `Footing` already reached through §13.3.2.1. A 100×20 strip
  with ADN 420 goes from As,min = 5.63 cm² to 3.60 cm², and a face whose moment asks for
  less than that is now designed to the minimum itself rather than to 4/3·A_s,calc. The
  Calcpad sheet "ACI 318-19 Slab Flexure 01 - Metric" was written with the beam minimum
  and needs the same update. EN 1992-1-1 is unchanged.

- **The slab and footing minimum is 0.0018·Ag for every steel grade.** mento scaled it as
  0.0018·420/f_y with a 0.0014 floor, the Table 7.6.1.1 / 24.4.3.2 of ACI 318-14.
  ACI 318-19 withdrew that reduction (R24.4.3.2) and CIRSOC 201-25 prints the flat ratio
  as well. With ADN 420 or Grade 60 nothing changes; a B500S footing goes from 1.51‰ to
  1.8‰, and for f_y below 420 MPa the minimum goes **down**: the old scaling
  0.0018·420/f_y gave 2.7‰ at f_y = 280 MPa (Grade 40) and 2.16‰ at 350 MPa, where the
  flat ratio is 1.8‰ (a 1 m × 200 mm footing with f_y = 280 MPa goes from 5.40 cm² to
  3.60 cm²; ACI 318-14's Table 24.4.3.2 had 0.0020 for those grades, ACI 318-19 prints
  0.0018 for all).

- **EN 1992-1-1 A_s,max is 0.04·b·h**, the 0.04·A_c of §9.2.1.1(3) with A_c the concrete
  section (§1.6). It was 0.04·b·d, tighter by the cover and different on each face: a
  20×60 C30/37 with 3Ø32 + 2Ø32 + 1Ø20 = 43.35 cm² below (d = 526 mm) was held to
  42.1 cm² there and 44.9 cm² on top, and warned `As_above_max`; both faces now take
  48.0 cm². The check, the design and the `flexure_admissible` gate read it.

- **Under ACI 318-19 / CIRSOC 201-25 a bottom face with no moment is held to 1.8‰ of
  b·h.** The design already gave it that floor (a member always carries bottom steel), but
  the check reported a zero minimum, so a bottom left bare under a shear-only combination
  passed. The check now holds it to the same floor, with no 4/3 relief, and warns
  `As_below_min`; the top face keeps no minimum. A cantilever strip detailed with top bars
  only is warned on its bottom under a shear-only combination.

- **Under EN 1992-1-1 a top face that no combination puts in tension takes no minimum.**
  A combination with no moment held the top to §9.2.1.1(1) as well as the bottom, and a
  beam or slab designed for shear alone was warned `As_below_min` on its bare top. The
  bottom keeps its minimum: a member always carries bottom steel.

- **The EN 1992-1-1 flexure DCR is no longer rounded before it is compared with 1.** It
  was rounded to three decimals where it was computed, so a face up to 0.05 % short of its
  moment read 1.000, passed, and the design accepted layouts that short. The reports still
  print it to three decimals.

- **mento runs on pint 0.26.** The cap added after 0.26 broke CI is lifted and the
  dependency is `pint>=0.24` again. pint 0.26 types every arithmetic result as
  `PlainQuantity`, the base class of the registry's `Quantity`, so annotating with
  `pint.Quantity` rejected the result of any calculation under strict mypy. mento now
  annotates with `mento.units.Quantity`: the base class for the type checker and the
  registry class at runtime, so `isinstance` checks and user-side construction are
  unchanged. Under 0.26 the pretty multiplication sign in printed quantities is `⋅`
  (U+22C5) rather than `·`; the test that pinned the old sign now formats the expected
  value with pint itself, as the imperial one already did.

## [1.2.0] - 2026-09-09

How a Word report looks is now something a caller decides. The tables carried Word's
own `Light Shading`, whose colours were unreachable and whose fill Word overrode with a
theme; mento writes its own style definition instead, and `set_table_style` chooses it.

### Added

- **The section over a report's first three tables is called "Section Data".** It was
  called "Materials", which named only the first of the three tables under it — the others
  are the geometry and the design forces. The shear section that follows the limit checks
  is "Strength Checks" rather than "Design checks", because it is the strength that is
  checked there whether the run was a check or a design. Both are renamed in the per-beam
  reports, the shear wall report and the summaries, and both are translated. (#157)

- **The report headings are numbered and coloured.** The title is a `Heading 1` and the
  sections under it are `Heading 2`, numbered `1`, `1.1`, `1.2` … The numbers are Word's
  own rather than text mento wrote: the heading styles are attached to a multilevel list
  defined once in the document, so a section moved, deleted or inserted in Word renumbers
  the rest. The `Heading 1` is `#0A3E81`; the sub-headings, the running text and the tables
  are all `#323232`, so the one colour that appears reads as a heading rather than as
  decoration — `TableStyle.text_color` follows, and its default is no longer `1A1A1A`.
  Word's built-in heading styles are named in terms of the document theme twice over —
  `w:themeColor` beside `w:color`, `w:asciiTheme` beside `w:ascii` — and Word resolves the
  theme side first, the same trap as the theme fill in a table style. The colour survives
  because python-docx replaces the whole `w:color` element; the font needed the theme names
  removed by hand, which showed up in a place nobody looks: a heading's number is drawn in
  the paragraph mark's font, and the mark kept the theme's Calibri while the heading text,
  set run by run, was Lato. (#157)

- **The detailed annexes close on one page.** `flexure_results_detailed_doc()` and
  `shear_results_detailed_doc()` ran to two pages, and the title sat below the top margin
  rather than on it. Both came from python-docx's template defaults, which mento never
  overrode: 1.15-line spacing and a 10 pt gap after every paragraph. The extra leading of a
  multiple-spaced line goes *above* the text, and a heading's paragraph mark keeps the
  heading style's 14 pt whatever size its runs are, so a 10 pt title was set at the foot of
  a 14 pt line. `Normal` now carries single spacing and no trailing gap, a heading's mark
  is sized to its text, the space around a heading belongs to the heading, and the
  paragraph that keeps two tables from merging is 3 pt rather than a full line of body
  text. With the document text at 8.5 pt and `TableStyle.cell_padding_pt` — a new field —
  defaulting to 0.8 pt, a detailed annex produces
  one-page flexure and shear annexes under both ACI 318-19 and EN 1992-1-1, measured in
  Word. They stay one page whatever is checked: each report is built from the governing
  combination rather than from every one of them, so its tables have a fixed shape — 42
  rows for a flexure report, 40 for a shear one. `TableStyle(cell_padding_pt=1.4)` restores
  Word's own padding. (#157)

- **The Word tables have a style of their own, and it can be set.** Every table was tagged
  with Word's built-in `Light Shading`, whose grey and rule weights live in python-docx's
  template where no argument reaches them, whose fill names a colour and a *theme* colour
  at once — Word resolves the theme, so the grey on the page was never the grey declared —
  and which bolds the first column, which the builder then undid cell by cell. mento now
  writes its own definition into the document's `styles.xml`, once per document however
  many tables point at it, and `mento.set_table_style(TableStyle(...))` chooses it for the
  rest of the session the way `set_language` chooses the language. The knobs are the band
  fill and size, the header fill, colour and weight, the text and border colours, and the
  rules above the header, under it, at the foot, between rows and between columns. Because
  the look is a rule in the document rather than paint on the cells that existed when it
  was written, a row added in Word afterwards is banded like the rest. Colours are six hex
  digits and a `#` raises rather than being dropped silently by Word; thicknesses are
  points, clamped to the 0.25–12 pt Word will draw, and a thickness of zero means no rule.
  The default look is unchanged in kind — banded grey, bold header, ruled top, header and
  foot — and the green and red of a verdict column still outrank it. (#157)

### Added

- **`set_language` now reaches the summaries.** It translated every detailed report but
  stopped at `BeamSummary` and `ShearWallSummary`, which printed English tables and wrote
  English Word documents whatever the language was set to — the user guide said as much.
  `check()`, `flexure_results()` and `shear_results()` now return their DataFrames in the
  active language, and `results_detailed_doc()` writes a translated document: it was
  building its `DocumentBuilder` without passing the language along, and naming its
  headings with f-strings, so the interpolated text could never match a catalog key. Only
  the columns holding words are translated — `Beam`, `Label`, `Level`, `Position` and its
  `Top`/`Bottom`, `Status`. `b`, `As,bot`, `Av` and `DCRv` are the notation of the design
  code and stay identical in every language, as everywhere else in the catalog. English
  output is unchanged. (#155)

- **The sign convention is documented.** `N_x` is positive in compression, which is what
  feeds σ_Nu into v_c under ACI 318-19 §22.5.5.1 and σ_cp under EN 1992-1-1 §6.2.2(1), so
  a tension force entered positive is unconservative and silent; `M_y` is positive
  sagging and selects the tension face; `V_z` is a magnitude, and the design routine sizes
  stirrups from the largest required `A_v`, so a negative one reads as a smaller demand.
  The coordinate system page states all three with the clause each comes from, and the
  forces page states them where the components are introduced. No behaviour change — this
  is what the code already did, written down. (#155)

### Fixed

- **A translated summary table lost its pass/fail shading.** The Word builder looked its
  verdict column up by the English name and raised `KeyError` on a frame that had already
  been translated. It resolves the name against the document's language now, so the
  shading finds its column whichever spelling arrives. (#155)

## [1.1.0] - 2026-09-02

A footing is a section mento now designs as it is built, and the results a check returns
carry the resistance their ratio was formed from. Both came from mako, which had to
correct the engine's output for the first and divide it back out for the second.

### Added

- **`Footing`: a one-way slab bearing on the ground.** Everything about it is a
  `OneWaySlab`; what changes is the minimum longitudinal reinforcement, and that change is
  the design codes' rather than the class's. `Section.support` (`"free"` / `"soil"`) is
  a ClassVar the codes read, so the clause lives in `codes/`: ACI 318-19 §13.3.2.1 sends a
  one-way footing to Chapter 7, whose minimum is the shrinkage and temperature steel of
  §24.4.3.2 on the gross section (CIRSOC 201-25 shares the clauses; this entry used to
  cite a "§9.6.1.1(b)", which does not exist, and §13.3.1.2, which is about the depth of
  the bottom reinforcement); EN 1992-1-1 takes the
  halved geometric minimum of a foundation on every face and, on a face that is bending,
  the larger of that and the crack-control minimum of §7.3.2(2). A footing is detailed
  between 100 and 300 mm, both faces set out at one spacing (or the top at twice the
  bottom), and a thin one warns. mento does no geotechnical calculation: bearing,
  settlement, sliding, overturning, plan size and thickness stay with the caller, and
  a face the moment does not put in tension is left unreinforced, because whether a
  footing carries steel there is the consumer's call. A theory page and a user guide
  page open on exactly that. (#150, #151)

- **A designed slab reads as a spacing, and its bars may only sit so far apart.** The
  rebar search answers in groups of bars, and `OneWaySlab` applied that answer the beam's
  way, so a designed strip came out as `2Ø12 + 4Ø12` with the spacing that actually
  details a slab left at zero. Each layer is now spread over the strip when the design is
  applied and the spacing is what the slab stores — `str(slab.reinforcement.bottom)` is
  `Ø12 mm/17 cm` — with `RebarLayer.s` carrying it and reading `None` on a beam. Both
  codes also cap the centre-to-centre spacing (ACI 318-19 §7.7.2.3, EN 1992-1-1 §9.3.1.1)
  through a registry hook, so a lightly loaded strip no longer covers its area with a bar
  every half metre. Areas and DCRs are unchanged. (#149)

- **The frozen results carry the capacity the DCR was formed from.** `FlexureFaceCheck`
  and `FlexureFaceDesign` gain `M_capacity`; `ShearCheck` and `ShearDesign` gain
  `V_capacity`. One neutral name for every code: `ØMn` and `ØVn` (capped by `ØVmax`)
  under ACI 318-19 and CIRSOC 201-25, `MRd` and `VRd` under EN 1992-1-1. A caller
  printing the resistance next to the demand no longer divides the demand by a rounded
  ratio, gets a real number for a face reinforced against no demand, and needs none of
  the `_phi_M_n_*`, `_M_Rd_*`, `_phi_V_n` or `_V_Rd` attributes of the compatibility
  layer. On a design the capacity is the governing combination's, so `demand / DCR`
  gives it back there too. Brief: `docs/architecture/capacity-in-design-results.md`.
  (#152)

- **`A_s_calc`: the steel the moment alone asks for, next to `A_s_req`.** `A_s_req` on
  `FlexureFaceCheck` and `FlexureFaceDesign` has the minimum folded in — `max(mechanical,
  minimum)`, or the 4/3 rule under ACI — which is right for choosing bars and wrong for
  anchoring them: a development length scaled by `A_s,nec / A_s,prov` needs the
  mechanical area, and a footing mat governed by its minimum carries little of the
  stress the minimum is sized for. Both design codes now return that area before the
  `max` — `reinforcement_for_moment` or `A_s1_lim + A_s2` under EN, `A_s_calc` under
  ACI — and it reaches the results as `A_s_calc`, enveloped over the combinations like
  `A_s_req`. Zero with no moment; equal to `A_s_req` once the moment governs, compression
  steel included. `A_s_req` does not change meaning.

### Fixed

- **`flexure_check_results()` returned `A_s_req`, `A_s_min` and `A_s_max` as bare
  floats** in the design code's canonical units (mm² or in²), where `check_flexure()`
  returned them as quantities in cm² or in². Both entry points now read the check state
  through the same path and return quantities. (#152)

- **The EN crack-control minimum governs the thin footings, not the thick ones.** Two
  docstrings had it inverted; the calculation and the theory page were right all along.
  Written on `A_ct = b·h/2`, its ratio goes with `k/2`, and `k` decays from 1.00 to 0.65
  between 300 and 800 mm, so the geometric minimum takes over around h = 640 mm for C25
  with B500S. The trend is now pinned by tests. (#151)

## [1.0.1] - 2026-08-31

### Changed

- **`BeamSummary.check()` returns the columns the report prints, and only those.** It
  carried the section, the reinforcement, the required areas, the demands, the capacities
  and the three DCRs, and the Word report then selected a shorter set on its way to the
  page — so a notebook and the document disagreed about what the summary is. Both now
  show `Beam`, `b`, `h`, `As,top`, `As,bot`, `Av`, the governing demands, the three DCRs
  and `Ok?`: the shape the shear-wall summary already had, ending on the DCRs and the
  verdict.

  Gone from `check(capacity_check=False)`: `cc`, `As,req,top`, `As,req,bot`, `Av,req`,
  `Av,real`, and the capacity columns (`ØMn,top`/`MRd,top`, `ØMn,bot`/`MRd,bot`,
  `ØVn`/`VRd`). None of it is lost — `flexure_results()` and `shear_results()` report the
  required areas and the capacities per combination, which is where they mean something,
  and `check(capacity_check=True)` still returns the capacities.

  This removes columns from a public DataFrame, which under the policy above would call
  for a major release. It ships as a patch deliberately: 1.0.0 was a day old and the
  change is narrow. Recorded here rather than passed over quietly.

## [1.0.0] - 2026-08-31

The API is stable from this release on (ADR-0003): breaking changes need a major version
from here. What made 1.0 worth declaring is the architecture work below — checks that
return values instead of writing them to the section, so a caller can run one over many
sections and trust the answer.

### Added

- **`section.reinforcement`** — what a section carries right now, as a frozen
  `SectionReinforcement(bottom, top, transverse)`. It never raises, so a layout that was
  just set with `set_longitudinal_rebar_bot` can be read back without a check having run.
  The design-result objects were previously the only way to ask, and they are gated behind
  `DesignNotRunError`.
- **`beam.shear_check_results(forces)` and `beam.flexure_check_results(forces)`** — one
  frozen result per load combination, and no report built at all. Three to five times
  faster than the reporting path, and the numbers are identical; a test asserts that for
  both design codes.
- **`beam.shear_checks` and `beam.flexure_checks`** — every combination checked so far, so
  a caller that wants to envelope them differently no longer has to reach into the element.

### Changed

- **A check no longer writes to the section.** `shear_check_results` and
  `flexure_check_results` leave the element untouched — measured across both design codes,
  both checks and with and without stirrups: zero attributes changed, zero created. The
  reporting entry points still copy their results back, because the report tables read
  them off the element; that compatibility layer is deprecated and goes in a later release.
- **The shear check keeps the assumed stirrup diameter, as the flexure check already did.**
  On a section with no stirrups configured, `check_shear` used to drop the diameter the
  settings assume and recompute the effective depths on the section, so a `check_flexure`
  run afterwards reported a different DCR purely because of call order — 0.593 against
  0.582 on the same beam. Both checks now read the same effective depth. If you check a
  section that has no transverse reinforcement, say so with
  `set_transverse_rebar(n_stirrups=0, d_b=0, s_l=0)` and the depths follow.
- **`BeamSummary.check()` names its verdict column `Ok?`**, not `Status`.
- Adding a design code no longer means editing an element. A code declares itself in
  `mento/codes/<code>/code.py` and is found by walking that directory; nothing under
  `beam.py`, `shear_wall.py`, `rebar.py` or the summaries names a code any more.
- The Word reports read better on the page: tables are sized to their content rather than
  stretched across the line, forces show one decimal and DCRs two, the pass/fail cells are
  shaded green or red, and the summaries drop the capacity ticks that repeat what the DCR
  column beside them already says.

### Performance

- **A check is roughly ten times faster.** Shear and flexure on one section went from
  2.35 ms to 0.23 ms, so 20,000 sections take 4.6 s instead of 47 s. The equations run on
  plain floats and a section publishes its geometry and materials converted once
  (ADR-0005); pint stays at the boundary, where the inputs and the results are.
- Flexural design is four times faster: 306 ms to 72 ms, from the reinforcement search no
  longer building a `Quantity` per candidate.

### Fixed

- The report tables no longer write to the section they describe.


### Removed

- **Support for Python 3.10 and 3.11.** `requires-python` is now `>=3.12`, so pip refuses
  to install mento on the older interpreters instead of installing it and failing later.
  The classifiers and the conda recipe's `python_min` follow. Stay on 0.5.2 if you are
  pinned to 3.10 or 3.11.
- Ubuntu from the test matrix. Tests run on windows-latest against Python 3.12 and 3.13,
  down from eight jobs to two. mento is pure Python and nothing in it is
  platform-specific, but Linux is no longer verified on every pull request. The lint and
  docs jobs still run on ubuntu-latest, and the PyPI distributions are still built there.

### Fixed

- **Shear design ignored the spacing limit across the width of the section.** The stirrups
  were sized from the required area alone, so a wide beam came back with a single
  two-legged stirrup whose legs sat far further apart than ACI 318-19 Table 9.7.6.2.2 or
  EN 1992-1-1 9.2.2(8) allow — 44 cm against a 28 cm limit on a 50 cm section. The check
  reported the violation, but the design would not avoid it, so `design_shear` handed back
  a layout its own detailed report then marked as not compliant. The design now starts from
  the fewest legs the width admits and adds stirrups rather than only tightening the
  longitudinal spacing. Over a sweep of 168 width and demand combinations across the three
  codes, 95 designs were in violation and none are now. Closes
  [#94](https://github.com/mento-calc/mento/issues/94).
- The spacing across the width was computed with whatever stirrup diameter the previous
  pass had left on the beam instead of the one being tried, so the value stored for each
  candidate was off by the difference between the two diameters.

## [0.5.2] - 2026-08-25

### Added

- Spanish detailed reports. `mento.set_language("es")` switches
  `flexure_results_detailed()`, `shear_results_detailed()` and their `_doc()` counterparts
  to Spanish, for beams, one-way slabs and shear walls, in the console and in the generated
  Word documents. English remains the default, and `mento.get_language()` and
  `mento.available_languages()` report the current and the available choices. Variable
  names, units, the design code designation and the generated file names are not
  translated. A label with no translation is written in English rather than raising. See
  [Report language](https://mento-docs.readthedocs.io/en/latest/user_guide/language.html).
  Closes [#79](https://github.com/mento-calc/mento/issues/79) and
  [#126](https://github.com/mento-calc/mento/issues/126).
- A DOI. Releases are archived on Zenodo, and
  [10.5281/zenodo.21956634](https://doi.org/10.5281/zenodo.21956634) always resolves to the
  latest one. It is in `CITATION.cff`, in the README badge and in the citing guide.
- A [Theory section](https://mento-docs.readthedocs.io/en/latest/theory/index.html) in the
  documentation, with one page per element and design code, so the tool can be audited
  against the codes it implements. Each page names what is out of scope, the places where
  mento takes a position the code leaves open, and a table mapping every check to the test
  that pins it and the external source it was verified against.

### Changed

- Flexure output is labelled with the symbols of the active design code. An EN 1992-2004
  result was reported with ACI symbols — `M_u` and `\phi M_n` in the markdown line, and
  `Mu,top` / `Mu,bot` heading the design forces of the detailed table — where the Eurocode
  writes `M_Ed` and `M_Rd`. Only the limiting-case branch was affected, which is the one
  taken when no explicit force is passed. ACI 318-19 and CIRSOC 201-25 are unchanged.
- The conda recipe is pinned to 0.5.1 and its checksum.

### Fixed

- **EN 1992-2004 flexural design produced layouts that its own check then rejected.** Over
  a sweep of 288 combinations, 29 designs came back with DCR > 1. Several independent
  defects: the lever arm applied `lambda` twice, under-sizing the tension steel by about
  2%; the ductility limits mixed the neutral-axis and block-depth conventions, leaving
  `M_lim` about 20% too high; the redistribution limit ignored `k_3`/`k_4` above C50/60;
  `M_Rd` counted compression steel the section did not need, which made capacity
  non-monotonic; and the top face was sized with the bottom face's effective depth.
  Cross-checked against the Concise Eurocode 2 closed form and plain equilibrium. Flexural
  design is now driven by one shared strategy for both codes.
- **The ACI size effect factor was not capped at 1.0.** ACI 318-19 Eq. 22.5.5.1.3 writes
  `lambda_s = sqrt(2/(1 + d/10in)) <= 1.0`. Without the cap, sections with `d` below about
  250 mm got a factor above 1, inflating `V_c` instead of reducing it — the opposite of
  what the provision is for, and on the unsafe side. It only applies in the
  `A_v < A_v_min` branch, so in practice this moves slabs; beams under test are unaffected.
- Checking a section with no reinforcement for ACI shear raised `ZeroDivisionError`
  instead of reporting an insufficient section. With `rho_w` at zero, Table 22.5.5.1 puts
  `phi*V_n` at exactly zero and the DCR division blew up. It now reports `DCR = inf`,
  matching the guard already in the wall module. EN is unaffected, since `V_Rd,c` carries
  the `v_min` floor of 6.2.2(2).
- A one-way slab is no longer reported as a beam. `OneWaySlab` inherited the titles of
  `RectangularBeam`, so its detailed reports were headed `BEAM FLEXURE DETAILED RESULTS`
  and its Word file named `Beam S1 flexure check ACI 318-19.docx`. Slabs now use their own
  wording and file name; beams are unchanged.
- The forces table of the detailed flexure report is headed `Design forces`, matching the
  shear report and the Word output. It was `Design_forces` in the console output only.
- The Word reports spell the `Limit checks` heading the same way everywhere. Flexure used
  `Limit Checks` and shear used `Limit checks`, in both the element and the summary
  documents.

## [0.5.1] - 2026-08-15

### Added

- Public design results API: `beam.flexure_design` and `beam.shear_design` return plain,
  frozen data objects with the reinforcement a check or design produced, so results no
  longer have to be read from private attributes such as `_A_s_bot` or `_stirrup_s_l`.
  Reading either before running a check raises `DesignNotRunError`. Required areas and
  DCRs are the envelope over every load combination checked, so they describe the
  combination that governs each face. See
  [Design results](https://mento-docs.readthedocs.io/en/latest/user_guide/design_results.html).
- A [citing guide](https://mento-docs.readthedocs.io/en/latest/getting_started/citing.html)
  in the documentation, covering which version to cite and a BibTeX entry.
- A conda recipe under `conda-recipe/`, kept in step with `pyproject.toml`, ready to be
  submitted to conda-forge. The submission and update procedure, and the one-time Zenodo
  setup that gives releases a DOI, are documented in CONTRIBUTING.
- Two example notebooks in Spanish, design and check of a rectangular beam under
  CIRSOC 201-2025.

### Changed

- `mento.summary` was renamed to `mento.beam_summary`, matching `mento.shear_wall_summary`.
  The old module still works and emits a `DeprecationWarning`; `from mento import
  BeamSummary` is unaffected.

### Fixed

- **`pip install mento` on Google Colab.** The IPython requirement was `>=8.0`, while Colab
  pins ipython to 7.34.0, so installing mento there could not resolve without upgrading
  IPython out from under the running session. The floor is now `>=7.34`; mento only uses
  `IPython.display.Markdown` and `display`, which both bounds cover.

## [0.5.0] - 2026-08-01

Infrastructure release. No changes to the design calculations, and no changes to the public
API beyond one addition.

### Added

- `mento.__version__` exposes the installed package version.
- Contributing guide, code of conduct, security policy and citation metadata at the
  repository root, plus issue and pull request templates.
- Python 3.13 is tested and supported.
- Optional dependency groups: `mento[test]`, `mento[dev]` and `mento[docs]`.
- Continuous integration now runs mypy, `ruff format --check` and a documentation build in
  addition to the test suite.
- Releases are published to PyPI automatically from a GitHub Release, using trusted
  publishing.
- A disclaimer of professional responsibility in the README and the documentation.

### Changed

- Dependencies are declared in `pyproject.toml` instead of being read from
  `requirements.txt`, with lower bounds rather than exact pins.
- **numpy is no longer pinned to 1.26.4.** The pin blocked numpy 2.x and caused install
  conflicts in environments with other scientific packages. The test suite passes on both
  numpy 1.26 and numpy 2.5.
- The ruff pre-commit hook was updated from v0.6.2 to v0.15.22, so the hook, CI and a local
  `ruff format` all agree. Eleven files that had drifted were reformatted.
- mypy configuration moved from `mypy.ini` into `pyproject.toml` as a single source. Modules
  that do not pass strict checking yet are listed explicitly, so the modules that are clean
  cannot regress.
- Read the Docs builds on Python 3.12 and installs the `docs` extra.

### Fixed

- `RectangularSection._ax` was annotated as `plt.Axes`, which is not a valid type; it is now
  `matplotlib.axes.Axes`.
- The `LICENSE` file still contained the unfilled `<year>` and `<author>` placeholders.
- The test workflow checked for `requirements.txt` but installed `requirements_dev.txt`.

### Removed

- Dead `[tool.black]` and `[tool.pylint]` configuration, an empty `.github/workflow` file,
  and unused documentation dependencies (dask, xarray, sparse, mip and others that mento
  never imported).

## [0.4.1] - 2026-05-17

### Added

- Shear wall summary, with results across multiple walls and a Word export.

## [0.4.0] - 2026-05-15

### Fixed

- Minimum reinforcement calculation for ACI 318-19.

## [0.3.6] - 2026-05-15

### Added

- Shear wall check and design for ACI 318-19 and CIRSOC 201-25.

## [0.3.5] - 2026-01-04

## [0.3.4] - 2025-12-20

### Added

- One way slab check and design.

## [0.3.0] - 2025-11-09

### Added

- Flexure check and design for EN 1992-2004.

## [0.2.8] - 2025-10-21

## [0.2.7] - 2025-08-17

## [0.2.6] - 2025-07-27

## [0.2.5] - 2025-03-23

First public release on PyPI: rectangular concrete beam check and design for flexure and
shear under ACI 318-19 and CIRSOC 201-25, unit aware calculations, results as pandas
DataFrames, and Word calculation reports.

[Unreleased]: https://github.com/mento-calc/mento/compare/v1.8.0...HEAD
[1.8.0]: https://github.com/mento-calc/mento/compare/v1.7.0...v1.8.0
[1.7.0]: https://github.com/mento-calc/mento/compare/v1.6.3...v1.7.0
[1.6.3]: https://github.com/mento-calc/mento/compare/v1.6.2...v1.6.3
[1.6.2]: https://github.com/mento-calc/mento/compare/v1.6.1...v1.6.2
[1.6.1]: https://github.com/mento-calc/mento/compare/v1.6.0...v1.6.1
[1.6.0]: https://github.com/mento-calc/mento/compare/v1.5.0...v1.6.0
[1.5.0]: https://github.com/mento-calc/mento/compare/v1.4.1...v1.5.0
[1.4.0]: https://github.com/mento-calc/mento/compare/v1.3.1...v1.4.0
[1.3.1]: https://github.com/mento-calc/mento/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/mento-calc/mento/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/mento-calc/mento/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/mento-calc/mento/compare/v1.0.1...v1.1.0
[1.0.1]: https://github.com/mento-calc/mento/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/mento-calc/mento/compare/v0.5.2...v1.0.0
[0.5.2]: https://github.com/mento-calc/mento/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/mento-calc/mento/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/mento-calc/mento/compare/v0.4.1...v0.5.0
[0.4.1]: https://github.com/mento-calc/mento/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/mento-calc/mento/compare/v0.3.6...v0.4.0
[0.3.6]: https://github.com/mento-calc/mento/compare/v0.3.5...v0.3.6
[0.3.5]: https://github.com/mento-calc/mento/compare/v0.3.4...v0.3.5
[0.3.4]: https://github.com/mento-calc/mento/compare/v0.3.0...v0.3.4
[0.3.0]: https://github.com/mento-calc/mento/compare/v0.2.8...v0.3.0
[0.2.8]: https://github.com/mento-calc/mento/compare/v0.2.7...v0.2.8
[0.2.7]: https://github.com/mento-calc/mento/compare/v0.2.6...v0.2.7
[0.2.6]: https://github.com/mento-calc/mento/compare/v0.2.5...v0.2.6
[0.2.5]: https://github.com/mento-calc/mento/releases/tag/v0.2.5
