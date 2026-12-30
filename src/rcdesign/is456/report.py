"""Text reports of the results of analysis.

The functions here only arrange what :class:`~rcdesign.is456.analysis.BeamResult` and
:class:`~rcdesign.is456.analysis.ColumnResult` hold. They must not calculate any strain, stress, force or capacity.
"""

from typing import Sequence

from rcdesign.is456.analysis import BeamResult, ColumnResult, ShearResult, total
from rcdesign.is456.rebar import LayerResult, ShearRebarType, StressLabel, StressType
from rcdesign.utils import header, underline


def _force_moment(F: float, M: float) -> str:
    """A force in kN and a moment in kNm"""
    return f"{F / 1e3:8.2f} {M / 1e6:8.2f}"


def _by_depth(steel: Sequence[LayerResult]) -> list[LayerResult]:
    return sorted(steel, key=lambda r: r.layer.xc)


def rect_beam_report(res: BeamResult) -> str:
    """Report of a rectangular beam section"""
    sec = res.section
    s = f"{header(f'RECTANGULAR BEAM SECTION: {sec.b} x {sec.D}', '~')}\n"
    s += f"{header('FLEXURE', '=')}\nEquilibrium NA = {res.xu:.2f} (k = {res.k:.2f}) (ec_max = {res.ecmax:.6f})\n\n"
    hdr = f"{'fck':>6} {' ':>8} {' ':>12} {'ec_max':>12} {'Type':>4} {' ':>8} {'f_c':>6} {'F (kN)':>8} {'M (kNm)':>8}"
    s += f"{header(hdr)}\n"
    for c in res.concrete:
        s += f"{sec.conc.fck:6.2f} {' ':>8} {' ':>12} {c.ec_max:12.8f} {'C':>4} {' ':>8} {c.fc_max:6.2f} "
        s += f"{_force_moment(c.F, c.M)}\n"
    s += f"{underline(hdr)}\n\n"
    return s + _beam_steel(res, "F (kN)") + _shear(res.shear) + _beam_capacity(res)


def flanged_beam_report(res: BeamResult) -> str:
    """Report of a flanged beam section. The breadth in the row of the flange is that outside the web, since the force in
    that row is for the same breadth"""
    sec = res.section
    web, flange = res.concrete
    title = f"FLANGED BEAM SECTION - Web: {sec.bw} x {sec.D}, Flange: {sec.bf} x {sec.Df}"
    if not sec._flange_in_compression:
        title += " at the tension edge"
    s = f"{header(title, '~')}\n"
    s += f"{header('FLEXURE', '=')}\nEquilibrium NA = {res.xu:.2f} (ec_max = {res.ecmax:.6f})\n\n"
    hdr = f"{'fck':>6} {'Breadth':>10} {'Depth':>10} {'ec_min':>12}  {'ec_max':>12} {'Type':>6} {'C (kN)':>8} {'M (kNm)':>8}"
    s += f"{header(hdr)}\n"
    s += f"{sec.conc.fck:6.0f} {sec.bw:10.2f} {sec.D:10.2f} {web.ec_min:12.8f}  {web.ec_max:12.8f} {'C':>6} "
    s += f"{_force_moment(web.F, web.M)}\n"
    s += f"{sec.conc.fck:6.0f} {flange.b:10.2f} {sec.Df:10.2f} {' ':>12}  {flange.ec_max:12.8f} {'C':>6} "
    s += f"{_force_moment(flange.F, flange.M)}\n"
    s += f"{underline(hdr)}\n{' ':>62} {_force_moment(*total(res.concrete))}\n\n"
    return s + _beam_steel(res, "C (kN)") + _shear(res.shear) + _beam_capacity(res)


def _beam_steel(res: BeamResult, force_label: str) -> str:
    """Table of the layers of bars, and the sum of the forces and moments in steel and concrete"""
    hdr = f"{'fy':>6} {'Bars':>12} {'xc':>8} {'Strain':>12} {'Type':>4} {'f_s':>8} {'f_c':>6} {force_label:>8} {'M (kNm)':>8}"
    s = f"{header(hdr)}\n"
    for r in _by_depth(res.steel):
        L = r.layer
        fc = f"{r.fc:6.2f}" if r.stress_type == StressType.STRESS_COMPRESSION else " " * 6
        s += f"{L.rebar.fy:6.0f} {L.bar_list():>12} {L.xc:8.2f} {r.strain:12.8f} {StressLabel[r.stress_type][0]:>4} "
        s += f"{r.fs:8.2f} {fc} {_force_moment(r.F, r.M)}\n"
    s += f"{underline(hdr)}\n"
    if len(res.steel) > 1:
        subtotal = _force_moment(*total(res.steel))
        s += f"{' ':>62} {subtotal}\n{' ':>62} {underline(subtotal, '=')}\n"
    F = 0.0 if abs(res.F) <= 1e-10 else res.F
    s += f"{' ':>62} {_force_moment(F, res.Mu)}\n"
    return s


