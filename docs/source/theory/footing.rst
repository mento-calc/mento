Footing
========

``Footing`` subclasses ``OneWaySlab``, which subclasses ``RectangularBeam``.
**The strength provisions are identical** — a footing strip is solved as a wide,
shallow beam, and every equation on the :doc:`ACI <beam_aci_318_19>` and
:doc:`EN <beam_en_1992_2004>` pages applies unchanged, as does everything on the
:doc:`one_way_slab` page.

This page covers only what differs: the minimum reinforcement, and the detailing
limits that go with it. Under ACI 318-19 and CIRSOC 201-25 the minimum is in fact the
one a suspended one-way slab already takes; it is under EN 1992-1-1 that a footing has
a minimum of its own.

.. warning::

   mento performs **no geotechnical calculation**. Bearing pressure, settlement,
   sliding, overturning, uplift and the plan dimensions needed to spread the load are
   outside its scope, and so is the choice of thickness. The plan size and the depth
   are decided from the soil first; ``Footing`` then designs the section that
   decision produced, for the sectional forces it is given. Punching shear is a
   separate check — see ``PunchingSlab`` in the API reference.

Why the minimum differs
-----------------------

The minimum flexural reinforcement of a beam exists to prevent one failure mode: a
lightly reinforced section that cracks and, at that instant, finds its steel unable to
carry the moment the uncracked concrete had been carrying. The failure is sudden,
which is why the minimum is written as the steel needed to exceed the cracking moment.

A member bearing on the ground cannot fail that way. The soil under it goes on
carrying it after the section cracks, so there is no sudden loss of support to guard
against. Both codes send the member to a rule with a different purpose — restraining
shrinkage and temperature movement under ACI, controlling crack widths under EN.

mento expresses the distinction as a single attribute on the section,
``Section.support``: ``"free"`` for anything spanning between supports, ``"soil"``
for a member bearing on the ground. ``Footing`` sets it to ``"soil"``; the design code
reads it and picks the clause. It is a class attribute, not a constructor argument —
it says what kind of element this is.

ACI 318-19 and CIRSOC 201-25
----------------------------

§13.3.2.1 sends a one-way shallow foundation to Chapters 7 and 9, and the minimum
that answers there is Chapter 7's: §7.6.1.1 (CIRSOC 201-25 §7.6.1, an unnumbered
paragraph under that heading), the same ratio as the shrinkage and temperature
reinforcement of §24.4.3.2. A footing spanning two ways goes by §13.3.3.1 to §8.6.1.1,
which reads "0.0018 A\ :sub:`g`, or as defined in 8.6.1.2": the second is the minimum a
two-way slab carries over the width of the shear critical section around a column when
the punching stress exceeds :math:`\phi 2 \lambda_s \lambda \sqrt{f'_c}` (Eq. 8.6.1.2);
mento does not implement it, so a two-way footing gets the flat 0.0018 A\ :sub:`g` here
(CIRSOC 201-25 §8.6.1.1 and §8.6.1.2 read the same). It is written on the **gross**
section, so the effective depth does not enter it, and it is one ratio for every steel
grade:

.. math::

   A_{s,min} = 0.0018\, b\, h

ACI 318-14 scaled it as :math:`0.0018 \times 420/f_y \ge 0.0014` above 420 MPa;
ACI 318-19 withdrew that reduction (R24.4.3.2: a stronger steel gives no benefit for
crack control), and CIRSOC 201-25 prints the flat 0.0018 as well. A suspended one-way
slab takes the same minimum directly from §7.6.1.1 — see :doc:`one_way_slab`.

For comparison, the beam minimum of §9.6.1.2 it replaces is

