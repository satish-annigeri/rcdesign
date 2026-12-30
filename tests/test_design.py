import re
from dataclasses import replace
from math import pi, sqrt, isclose, ceil

from rcdesign.is456.concrete import Concrete
from rcdesign.is456.design import LSMBeam
from rcdesign.is456.rebar import RebarGroup, RebarHYSD, RebarLayer, RebarMS, ShearRebarGroup, Stirrups
from rcdesign.is456.section import FlangedBeamSection, RectBeamSection
from rcdesign.is456.stressblock import LSMStressBlock
from rcdesign.utils import num_bars
import pytest


def xumax_d(fy: float) -> float:
    return 0.0035 / (fy / (1.15 * 2e5) + 0.0055)


def mulim_const(fy: float) -> float:
    return (17 * 0.67) / (21 * 1.5) * xumax_d(fy) * (1 - 99 / 238 * xumax_d(fy))


def d_req(fck: float, fy: float, b: float, Mu: float) -> float:
    return sqrt(Mu / (fck * b * mulim_const(fy)))


def reqd_xu_d(fck, b, d, Mu):
    aa = 1.0
    bb = -(238 / 99)
    cc = (Mu / (fck * b * d ** 2)) * (21 / 17) * (1.5 / 0.67) * (238 / 99)
    xu_d = (-bb - sqrt(bb ** 2 - 4 * aa * cc)) / (2 * aa)
    return xu_d


def reqd_ast(fck, fy, b, d, Mu):
    xu = reqd_xu_d(fck, b, d, Mu) * d
    ast = Mu / (fy / 1.15 * (d - 99 / 238 * xu))
    return ast


@pytest.fixture
def beam():
    return LSMBeam()


class TestIS456Design:
    def test_01(self, beam):
        assert isclose(beam.xumax_d(250), xumax_d(250))
        assert isclose(beam.xumax_d(415), xumax_d(415))
        assert isclose(beam.xumax_d(500), xumax_d(500))

    def test_02(self, beam):
        assert isclose(beam.Mulim_const(250), mulim_const(250))
        assert isclose(beam.Mulim_const(415), mulim_const(415))
        assert isclose(beam.Mulim_const(500), mulim_const(500))

    def test_03(self, beam):
        fck = 20
        fy = 415
        b = 230
        Mu = 100e6
        assert isclose(beam.reqd_d(fck, fy, b, Mu), d_req(fck, fy, b, Mu))

    def test_04(self, beam):
        fck = 20
        b = 230
        d = 450 - 25 - 16 / 2
        Mu = 100e6
        assert isclose(beam.reqd_xu_d(fck, b, d, Mu), reqd_xu_d(fck, b, d, Mu))

    def test_05(self, beam):
        fck = 20
        fy = 415
        b = 230
        d = 450 - 25 - 16 / 2
        Mu = 100e6
        Ast = beam.reqd_Ast(fck, fy, b, d, Mu)
        assert Ast == reqd_ast(fck, fy, b, d, Mu)
        n = num_bars(Ast, 16)
        assert n == int(ceil(Ast / (pi / 4 * 16 ** 2)))
        assert beam.hor_spacing(b, 25, [16] * n) == (b - 2 * 25 - n * 16) / (n - 1)


class TestLSMBeamSafetyFactors:
    """Every method must use the partial safety factors set on the object, not the defaults"""

    @pytest.mark.parametrize("gamma_mc", [1.0, 1.3, 1.5, 1.8])
    @pytest.mark.parametrize("gamma_ms", [1.0, 1.15])
    @pytest.mark.parametrize("fy", [250, 415, 500])
    def test_limiting_moment_gives_limiting_section(self, gamma_mc, gamma_ms, fy):
        fck, b, d = 20, 230, 400
        beam = LSMBeam()
        beam.gamma_mc = gamma_mc
        beam.gamma_ms = gamma_ms
        xu_d = beam.xumax_d(fy)
        Mulim = beam.Mulim_const(fy) * fck * b * d**2

        # At the limiting moment, the neutral axis is at its limiting depth
        assert isclose(beam.reqd_xu_d(fck, b, d, Mulim), xu_d)
        # and the steel balances the compression in the concrete
        C = 17 / 21 * 0.67 * fck / gamma_mc * b * xu_d * d
        assert isclose(beam.reqd_Ast(fck, fy, b, d, Mulim), C / (fy / gamma_ms))


