Punching — EN 1992-1-1:2004
===========================

Provisions implemented for ``PunchingNode`` with ``Concrete_EN_1992_2004``: punching of
slabs and column bases per EN 1992-1-1:2004 §6.4, with the amendment A1:2014, and the
detailing of the punching reinforcement of §9.4.3.

Scope
-----

**Implemented**: check with and without shear reinforcement, and the design of that
reinforcement, for rectangular and circular columns, interior, at an edge or at a corner,
with openings and capitals; the check of the end and the corner of a wall.

.. warning::

   **Only punching is checked.** The flexure of the slab around the column, the minimum
   moments of §6.4.5(1) and the integrity reinforcement of §9.4.1(3) go apart. Not covered
   either: polygonal columns, a contour that runs to two opposite free edges, where one-way
   shear is the check to make, reinforcement around a wall, a capital or a perimeter closer than 2d, inclined reinforcement and prestress.

.. code-block:: python

   slab = PunchingSlab(concrete=concrete, steel_bar=steel, h=29 * cm, c_c=30 * mm)
   slab.set_rebar_x(d_b1=12 * mm, s_b1=15 * cm)
   slab.set_rebar_y(d_b1=12 * mm, s_b1=15 * cm)
   column = Column("rectangular", b=50 * cm, h=50 * cm)
   force = PunchingForces(label="ULS", V_z=800 * kN, M_y=100 * kNm)

   node = PunchingNode(slab, column, force)
   node.check().status                   # "fail"
   sized = node.design(system="stirrup_grid", diameter=10 * mm, f_yt=500 * MPa)
   node.reinforcement = sized.reinforcement
   node.check().status                   # "pass"

Perimeters
----------

Every combination is checked on these perimeters, all drawn with round corners, and the
worst one governs.

.. list-table::
   :header-rows: 1
   :widths: 14 34 30 22

   * - Perimeter
     - Where
     - Resistance
     - Source
   * - :math:`u_0`
     - Face of the column: the whole of it inside, :math:`c_2 + 3d \le c_2 + 2c_1` at an
       edge, :math:`3d \le c_1 + c_2` at a corner
     - :math:`v_{Rd,max} = 0.4\,\nu\,f_{cd}`
     - §6.4.5(3), Eq. (6.53)
   * - :math:`u_1`
     - 2d from the face
     - :math:`v_{Rd,c}`, or :math:`v_{Rd,cs}` with reinforcement
     - §6.4.2, Eqs. (6.47), (6.52)
   * - :math:`u_{out}`
     - 1.5d past the outermost legs
     - :math:`v_{Rd,c}`
     - §6.4.5(4), Fig. 6.22
   * - :math:`u`, at :math:`a < 2d`
     - Only under a pressure ``q_u``: the worst from the face to 2d
     - :math:`v_{Rd,c}\cdot 2d/a`
     - §6.4.4(2), Eq. (6.50)

With a capital, :math:`u_0` and :math:`u_1` are checked around the column, at the depth of
slab and capital, and around the capital, at the depth of the slab. A capital that reaches out
twice its thickness or less has no :math:`u_1` around the column.

Demand
------

.. math::

   v_{Ed} = \beta\,\frac{V_{Ed}}{u\,d}
   \qquad
   d = \frac{d_x + d_y}{2}

.. list-table::
   :header-rows: 1
   :widths: 34 40 26

   * - Column
     - :math:`\beta`
     - Source
   * - Interior
     - :math:`1 + \sqrt{\sum \left(k\,\dfrac{M_{Ed}}{V_{Ed}}\,\dfrac{u_1}{W_1}\right)^2}`
     - Eqs. (6.39), (6.43)
   * - Edge, load toward the slab
     - :math:`\dfrac{u_1}{u_1^*} + k\,\dfrac{u_1}{W_1}\,e_{par}`
     - Eq. (6.44), Fig. 6.20
   * - Corner, load toward the slab
     - :math:`u_1/u_1^*`
     - Eq. (6.46)
   * - Edge or corner, load toward the outside
     - The largest of the row above and Eq. (6.39)
     - §6.4.3(4), (5)
   * - No moments given
     - 1.15, 1.40 or 1.50 as the least
     - §6.4.3(6), Fig. 6.21N
   * - End or corner of a wall
     - 1.35 or 1.20
     - DIN EN 1992-1-1/NA, NDP to 6.4.3(6)

:math:`W_1 = \int |e|\,dl` is integrated on the perimeter that is left once the openings are
out, about its own centroid. :math:`k` comes from Table 6.1.

Resistance
----------

.. math::

   v_{Rd,c} = \frac{0.18}{\gamma_c}\,k\,(100\,\rho_l\,f_{ck})^{1/3} \ge 0.035\,k^{3/2}\,f_{ck}^{1/2}
   \qquad
   v_{Rd,cs} = 0.75\,v_{Rd,c} + 1.5\,\frac{A_{sw}\,f_{ywd,ef}}{s_r\,u_1} \le 1.5\,v_{Rd,c}

with :math:`k = 1 + \sqrt{200/d} \le 2`, :math:`\rho_l = \sqrt{\rho_x\,\rho_y} \le 0.02` and
:math:`f_{ywd,ef} = 250 + 0.25\,d \le f_{ywd}`. :math:`A_{sw}` is the row with the least
steel among those inside :math:`u_1`.

Detailing of the reinforcement
------------------------------

.. list-table::
   :header-rows: 1
   :widths: 50 28 22

   * - Rule
     - Limit
     - Source
   * - Slab thickness
     - 200 mm or more
     - §9.3.2(1)
   * - Face of the column to the first row
     - 0.3d to 0.5d
     - §9.4.3(4), Fig. 9.10
   * - Rows
     - 2 or more
     - §9.4.3(1)
   * - Between rows
     - 0.75d
     - §9.4.3(1)
   * - Between legs of a row, inside :math:`u_1` and past it
     - 1.5d and 2d
     - §9.4.3(1), decision 11
   * - Area of a leg
     - Eq. (9.11)
     - §9.4.3(2)

