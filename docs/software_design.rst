Software Design
===================
This project has adopted the Object Oriented Programming (OOP) approach to design and implement a set of classes and class hierarchies to represent the important components of reinforced concrete sections and structural elements. This approach is well suited to the problem at hand for several reasons:

1. The concepts of data encapsulation is very helpful since each entity has several attributes and passing an object of a specific class automatically carries its state in a single object. This greatly reduces the number of arguments that would have to be passed to functions if it were to be implemented using the procedural programming paradigm.
2. The concept of abstract classes and inheritance repesents the relation between entities such as a rectangular beam section and a flanged beam section which are concrete types of the abstract class representing a section. Similar relation exists between mild steel reinforcement bar and HYSD bar which are concrete classes of the abstract class representing a reinforcement bar. Similarly, vertical stirrups, inclined stirrups and bent-up bars are concrete classes of the abstract class representing shear reinforcement.
3. The concept of composition, where a class is a synthesis of several components directly represents a class such as a section that consists of concrete, main reinforcement bars and shear reinforcement bars, in addition to the attributes of a section such as its dimensions.

This package therefore consist of several abstract and concrete classes, at present, to represent the following:

1. Concrete stress block
2. Concrete
3. Reinforcement bars - Mild steel reinforcement bars and HYSD reinforcement bars
4. Reinforcement concrete section, Rectangular beam section, flanged beam section and rectangular column section

Since it is decided to begin with analysis, the methods that are being implemented at present will aim to determine the limit state capacity of the different sections, such as :math:`M_u` and :math:`V_u` for beam sections and :math:`P_u` and :math:`M_u` for column sections, given the exact dimensions, material and reinforcement details.

Classes
-----------

The following classes have been implemented:

1. A class **LSMStressBlock** to represent the stress block for concrete in compression under limit state of flexure, as well as limit state of combined axial compression and flexure as per IS 456:2000.
2. A class **Concrete** to represent concrete.
3. An abstract class **Rebar** to represent reinforcement bars. Two derived classes **RebarMS** and **RebarHYSD** to represent mild steel bars and high yield strength deformed bars, respectively.
4. A class **RebarLayer** to represent a single layer of reinforcement bars, defined as a list of bar diameters and the distance of the centre of the bars from the nearest edge. A class **RebarGroup** to represnt a list of layers of reinforcement bars.
5. An abstract class **ShearReinforcement** to represent shear reinforcement. Two derived classes **Stirrups** and **BentupBars** to represent vertical/inclined stirrups and bent up bars, respectively.
6. A class **ShearRebarGroup** to represent a group of shear reinforcement bars.
7. An abstract class **BeamSection** to represent a reinforced concrete beam section subjected to flexure and shear. Two derived classes **RectBeamSection** and **FlangedBeamSection** to represent rectangular and flanged beam sections, respectively.
8. A class *RectColumnSection** to represent a reinforced concrete rectangular coulmn section subjected to combined axial compression and bending about one axis.

.. _changing-inputs:

Changing the inputs
---------------------

Concrete, stress blocks, reinforcement bars, layers, groups, stirrups and sections hold only what the user entered, and cannot be changed after they are created. An attempt to assign a new value to an attribute raises ``FrozenInstanceError``. Therefore the same bars can be used in any number of sections, and results calculated for one section cannot affect another.

To use a different value, create another object, either directly or from an existing one using ``replace()`` from the Python standard library:

.. code-block:: python

    from dataclasses import replace

    fe415 = RebarHYSD("Fe 415", 415, gamma_m=1.0)  # Instead of fe415.gamma_m = 1.0
    deeper = replace(sec, D=600)                   # Instead of sec.D = 600

    # Stirrups at the spacing required to resist a shear force Vus
    sv = Stirrups(fe415, 2, 8).calc_sv(Vus, d)
    stirrups = Stirrups(fe415, 2, 8, sv)

.. _analysis-result:

Results of analysis
---------------------

The method ``analyse()`` of a section calculates everything once and returns a result. Methods such as ``Mu()``, ``Vu()`` and ``C_M()`` take their values from the same calculation, and ``report()`` only prints the result. Therefore a report cannot differ from the analysis.

.. code-block:: python

    res = sec.analyse(0.0035)   # Finds the neutral axis from equilibrium
    res.xu, res.Mu, res.Vu      # mm, N mm, N
    for r in res.steel:         # Each layer of bars. Compression is positive
        print(r.layer.xc, r.strain, r.fs, r.fc, r.F, r.M)
    print(res.report())

    xu, Mu = sec.analyse(0.0035)            # The result of a beam can also be unpacked
    res = sec.analyse(0.0035, xu=150)       # For a chosen depth of the neutral axis

    res = colsec.analyse(300)   # Column, for a depth of the neutral axis of 300 mm
    res.Pu, res.Mu, res.e       # N, N mm about the centroidal axis, mm

The calculations are in plain functions, ``concrete_forces()`` and ``shear_capacity()`` in :mod:`rcdesign.is456.analysis` and ``layer_force()`` in :mod:`rcdesign.is456.rebar`. The functions that arrange the text are in :mod:`rcdesign.is456.report`.