def centroid(layers):
    """Distance of the centroid of layers of bars from the edge that they are near"""
    return sum(L.area * abs(L.dc) for L in layers) / sum(L.area for L in layers)


def lumped(sec, dia, Ast, Asc, des=None):
    """Exactly the areas of steel given, at the centroids of the bars of the design ``des``, or in one layer each"""
    dc = dt = sec.clear_cover + dia / 2
    if des:
        dt = centroid(des.tension_layers)
        dc = centroid(des.compression_layers) if Asc else dc
    rebar = sec.long_steel.layers[-1].rebar
    return [RebarLayer(rebar, [sqrt(4 * a / pi)], x) for a, x in ((Asc, dc), (Ast, -dt)) if a]


def analysed(sec, dia, Ast, Asc, des=None):
    """The section with the bars given by ``lumped()``"""
    layers = lumped(sec, dia, Ast, Asc, des)
    return replace(sec, long_steel=RebarGroup(layers)).analyse()


class TestFlangedDesign:
    BW, D, BF, DF, COVER, DIA = 300, 475, 800, 150, 25, 20
    d = D - COVER - DIA / 2

    def section(self, fy=415, fck=25, csb=LSMStressBlock(), bf=BF, Df=DF, gamma_c=1.5, gamma_s=1.15):
        rebar = (RebarMS if fy == 250 else RebarHYSD)("Steel", fy, gamma_m=gamma_s)
        return FlangedBeamSection(
            self.BW,
            self.D,
            bf,
            Df,
            csb,
            Concrete("Concrete", fck, gamma_c),
            RebarGroup([RebarLayer(rebar, [self.DIA] * 3, -35)]),
            ShearRebarGroup([Stirrups(rebar, 2, 8, 150)]),
            self.COVER,
        )

    # 250 kNm: neutral axis in the flange. 450 kNm: in the web. 650 kNm: more than the limiting moment
    @pytest.mark.parametrize("Mu, in_flange, doubly", [(250e6, True, False), (450e6, False, False), (650e6, False, True)])
    def test_section_designed_resists_the_moment(self, Mu, in_flange, doubly):
        sec = self.section()
        des = sec.design_singly(self.DIA, Mu)
        Ast, Asc = des
        res = analysed(sec, self.DIA, Ast, Asc, des)
        assert res.Mu == pytest.approx(Mu, rel=1e-6)
        assert (res.xu <= self.DF) == in_flange
        assert (Asc > 0) == doubly
        if doubly:
            assert res.xu == pytest.approx(xumax_d(415) * des.d, rel=1e-6)

    @pytest.mark.parametrize("fy", [250, 415, 500])
    @pytest.mark.parametrize("Df", [60, 150])
    @pytest.mark.parametrize("gammas", [(1.5, 1.15), (1.3, 1.0)])
    @pytest.mark.parametrize("ratio", [0.2, 0.5, 0.95, 1.0, 1.3])
    def test_other_materials_and_flanges(self, fy, Df, gammas, ratio):
        sec = self.section(fy, Df=Df, gamma_c=gammas[0], gamma_s=gammas[1])
        rebar = sec.long_steel.layers[-1].rebar
        Mu = ratio * sec._Mulim(rebar, self.d)
        # Strength alone, since Fe 250 with a thick flange requires more than the maximum area
        Ast, Asc = sec._reqd_steel(rebar, self.d, self.D - self.d, Mu)
        assert (Asc > 0) == (ratio > 1)
        assert analysed(sec, self.DIA, Ast, Asc).Mu == pytest.approx(Mu, rel=1e-6)

    def test_neutral_axis_in_flange_by_hand(self):
        """The section is then the same as a rectangular one of breadth bf"""
        assert self.section().design_singly(self.DIA, 250e6)[0] == pytest.approx(reqd_ast(25, 415, self.BF, self.d, 250e6))

    def test_limiting_moment_by_hand(self):
        """A thin flange, all of it at the design stress"""
        sec = self.section(Df=60)
        fcd, xu = 0.67 * 25 / 1.5, xumax_d(415) * self.d
        web = mulim_const(415) * 25 * self.BW * self.d**2
        flange = fcd * (self.BF - self.BW) * 60 * (self.d - 30)
        assert sec._Mulim(sec.long_steel.layers[-1].rebar, self.d) == pytest.approx(web + flange)
        Ast, Asc = sec._reqd_steel(sec.long_steel.layers[-1].rebar, self.d, self.D - self.d, web + flange)
        assert Ast == pytest.approx((17 / 21 * fcd * self.BW * xu + fcd * (self.BF - self.BW) * 60) / (415 / 1.15))
        assert Asc == pytest.approx(0, abs=1e-6)

    @pytest.mark.parametrize("Mu", [0, 50e6, 200e6, 300e6])
    def test_flange_as_wide_as_web_agrees_with_rectangular_section(self, Mu):
        t = self.section(bf=self.BW)
        r = RectBeamSection(t.b, t.D, t.csb, t.conc, t.long_steel, t.shear_steel, t.clear_cover)
        assert t.design_singly(self.DIA, Mu) == pytest.approx(r.design_singly(self.DIA, Mu), rel=1e-9)

    def test_nothing_is_printed(self, capsys):
        self.section().design_singly(self.DIA, 650e6)
        assert capsys.readouterr().out == ""