def _shear(shear: ShearResult) -> str:
    s = f"{header('SHEAR', '=')}\n"
    hdr1 = f"{'Type':>14} {' ':>14} {'tau_c':>6} {'Area (mm^2)':>16} {' ':>8} {' ':>8} {'V_uc (kN)':>8}"
    s += f"{header(hdr1)}\n"
    s += f"{'Concrete':>14} {' ':>14} {shear.tauc:6.2f} {shear.area:16.2f} {' ':>8} {' ':>8} {shear.Vuc / 1e3:8.2f}\n"
    s += f"{underline(hdr1)}\n"
    hdr2 = f"{'Type':>14} {'Variant':>14} {'f_y':>6} {'Bars':>16} {'s_v':>8} {'A_sv':>8} {'V_us (kN)':>8}"
    s += f"{header(hdr2)}\n"
    for bar in shear.bars:
        if bar["sh_type"] in (
            ShearRebarType.SHEAR_REBAR_VERTICAL_STIRRUP,
            ShearRebarType.SHEAR_REBAR_INCLINED_STIRRUP,
        ):
            bar_info = f"{bar['legs']}-{bar['bar_dia']}#"
        else:
            bar_info = f"{bar['bars']}"
        s += f"{bar['label']:>14} {bar['type']:>14} {bar['fy']:6} "
        s += f"{bar_info:>16} {bar['sv']:8.1f} {bar['Asv']:8.2f} {bar['Vus'] / 1e3:8.2f}\n"
    vu = f"{shear.Vu / 1e3:8.2f}"
    s += f"{' ':>71} {underline(vu, '=')}\n{' ':>71} {vu}\n"
    return s


def _beam_capacity(res: BeamResult) -> str:
    return f"{header('CAPACITY', '=')}\n{'Mu = ':>5}{res.Mu / 1e6:.2f} kNm\n{'Vu = ':>5}{res.Vu / 1e3:.2f} kN\n"


def rect_column_report(res: ColumnResult) -> str:
    """Report of a rectangular column section"""
    sec = res.section
    s = f"{header(f'RECTANGULAR COLUMN {sec.b} x {sec.D} xu = {res.xu:.2f} (k = {res.k:.2f})', '~')}\n"
    s += f"Concrete: {sec.conc} Clear Cover: {sec.clear_cover}\n"
    # Concrete
    hdr1 = f"{'fck':>6} {' ':>8} {'ecmin':>12} {'ecmax':>12} {'Type':>4} {'fsc1':>8} {'fsc2':>6} {'Cc':>8} {'Mc':>8}"
    s += f"\n{header(hdr1)}\n"
    for c in res.concrete:
        s += f"{sec.conc.fck:6.2f} {' ':>8} {c.ec_min:12.8f} {c.ec_max:12.8f} {'C':>4} {c.fc_min:8.2f} {c.fc_max:6.2f} "
        s += f"{_force_moment(c.F, c.M)}\n"
    s += f"{underline(hdr1)}\n"
    # Longitudinal steel
    hdr2 = f"{'fy':>6} {'Bars':>12} {'xc':>8} {'Strain':>12} {'Type':>4} {'fsc':>8} {'fcc':>6} {'C (kN)':>8} {'M (kNm)':>8}"
    s += f"\n{header(hdr2)}\n"
    for r in _by_depth(res.steel):
        L = r.layer
        s += f"{L.rebar.fy:6.0f} {L.bar_list():>12} {L.xc:8.2f} {r.strain:12.8f} {StressLabel[r.stress_type][0]:>4} "
        s += f"{r.fs:8.2f} {r.fc:6.2f} {_force_moment(r.F, r.M)}\n"
    s += f"{underline(hdr2)}\n{' ':>62} {_force_moment(*total(res.steel))}\n"
    sums = _force_moment(res.Pu, res.M_na)
    s += f"{' ':>62} {underline(sums, '=')}\n{' ':>62} {sums}\n"
    s += f"{header('CAPACITY', '=')}\n"
    s += f"Pu = {res.Pu / 1e3:10.2f} kN\nMu = {res.Mu / 1e6:10.2f} kNm (about centroidal axis)\n e = {res.e:10.2f} mm\n"
    return s
