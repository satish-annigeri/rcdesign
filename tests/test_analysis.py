"""The result of analysis, and its agreement with the other methods and the reports"""

from dataclasses import FrozenInstanceError
from math import inf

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
    StressType,
)
from rcdesign.is456.section import FlangedBeamSection, RectBeamSection, RectColumnSection
from rcdesign.is456.stressblock import LSMStressBlock

CSB = LSMStressBlock()
M20 = Concrete("M20", 20)
FE415 = RebarHYSD("Fe 415", 415)
MS = RebarMS("MS 250", 250)
STEEL = RebarGroup([RebarLayer(FE415, [16, 16, 16], -35), RebarLayer(FE415, [16, 16], 35), RebarLayer(MS, [20, 20], -70)])
SHEAR = ShearRebarGroup([Stirrups(MS, 2, 8, 150), Stirrups(MS, 2, 8, 200, 45), BentupBars(FE415, [16, 16])])


def rect(shear=SHEAR):
    return RectBeamSection(230, 450, CSB, M20, STEEL, shear, 25)


def flanged(shear=SHEAR):
    return FlangedBeamSection(230, 450, 700, 100, CSB, M20, STEEL, shear, 25)


def column():
    return RectColumnSection(230, 450, CSB, M20, STEEL, LateralTie(FE415, 8, 150), 25)


beams = pytest.mark.parametrize("section", [rect, flanged])


@beams
def test_beam_result_can_be_unpacked(section):
    res = section().analyse(0.003)
    xu, Mu = res
    assert (xu, Mu) == (res.xu, res.Mu) == (res[0], res[1])
    assert len(res) == 2


@beams
def test_analyse_finds_equilibrium_unless_xu_is_given(section):
    sec = section()
    assert sec.analyse().xu == sec.xu()
    assert sec.analyse().F == pytest.approx(0, abs=1e-3)
    assert sec.analyse(xu=200).xu == 200
    assert sec.analyse(xu=200).k == pytest.approx(200 / 450)
    assert sec.analyse(xu=200).F == pytest.approx(sec.C_T(200))


@beams
@pytest.mark.parametrize("xu", [60, 200, 380])
@pytest.mark.parametrize("ecmax", [0.0035, 0.0018])
def test_beam_methods_agree_with_result(section, xu, ecmax):
    sec = section()
    res = sec.analyse(ecmax, xu)
    assert res.Mu == sec.Mu(xu, ecmax)
    Fc, Mc, Ft, Mt = sec.F_M(xu, ecmax)
    assert Fc - Ft == pytest.approx(res.F)
    assert Mc + Mt == pytest.approx(res.Mu)
    assert (Fc, Mc) == sec.C(xu, ecmax)
    assert (Ft, Mt) == sec.T(xu, ecmax)
    assert (res.shear.Vuc, res.shear.Vus) == sec.Vu(xu)
    assert res.Vu == pytest.approx(res.shear.Vuc + sum(res.shear.Vus))
    assert (res.shear.d, res.shear.pt, res.shear.tauc) == (sec.eff_d(xu), sec.pt(xu), sec.tauc(xu))


def test_compression_in_flanged_section_includes_flange():
    # C() and F_M() left out the flange up to version 0.6.0. Mu(), xu() and C_M() did not
    sec = flanged()
    Cw, Mw = sec.Cw(200)
    Cf, Mf = sec.Cf(200)
    Cs, Ms = sec.long_steel.force_compression(200, CSB, M20)
    assert Cf > 0
    assert sec.C(200) == pytest.approx((Cw + Cf + Cs, Mw + Mf + Ms))
    assert sec.C(200) == sec.C_M(200)


@beams
def test_layers_are_in_the_order_of_the_section(section):
    sec = section()
    res = sec.analyse()
    assert [r.layer.xc for r in res.steel] == [415, 35, 380]
    assert [r.stress_type for r in res.steel] == sec.get_stress_type(res.xu)
    for r in res.steel:
        sign = 1 if r.stress_type == StressType.STRESS_COMPRESSION else -1
        assert sign * r.strain > 0 and sign * r.fs > 0 and sign * r.F > 0 and r.M > 0
        assert (r.fc > 0) == (sign > 0)
        assert r.F == pytest.approx(r.layer.area * (r.fs - r.fc))


def test_layer_dictionaries_agree_with_result():
    sec = rect()
    res = sec.analyse()
    for r in res.steel:
        given = r.layer.report(res.xu, CSB, M20, r.layer.rebar)
        assert given["type"] == ("C" if r.F > 0 else "T")
        # Strain, stress and force are given as positive in tension also
        assert (given["es"], given["fs"], given["fc"]) == (abs(r.strain), abs(r.fs), r.fc)
        assert (given["F"], given["M"]) == (abs(r.F), r.M)
        row = r.layer.asdict(res.xu, CSB, M20)
        assert (row["Strain"], row["f_s"], row["f_c"], row["F"], row["M"]) == (r.strain, r.fs, r.fc, r.F, r.M)


@beams
def test_flexure_does_not_need_spacing_of_stirrups(section):
    res = section(ShearRebarGroup([Stirrups(FE415, 2, 8)])).analyse()
    assert res.Mu > 0
    with pytest.raises(ValueError, match="spacing"):
        res.Vu


def test_result_cannot_be_changed():
    for res in (rect().analyse(), column().analyse(300)):
        with pytest.raises(FrozenInstanceError):
            res.xu = 100


@beams
def test_beam_report_prints_the_result(section):
    sec = section()
    res = sec.analyse(0.003)
    text = res.report()
    assert text == sec.report(res.xu, 0.003)
    assert f"Equilibrium NA = {res.xu:.2f}" in text
    assert f"Mu = {res.Mu / 1e6:.2f} kNm" in text
    assert f"Vu = {res.Vu / 1e3:.2f} kN" in text
    for part in (*res.concrete, *res.steel):
        assert f"{part.F / 1e3:8.2f} {part.M / 1e6:8.2f}\n" in text
    for r in res.steel:
        assert f"{r.strain:12.8f}" in text


def test_report_gives_the_type_of_stirrups():
    lines = rect().analyse().report().splitlines()
    assert sum("Stirrups" in L and "Vertical" in L for L in lines) == 1
    assert sum("Stirrups" in L and "Inclined" in L for L in lines) == 1
    assert "inclined at 45 degrees" in repr(SHEAR.shear_reinforcement[1])


@pytest.mark.parametrize("xu", [100, 300, 450, 700])
def test_column_result(xu):
    sec = column()
    res = sec.analyse(xu)
    assert (res.Pu, res.Mu) == sec.C_M(xu)
    assert res.k == sec.k(xu)
    assert res.Mu == pytest.approx(res.M_na - res.Pu * (xu - 225))
    assert res.e == res.Mu / res.Pu
    text = res.report()
    assert text == sec.report(xu)
    for value, unit in ((res.Pu / 1e3, "kN"), (res.Mu / 1e6, "kNm"), (res.e, "mm")):
        assert f"= {value:10.2f} {unit}" in text


def test_column_without_axial_load():
    res = column().analyse(0)
    assert (res.Pu, res.Mu, res.e) == (0, 0, 0)
    assert "Pu =       0.00 kN" in res.report()  # It failed up to version 0.6.0


def test_eccentricity_of_pure_bending(monkeypatch):
    res = column().analyse(300)
    monkeypatch.setattr(type(res), "Pu", 0.0)
    assert res.e == inf
