Sections
==================

Reinforced concrete structures are made of reinforced concrete structural members. They can be broadly classified into:

1. **Beams** which are predominantly subjected to bending, shear and torsion, and
2. **Columns** which are predominantly subjected to axial compression, possibly with an accompanying bending moment.

Strctural members where both bending and axial compression forces are equally dominant are called beam-columns. Analysis and design of beams is simpler because bending and shear behaviours can be treated independently. Analysis and design of sections subjected only to axial compression is also simple.

Analysis of sections subjected to axial compression and bending about one axis is a coupled problem. That is, for a given section, materials, reinforcement, and chosen location of neutral axis, there is a unique pair of axial compression $P_u$ and bending $M_u$ about one axis. But changing the location of the neutral axis results in a different combination of $P_u$ and $M_u$.

Design of such sections is carried out as an inverse step of carrying out a large number of analyses and choosing the combination nearest to the given design forces. Usual practice is to construct interaction diagrams for different amounts of longitudinal reinforcement and plotting an interaction diagram for each value of area of longitudinal reinforcement.

Beam Sections
----------------------

A beam section can have any shape but from the point of view of ease of fabrication and aesthetics, rectangular beam section is the most common. The attributes, required to repesent a section irrespective of whether it belongs to a beam or a column, are listed below:

1. ``csb``: Object of type concrete stress block repesenting strain distribution and stress stran relation for flexure.
2. ``conc``: Object of type ``Concrete``. There must only be one object of this type associated with a given section.
3. ``long_steel``: Object of type ``RebarGroup`` representing the longitudinal reinforcement provided along the length of the structural member. There must only be one object of this type associated with a given section.
4. ``shear_steel``: A list of objects of type ``ShearRebarGroup``, consisting of zero or more of vertical or inclined stirrups, or bent-up bars.
5. ``clear_cover``: Clear cover to reinforcement bars. 

Effective section of a beam can be rectangular or flanged. Since reinforced concrete slab is cast together with beams, the effective shape of the section is:
1. A flanged section when the slab happens to be in the compression zone, or 
2. Rectangular when the slab happens to be in the tension zone.

A flanged section can be a T section with the flange extending on both sides of the web (as in the case of an intermediate beam) or an L section with the flange extending on only one side (as in the case of an end beam). Typically, mid-span section (with the beam subjected to gravity loads) is subjected to sagging bending moment and the slab is in the compression zone resulting in a flanged section. But under the same loading direction, end sections are subjected to hogging bending moment and the slab is in the tension zone resulting in a rectangular section. Based on the bending moment distribution and the location of the given section, a section can be categorized as rectangular or flanged.

Rectangular Beam Sections
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The ``RectBeamSection`` class represents a rectangular beam section, and it is expected to be subjected to bending, shear and torsion. Additional attributes of a ``RectBeamSection`` are:
1. ``b``: Breadth of the beam, in mm
2. ``D``: Overall depth of the beam, in mm
3. ``long_steel``: Object of type ``RebarGroup``, representing longitudinal reinforcement bars. The group of reinforcement bars, in turn, may consist of one or more layers of reinforcement bars, placed parallel to the edge of size ``b``.
4. ``shear_steel``: Object of type ``ShearRebarGroup``, containing a list of one or more shear reinforcement types.

Flanged Beam Sections
~~~~~~~~~~~~~~~~~~~~~~~~~~~

The ``FlangedBeamSection`` class represents a flanged beam section, with the flange at the top or the bottom. It has the same methods as ``RectBeamSection``, since both are derived from ``BeamSection``. Its attributes ``D``, ``long_steel`` and ``shear_steel`` are the same as those of ``RectBeamSection``. The others are:

1. ``bw``: Breadth of the web, in mm. It is also available as ``b``
2. ``bf``: Breadth of the flange, including the web, in mm
3. ``Df``: Depth of the flange, in mm
4. ``flange_position``: ``"top"``, which is the default, or ``"bottom"``

Sign of the Bending Moment
~~~~~~~~~~~~~~~~~~~~~~~~~~~

A sagging moment is positive, with tension at the bottom. A hogging moment is negative, with tension at the top. ``design_singly()`` decides from the sign of the moment and the position of the flange how the section is designed:

