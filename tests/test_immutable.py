"""Sections, materials and reinforcement cannot be changed after they are created, so objects can be shared safely"""

from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
from math import isclose

import pytest

from rcdesign.is456.concrete import Concrete
from rcdesign.is456.rebar import (
    BentupBars,
    LateralTie,
    RebarGroup,
    RebarHYSD,
    RebarLayer,
    RebarMS,
    ShearRebarGroup,
    Stirrups,
)
from rcdesign.is456.section import FlangedBeamSection, RectBeamSection, RectColumnSection
from rcdesign.is456.stressblock import LSMStressBlock

CSB = LSMStressBlock()
M20 = Concrete("M20", 20)
FE415 = RebarHYSD("Fe 415", 415)


def steel():
    return RebarGroup([RebarLayer(FE415, [16, 16], 35), RebarLayer(FE415, [20, 16, 20], -35)])


def shear():
    return ShearRebarGroup([Stirrups(FE415, 2, 8, 150)])


def rect(D, long_steel):
    return RectBeamSection(230, D, CSB, M20, long_steel, shear(), 25)


def flanged(D, long_steel):
    return FlangedBeamSection(230, D, 1000, 100, CSB, M20, long_steel, shear(), 25)


def column(D, long_steel):
    return RectColumnSection(230, D, CSB, M20, long_steel, LateralTie(FE415, 8, 150), 25)


def beam_results(sec):
    xu, Mu = sec.analyse()
    return xu, Mu, sec.eff_d(xu), sec.pt(xu), sec.Vu(xu), sec.has_compr_steel(xu), sec.report(xu)


def column_results(sec):
    return sec.C_M(300), sec.report(300), repr(sec)


@pytest.mark.parametrize("section, results", [(rect, beam_results), (flanged, beam_results), (column, column_results)])
def test_sections_sharing_bars_do_not_affect_each_other(section, results):
    alone_450 = results(section(450, steel()))
    alone_600 = results(section(600, steel()))

    shared = steel()
    s450, s600 = section(450, shared), section(600, shared)
    for _ in range(2):  # In any order, any number of times
        assert results(s450) == alone_450
        assert results(s600) == alone_600


def test_shear_capacity_after_creating_another_section():
    """The case that went wrong. The effective depth of the first section became that of the second"""
    shared = steel()
    sec = rect(450, shared)
    xu = sec.xu()
    rect(600, shared)
    assert isclose(sec.eff_d(xu), 450 - 35)


def test_section_does_not_change_the_bars_given():
    shared = steel()
    sec = rect(450, shared)
    assert [L.D for L in shared.layers] == [None, None]
    assert [L.xc for L in sec.long_steel.layers] == [35, 415]
    # Bars taken from one section take their position in the other
    assert rect(600, sec.long_steel).long_steel.layers[1].xc == 565


def test_unknown_position_is_an_error():
    """Old code that ignores the group returned by calc_xc() must stop, and not go on with a wrong position"""
    group = steel()
    group.calc_xc(450)
    assert group.layers[0].xc == 35
    with pytest.raises(ValueError, match="calc_xc"):
        group.layers[1].xc
    with pytest.raises(ValueError, match="calc_xc"):
        group.force_tension(75)
    assert "-35.00" in repr(group)  # Printing and comparing still work
    assert group.layers[1] == group.layers[1]


@pytest.mark.parametrize(
    "obj, names",
    [
        (M20, ["fck", "gamma_m", "density"]),
        (CSB, ["ecu", "ecy", "curve"]),
        (FE415, ["fy", "gamma_m", "Es", "rebar_type"]),
        (RebarMS("Fe 250", 250), ["fy", "gamma_m", "Es"]),
        (RebarLayer(FE415, [16], 35), ["rebar", "dia", "dc", "xc"]),
        (steel(), ["layers"]),
        (Stirrups(FE415, 2, 8, 150), ["rebar", "nlegs", "bar_dia", "sv"]),
        (BentupBars(FE415, [16, 16]), ["rebar", "bars"]),
        (shear(), ["shear_reinforcement"]),
        (LateralTie(FE415, 8, 150), ["bar_dia", "spacing"]),
        (rect(450, steel()), ["b", "D", "conc", "long_steel"]),
        (flanged(450, steel()), ["b", "bw", "D", "bf", "Df", "long_steel"]),
        (column(450, steel()), ["b", "D", "long_steel"]),
    ],
)
def test_assignment_is_an_error(obj, names):
    for name in names:
        with pytest.raises(FrozenInstanceError):
            setattr(obj, name, getattr(obj, name, 1.0))


def test_lists_given_are_copied():
    dia, layers, stirrups = [16, 16], [], [Stirrups(FE415, 2, 8, 150)]
    layer = RebarLayer(FE415, dia, 35)
    layers.append(layer)
    group, shear_group, bentup = RebarGroup(layers), ShearRebarGroup(stirrups), BentupBars(FE415, dia)
    for given in (dia, layers, stirrups):
        given.clear()
    assert layer.dia == bentup.bars == (16, 16)
    assert group.layers == (layer,)
    assert len(shear_group.shear_reinforcement) == 1


@pytest.mark.parametrize("bar", [RebarHYSD, RebarMS])
@pytest.mark.parametrize("gamma_m", [1.0, 1.15, 1.3])
def test_design_strength_and_curve_agree(bar, gamma_m):
    """A different gamma_m needs another bar, whose stress-strain curve uses it"""
    for steel_bar in (bar("Steel", 415, gamma_m=gamma_m), replace(bar("Steel", 415), gamma_m=gamma_m)):
        assert steel_bar.fd == 415 / gamma_m
        assert isclose(steel_bar.fs(0.01), steel_bar.fd)


def test_curve_of_HYSD_bar_cannot_be_changed():
    with pytest.raises(ValueError):
        FE415.es[0, 0] = 1.0


@pytest.mark.parametrize("section, results", [(rect, beam_results), (flanged, beam_results), (column, column_results)])
def test_replace_and_copy(section, results):
    sec = section(450, steel())
    assert results(replace(sec, D=600)) == results(section(600, steel()))
    assert results(deepcopy(sec)) == results(sec)


def test_replace_web_of_flanged_section():
    sec = replace(flanged(450, steel()), bw=300)
    assert sec.b == sec.bw == 300
    assert sec.bf == 1000
