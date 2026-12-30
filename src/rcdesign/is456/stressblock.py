from collections.abc import Callable
from dataclasses import dataclass
from math import sqrt

import numpy as np

from rcdesign.is456 import constants as const

# from rcdesign.stressblock import StressBlock

# Points and weights for 4-point Gauss-Legendre quadrature over [-1, 1]. Exact for polynomials up to degree 7
_GAUSS = tuple(zip(*(a.tolist() for a in np.polynomial.legendre.leggauss(4))))


@dataclass(frozen=True)
class LSMStressBlock:
    """Stress block for concrete in compression, for the limit state method.

    The default stress-strain curve is the parabola followed by a straight line in IS 456:2000. To use a
    different one, give both ``curve`` and ``breaks``, and ``ecy`` and ``ecu`` if they differ. Nothing else
    needs to change, since the stresses are integrated numerically. A stress block cannot be changed after it is
    created.

    Args:
        label (str): Label to identify the stress block
        ecy (float): Strain at which the stress reaches its design value. It also locates the point of fixed
            strain when the neutral axis is outside the section
        ecu (float): Ultimate strain in flexure
        curve (Callable): Function that returns the stress, as a fraction of the design strength, for a
            strain of zero or more
        breaks (tuple): Strains at which the curve changes from one form to another. The integration is exact
            if the curve is a polynomial of degree 6 or less between breaks, and approximate otherwise
    """

    label: str = "IS 456 LSM"
    ecy: float = const.ecy
    ecu: float = const.ecu
    curve: Callable[[float], float] | None = None
    breaks: tuple[float, ...] | None = None

    def __post_init__(self):
        if (self.curve is None) != (self.breaks is None):
            raise ValueError("Give both curve and breaks, or neither")
        if self.breaks is not None:
            object.__setattr__(self, "breaks", tuple(self.breaks))

    def __repr__(self):
        s = self.label
        return s

    def isvalid_ecmax(self, ecmax: float) -> float:
        if (ecmax < 0) or (ecmax > self.ecu):
            raise ValueError
        else:
            return ecmax

    def isvalid_k(self, k: float) -> float:
        if k < 0:
            raise ValueError
        else:
            return k

    def isvalid_z(self, z: float, k: float):
        k = self.isvalid_k(k)
        if (z < k - 1) or (z > k):
            raise ValueError
        else:
            return z

    def _zcy(self, k: float, ecmax: float) -> float:
        """Distance from the neutral axis, as a fraction of D, at which the strain is ecy"""
        if k <= 1:  # Flexure or axial compression with NA within the section
            return self.ecy / ecmax * k
        else:  # Axial compression with NA outside the section
            return k - (1 - self.ecy / self.ecu)

    def ec(self, z: float, k: float, ecmax: float = const.ecu) -> float:
        """Strain at distance z from the neutral axis, as a multiple of ecy"""
        ecmax = self.isvalid_ecmax(ecmax)
        k = self.isvalid_k(k)
        if k == 0:  # Unstressed condition
            return 0.0
        return z / self._zcy(k, ecmax)

    def _stress(self, ec: float) -> float:
        """Stress for strain ec >= 0, as a fraction of the design strength"""
        if self.curve is not None:
            return self.curve(ec)
        ec_ecy = ec / self.ecy
        if ec_ecy < 1:
            return 2 * ec_ecy - ec_ecy**2
        else:
            return 1.0

    def _fc_(self, ec: float) -> float:
        if (ec < 0) or (ec > self.ecu):
            return 0.0
        return self._stress(ec)

    def fc(self, z: float, k: float, ecmax: float = const.ecu) -> float:
        """Stress at distance z from the neutral axis, as a fraction of the design strength"""
        ec = self.ec(z, k, ecmax)
        if ec <= 0:
            return 0.0
        return self._stress(ec * self.ecy)

    def _integrate(self, z1: float, z2: float, k: float, ecmax: float) -> tuple[float, float]:
        """Integrals of fc and of fc * z from z1 to z2, using Gauss-Legendre quadrature"""
        ecmax = self.isvalid_ecmax(ecmax)
        k = self.isvalid_k(k)
        if k == 0:
            return 0.0, 0.0

        z1 = self.isvalid_z(z1, k)
        z2 = self.isvalid_z(z2, k)
        if z1 > z2:
            z1, z2 = z2, z1
        # Quadrature is exact only over a smooth curve, so split the range where the curve changes form
        zcy = self._zcy(k, ecmax)
        breaks = (self.ecy,) if self.breaks is None else self.breaks
        zb = sorted(ec / self.ecy * zcy for ec in (0.0, *breaks))
        cuts = [z1, *(z for z in zb if z1 < z < z2), z2]
        C = M = 0.0
        for a, b in zip(cuts, cuts[1:]):
            h, mid = (b - a) / 2, (a + b) / 2
            for x, w in _GAUSS:
                z = mid + h * x
                f = w * h * self.fc(z, k, ecmax)
                C += f
                M += f * z
        return C, M

    def C(self, z1: float, z2: float, k: float, ecmax: float = const.ecu) -> float:
        """Compression force between z1 and z2 from the neutral axis, as a fraction of fd * b * D"""
        return self._integrate(z1, z2, k, ecmax)[0]

    def M(self, z1: float, z2: float, k: float, ecmax: float = const.ecu) -> float:
        """Moment about the neutral axis of the compression force C, as a fraction of fd * b * D**2"""
        return self._integrate(z1, z2, k, ecmax)[1]