=============== ============== ============ ==========================================
Flange position Moment         Tension edge Designed as
=============== ============== ============ ==========================================
Top             Sagging (+)    Bottom       Flanged
Top             Hogging (-)    Top          Rectangular, with the breadth of the web
Bottom          Sagging (+)    Bottom       Rectangular, with the breadth of the web
Bottom          Hogging (-)    Top          Flanged
=============== ============== ============ ==========================================

For a rectangular section, the sign decides only which edge is in tension. For example, for the support of a continuous beam with a slab at the top:

.. code-block:: python

    tsec = FlangedBeamSection(300, 475, 800, 150, sb, m25, main_steel, shear_steel, 25, flange_position="top")
    des = tsec.design_singly(20, -150e6)
    print(des.Ast, des.Asc)   # areas of tension and compression reinforcement
    print(des.tension_edge)   # top
    print(des.flanged)        # False
    Ast, Asc = des            # only the areas

.. _bars-in-layers:

Bars in Several Layers
~~~~~~~~~~~~~~~~~~~~~~~~~~~

``design_singly()`` also chooses the bars, all of the diameter given. If they do not fit in one layer, it adds others:

1. The areas are calculated for one layer of bars, and then the number of bars that provides them. There are at least two bars in tension, and in compression if there are any.
2. The layer nearest the edge is filled first, within the breadth of the section, or of the web if the section is flanged. The clear cover is to these bars. The horizontal and vertical spacings are the minimum in IS 456, 26.3.2 for aggregate of 20 mm.
3. The effective depth is calculated to the centroid of all the tension bars, and the areas for this depth. This is repeated until no more bars are required.
4. The section with these bars is analysed, with the strain in each layer at its own depth. Compression bars are added if the neutral axis is deeper than its limiting depth, and tension bars if the section does not resist the moment. The first can occur because a whole number of tension bars can have an area larger than the limiting area.

``Ast`` and ``Asc`` are the areas required, for the effective depth in ``d``. The bars provide at least these areas, and sometimes more because of step 4. There can be compression bars even if ``Asc`` is zero. Use the bars, and not only the areas, to be sure that the section is not over-reinforced.

For example, six bars of 20 mm fit in a layer in a beam 300 mm wide with a clear cover of 25 mm:

.. code-block:: python

    from dataclasses import replace

    sec = RectBeamSection(300, 700, sb, m30, main_steel, shear_steel, 25)
    des = sec.design_singly(20, 460e6)
    print(des.tension_bars)      # (6, 2), the layer nearest the edge first
    print(des.compression_bars)  # (), since none are required
    print(des.d)                 # 655.0, which is 10 mm less than for one layer
    print(des.Ast, des.Ast_provided)
    print(replace(sec, long_steel=des.long_steel).analyse())

The layers, with their distances from the edges, are in ``des.tension_layers`` and ``des.compression_layers``. For a hogging moment, analyse ``replace(sec, long_steel=des.long_steel).inverted()``.

There is a ``ValueError`` if two bars do not fit side by side, if the layers do not fit in the depth, or if the area required or the area of the bars is more than the maximum in IS 456, 26.5.1.

Hogging Moment in Analysis
~~~~~~~~~~~~~~~~~~~~~~~~~~~

Analysis is always for a sagging moment, with compression at the top. The distance of a layer of bars is from the top if it is positive, and from the bottom if it is negative. To analyse the section for a hogging moment, turn it upside down with ``inverted()``, which also moves the bars. The depth of the neutral axis is then from the bottom of the original section:

.. code-block:: python

    xu, Mu = tsec.inverted().analyse()


Column Sections
---------------------

At present, only rectangular column sections have been implemented.

Rectangular Column Sections
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The ``RectColumnSection`` is a class with the following attributes:
1. ``b``: Breadth of the column, in mm
2. ``D``: Depth of the column, in mm
3. ``long_steel``: Object of type ``RebarGroup``, with one or more layers of reinforcement bars, placed parallel to the edge of size ``b``.
4. ``LateralTie``: Object of type ``LateralTie``
