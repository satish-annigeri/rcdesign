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


def analysed(sec, dia, Ast, Asc):
    """The section with exactly the areas of steel given, at the depths assumed in design"""
    dc = sec.clear_cover + dia / 2
    rebar = sec.long_steel.layers[-1].rebar
    layers = [RebarLayer(rebar, [sqrt(4 * a / pi)], x) for a, x in ((Asc, dc), (Ast, -dc)) if a]
    return replace(sec, long_steel=RebarGroup(layers)).analyse()


class TestFlangedDesign:
    BW, D, BF, DF, COVER, DIA = 300, 475, 800, 150, 25, 20
    d = D - COVER - DIA / 2

    def section(self, fy=415, fck=25, ecu=0.0035, bf=BF, Df=DF, gamma_c=1.5, gamma_s=1.15):
        rebar = (RebarMS if fy == 250 else RebarHYSD)("Steel", fy, gamma_m=gamma_s)
        return FlangedBeamSection(
            self.BW,
            self.D,
            bf,
            Df,
            LSMStressBlock(ecu=ecu),
            Concrete("Concrete", fck, gamma_c),
            RebarGroup([RebarLayer(rebar, [self.DIA] * 3, -35)]),
            ShearRebarGroup([Stirrups(rebar, 2, 8, 150)]),
            self.COVER,
        )

    # 250 kNm: neutral axis in the flange. 450 kNm: in the web. 650 kNm: more than the limiting moment
    @pytest.mark.parametrize("Mu, in_flange, doubly", [(250e6, True, False), (450e6, False, False), (650e6, False, True)])
    def test_section_designed_resists_the_moment(self, Mu, in_flange, doubly):
        sec = self.section()
        Ast, Asc = sec.design_singly(self.DIA, Mu)
        res = analysed(sec, self.DIA, Ast, Asc)
        assert res.Mu == pytest.approx(Mu, rel=1e-6)
        assert (res.xu <= self.DF) == in_flange
        assert (Asc > 0) == doubly
        if doubly:
            assert res.xu == pytest.approx(xumax_d(415) * self.d, rel=1e-6)

    @pytest.mark.parametrize("fy", [250, 415, 500])
    @pytest.mark.parametrize("ecu", [0.0035, 0.003])
    @pytest.mark.parametrize("Df", [60, 150])
    @pytest.mark.parametrize("gammas", [(1.5, 1.15), (1.3, 1.0)])
    @pytest.mark.parametrize("ratio", [0.2, 0.5, 0.95, 1.0, 1.3])
    def test_other_materials_and_flanges(self, fy, ecu, Df, gammas, ratio):
        sec = self.section(fy, ecu=ecu, Df=Df, gamma_c=gammas[0], gamma_s=gammas[1])
        Mu = ratio * sec._Mulim(sec.long_steel.layers[-1].rebar, self.d)
        Ast, Asc = sec.design_singly(self.DIA, Mu)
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
        Ast, Asc = sec.design_singly(self.DIA, web + flange)
        assert Ast == pytest.approx((17 / 21 * fcd * self.BW * xu + fcd * (self.BF - self.BW) * 60) / (415 / 1.15))
        assert Asc == pytest.approx(0, abs=1e-6)

    @pytest.mark.parametrize("Mu", [0, 50e6, 200e6, 300e6])
    def test_flange_as_wide_as_web_agrees_with_rectangular_section(self, Mu):
        t = self.section(bf=self.BW)
        r = RectBeamSection(t.b, t.D, t.csb, t.conc, t.long_steel, t.shear_steel, t.clear_cover)
        assert t.design_singly(self.DIA, Mu) == pytest.approx(r.design_singly(self.DIA, Mu), rel=1e-9)

    def test_negative_moment_is_an_error(self):
        with pytest.raises(ValueError, match="limiting moment"):
            self.section().design_singly(self.DIA, -1e6)

    def test_nothing_is_printed(self, capsys):
        self.section().design_singly(self.DIA, 650e6)
        assert capsys.readouterr().out == ""