class TestSteelLimits:
    """Limits on the areas of steel in beams, IS 456, 26.5.1"""

    DIA, B, D, d = 20, 300, 475, 440

    @staticmethod
    def sections(fy=415, fck=25):
        """A rectangular section, and a flanged one with a web of the same size"""
        t = TestFlangedDesign().section(fy, fck)
        return RectBeamSection(t.b, t.D, t.csb, t.conc, t.long_steel, t.shear_steel, t.clear_cover), t

    @pytest.mark.parametrize("fy", [250, 415, 500])
    @pytest.mark.parametrize("Mu", [0, 1e6, 20e6])
    def test_minimum_tension_steel(self, fy, Mu):
        for sec in self.sections(fy):
            Ast, Asc = sec.design_singly(self.DIA, Mu)
            assert Ast == pytest.approx(0.85 * self.B * self.d / fy)  # breadth of the web, also with a flange
            assert Asc == 0
            assert analysed(sec, self.DIA, Ast, Asc).Mu > Mu

    def test_no_jump_at_the_minimum(self):
        Ast_min = 0.85 * self.B * self.d / 415
        for sec in self.sections():
            Mu = analysed(sec, self.DIA, Ast_min, 0).Mu
            assert sec.design_singly(self.DIA, 0.99 * Mu)[0] == pytest.approx(Ast_min)
            assert sec.design_singly(self.DIA, Mu)[0] == pytest.approx(Ast_min, rel=1e-6)
            assert sec.design_singly(self.DIA, 1.01 * Mu)[0] > 1.005 * Ast_min

    @pytest.mark.parametrize(
        "which, fy, fck, name", [(0, 415, 25, "tension"), (1, 415, 25, "tension"), (0, 500, 15, "compression")]
    )
    def test_maximum_steel(self, which, fy, fck, name):
        """The areas are within the limit up to some moment, and there is an error for any larger moment"""
        sec = self.sections(fy, fck)[which]
        if name == "compression":  # bars near the neutral axis have a low stress, so more area is required
            sec = replace(sec, clear_cover=50)
        failed, largest = False, 0
        for Mu in range(200, 1200, 10):
            try:
                des = sec.design_singly(self.DIA, Mu * 1e6)
            except ValueError as e:
                if not failed:
                    assert re.search(f"{name} reinforcement .* 5700 mm.* larger section", str(e))
                failed = True
            else:
                assert not failed
                assert des.Ast <= des.Ast_provided <= 5700 and des.Asc <= des.Asc_provided <= 5700
                largest = max(largest, des.Ast_provided, des.Asc_provided)
        assert failed and largest > 0.7 * 5700

    def test_area_of_whole_bars_is_also_limited(self):
        """18 bars of 20 mm are 5655 mm^2, and 19 are 5969 mm^2"""
        sec = self.sections()[0]
        sec._check_bars([(18, 35)], [], 20)
        with pytest.raises(ValueError, match="tension reinforcement in whole bars of diameter 20 mm, 5969 mm.* 5700 mm"):
            sec._check_bars([(19, 35)], [], 20)

    def test_limits_for_hogging_moment(self):
        """The limits are for the breadth of the web, whichever edge the flange is at"""
        for sec in self.sections():
            assert sec.design_singly(self.DIA, -1e6)[0] == pytest.approx(0.85 * self.B * self.d / 415)
            with pytest.raises(ValueError, match="tension reinforcement .* larger section"):
                sec.design_singly(self.DIA, -2000e6)


