from math import pi, sqrt, isclose, ceil

from rcdesign.is456.design import LSMBeam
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
