"""Flange at the top or the bottom, and sagging and hogging moments"""

from dataclasses import replace

import pytest

from rcdesign.is456.rebar import RebarGroup, RebarLayer
from rcdesign.is456.section import FlangedBeamSection, RectBeamSection
from rcdesign.is456.shape import Edge, FlangePosition, Strip, flanged
from tests.test_design import TestFlangedDesign as Flanged
from tests.test_design import analysed, lumped
from tests.test_reference_results import flanged_na_in_web, rect_doubly

DIA = 20
MOMENTS = [20e6, 150e6, 190e6, 300e6]  # Minimum steel, singly reinforced, and more than the limiting moment of the web


def tee(position="top"):
    return replace(Flanged().section(), flange_position=position)


def rect(b):
    t = tee()
    return RectBeamSection(b, t.D, t.csb, t.conc, t.long_steel, t.shear_steel, t.clear_cover)


def test_default_is_the_top():
    t = Flanged().section()
    assert t.flange_position == FlangePosition.TOP == "top"
    assert t.strips == flanged(300, 475, 800, 150) == (Strip("Web", 300, 0, 475), Strip("Flange", 500, 0, 150))


def test_flange_at_the_bottom():
    assert tee("bottom").flange_position is FlangePosition.BOTTOM
    assert tee(FlangePosition.BOTTOM) == tee("bottom")
    assert tee("bottom").strips == (Strip("Web", 300, 0, 475), Strip("Flange", 500, 325, 475))


def test_other_positions_are_an_error():
    with pytest.raises(ValueError, match="left"):
        tee("left")


@pytest.mark.parametrize("Mu", MOMENTS)
@pytest.mark.parametrize(
    "position, sign, edge, is_flanged",
    [("top", 1, "bottom", True), ("top", -1, "top", False), ("bottom", 1, "bottom", False), ("bottom", -1, "top", True)],
)
def test_design_of_flanged_section(Mu, position, sign, edge, is_flanged):
    des = tee(position).design_singly(DIA, sign * Mu)
    assert (des.tension_edge, des.flanged) == (Edge(edge), is_flanged)
    # Flange in tension: rectangular section of the breadth of the web. In compression: as before, with the flange at the top
    expected = tee().design_singly(DIA, Mu) if is_flanged else rect(300).design_singly(DIA, Mu)
    assert tuple(des) == pytest.approx(tuple(expected), rel=1e-8)
    assert (des.Asc > 0) == (Mu == 300e6 and not is_flanged)


@pytest.mark.parametrize("Mu", MOMENTS)
def test_sign_decides_only_the_edge_for_a_rectangular_section(Mu):
    sag, hog = rect(300).design_singly(DIA, Mu), rect(300).design_singly(DIA, -Mu)
    assert tuple(sag) == tuple(hog)
    assert (sag.tension_edge, hog.tension_edge) == ("bottom", "top")
    assert not sag.flanged and not hog.flanged


def test_design_can_be_used_as_a_tuple():
    des = tee().design_singly(DIA, 650e6)
    Ast, Asc = des
    assert (Ast, Asc) == (des.Ast, des.Asc) == (des[0], des[1])
    assert len(des) == 2
    assert des == (Ast, Asc) and (Ast, Asc) == des and des != (Ast, 0.0)
    assert hash(des) == hash((Ast, Asc))
    assert des == tee().design_singly(DIA, 650e6)
    assert des != tee("bottom").design_singly(DIA, -650e6) == (Ast, Asc)  # The other edge is in tension


@pytest.mark.parametrize("position", ["top", "bottom"])
@pytest.mark.parametrize("Mu", [150e6, 300e6, -150e6, -300e6])
def test_bars_at_the_edges_given_resist_the_moment(position, Mu):
    sec = tee(position)
    des = sec.design_singly(DIA, Mu)
    layers = lumped(sec, DIA, *des, des)
    if des.tension_edge == "top":  # Positive distances are from the top
        layers = [L.inverted() for L in layers]
    assert [L.dc > 0 for L in layers] == [L.dc > 0 for L in (*des.compression_layers[:1], *des.tension_layers[:1])]
    placed = replace(sec, long_steel=RebarGroup(layers))
    assert (placed if Mu > 0 else placed.inverted()).analyse().Mu == pytest.approx(abs(Mu), rel=1e-6)


def test_deep_flange_in_tension_is_not_ignored():
    """The neutral axis is within the flange, though the flange is at the tension edge"""
    sec = replace(tee("bottom"), Df=375)
    des = sec.design_singly(DIA, 250e6)
    Ast, Asc = des
    res = analysed(sec, DIA, Ast, Asc, des)
    assert res.xu > 100 and res.concrete[1].F > 0
    assert res.Mu == pytest.approx(250e6, rel=1e-6)
    assert Asc == 0 < rect(300).design_singly(DIA, 250e6).Asc


def test_analysis_with_the_flange_in_tension():
    t = replace(flanged_na_in_web(), flange_position="bottom")
    r = RectBeamSection(t.b, t.D, t.csb, t.conc, t.long_steel, t.shear_steel, t.clear_cover)
    a, b = t.analyse(), r.analyse()
    assert (a.xu, a.Mu, a.Vu) == pytest.approx((b.xu, b.Mu, b.Vu))
    assert t.Cf(a.xu) == (0, 0)
    title = a.report().splitlines()[0]
    assert title.endswith("Flange: 700 x 100 at the tension edge")
    assert "edge" not in flanged_na_in_web().analyse().report()


@pytest.mark.parametrize("section", [rect_doubly, flanged_na_in_web])
def test_inverted(section):
    sec = section()
    inv = sec.inverted()
    assert [L.xc for L in inv.long_steel.layers] == pytest.approx([sec.D - L.xc for L in sec.long_steel.layers])
    assert inv.analyse().xu != pytest.approx(sec.analyse().xu)
    assert inv.inverted().analyse().report() == sec.analyse().report()
    if isinstance(sec, FlangedBeamSection):
        assert inv.flange_position == "bottom"


def test_bars_at_no_known_edge():
    """They can be used for design, which does not use the position, but cannot be inverted"""
    sec = tee()
    sec = replace(sec, long_steel=RebarGroup([RebarLayer(sec.long_steel.layers[0].rebar, [20])]))
    assert sec.design_singly(DIA, -150e6) == tee().design_singly(DIA, -150e6)
    with pytest.raises(ValueError, match="dc = 0"):
        sec.inverted()