@dataclass
class WSMStressBlock:
    _fcbc: float
    _fst: float

    @property
    def fcbc(self) -> float:
        return self._fcbc

    @fcbc.setter
    def fcbc(self, _fcbc: float) -> None:
        self._fcbc = _fcbc

    @property
    def fst(self) -> float:
        return self._fst

    @fst.setter
    def fst(self, _fst: float) -> None:
        self._fst = _fst

    @property
    def m(self) -> float:
        return 280.0 / (3 * self.fcbc)

    def kb(self, d: float = 1.0) -> float:
        m = self.m
        return (m * self.fcbc) / (m * self.fcbc + self.fst) * d

    def jb(self, d: float = 1.0) -> float:
        return d * (1 - self.kb(d) / 3.0)

    def Qb(self, b: float = 1.0, d: float = 1.0) -> float:
        xb = self.kb(d)
        # print(b, xb, fcbc, d)
        return b * xb * self.fcbc / 2.0 * (d - xb / 3.0)

    def xb(self, d):
        m = self.m
        return m * self.fcbc * d / (self.fst + m * self.fcbc)

    def x(self, b: float, d: float, Ast: float) -> float:
        m = self.m
        ca = b / 2.0
        cb = m * Ast
        cc = -m * Ast * d
        return (-cb + sqrt(cb**2 - 4 * ca * cc)) / (2 * ca)

    def reqd_Asc_Ast(self, b, d, dd: float, M):
        Mb = self.Qb(b, d)
        if M <= Mb:
            x = (1.5 - sqrt(1.5**2 - (6 * M / (self.fcbc * b * d**2)))) * d
            Ast = b * x * self.fcbc / (2 * self.fst)
            Asc = 0.0
            # print('Singly', x, Ast, Asc, M/1e6, Mb/1e6)
        else:
            xb = self.kb(d)
            Ast1 = b * xb * self.fcbc / (2 * self.fst)
            M2 = M - Mb
            Ast2 = M2 / (self.fst * (d - dd))
            Ast = Ast1 + Ast2
            m = self.m
            Asc = (m * Ast2 * (d - xb)) / ((1.5 * m - 1) * (xb - dd))
            # print('Doubly', xb, Asc, Ast, M/1e6, Mb/1e6)
        return Asc, Ast
