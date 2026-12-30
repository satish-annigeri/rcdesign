"""The strain profile, and its use by the concrete, the bars, the results and the reports"""

from dataclasses import replace
from math import isclose

import pytest

from rcdesign.is456.rebar import RebarLayer
from rcdesign.is456.stressblock import LSMStressBlock
from tests.test_reference_results import FE415, M20, column, flanged_na_in_web, rect_doubly

D = 450


def with_ecu(section, ecu):
    return replace(section, csb=LSMStressBlock(ecu=ecu))


@pytest.mark.parametrize("ecmax", [0.0018, 0.003, 0.0035])
def test_neutral_axis_within_section(ecmax):
    s = LSMStressBlock().strain_profile(180, D, ecmax)
    assert s.ecmax == ecmax
    assert s.at(0) == 0
    assert isclose(s.at(90), ecmax / 2)
    assert isclose(s.ecmin, -ecmax * 270 / 180)
    assert isclose(s.x_at(ecmax / 4), 45)


@pytest.mark.parametrize("k", [1.0, 1.0001, 1.05, 1.5, 5, 1000])
def test_neutral_axis_outside_section_as_in_clause_39_1(k):
    s = LSMStressBlock().strain_profile(k * D, D)
    assert isclose(s.ecmax, 0.0035 - 0.75 * s.ecmin)
    assert isclose(s.at(k * D - 3 / 7 * D), 0.002)


@pytest.mark.parametrize("ecu", [0.0025, 0.003, 0.0035])
def test_neutral_axis_outside_section_for_other_ultimate_strains(ecu):
    csb = LSMStressBlock(ecu=ecu)
    assert csb.strain_profile(D, D).ecmax == ecu
    assert isclose(csb.strain_profile(D * (1 + 1e-9), D).ecmax, ecu, rel_tol=1e-6)  # No jump at the edge
    for k in (1.05, 1.5, 5):
        s = csb.strain_profile(k * D, D)
        assert isclose(s.ecmax, ecu - (ecu - 0.002) / 0.002 * s.ecmin)
    s = csb.strain_profile(1e9 * D, D)  # Pure axial compression
    assert isclose(s.ecmax, 0.002, rel_tol=1e-6) and isclose(s.ecmin, 0.002, rel_tol=1e-6)


@pytest.mark.parametrize("k", [1.0, 1.05, 1.5, 1000])
def test_strain_never_exceeds_an_ultimate_strain_less_than_ecy(k):
    s = LSMStressBlock(ecu=0.0018).strain_profile(k * D, D)
    assert s.ecmax == 0.0018


@pytest.mark.parametrize("ecu", [0.0036, 0.0045, 0, -0.003])
def test_ultimate_strain_is_limited_to_the_value_in_the_code(ecu):
    with pytest.raises(ValueError, match="not more than 0.0035"):
        LSMStressBlock(ecu=ecu)
    with pytest.raises(ValueError, match="not more than 0.0035"):
        replace(LSMStressBlock(), ecu=ecu)


def test_invalid_input():
    csb = LSMStressBlock(ecu=0.003)
    with pytest.raises(ValueError, match="ecmax = 0.0035"):
        csb.strain_profile(200, D, 0.0035)
    with pytest.raises(ValueError):
        csb.strain_profile(-1, D)
    with pytest.raises(ValueError, match="outside the section"):
        csb.force_moment(0, 500, csb.strain_profile(500, D))
    assert csb.strain_profile(0, D).ecmax == 0


@pytest.mark.parametrize("ecu", [0.0018, 0.003, 0.0035])
@pytest.mark.parametrize("k", [0.4, 0.7, 1.0, 1.05, 1.5])
def test_column_uses_ultimate_strain_of_its_stress_block(ecu, k):
    """Compared with a calculation by strips that shares no code with the package, except the curve of the bars"""
    sec = with_ecu(column(FE415, D), ecu)
    xu = k * D
    if k <= 1:
        slope = ecu / xu
    elif ecu < 0.002:
        slope = ecu / xu
    else:
        slope = 0.002 / (xu - D * (1 - 0.002 / ecu))

    def fc(ec):
        r = min(ec / 0.002, 1)
        return (2 * r - r**2) * 0.67 * 20 / 1.5 if ec > 0 else 0.0

    n = 20000
    P = M = 0.0
    for i in range(n):
        y = (i + 0.5) * D / n
        dF = fc(slope * (xu - y)) * 230 * D / n
        P += dF
        M += dF * (D / 2 - y)
    for L in sec.long_steel.layers:
        ec = slope * (xu - L.xc)
        F = L.area * (FE415.fs(ec) - fc(ec))
        P += F
        M += F * (D / 2 - L.xc)
    res = sec.analyse(xu)
    assert isclose(res.Pu, P, rel_tol=1e-6)
    assert isclose(res.Mu, M, rel_tol=1e-6)


@pytest.mark.parametrize("section", [rect_doubly, flanged_na_in_web])
@pytest.mark.parametrize("ecu", [0.0018, 0.003])
def test_beam_uses_ultimate_strain_of_its_stress_block(section, ecu):
    sec = with_ecu(section(), ecu)
    res = sec.analyse()
    assert res.ecmax == ecu
    assert res.xu == sec.xu() == sec.xu(ecu)
    assert res.Mu == sec.Mu(res.xu) == sec.analyse(ecu).Mu
    assert sec.C_T(200) == sec.C_T(200, ecu)
    assert repr(sec) == res.report() == sec.report(res.xu)
    # The curve is the same, so this is the same as the standard stress block at a smaller strain
    assert isclose(res.Mu, section().analyse(ecu).Mu)


@pytest.mark.parametrize("sec, xu", [(rect_doubly(), 150), (column(FE415, D), 300), (column(FE415, D), 675)])
def test_concrete_bars_and_report_agree(sec, xu):
    res = sec.analyse(xu=xu)
    line = res.ecmax / xu
    assert res.concrete[0].ec_max == res.ecmax
    assert isclose(res.concrete[0].ec_min, max(0, res.strain.ecmin))
    text = res.report()
    assert f"{res.ecmax:12.8f}" in text
    Fc, _, Ft, _ = sec.long_steel.force_moment(xu, sec.csb, sec.conc)
    assert isclose(Fc - Ft, sum(r.F for r in res.steel))
    for r in res.steel:
        assert isclose(r.strain, line * r.x)
        assert isclose(r.strain, r.layer.es(xu, res.ecmax))
        assert r.strain == r.layer.asdict(xu, sec.csb, sec.conc)["Strain"]
        assert f"{r.strain:12.8f}" in text


def test_layer_that_is_not_in_a_section():
    layer = RebarLayer(FE415, [16, 16], 35)
    csb = LSMStressBlock(ecu=0.003)
    _, _, res = layer.force_compression(200, csb, M20)
    assert isclose(res["esc"], 0.003 * 165 / 200)
