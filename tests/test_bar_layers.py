"""Bars chosen by design_singly(), in one or more layers"""

from dataclasses import replace
from math import pi

import pytest

from rcdesign.is456.concrete import Concrete
from rcdesign.is456.design import arrange_bars, bars_centroid, max_bars_in_layer, reqd_bars
from rcdesign.is456.rebar import RebarGroup, RebarHYSD, RebarLayer, RebarMS, ShearRebarGroup, Stirrups
from rcdesign.is456.section import FlangedBeamSection, RectBeamSection
from rcdesign.is456.stressblock import LSMStressBlock

A20 = pi / 4 * 20**2


def section(b=300, D=475, fy=415, fck=25, cover=25, flange=None, csb=LSMStressBlock()):
    rebar = (RebarMS if fy == 250 else RebarHYSD)("Steel", fy)
    steel = RebarGroup([RebarLayer(rebar, [20, 20], -35)])
    stirrups = ShearRebarGroup([Stirrups(rebar, 2, 8, 150)])
    conc = Concrete("Concrete", fck)
    if flange:
        return FlangedBeamSection(b, D, 3 * b, 120, csb, conc, steel, stirrups, cover, flange_position=flange)
    return RectBeamSection(b, D, csb, conc, steel, stirrups, cover)


def placed(sec, des, Mu):
    """Analysis of the section with the bars of the design"""
    sec = replace(sec, long_steel=des.long_steel)
    return (sec if Mu >= 0 else sec.inverted()).analyse()


class TestArrangement:
    def test_example_by_hand(self):
        """Six bars of 20 mm need 6 x 20 + 5 x 25 = 245 mm, and 250 mm is available. Layers are at 20 + 20 mm"""
        assert max_bars_in_layer(300, 25, 20) == 6
        layers = arrange_bars(8, 300, 25, 20)
        assert layers == ((6, 35), (2, 75))
        assert bars_centroid(layers) == 45  # 10 mm more than for one layer

    def test_exact_fit(self):
        assert max_bars_in_layer(295, 25, 20) == 6
        assert max_bars_in_layer(294.9, 25, 20) == 5

    def test_full_layers(self):
        assert [n for n, _ in arrange_bars(12, 300, 25, 20)] == [6, 6]
        assert [n for n, _ in arrange_bars(13, 300, 25, 20)] == [6, 6, 1]
        assert arrange_bars(0, 300, 25, 20) == ()

    def test_number_of_bars(self):
        assert [reqd_bars(a, 20) for a in (0, 1e-9, 1, 2 * A20, 2.01 * A20, 3 * A20)] == [0, 0, 2, 2, 3, 3]

    @pytest.mark.parametrize("b", [40, 50, 114])
    def test_two_bars_do_not_fit(self, b):
        with pytest.raises(ValueError, match="Two bars of diameter 20 mm do not fit side by side"):
            section(b).design_singly(20, 1e6)