.. math::

   A_{s,min} = \rho_{min}\, b\, d
   \qquad
   \rho_{min} = \max\!\left(\frac{0.25\sqrt{f'_c}}{f_y},\ \frac{1.4}{f_y}\right)

On a 1 m strip 600 mm deep in H25 with :math:`f_y = 420` MPa, the footing rule gives
10.8 cm² against the beam rule's 18.1 cm².

EN 1992-1-1:2004
----------------

Two rules apply and **the larger governs**. Both are asked only for a face the moment
puts in tension: a face that is not in tension is given no minimum at all, not a smaller
one.

Geometric minimum
^^^^^^^^^^^^^^^^^

EN 1992-1-1:2004 §9.8.1(3) refers to minimum reinforcement in pile caps;
§9.8.2.1(1) specifies anchorage and a minimum bar diameter
(:math:`\phi_{min}`, 8 mm recommended). Neither provides the two geometric
ratios adopted here. These ratios do not exempt a footing from EN strength
or crack-control checks. mento takes the foundation minimum of the
Spanish code, EHE-08 Tabla 42.3.5, note (1) — half the geometric minimum of a slab
(2.0 ‰ with :math:`f_y = 400` MPa, 1.8 ‰ with 500 MPa, of the gross section) in each
direction — as detailing practice under EN, written on the gross section:

.. math::

   A_{s,min} = \rho_{geo}\, b\, h
   \qquad
   \rho_{geo} =
   \begin{cases}
     0.0010 & f_{yk} \le 400\ \text{MPa} \\
     0.0009 & f_{yk} \ge 500\ \text{MPa}
   \end{cases}

EHE-08 supplies the 400 and 500 MPa values. Interpolation between them and
holding them constant outside those grades are mento choices.

Crack control — §7.3.2(2), Eq. (7.1)
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Enough steel to carry, without breaking, the tension the concrete releases at the
instant it cracks:

.. math::

   A_{s,min}\,\sigma_s = k_c\, k\, f_{ct,eff}\, A_{ct}
   \qquad\Longrightarrow\qquad
   A_{s,min} = \frac{k_c\, k\, f_{ct,eff}\, A_{ct}}{\sigma_s}

with

.. list-table::
   :header-rows: 1
   :widths: 14 46 40

   * - Term
     - Value mento uses
     - Source
   * - :math:`k_c`
     - 0.40 — rectangular section in pure bending
     - §7.3.2(2)
   * - :math:`k`
     - :math:`1.00` at :math:`h \le 300` mm, :math:`0.65` at :math:`h \ge 800` mm,
       linear between, saturated outside
     - §7.3.2(2)
   * - :math:`f_{ct,eff}`
     - :math:`f_{ctm} = 0.3\,f_{ck}^{2/3}` for :math:`\le` C50/60
     - §7.3.2(2), Table 3.1
   * - :math:`A_{ct}`
     - :math:`b\,h/2` — see below
     - §7.3.2(2)
   * - :math:`\sigma_s`
     - :math:`f_{yd} = f_{yk}/\gamma_s`
     - §7.3.2(2), §2.4.2.4

Worked reference case — a 1 m strip, :math:`h = 600` mm, C25
(:math:`f_{ctm} = 2.565` MPa), B500S:

.. math::

   k = 1.00 - \frac{600 - 300}{800 - 300}\,(1.00 - 0.65) = 0.79

.. math::

   A_{s,min} = \frac{0.40 \times 0.79 \times 2.565 \times (1000 \times 600 / 2)}
                    {500/1.15} = 559\ \text{mm}^2 = 5.59\ \text{cm}^2

against a geometric minimum of :math:`0.0009 \times 1000 \times 600 = 540` mm², so
crack control governs. The beam rule this replaces,
:math:`\max(0.26 f_{ctm}/f_{yk},\ 0.0013)\, b\, d`, would give 7.26 cm².

Which of the two governs depends only on :math:`k`, since both are proportional to
:math:`h`. With :math:`A_{ct} = b\,h/2` the crack-control ratio goes
with :math:`k/2`, and :math:`k` decays from 1.00 to 0.65 between 300 and 800 mm — so
crack control governs the **thin** footings and the geometric minimum takes over in the
thick ones, the crossover falling around :math:`h = 640` mm for C25 with B500S:

.. list-table::
   :header-rows: 1
   :widths: 20 27 27 26

   * - :math:`h`
     - A_s,min applied
     - Geometric alone
     - Governing rule
   * - 0.40 m
     - 1.097 ‰
     - 0.900 ‰
     - Crack control, +22%
   * - 0.60 m
     - 0.932 ‰
     - 0.900 ‰
     - Crack control, +4%
   * - 0.90 m
     - 0.900 ‰
     - 0.900 ‰
     - Geometric

.. note::

   A footing bending both ways has a tension zone on each face, so each is owed the
   crack-control minimum. A face the moment does not put in tension is given no minimum
   at all: whether a footing carries steel there is the consumer's call — it is the only
   one that sees both orthogonal sections of the element — so a design given no negative
   moment leaves the top face empty.

   The distribution reinforcement perpendicular to the span is the same question asked
   of a different section, and is designed as one. mento never reasons about two
   directions at once.

Detailing
---------

Bar spacing
^^^^^^^^^^^

Kept between **100 and 300 mm**, both bounds supplied by the design code through the
registry:

.. list-table::
   :header-rows: 1
   :widths: 20 30 50

   * - Bound
     - Value
     - Reason
   * - Maximum
     - 300 mm, in place of the slab's
       :math:`\min(3h,\ 450\,/\,400\ \text{mm})`; under ACI 318-19 and CIRSOC 201-25
       also the crack-control cap of Table 24.3.2 with the footing's own cover,
       :math:`380 - 2.5\,c_c` mm with ADN 420 (255 mm at 50 mm of cover)
     - A footing is thick, so :math:`3h` stops binding long before the bars are close
       enough to spread the bearing pressure into them. ACI §7.7.2.3 and
       EN §9.3.1.1(3) still apply; the 300 mm cap is simply always the smaller. And
       §13.3.2.1 sends a one-way footing to Chapter 7, whose §7.7.2.2 sends the bars
       nearest the tension face to Table 24.3.2 (see :doc:`one_way_slab`); with the
       deep cover of a member cast against the ground that cap is the tightest of all.
   * - Minimum
     - 100 mm
     - EN detailing practice for foundations, applied under both codes: nothing about
       it is particular to EN. Below it, placing and vibrating over the soil stops
       being worth the closer bars.

The maximum is applied when a design is written back as a spacing, which only ever
adds bars, so the area stays covered. The minimum cannot be applied that way — the
rebar search chooses a **bar count**, and the spacing is what that count implies — so
it is enforced as a cap on ``max_bars_per_layer``:

.. math::

   n_{max} = n(s_{min})

with :math:`n(s)` the count below. A heavier demand is therefore answered with a larger
bar rather than with bars closer together. Both bounds are reported in the flexure check
table, so a footing detailed outside the range fails the check rather than passing
quietly.

Whole bars
^^^^^^^^^^

A slab strip goes on past both of its edges, so it counts :math:`b/s` bars, a number that
need not be whole (see :doc:`one_way_slab`). A footing ends at its edges and is built with
whole bars. Its count at a spacing :math:`s` is

.. math::

   n(s) = \max\left(\left\lfloor \frac{span}{s} \right\rfloor + 1,\ 2\right), \qquad
   span = b - 2\,c - 2\,h, \qquad
   A_s = n(s)\,A_b

:math:`c` is the real cover at the sides of the footing (``edge_cover``, by default
:math:`c_c`) and :math:`h` a clearance per side (``bend_clearance``, by default 4 cm or
1.5 in.): the bar cannot lie right against the cover of the edge parallel to it, where it
would run into the bend of the bars crossing it. This is detailing practice, not a clause.

:math:`c` is kept apart from :math:`c_c` because the two can be different numbers. With the
top layer resting on the bottom one, :math:`c_c = c + \varnothing` is what gives the depth
:math:`d = h_{total} - c - 1.5\,\varnothing`, and it does not describe the sides. The cover
the codes read for the depth and for the crack-control cap of Table 24.3.2 stays
:math:`c_c`.

The count is the same everywhere: in the capacity, the DCR, ``layer.n`` and the search
below. Going the other way, the widest whole spacing that gives :math:`n` bars is
:math:`\lfloor span/(n-1) \rfloor`, never wider than the span itself, where two bars no
longer lie that far apart. On a footing 130 cm wide with 5 cm of side cover, the span is
112 cm and Ø12/28 is 5 bars, 5.65 cm², where the strip's count would give 4.64 bars,
5.25 cm².

One mat, chosen rather than reconciled
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

A footing is not built as two independently detailed faces. The bars go down as one
grid: the bottom is placed, the top is placed over it, and the two are tied. The module
has to be one number, and on a drawing the top sits either at the bottom's spacing or at
exactly twice it, so that one top bar lands on every second bottom bar.

Reconciling the two spacings the per-face design arrived at — taking the smaller of them
— is safe but expensive. The face governed by the minimum is detailed as many thin bars,
which comes out closer than the few thick bars the loaded face needs, so the smaller of
the two is often the *lightly loaded* face's spacing, and adopting it closes the loaded
face up and buys steel nobody asked for. Measured over 72 footings for each code, 1 to 4 m
wide and 35 to 80 cm thick, bending both ways, that costs about 18% (EN) and 12% (ACI)
more longitudinal steel than the two faces actually require.

So the mat is chosen, not reconciled. Over the modules the code allows and the bars the
catalogue holds, mento takes the lightest combination that covers both faces:

.. math::

   \min_{s,\ d_{bot},\ d_{top}} \;
   n(s)\,A_b(d_{bot}) + n(s_{top})\,A_b(d_{top})

subject to

.. math::

   s_{top} \in \{s,\ 2s\}, \qquad
   s_{min} \le s \le s_{top} \le \min(s_{max},\ span)

with :math:`n(s)` the whole bars above, each face covering its own required area and each
bar leaving the clear distance the settings ask for. The module is searched in whole
centimetres (inches in imperial), so it is a number a detailer writes. Among mats of the
same weight the wider module wins. Allowing a triple module as well was tried and changes
nothing: ``s`` and ``2s`` already carry it.

Over the same footings that lands about **7% (EN) and 6% (ACI)** over what the two faces
require, against the 18% and 12% of taking the smaller spacing — and no heavier, on
average, than mento's own per-face design, which is not even buildable as a single mat.

Every candidate is verified before it is kept, because the choice feeds back into
itself: a thicker bar sits deeper, lowering the effective depth the required area was
computed against. Candidates are tried lightest first and applied to the section, and
the first that resists both design moments is the answer. If none verifies, the design
falls back to reconciling the two spacings it had already proved.

A face carrying no reinforcement is left with none: a footing reinforced on the bottom
only has no second grid to place, and one is not invented for it.

One layer, unless a second is asked for
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

A demand that does not fit in one layer is answered with a thicker bar. This is a decision
about how a footing is built, not a clause. ``max_layers`` is 1 by default:

#. The search of each face is held to one layer, and so is the depth the required areas
   are read at. Then the mat search above runs over the bars of the settings, with every
   candidate tried rather than the first 12, so that a bar past the maximum is never
   adopted while one within it would do.
#. The two spacings the faces arrived at are reconciled. They are single layers now, so
   this is one more mat, and unlike with two layers it has to resist to be kept: this is
   the route of a layout that relies on compression steel the required area overstates.
#. Otherwise the search runs again with the next bar of the catalogue allowed, one at a
   time and smallest first, trying only the mats that use the new bar. The first that
   resists is kept, and the warning ``bar_diameter_above_max`` and
   ``FlexureFaceDesign.d_b_above_max`` say which bar it took on each face.
#. If the largest bar does not resist, the section is short of depth. The design leaves
   the single layer per face that comes closest, as the design reads closeness everywhere
   else: within the code's limits on the reinforcement before past them, then the lowest
   ratio; among equals a bar within the maximum, then the lightest. Past the limit of the
   compression zone more steel adds nothing and a thinner bar sits deeper, so this need not
   be the most steel that fits. The DCR stays above 1 and it warns
   ``depth_too_small_for_one_layer``.

The last step tries up to about 400 mats, 1 to 2 s, and it only runs on a section that
cannot close.

``max_layers = 2`` keeps the search as it was before this field: a second layer for each
face, 12 candidates, no bar past the maximum, and the reconciled spacings kept without
asking them to resist.

Suggesting a height
^^^^^^^^^^^^^^^^^^^

``design(suggest_geometry=True)`` answers a section that is not enough with a height instead of
stirrups. It adds no formula. The section is designed as always; if that ends with stirrups, it is
designed again leaving them out. If the concrete alone does not carry the shear over that mat, the
lightest one-layer mat that lets it is looked for: the least steel that carries the shear on each
face, found by checking the section with it, and from there the mats lightest first, verified in
shear and flexure. The steel laid for the shear stops at
:math:`A_s / (b\,d) \le` ``max_shear_ratio``, 0.6 % by default. That limit is practice, not a clause.

If no mat within it carries the shear, or the flexure does not verify, the section keeps the mat of
the flexure and its DCR, and a copy is designed in the same way at each multiple of ``height_step``
above the height given. The first that passes its own checks is the suggestion. The
heights are tried in order and none is skipped, because verifying is not monotonic in the height:
the mat changes from one to the next, and the shear strength without stirrups reads its steel ratio.

Under ACI 318-19 and CIRSOC 201-25 that strength (row (c) of Table 22.5.5.1) grows slowly with the
depth. With :math:`\lambda_s` of Eq. (22.5.5.1.3), which mento applies to footings, it goes as
:math:`\lambda_s \rho_w^{1/3} b_w d`: about :math:`d^{1/2}` in a deep mat governed by its minimum
steel, whose ratio stays constant. A shear DCR well above 1 therefore asks for a lot of height over
the mat of the flexure, which is why a heavier one is tried first. In EN 1992-1-1 Eq. (6.2a) the
strength goes with :math:`\rho_l^{1/3}` too, up to :math:`\rho_l = 0.02`, and :math:`v_{min}` does
not read the steel.

A face short of nothing but :math:`A_{s,min}` is not a reason to suggest a height, since that
minimum grows with it.

Practical bar size
^^^^^^^^^^^^^^^^^^

The search does not reach below **Ø10** for a footing mat, whatever the catalogue holds
under it. Practice rather than code: a mesh finer than that is not what goes down over
the ground, and without the floor the optimisation reaches for the thinnest bar
available to shave the lightly loaded face.

Minimum depth
^^^^^^^^^^^^^

The two families measure a different quantity, so mento compares a different one:

.. list-table::
   :header-rows: 1
   :widths: 30 20 50

   * - Code
     - Minimum
     - Source
   * - ACI 318-19, CIRSOC 201-25
     - :math:`d \ge 150` mm (6 in.)
     - §13.3.1.2 / art. 13.3.1.2 — *the overall depth shall be selected such that the
       effective depth of bottom reinforcement is at least 150 mm*. A limit on
       :math:`d`, not on :math:`h`
   * - EN 1992-1-1
     - :math:`h \ge 250` mm
     - Practice, not a clause — the depth below which bar anchorage and the tolerance
       on a surface cast against the ground stop working out

The distinction matters on a footing, because the cover against the ground is large:
75 mm under ACI 318-19 Table 20.5.1.3.1, and 55 mm (under control of execution) or
60 mm under CIRSOC 201-25 Tabla 20.5.1.3.1, fila (a), neither counting the blinding
layer. A 200 mm section with a Ø16 bottom mat is left with :math:`d = 117` mm under ACI
and 132 to 137 mm under CIRSOC — both short of the clause, though the section is over
any overall figure in the 200 mm range. Meeting :math:`d \ge 150` mm with Ø16 takes
:math:`h \approx 233` mm under ACI and :math:`\approx 218` mm under CIRSOC.

The check runs when the section is built, before any bar is chosen, so what it measures
is the depth the thinnest mat the settings allow would leave: :math:`h - c_c` less half
the smallest longitudinal bar. That is the most depth the design can reach, so a section
reported here falls short whatever the search later picks.

The check is repeated with the actual bottom-bar effective depth when flexure or
shear is checked, including the final check after design. This catches a section
that admits the thinnest mat but falls below the limit with the selected bars.

A section below the minimum **warns and is still designed**. The depth is the engineer's
to choose, and the design that follows is the right design for the section given;
refusing would decline to answer a question that has an answer.

Implementation decisions
------------------------

.. _footing-decisions:

Where the codes leave room for judgement, mento takes these readings:

**The tension zone is half the section.** :math:`A_{ct}` in Eq. (7.1) is *"the area of
concrete within the tensile zone... just before formation of the first crack"*. Just
before cracking the section is still uncracked, so for a rectangle in pure bending the
neutral axis sits at mid-depth and :math:`A_{ct} = b\,h/2`. Taking the full
:math:`b\,h` would double the minimum and make the geometric rule irrelevant at every
depth.

**The 4/3 relief is not applied to a footing.** ACI §9.6.1.3 lets a section satisfy
:math:`4/3` of the required steel instead of the minimum. It belongs to the clause it
relieves, §9.6.1.2, the beam minimum, which is not the one that governs here — so the
§7.6.1.1 minimum stands as written, for a footing as for a suspended slab.

**The 1.8‰ geometric minimum of a beam is not needed here.** The custom
:math:`1.8\text{‰}\,b\,h` floor mento adds to a beam under ACI (see
:ref:`aci-decisions`) is the code minimum itself on a slab or a footing.

**Steel grades between the anchors of the table are interpolated.** The halved
geometric minimum is tabulated at :math:`f_{yk} = 400` and 500 MPa only (EHE-08 Tabla
42.3.5). mento interpolates
linearly between them and holds the value flat outside, rather than extrapolating a
rule the source does not state.

**The minimum is split by face, as it is for a beam.** A check reports the minimum on
the face in tension for the combination and zero on the other, following the same
convention every element uses. A footing with reinforcement on both faces meets it on
each face through the combination that puts that face in tension.

**An unreinforced face reports DCR ≫ 1.** A footing whose demand cannot be met within
the 100 mm spacing floor comes back with no layout, as any section does when the bar
catalogue cannot satisfy it. The DCR is then formed against a floor of 0.01 kNm rather
than against zero, so it reports a ratio far above 1 instead of failing to divide.

Not implemented
---------------

Everything the :doc:`one_way_slab` page lists as out of scope, plus:

- **Any geotechnical quantity** — see the warning at the top of this page.
- **Punching shear** — a separate element, ``PunchingSlab``.
- **The transverse direction.** A footing spans both ways; mento designs one strip at
  a time, and the second direction is a second ``Footing``. Distribution steel and the
  reduction some codes allow in the short direction of a rectangular footing are the
  engineer's.
- **Anchorage of the bars beyond the critical section**, which for a footing is often
  what sets the plan dimension.

Validation
----------

.. list-table::
   :header-rows: 1
   :widths: 34 40 26

   * - Check
     - Test (``tests/elements/test_footing.py``)
     - Verified against
   * - :math:`\rho_{st} = 0.0018` for every steel grade
     - ``test_aci_shrinkage_and_temperature_ratio``
     - ACI 318-19 §7.6.1.1, §24.4.3.2
   * - :math:`A_{s,min}` on the gross section, ACI
     - ``test_aci_footing_minimum_is_the_gross_section_rule``,
       ``test_aci_footing_minimum_does_not_scale_with_the_steel_grade``,
       ``test_aci_footing_minimum_in_imperial_units``
     - ACI 318-19 §13.3.2.1, §7.6.1.1
   * - ACI: the footing takes the slab minimum
     - ``test_aci_footing_takes_the_slab_minimum``
     - ACI 318-19 §13.3.2.1 → §7.6.1.1
   * - EN: the foundation minimum is lower than the slab one
     - ``test_en_footing_minimum_is_lower_than_the_slab_minimum``
     - EN 1992-1-1 §9.2.1.1
   * - CIRSOC shares the ACI clause
     - ``test_cirsoc_shares_the_aci_clause``
     - CIRSOC 201-25
   * - :math:`k` interpolated with the depth
     - ``test_en_crack_control_coefficient_k``
     - EN 1992-1-1 §7.3.2(2)
   * - :math:`\rho_{geo}` at and between the anchors
     - ``test_en_foundation_min_reinforcement_ratio``
     - EHE-08 Tabla 42.3.5, note (1)
   * - Eq. (7.1) as written
     - ``test_en_crack_control_min_reinforcement_is_equation_7_1``
     - EN 1992-1-1 §7.3.2(2)
   * - The larger of the two rules governs
     - ``test_en_footing_minimum_is_the_crack_control_rule``,
       ``test_en_footing_minimum_is_the_larger_of_the_two_rules``
     - Worked reference case above
   * - Crack control governs the thin sections, not the thick
     - ``test_the_crack_rule_governs_the_thin_footings_not_the_thick``,
       ``test_the_excess_over_the_geometric_minimum_shrinks_with_depth``
     - EN 1992-1-1 §7.3.2(2); the depth table above
   * - Both faces in tension are both owed it
     - ``test_both_faces_in_tension_both_get_the_crack_minimum``
     - EN 1992-1-1 §7.3.2(2)
   * - A face not in tension is given no minimum
     - ``test_a_footing_with_no_top_moment_is_left_without_top_steel``
     - Internal consistency
   * - A design covers the minimum without correction
     - ``test_design_already_covers_the_minimum``,
       ``test_aci_footing_with_no_moment_still_gets_the_minimum``,
       ``test_a_footing_still_carries_its_moment``
     - Internal consistency
   * - Spacing bounds, and a design inside them
     - ``test_footing_bars_are_capped_by_the_ground_practice_and_table_24_3_2``,
       ``test_footing_bars_are_floored_at_100_mm``,
       ``test_a_designed_footing_stays_inside_the_spacing_range``,
       ``test_the_floor_is_what_holds_the_footing_apart``
     - Detailing rules above
   * - Both bounds reported in the check table
     - ``test_the_spacing_row_of_a_footing_reports_both_bounds``
     - Internal consistency
   * - Whole bars in the span: the count, the area and the capacity
     - ``test_a_footing_counts_the_whole_bars_that_fit_in_its_span``,
       ``test_with_a_free_diameter_the_lightest_whole_mat_wins``,
       ``test_the_top_at_twice_the_module_counts_its_own_whole_bars``,
       ``test_a_designed_mat_is_whole_bars_that_fit``,
       ``test_the_capacity_is_the_capacity_of_the_whole_bars``,
       ``test_what_a_design_reports_is_whole_bars``
     - The rule above; the values agree with an independent Calcpad sheet
   * - The side cover and the clearance
     - ``test_the_side_cover_and_the_clearance_set_the_span``,
       ``test_the_imperial_clearance_is_an_inch_and_a_half``,
       ``test_the_aci_spacing_cap_does_not_read_the_side_cover``
     - Detailing practice; ACI 318-19 Table 24.3.2
   * - The other paths that count bars
     - ``test_a_spacing_set_by_hand_is_counted_in_the_span_with_two_bars_at_least``,
       ``test_the_spacing_for_a_count_gives_at_least_that_many_bars``,
       ``test_no_mat_is_offered_past_the_span``,
       ``test_the_fallback_counts_whole_bars_and_never_loses_one``
     - Internal consistency
   * - A slab keeps counting bars per strip
     - ``test_a_slab_still_counts_bars_per_strip``
     - ACI 318-19 §7.7.2.3; see :doc:`one_way_slab`
   * - One layer on both faces, whole bars, closing or not
     - ``test_no_design_leaves_a_second_layer``,
       ``test_a_top_face_with_no_moment_never_gets_two_layers``,
       ``test_a_footing_keeps_to_one_layer_by_default``,
       ``test_max_layers_is_one_or_two``
     - Project decision; the rule above
   * - A thicker bar, and saying so
     - ``test_a_mat_that_does_not_fit_goes_up_to_the_first_bar_that_resists``,
       ``test_it_skips_the_bars_that_do_not_resist_either``,
       ``test_when_the_maximum_is_enough_nothing_is_said``,
       ``test_imperial_bars_go_up_the_astm_sizes``,
       ``test_the_warning_on_the_bar_above_the_maximum_is_in_spanish_too``,
       ``test_setting_the_bars_by_hand_drops_what_the_design_had_to_say``,
       ``test_the_mats_of_the_reference_cases``,
       ``test_a_mat_that_fits_is_not_reported_as_bars_that_do_not_fit``
     - Internal consistency
   * - Nothing resists: one layer, the closest, and asking for depth
     - ``test_with_no_solution_it_leaves_one_layer_and_asks_for_depth``,
       ``test_with_no_solution_it_carries_the_most_a_layer_can``,
       ``test_with_no_solution_the_bars_keep_the_clear_distance_the_settings_ask_for``,
       ``test_setting_the_bars_by_hand_drops_the_call_for_more_depth``,
       ``test_a_footing_too_narrow_for_any_module_still_keeps_to_one_layer``,
       ``test_a_code_that_caps_nothing_leaves_what_the_search_arrived_at``,
       ``test_designing_twice_gives_the_same_mat``
     - Internal consistency
   * - The budget does not get in the way
     - ``test_the_budget_does_not_keep_a_mat_within_the_maximum_from_being_found``,
       ``test_the_budget_does_not_keep_the_design_from_going_up_the_catalogue``
     - Internal consistency
   * - Two layers when asked; slabs and beams untouched
     - ``test_two_layers_when_asked_keep_the_design_as_it_was``,
       ``test_two_layers_when_asked_keep_the_budget``,
       ``test_a_slab_and_a_beam_are_not_limited_to_one_layer``
     - Internal consistency
   * - One module across both faces, the top at ``s`` or ``2s``
     - ``test_a_designed_footing_is_one_mat``,
       ``test_the_top_may_be_set_out_at_twice_the_bottom``,
       ``test_each_face_keeps_its_own_diameter``
     - Detailing practice; the rule above
   * - The chosen mat is lighter than reconciling the two spacings
     - ``test_the_mat_is_lighter_than_reconciling_the_two_spacings``
     - The measured comparison above
   * - Ø10 floor on the mat
     - ``test_no_mat_is_detailed_below_the_practical_bar``
     - Detailing practice
   * - The mat never undoes the design
     - ``test_matching_the_mat_never_undoes_the_design``,
       ``test_the_mat_is_credited_with_the_whole_bars_it_has``,
       ``test_the_mat_keeps_each_face_within_the_spacing_range``,
       ``test_a_footing_reinforced_on_one_face_gets_no_second_grid``,
       ``test_a_slab_still_details_its_faces_independently``
     - Internal consistency
   * - A candidate that does not verify is passed over
     - ``test_a_mat_that_does_not_verify_is_passed_over``,
       ``test_a_section_that_cannot_carry_the_moment_falls_back``,
       ``test_the_fallback_takes_the_smaller_of_the_two_spacings``,
       ``test_the_fallback_leaves_a_single_grid_alone``,
       ``test_reconciling_an_existing_mat_is_a_no_op``
     - Internal consistency
   * - The edges of the search
     - ``test_a_section_needing_nothing_is_offered_no_mat``,
       ``test_a_face_no_bar_can_cover_drops_that_module``
     - Internal consistency
   * - The bounds are a footing's, not every slab's
     - ``test_a_slab_keeps_the_wider_slab_limits``,
       ``test_support_says_which_clause_applies``
     - ACI 318-19 §7.7.2.3; EN 1992-1-1 §9.3.1.1(3)
   * - Depth warns and still designs
     - ``test_a_thin_footing_warns``,
       ``test_a_footing_of_the_usual_depth_does_not_warn``,
       ``test_a_thin_slab_does_not_warn``,
       ``test_a_thin_footing_is_still_designed``,
       ``test_the_warning_names_the_footing_and_the_code``
     - ACI 318-19 §13.3.1.2; EN practice
   * - The limit is on :math:`d`, not on :math:`h`
     - ``test_the_limit_is_on_the_effective_depth_not_on_the_thickness``,
       ``test_a_thin_section_with_little_cover_meets_the_clause``,
       ``test_the_effective_depth_limit_in_imperial_units``,
       ``test_both_codes_register_the_same_effective_depth``
     - ACI 318-19 §13.3.1.2, Table 20.5.1.3.1;
       CIRSOC 201-25 art. 13.3.1.2, Tabla 20.5.1.3.1
   * - An unreinforced face reports a failing DCR
     - ``test_an_unreinforced_face_reports_a_failing_dcr``
     - Internal consistency, both codes