class TestDesignStrain:
    """Design is always for a strain of 0.0035. A lower ecu is only for analysis"""

    DIA = 20

    @staticmethod
    def sections(csb):
        t = TestFlangedDesign().section(csb=csb)
        return RectBeamSection(t.b, t.D, t.csb, t.conc, t.long_steel, t.shear_steel, t.clear_cover), t

    # The last moment is more than the limiting moment of both sections
    @pytest.mark.parametrize("Mu", [50e6, 200e6, 450e6, 650e6])
    @pytest.mark.parametrize("ecu", [0.0015, 0.0025, 0.003])
    @pytest.mark.parametrize("other", [{}, {"curve": lambda ec: min(ec / 0.001, 1.0), "breaks": (0.001,), "ecy": 0.001}])
    def test_lower_ecu_has_no_effect_on_design(self, Mu, ecu, other):
        for low, full in zip(self.sections(LSMStressBlock(ecu=ecu, **other)), self.sections(LSMStressBlock(**other))):
            assert low.design_singly(self.DIA, Mu) == full.design_singly(self.DIA, Mu)
            assert low.analyse().ecmax == ecu

    def test_compression_steel_by_hand(self):
        rect, _ = self.sections(LSMStressBlock(ecu=0.003))
        d, dc, fd, fcd = 434, 41, 415 / 1.15, 0.67 * 25 / 1.5
        Mu, Mulim, xu = 400e6, mulim_const(415) * 25 * 300 * d**2, xumax_d(415) * d
        esc = 0.0035 * (xu - dc) / xu
        assert esc > 0.002  # so the concrete displaced by the bars is at its design stress
        fsc = rect.long_steel.layers[0].rebar.fs(esc)
        Asc = (Mu - Mulim) / ((d - dc) * (fsc - fcd))
        assert rect.design_singly(32, Mu)[1] == pytest.approx(Asc)
        assert fsc < fd


class TestShallowNeutralAxis:
    """Neutral axis less than 10 mm deep"""

    @staticmethod
    def sections(dia, layers=()):
        t = TestFlangedDesign().section()
        group = RebarGroup([RebarLayer(t.long_steel.layers[0].rebar, [dia], -35), *layers])
        t = replace(t, long_steel=group)
        return RectBeamSection(t.bf, t.D, t.csb, t.conc, group, t.shear_steel, t.clear_cover), t

    @pytest.mark.parametrize("dia", [1, 8, 12, 20, 22])
    def test_by_hand(self, dia):
        """The bars are at the design stress"""
        T = pi / 4 * dia**2 * 415 / 1.15
        xu = T / (17 / 21 * 0.67 * 25 / 1.5 * 800)
        assert xu < 20
        for sec in self.sections(dia):
            res = sec.analyse()
            assert res.xu == sec.xu() == pytest.approx(xu, abs=1e-5)
            assert res.Mu == pytest.approx(T * (440 - 99 / 238 * xu), rel=1e-6)
            assert res.F == pytest.approx(0, abs=0.1)
            assert res.Vu > 0
            assert res.report()

    def test_no_jump_at_10_mm(self):
        dia = sqrt(4 / pi * 10 * 17 / 21 * 0.67 * 25 / 1.5 * 800 * 1.15 / 415)
        for sec in self.sections(dia * (1 - 1e-7)) + self.sections(dia * (1 + 1e-7)):
            assert sec.xu() == pytest.approx(10, abs=1e-5)

    def test_strain_less_than_ultimate(self):
        for sec in self.sections(8):
            res = sec.analyse(0.001)
            assert 0 < res.xu < 10
            assert res.F == pytest.approx(0, abs=0.1)

    def test_top_bars_in_tension(self):
        for sec in self.sections(8, [RebarLayer(RebarHYSD("Steel", 415), [8], 35)]):
            res = sec.analyse()
            assert res.xu < 10 and all(r.F < 0 for r in res.steel)
            assert res.xu == pytest.approx(2 * self.sections(8)[0].xu(), abs=1e-5)

    def test_no_solution_is_a_clear_error(self):
        sec = self.sections(8)[0]
        with pytest.raises(ValueError, match="do not balance"):
            replace(sec, long_steel=RebarGroup([])).xu()
        with pytest.raises(ValueError, match="do not balance"):
            sec.analyse(0)