class TestDesign:
    def test_two_layers_by_hand(self):
        """The area is that for the effective depth to the centroid of 6 + 2 bars"""
        Mu, d, fcd = 460e6, 700 - 45, 0.67 * 30 / 1.5
        des = section(D=700, fck=30).design_singly(20, Mu)
        assert des.tension_bars == (6, 2) and des.compression_bars == ()
        assert des.d == d
        # Mu = C (d - 99/238 xu), with C = 17/21 fcd b xu
        C, k = 17 / 21 * fcd * 300, 99 / 238
        xu = (d - (d**2 - 4 * k * Mu / C) ** 0.5) / (2 * k)
        assert des.Ast == pytest.approx(C * xu / (415 / 1.15))
        assert 6 * A20 < des.Ast < des.Ast_provided == pytest.approx(8 * A20)

    def test_one_layer_has_the_depth_as_before(self):
        des = section().design_singly(20, 150e6)
        assert des.tension_bars == (4,) and des.d == 440
        assert [(L.dc, L.dia) for L in des.tension_layers] == [(-35, (20,) * 4)]

    def test_at_least_two_bars(self):
        des = section().design_singly(20, 0)
        assert des.Ast < A20 and des.tension_bars == (2,)

    def test_compression_bars_in_two_layers(self):
        sec = section(D=600)
        des = sec.design_singly(16, 850e6)
        assert len(des.compression_bars) > 1
        assert placed(sec, des, 850e6).Mu >= 850e6

    def test_compression_bars_that_keep_the_section_under_reinforced(self):
        """No compression steel is required, but the tension bars, a whole number, would be more than the limiting area"""
        sec = section(b=230, D=450, fy=250, fck=20)
        Mu = 0.91 * sec._Mulim(sec.long_steel.layers[0].rebar, 412.5)
        des = sec.design_singly(25, Mu)
        xumax = sec._xumax(sec.long_steel.layers[0].rebar, des.d)
        assert des.Asc == 0 and des.compression_bars == (2,) and des.tension_bars == (4,)
        assert replace(sec, long_steel=RebarGroup(des.tension_layers)).analyse().xu > xumax
        assert placed(sec, des, Mu).xu <= xumax

    def test_tension_bar_added_after_analysis(self):
        """The bars that provide the area required do not resist the moment, since the inner layers strain less"""
        sec = section(b=450, D=900, fck=30, flange="top")
        Mu = 3300e6
        des = sec.design_singly(12, Mu)
        n = sum(des.tension_bars)
        assert n == reqd_bars(des.Ast, 12) + 1
        assert placed(sec, des, Mu).Mu >= Mu
        *others, last = des.long_steel.layers
        fewer = RebarGroup([*others, replace(last, dia=last.dia[1:])])
        assert fewer.area < des.long_steel.area
        assert replace(sec, long_steel=fewer).analyse().Mu < Mu

    @pytest.mark.parametrize("flange", [None, "top", "bottom"])
    @pytest.mark.parametrize("fy", [250, 415, 500])
    @pytest.mark.parametrize("dia", [12, 20, 32])
    @pytest.mark.parametrize("sign", [1, -1])
    def test_bars_resist_the_moment(self, flange, fy, dia, sign):
        sec = section(fy=fy, flange=flange)
        shape = sec._inverted_shape() if sign < 0 else sec
        rebar = sec.long_steel.layers[0].rebar
        designed = 0
        for Mu in range(0, 500, 25):
            Mu *= sign * 1e6
            try:
                des = sec.design_singly(dia, Mu)
            except ValueError as e:
                assert "larger section" in str(e)
                continue
            designed += 1
            res = placed(sec, des, Mu)
            assert res.Mu >= abs(Mu) * (1 - 2e-6)
            assert res.xu <= shape._xumax(rebar, des.d) * (1 + 2e-6)
            assert des.Ast <= des.Ast_provided and des.Asc <= des.Asc_provided + 1e-6
            for L in des.long_steel.layers:
                assert len(L.dia) == 1 or L.spacing(300, 25) >= max(25, dia)
            assert all((L.dc < 0) == (Mu >= 0) for L in des.tension_layers)
            assert all((L.dc > 0) == (Mu >= 0) for L in des.compression_layers)
        assert designed >= 7

    def test_lower_ecu_has_no_effect_on_the_bars(self):
        for Mu in (300e6, 400e6):
            assert section(csb=LSMStressBlock(ecu=0.0025)).design_singly(20, Mu) == section().design_singly(20, Mu)

    def test_hogging_bars_are_within_the_web(self):
        """The same as for a rectangular section of the breadth of the web, though the flange is three times as wide"""
        des = section(D=700, fck=30, flange="top").design_singly(20, -460e6)
        assert des.tension_edge == "top" and des.tension_bars == (6, 2)
        assert [L.dc for L in des.tension_layers] == [35, 75]


class TestBarsDoNotFit:
    def test_in_the_depth(self):
        sec = section(fy=250, D=300)
        sec._check_bars([(1, 35), (1, 75), (1, 115)], [(1, 35), (1, 75), (1, 115)], 20)  # 125 + 125 + 20 mm
        with pytest.raises(ValueError, match="4 layers of tension bars and 3 of compression bars .* larger section"):
            sec._check_bars([(1, 35), (1, 75), (1, 115), (1, 155)], [(1, 35), (1, 75), (1, 115)], 20)

    def test_compression_bars_below_the_neutral_axis(self):
        """They would be in tension, for which the area calculated was negative up to version 0.8.0"""
        with pytest.raises(ValueError, match="Compression reinforcement at a depth of 110 mm has no effect"):
            section(D=300, cover=100, fy=500).design_singly(20, 100e6)