.. _strain-profile:

Strain profile
---------------------

The distribution of strain over the depth of a section is defined in one place, :mod:`rcdesign.is456.strain`. The concrete, the bars and the reports all take their strains from it. It is a straight line through zero at the neutral axis and through one more point:

* When the neutral axis is within the section, the strain is ``ecmax`` at the compression edge. The default is ``ecu`` of the stress block. Beams can be analysed with a smaller value.
* When the neutral axis is outside the section, which is possible in columns, the strain is ``ecy`` at the depth :math:`(1 - \epsilon_{cy} / \epsilon_{cu}) D` from the compression edge. For the strains in IS 456 this depth is :math:`3D/7`, and the strain at the compression edge is 0.0035 less 0.75 times the strain at the least compressed edge, as in clause 39.1. IS 456 gives the rule only for these strains. For other values of ``ecy`` and ``ecu``, the same line is used, so that the strain at the compression edge changes from ``ecu`` when :math:`x_u = D` to ``ecy`` under pure axial compression.

.. code-block:: python

    strain = colsec.analyse(600).strain   # Neutral axis outside a column of depth 450 mm
    strain.ecmax, strain.ecmin            # Strains at the two edges
    strain.at(200)                        # Strain at 200 mm from the neutral axis

    # Columns and beams with an ultimate strain of 0.003
    csb = LSMStressBlock(ecu=0.003)

.. _section-shape:

Shape of a section
---------------------

The shape of the concrete is described as rectangular strips, in :mod:`rcdesign.is456.shape`. Each strip has a breadth, and the depths of its top and bottom edges from the compression edge. A rectangular beam or column is one strip. A flanged beam is two, the web over the full depth of the section and the flange outside the web, which is at the compression edge or the tension edge depending on the position of the flange. One function, ``concrete_forces()`` in :mod:`rcdesign.is456.analysis`, calculates the force and moment in the strips of any section.

.. code-block:: python

    >>> tsec.strips    # bw = 300, D = 475, bf = 800, Df = 150
    (Strip(label='Web', b=300, top=0.0, bottom=475), Strip(label='Flange', b=500, top=0.0, bottom=150))

A flanged section is not a kind of rectangular section. To check whether an object is a beam section of any shape, use ``isinstance(sec, BeamSection)``.

Methods
------------

Following funcationality has been implemented for the different classes:

1. **LSMStressBlock**: Calculation of the following:

    * strain distribution,
    * stress for a given strain,
    * stress at a specified distance :math:`x` from neutral axis,
    * area of stress distribution between two locations :math:`x_1` and :math:`x_2` from neutral axis, and
    * moment of stress block between the two locations with respect to depth :math:`x_u` of the neutral axis.

    These are implemented for the following cases:

    * Flexure
    * Combined axial compression and bending about one axis.

2. **Concrete**: Calculation of design stress :math:`f_d`, shear stress :math:`\tau_c` and maximum shear stress :math:`\tau_{c,max}`.
3. **RebarMS** and **RebarHYSD**: Stress for a specified value of strain and design stress.
4. **RebarLayer**: Area of bars in a layer.
5. **RebarGroup**: Calculation of the sum of the following values aggregated after calculating the values individually for each layer:

    * Area of reinforcing bars in the group,
    * Force in reinforcing bars in the group, in tension and in compression,
    * Moment of force in reinforcing bars in the group about the neutral axis, in tension and in compression

6. **RectBeamSection** and **FlangedBeamSection**:
   Calculation of:

    * Total compression force and the corresponding moment about the neutral axis for a specified neutral axis location :math:`x_u`, considering concrete in compression and compression reinforcement bars, if present,
    * Total tension force and the corresponding moment about the neutral axis due to a group of tension reinforcement bars,
    * Position of the neutral axis :math:`x_u`, calculated iteratively to satisfy equilibrium,
    * Shear force capacity of a section for a given shear reinforcement in the form of vertical or inclined stirrups,
    * Spacing of vertical or inclined stirrups for a given design shear force
    * Areas of tension and compression reinforcement required for a given bending moment, using ``design_singly()``. For flanged sections, the stress block is integrated over the web and the flange. The approximate formulas in IS 456 Annex G are not used. The areas are within the limits for beams in IS 456, 26.5.1. If the moment requires less than the minimum tension reinforcement :math:`0.85 b d / f_y`, the minimum is returned. If it requires more tension or compression reinforcement than the maximum :math:`0.04 b D`, there is a ``ValueError``, since a larger section is necessary. For flanged sections, :math:`b` in these limits is the breadth of the web. The moment is positive if sagging and negative if hogging. The sign, with the position of the flange, decides which edge is in tension and whether the flange is in compression. The bars are also chosen, in more than one layer if necessary, as described in :ref:`bars-in-layers`

7. **RectColumnSection**: Calculation of:
    * Total axial compression force and bending moment about the neutral axis for a given position of the neutral axis.