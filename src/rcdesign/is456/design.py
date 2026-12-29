from math import sqrt
from typing import List
from dataclasses import dataclass

from rcdesign.is456 import constants as const

# Stress block with the extreme strain at ecu, as fractions of xu
_AREA = float(const._A)  # Area, 17 / 21
_CENTROID = float(const.k2)  # Depth of the centroid from the compression edge, 99 / 238
_CENTROID_INV = float(1 / const.k2)  # 238 / 99


@dataclass
class LSMBeam:
    ecy = const.ecy
    ecu = const.ecu
    gamma_mc = float(const.gamma_c)
    gamma_ms = float(const.gamma_s)
    Es = const.Es

    def xumax_d(self, fy: float) -> float:
        return self.ecu / (fy / self.gamma_ms / self.Es + const.es_inel + self.ecu)

    def Mulim_const(self, fy: float) -> float:
        xumax_d = self.xumax_d(fy)
        k = _AREA * (const.fck_factor / self.gamma_mc) * xumax_d * (1 - _CENTROID * xumax_d)
        return k

    def reqd_d(self, fck: float, fy: float, b: float, Mu: float) -> float:
        Mulim_fckbd2 = self.Mulim_const(fy)
        return sqrt(Mu / (Mulim_fckbd2 * fck * b))

    def reqd_xu_d(self, fck: float, b: float, d: float, Mu: float) -> float:
        aa = 1.0
        bb = -_CENTROID_INV
        cc = float(1 / const._A) * (float(const.gamma_c) / const.fck_factor) * _CENTROID_INV * (Mu / (fck * b * d ** 2))
        xu_d = (-bb - sqrt(bb ** 2 - 4 * aa * cc)) / (2 * aa)
        return xu_d

    def reqd_Ast(self, fck: float, fy: float, b: float, d: float, Mu: float) -> float:
        xu = self.reqd_xu_d(fck, b, d, Mu) * d
        return Mu / ((fy / self.gamma_ms) * (d - (_CENTROID * xu)))

    @staticmethod
    def hor_spacing(b: float, cl_cov: float, bars: List[int]) -> float:
        n = len(bars)
        return (b - (2 * cl_cov) - sum(bars)) / (n - 1)
