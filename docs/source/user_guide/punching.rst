Punching shear
==============

A :class:`~mento.punching.PunchingNode` is the connection of one column to a slab. It holds the
slab, the column, the actions, and what surrounds them: free edges, openings and a thickening of
the slab. ``check()`` verifies the connection and ``design()`` sizes its shear reinforcement.

The design code comes from the concrete, as everywhere else in mento. This page follows
ACI 318-19 and CIRSOC 201-25. For EN 1992-1-1 see :doc:`../theory/punching_en_1992_2004`.

An interior column
------------------

.. code-block:: python

    from mento import (
        Column, Concrete_ACI_318_19, PunchingForces, PunchingNode, PunchingSlab, SteelBar,
        MPa, cm, kN, kNm, mm,
    )

    concrete = Concrete_ACI_318_19(name="H30", f_c=30 * MPa)
    steel = SteelBar(name="ADN 420", f_y=420 * MPa)

    slab = PunchingSlab(concrete=concrete, steel_bar=steel, h=25 * cm, c_c=25 * mm)
    slab.set_rebar_x(d_b1=16 * mm, s_b1=12 * cm)  # top bars over the column
    slab.set_rebar_y(d_b1=16 * mm, s_b1=12 * cm)

    column = Column("rectangular", b=40 * cm, h=40 * cm)
    forces = [
        PunchingForces(label="U1", V_z=500 * kN, M_x=20 * kNm),
        PunchingForces(label="U2", V_z=420 * kN, M_y=45 * kNm),
    ]

    interior = PunchingNode(slab, column, forces)
    connection = interior.check()

    connection.status     # 'pass', 'fail' or 'incomplete'
    connection.governing  # the control and the combination that decide it
    connection.shear.DCR  # demand over capacity in shear

``V_z`` is the load that punches the slab, always positive. ``M_x`` and ``M_y`` are the moments
the column transfers, **at the axis of the column**: mento carries them to the centroid of each
critical section. ``M_x > 0`` loads the +y side and ``M_y > 0`` the +x side. Read
:doc:`local_axes` before bringing them from another program.

``check()`` looks at three things: the shear on the critical section, the flexure in the strip
that takes the rest of the moment, and the minimum top reinforcement. The status is
``incomplete`` when something is left to decide, such as top bars that were not declared, and
``connection.governing.reason`` names it.

To see the numbers:

.. code-block:: python

    interior.results                 # the combination that governs
    interior.results_detailed()      # section by section
    interior.results_detailed_doc()  # the same in a Word document
    interior.plot_results()          # the stresses in plan

An edge column
--------------

Give the free edges in ``edges``, each one measured **from the face of the column**. A column
flush with the edge has a distance of zero.

.. code-block:: python

    edge = PunchingNode(
        slab, column, PunchingForces(label="U1", V_z=260 * kN, M_y=-70 * kNm), edges={"+x": 0 * cm}
    )
    edge.check()

Here ``M_y`` is negative because gravity loads the inner face, the one away from the edge. The
centroid of the section is off the axis of the column, so ``V_z`` adds a moment of the other
sign. With a small ``M_y`` that one wins, the strip bends the other way and needs bottom steel,
which ``PunchingSlab`` does not hold: the result is then ``incomplete``, by ``missing_bottom_steel``.

You do not say whether the column is interior, edge or corner. mento tries every contour the
edges allow and keeps the shortest, so an edge several metres away changes nothing. Where that
contour runs straight between two opposite edges the slab is a strip, and ``check()`` asks for a
one-way shear check instead of giving a ratio.

A corner column
---------------

The section of a corner column is not symmetric, and there are two accepted ways to compute its
stresses: about the axes of the slab, or about the principal axes of the section, as
ACI 421.1R-20 does. ``check()`` solves both.

.. code-block:: python

    corner = PunchingNode(
        slab,
        column,
        PunchingForces(label="U1", V_z=130 * kN, M_x=-35 * kNm, M_y=-35 * kNm),
        edges={"+x": 0 * cm, "+y": 0 * cm},
    )
    connection = corner.check()

Where both agree there is a verdict. Where they do not, the status is ``incomplete`` until you
pick one, ``corner_method="slab_axes_v11"`` or ``corner_method="principal_axes_421_20"``, when
you build the node. ``design()`` does not wait for that: without a method it sizes one layout that
satisfies both, and ``design.corner_bare`` and ``design.corner_outer`` compare them.

Sizing studs or stirrups
------------------------

.. code-block:: python

    heavy = PunchingNode(slab, column, PunchingForces(label="U1", V_z=750 * kN))
    design = heavy.design(
        system="studs", diameter=10 * mm, f_yt=420 * MPa, head=32 * mm, rail_width=25 * mm
    )

    design.status        # 'sized', 'not_required', 'incomplete' or 'rejected'
    design.issues        # why, when it is rejected
    design.layout.lines  # lines of studs on each side of the column
    design.layout.spacing

``system="stirrups"`` sizes stirrups instead. ``head`` and ``rail_width`` come from the
manufacturer. They matter by a free edge, where the widest part of the assembly has to keep its
cover: the outer rails move in as far as they need, and lines that no longer fit are left out.

The result is a first size of the shear reinforcement. Anchorage, integrity bars and the
detailing of the assembly are separate checks.

Openings and thickenings
------------------------

.. code-block:: python

    from mento import Capital, Opening

    opened = PunchingNode(
        slab, column, forces, openings=[Opening("rectangular", x=60 * cm, y=0 * cm, b=20 * cm, h=20 * cm)]
    )
    capped = PunchingNode(
        slab, column, forces, capital=Capital(b=90 * cm, h=90 * cm, thickness=15 * cm, kind="shear_cap")
    )

An opening is placed by its centre, from the axis of the column. Within ``4h`` of the column it
takes out the part of the perimeter between its tangents (§22.6.4.3). For a wide opening that is far
more than the slab loses, so ``check()`` also tries the opening as a straight cut and keeps the less
unfavourable of the two:

* Where the opening reaches the section, it is a free edge there, as Fig. R22.6.4.3 draws it.
* Where it does not, the section gives up the whole side facing it. The code does not say this. It
  is an interpretation, and the results say so whenever it is used, for you to accept or not.

An opening may touch the column, and it may cut a free edge. Give such a notch as any other opening,
across the edge. Each leg of the section then leaves the slab by its shortest way, the notch or the
edge, and the tangents of the notch are taken out after that.

A rectangular interior column may be turned from the axes of the slab with ``rotation=30 * deg``,
counterclockwise. Forces and openings are still given in the axes of the slab. Near a free edge or
under a thickening a turned column is refused, and the strip that takes the moment is left to you.

A ``shear_cap`` has to project at least its own thickness (§8.2.5), and a ``drop_panel`` has to
meet §8.2.4. Both add a critical section around their edge, and the worse of the two governs.

In both cases the shear is checked in full, ``connection.shear``, and the strip that takes the
moment in flexure is left to you: the connection reads ``incomplete`` and says why.

What it does not do
-------------------

Under ACI 318-19 and CIRSOC 201-25 there is no check of a reinforcement you declare yourself, no
walls, and no sizing around a thickening or an opening that weakens the section. mento says so
by name instead of giving a number. Prestressed slabs are not covered by any code.
