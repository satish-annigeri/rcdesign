from collections.abc import Callable
from dataclasses import dataclass
from math import sqrt

import numpy as np

from rcdesign.is456 import constants as const
from rcdesign.is456.strain import StrainProfile, fixed_point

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
            strain when the neutral axis is outside the section, see :func:`rcdesign.is456.strain.fixed_point`
        ecu (float): Ultimate strain in flexure. Sections with this stress block use it as the strain at the
            compression edge, unless they are given another strain. It can be less than 0.0035, the value in
            IS 456, but not more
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
        if not 0 < self.ecu <= const.ecu:
            raise ValueError(f"ecu = {self.ecu} must be more than 0 and not more than {const.ecu}, as per IS 456:2000")
        if (self.curve is None) != (self.breaks is None):
            raise ValueError("Give both curve and breaks, or neither")
        if self.breaks is not None:
            object.__setattr__(self, "breaks", tuple(self.breaks))

    def __repr__(self):
        s = self.label
        return s

    def isvalid_ecmax(self, ecmax: float) -> float:
        if (ecmax < 0) or (ecmax > self.ecu):
            raise ValueError(f"ecmax = {ecmax} must be from 0 to the ultimate strain of the stress block, {self.ecu}")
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

    def strain_profile(self, xu: float, D: float, ecmax: float | None = None) -> StrainProfile:
        """Distribution of strain over the depth of a section

        Args:
            xu (float): Depth of the neutral axis
            D (float): Depth of the section, in the same unit as ``xu``
            ecmax (float): Strain at the compression edge when the neutral axis is within the section (default: ``ecu``
                of the stress block). It has no effect when the neutral axis is outside the section
        """
        ecmax = self.isvalid_ecmax(self.ecu if ecmax is None else ecmax)
        xu = self.isvalid_k(xu)
        return StrainProfile(xu, D, *fixed_point(xu, D, ecmax, self.ecy, self.ecu))

    def ec(self, z: float, k: float, ecmax: float | None = None) -> float:
        """Strain at distance z from the neutral axis, as a multiple of ecy"""
        return self.strain_profile(k, 1.0, ecmax).at(z) / self.ecy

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

    def stress_at(self, x: float, strain: StrainProfile) -> float:
        """Stress at distance x from the neutral axis, as a fraction of the design strength. It is zero in tension"""
        ec = strain.at(x)
        return self._stress(ec) if ec > 0 else 0.0

    def force_moment(self, x1: float, x2: float, strain: StrainProfile) -> tuple[float, float]:
        """Integrals of the stress and of its moment about the neutral axis, between distances x1 and x2 from the
        neutral axis. Multiply them by ``fd * b`` to get the force and the moment"""
        for x in (x1, x2):
            if not strain.xu - strain.D <= x <= strain.xu:
                raise ValueError(f"Distance {x} from the neutral axis is outside the section")
        if strain.unstressed:
            return 0.0, 0.0
        if x1 > x2:
            x1, x2 = x2, x1
        # Quadrature is exact only over a smooth curve, so split the range where the curve changes form
        breaks = (self.ecy,) if self.breaks is None else self.breaks
        xb = sorted(strain.x_at(ec) for ec in (0.0, *breaks))
        cuts = [x1, *(x for x in xb if x1 < x < x2), x2]
        C = M = 0.0
        for a, b in zip(cuts, cuts[1:]):
            h, mid = (b - a) / 2, (a + b) / 2
            for g, w in _GAUSS:
                x = mid + h * g
                f = w * h * self.stress_at(x, strain)
                C += f
                M += f * x
        return C, M

    # The methods below give locations as fractions of the depth D of the section
    def fc(self, z: float, k: float, ecmax: float | None = None) -> float:
        """Stress at distance z from the neutral axis, as a fraction of the design strength"""
        return self.stress_at(z, self.strain_profile(k, 1.0, ecmax))

    def C(self, z1: float, z2: float, k: float, ecmax: float | None = None) -> float:
        """Compression force between z1 and z2 from the neutral axis, as a fraction of fd * b * D"""
        return self._force_moment_k(z1, z2, k, ecmax)[0]

    def M(self, z1: float, z2: float, k: float, ecmax: float | None = None) -> float:
        """Moment about the neutral axis of the compression force C, as a fraction of fd * b * D**2"""
        return self._force_moment_k(z1, z2, k, ecmax)[1]

    def _force_moment_k(self, z1: float, z2: float, k: float, ecmax: float | None) -> tuple[float, float]:
        if k == 0:  # Unstressed, wherever z1 and z2 are
            return 0.0, 0.0
        return self.force_moment(z1, z2, self.strain_profile(k, 1.0, ecmax))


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