``design()`` takes the widest spacing between rows, in whole centimetres, and the fewest legs
that carry the shear, and then adds rows until :math:`u_{out}` needs no reinforcement. It
sizes studs or stirrups in strips square to the column, or stirrups in a square grid
(``system="stirrup_grid"``). There is no arrangement in circles.

Implementation decisions
------------------------

1. **β at the face.** Eq. (6.53) uses the β of :math:`u_1`, and so does mento. Some programs
   work out another one with a modulus of :math:`u_0`, which is larger.
2. **Load toward the outside.** The moment of Eq. (6.39) is the one about the centroid of the
   perimeter, which at a free edge is far inside the slab. So β jumps when the moment changes
   sign: it is the step the code has between its two rules.
3. **k along an edge.** §6.4.3(4) enters Table 6.1 with :math:`c_1/2c_2`, and :math:`c_1` is
   not the same side in the table and in Fig. 6.20. mento takes the larger of the two readings.
4. **No moments.** ``M_x = M_y = 0`` reads as "not given" and takes the approximate β, which
   is for braced structures with adjacent spans that differ by 25 % at most.
5. **Openings.** Those within 6d of the loaded area take out the stretch between their
   tangents (§6.4.2(3)). They also move the centroid the eccentricity is measured from, which
   the code does not ask for. The wide openings of Fig. 6.14, that may count as
   :math:`\sqrt{l_1\,l_2}`, count whole. The eccentricity is the larger of the ones from the
   centroid with the openings out and from the one of the whole perimeter.
6. **Long supports.** A column more than twice as long as wide, and the end and corner of a
   wall, count from their corners only. EN 1992-1-1 leaves this to the designer. The stretches
   are those of Jiménez Montoya, *Hormigón Armado*, 15th ed., §22.13.1 c):
   :math:`2b_1 = \min(b_0,\,2.8d)` along the short side and
   :math:`2a_1 = \min(a_0,\,2b_0,\,5.6d - 2b_1)` along the long one. The book draws them on a
   contour at 1.5d. mento takes them on the one at 2d, for which Eq. (6.47) is written. What is
   in front of the middle of a long side counts nowhere: not in :math:`u_0`, :math:`u_1` or
   :math:`u_{out}`, nor its legs in :math:`A_{sw}`. An ``l`` declared on ``WallSupport``
   replaces :math:`a_1`.
7. **Strips.** Where the ends of two strips are more than 2d apart, :math:`u_{out}` breaks and
   goes on d past each outer leg (Fig. 6.22 B). From there on more rows do not lengthen it, so
   strips have a limit that a grid does not. The contour of a strip is its width,
   :math:`3\pi d/4` of arc and :math:`2d`, as in the design manual of Shearail, by Max Frank.
   Jiménez Montoya (Fig. 22.23) joins the strips with a straight line whatever the distance,
   which gives a longer perimeter.
8. **Bars of the stirrups.** The top longitudinal bars declared with the stirrups count in
   :math:`\rho_l` where they are anchored past the perimeter being checked.
9. **Circular column.** At an edge its :math:`u_0` and its :math:`u_1^*` take the rules for
   rectangles: the square of the same perimeter for the first and the diameter for the second.
   Its reinforcement goes in squares, and the nearest leg is the one held to 0.3d and 0.5d.
10. **Bases.** With ``q_u`` the load is the gross one and mento takes off the pressure inside
    each perimeter, which it looks for at sixteenths of 2d. The moments are not changed by it.
11. **Legs of the strips.** The first row is measured all around the column, corners included,
    and the ones past it in front of each face only. Between two strips the later rows are
    farther apart than 1.5d, as in any arrangement in a cross. A grid has no such gap.
12. **Thin capitals.** The check around the column at the depth of the capital starts at
    :math:`l_H > 2h_H`. The corrigendum of 2010 has :math:`l_H > 2(d + h_H)` under Fig. 6.18 and
    no rule for what lies between.

Validation
----------

.. list-table::
   :header-rows: 1
   :widths: 34 40 26

   * - Check
     - Test
     - Verified against
   * - :math:`u_0`, :math:`u_1`, β, :math:`v_{Ed}`, :math:`v_{Rd,c}`, :math:`v_{Rd,max}`,
       interior rectangular and circular columns
     - ``test_an_interior_column_without_reinforcement``
     - EurocodeApplied.com
   * - :math:`A_{sw}`, :math:`f_{ywd,ef}`, :math:`u_{out}`, the cap of 1.5
     - ``test_the_reinforcement_an_interior_column_asks_for``
     - EurocodeApplied.com
   * - Every equation
     - ``tests/equations/test_en_1992_2004_punching_equations.py``
     - By hand
   * - :math:`W_1` against Eqs. (6.41) and (6.45), edges, corners, openings, capitals
     - ``TestInterior``, ``TestFreeEdges``, ``TestCapital``
     - By hand
   * - Perimeters closer than 2d
     - ``TestBases``
     - Scan by hand of Eqs. (6.50), (6.51)
   * - Long supports and walls
     - ``TestLongSupports``
     - By hand
   * - :math:`u_{out}` in parts, :math:`v_{Rd,cs}`, §9.4.3, long and circular columns
     - ``TestReinforcement``
     - By hand
   * - Design: what it sizes passes its own check
     - ``TestDesign``
     - Internal consistency

The first two live in ``tests/validation/test_punching_validated.py`` and the rest, unless the
table says otherwise, in ``tests/elements/test_punching_en.py``.
