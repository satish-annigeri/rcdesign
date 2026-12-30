import rcdesign.is456.constants as const
from fractions import Fraction

import rcdesign.is456 as is456
from rcdesign.is456.concrete import Concrete
from rcdesign.is456.design import LSMBeam
from rcdesign.is456.rebar import RebarHYSD, RebarMS
from rcdesign.is456.stressblock import LSMStressBlock


class TestConstants:
    def test_01(self):
        assert const.gamma_c == Fraction(3, 2)
        assert const.gamma_s == Fraction(115, 100)
        assert const.ecu == 0.0035
        assert const.ecy == 0.002
        assert const.Es == 2e5
        assert const.fdc == Fraction(2, 3) / Fraction(3, 2)
        assert const.fds == 1 / Fraction(115, 100)
        assert const._A1 == Fraction(2, 3) * Fraction(4, 7)
        assert const._A2 == Fraction(3, 7)
        assert const.k1 == Fraction(17, 21) * Fraction(4, 9)
        assert const.k2 == Fraction(99, 238)
        assert const.fck_factor == 0.67
        assert const.es_inel == 0.002
        assert const.inel_strain.tolist() == [
            [0.8, 0.0],
            [0.85, 0.0001],
            [0.9, 0.0003],
            [0.95, 0.0007],
            [0.975, 0.001],
            [1.0, 0.002],
        ]

    def test_defaults_come_from_constants(self):
        """Every class starts from the values in constants.py, as plain floats"""
        assert (is456.ecy, is456.ecu) == (const.ecy, const.ecu)

        sb = LSMStressBlock()
        assert (sb.ecy, sb.ecu) == (const.ecy, const.ecu)

        conc = Concrete("M20", 20)
        assert conc.gamma_m == const.gamma_c
        assert type(conc.gamma_m) is float

        for bar in (RebarMS("Fe 250", 250), RebarHYSD("Fe 415", 415)):
            assert (bar.gamma_m, bar.Es) == (float(const.gamma_s), const.Es)
            assert type(bar.gamma_m) is float
            assert type(bar.fd) is float

        beam = LSMBeam()
        assert (beam.ecy, beam.ecu, beam.Es) == (const.ecy, const.ecu, const.Es)
        assert (beam.gamma_mc, beam.gamma_ms) == (float(const.gamma_c), float(const.gamma_s))

    def test_hysd_curve_is_a_copy(self):
        """Changing the curve of the class must not change the constant"""
        assert RebarHYSD.inel.tolist() == const.inel_strain.tolist()
        assert RebarHYSD.inel is not const.inel_strain
