# Punching shear at a corner

This development branch extends the punching node with geometry, biaxial demand, preliminary reinforcement checks, ACI 318-19 and CIRSOC 201-25 support, figures and a Spanish calculation note. Codex continued the earlier work by Claude Code in nine commits. The methods and detailing assumptions remain under engineering review.

![Critical section in plan and signed shear stress along A, B and C. The principal-axis peak at B exceeds the positive resistance.](punching-corner.png)

## Reproduce the example

With the checkout installed in an editable Python environment, run `python scripts/punching_review.py` from the repository root. The [script](../../scripts/punching_review.py) creates `punching_review/corner.png` and `punching_review/corner.docx` in the working directory. The input is synthetic and self-contained.

The ACI SI example has a 400 × 400 mm column flush with two free edges. The slab is 250 mm thick with a mean effective depth of 200 mm. Concrete strength is 25 MPa. A 130 kN upward reaction and simultaneous moments of −46 kN m about x and +44 kN m about y act at the column center O. The check transfers those actions to the critical section centroid G.

| Corner option | Peak demand / design strength | Peak at |
| --- | ---: | --- |
| `slab_axes_v11` | 0.84970 | B |
| `principal_axes_421_20` | 1.10236 | B |

The same resistance is used for both fields. The choice of axes, inertia terms and moment fractions changes the stress distribution. The maximum absolute stress governs. A ratio over one exceeds the design strength for the section being checked. The comparison makes this sensitivity visible without choosing a method for the engineer.

## Review workflow

- Use `node.plot_results()` for a fresh Matplotlib figure. The plan and diagram use the same sequence of vertices. Openings remove segments, and circular checks include analytical stress extrema. The circular arc model is experimental.
- Pass `compare=True` for the corner envelopes. The two curves can share a plot only when the governing geometries, units and design strength match. Each envelope may select a different combination.
- Use `node.punching_results_detailed_doc("check.docx", compare=True)` for editable equations and tables, the load transfer, strength limits and signed point stresses. The calculation uses a copy of the node.
- Pass the keyword arguments of `node.design()` in `design_options` for a trial reinforcement layout. The plot shows the outer section. In the Word note the reinforcement page uses the selected method. Check anchorage, constructability, flexure and integrity separately.
- Run `python -m pytest -o addopts= tests/reports/test_punching_report.py` for figure and document regressions.

### Points for technical review

Verify the load reference, equilibrium of the transferred moments, choice of corner procedure, treatment of openings, and independent governing combinations for the inner and outer checks. The two corner options are explicit modeling choices. This example is intended for review before integration.
