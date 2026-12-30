"""Class to represent reinforced concrete cross sections"""

from enum import Enum
from typing import Any, ClassVar, List, Optional, Tuple, Union
from dataclasses import dataclass, field

# from abc import ABC, abstractmethod
# from scipy.optimize import brentq  # type: ignore
from rcdesign.brent import brent

from rcdesign.is456 import report
from rcdesign.is456.analysis import (
    BeamResult,
    ColumnResult,
    ConcreteResult,
    ShearResult,
    concrete_force,
    shear_capacity,
    total,
)
from rcdesign.is456.strain import StrainProfile
from rcdesign.is456.stressblock import LSMStressBlock
from rcdesign.is456.concrete import Concrete
from rcdesign.is456.rebar import (
    LayerResult,
    RebarGroup,
    ShearRebarGroup,
    LateralTie,
    StressType,
    layer_force,
)
from rcdesign.is456.design import LSMBeam
from rcdesign.utils import rootsearch


# DesignForce class


class DesignForceType(Enum):
    """DesignForceType object is an enumeration"""

    BEAM = 1
    COLUMN = 2
    SLAB = 3
    SHEARWALL = 4


@dataclass(frozen=True)
class RectBeamSection:
    """RectBeamSection object represnts a rectangular beam section subjected to bending and shear.

    A section cannot be changed after it is created. ``long_steel`` of the section is a copy of the group given, in which
    the position of each layer in this section is known. The group given does not change.

    Returns
    -------
    RectBeamSection
        _description_
    """

    b: float
    D: float
    csb: LSMStressBlock
    conc: Concrete
    long_steel: RebarGroup
    shear_steel: ShearRebarGroup
    clear_cover: float

    design_force_type: ClassVar[DesignForceType] = DesignForceType.BEAM

    def __post_init__(self):
        object.__setattr__(self, "long_steel", self.long_steel.calc_xc(self.D))

    def calc_xc(self) -> None:
        """Does nothing, since the positions of the layers are known once the section is created. It is kept so that code
        that calls it continues to work."""
        return None

    def get_stress_type(self, xu: float) -> List[StressType]:
        """Stress type of each layer of longitudinal steel, in the same order as ``long_steel.layers``"""
        return self.long_steel.get_stress_type(xu)

    def C(self, xu: float, ecmax: Optional[float] = None) -> Tuple[float, float]:
        Fc, Mc, _, _ = self.F_M(xu, ecmax)
        return Fc, Mc

    def T(self, xu: float, ecmax: Optional[float] = None) -> Tuple[float, float]:
        _, _, Ft, Mt = self.F_M(xu, ecmax)
        return Ft, Mt

    def C_T(self, xu: float, ecmax: Optional[float] = None) -> float:
        C, _, T, _ = self.F_M(xu, ecmax)
        return C - T

    def F_M(self, xu: float, ecmax: Optional[float] = None) -> Tuple[float, float, float, float]:
        """Compression force and its moment, and tension force and its moment, all positive. Moments are about the
        neutral axis"""
        strain = self.strain_profile(xu, ecmax)
        steel = self._steel(strain)
        Fc, Mc = total(self._concrete(strain))
        Fsc, Msc = total([r for r in steel if r.x > 0])
        Fst, Mst = total([r for r in steel if r.x < 0])
        return Fc + Fsc, Mc + Msc, -Fst, Mst

    def strain_profile(self, xu: float, ecmax: Optional[float] = None) -> StrainProfile:
        """Distribution of strain over the depth of the section"""
        return self.csb.strain_profile(xu, self.D, ecmax)

    def _concrete(self, strain: StrainProfile) -> Tuple[ConcreteResult, ...]:
        """Forces in the parts of the concrete"""
        return (concrete_force("Concrete", self.b, 0, strain.xu, strain, self.csb, self.conc),)

    def _steel(self, strain: StrainProfile) -> Tuple[LayerResult, ...]:
        """Forces in the layers of longitudinal steel"""
        return tuple(layer_force(L, strain, self.csb, self.conc) for L in self.long_steel.layers)

    def _shear(self, xu: float) -> ShearResult:
        return shear_capacity(self.b, self.eff_d(xu), self.long_steel.Ast(xu), self.conc, self.shear_steel)

    def _format(self, result: BeamResult) -> str:
        return report.rect_beam_report(result)

    def xu(self, ecmax: Optional[float] = None) -> Union[float, Any]:
        dc_max = 10

        x1, x2 = rootsearch(self.C_T, dc_max, self.D, 10, ecmax)
        x = brent(self.C_T, x1, x2, ecmax)
        # x = brentq(self.C_T, x1, x2, args=(ecmax,))
        return x

    def Mu(self, xu: float, ecmax: Optional[float] = None) -> float:
        # Assuming area of tension steel to be such as to produce a tension force equal to C
        return self.analyse(ecmax, xu).Mu

    def tauc(self, xu: float) -> float:
        return self.conc.tauc(self.pt(xu))

    def __repr__(self) -> str:
        return self.analyse().report()

    def has_compr_steel(self, xu: float) -> bool:
        for L in self.long_steel.layers:
            if L.xc < xu:
                return True
        return False

    def report(self, xu: float, ecmax: Optional[float] = None) -> str:
        """Report of the analysis for the given depth of the neutral axis. It is the same as
        ``analyse(ecmax, xu).report()``"""
        return self.analyse(ecmax, xu).report()

    def eff_d(self, xu: float) -> float:
        _, ct = self.long_steel.centroid(xu)
        return ct

    def pt(self, xu: float) -> float:
        """Tension reinforcement as a percentage of the effective area"""
        return self.long_steel.Ast(xu) / (self.b * self.eff_d(xu)) * 100

    def Vu(self, xu: float) -> Tuple[float, List[float]]:
        """Shear resisted by the concrete, and by each item of shear reinforcement"""
        shear = self._shear(xu)
        return shear.Vuc, shear.Vus

    def analyse(self, ecmax: Optional[float] = None, xu: Optional[float] = None) -> BeamResult:
        """Analyse the section.

        The result can be unpacked, as in ``xu, Mu = sec.analyse()``. It also has the strain, stress, force and moment
        in the concrete and in each layer of bars, and the shear capacity.

        Args:
            ecmax (float): Strain at the compression edge (default: ``ecu`` of the stress block ``csb``)
            xu (float): Depth of the neutral axis. If it is not given, it is found from equilibrium
        Returns:
            BeamResult: Result of the analysis
        """
        if xu is None:
            xu = self.xu(ecmax)
        strain = self.strain_profile(xu, ecmax)
        return BeamResult(self, strain, self._concrete(strain), self._steel(strain))

    def design_singly(self, bar_dia: float, Mu: float) -> Tuple[float, float]:
        beam = LSMBeam()
        fck = self.conc.fck
        bottom_layer = self.long_steel.layers[-1]
        beam.gamma_mc = self.conc.gamma_m
        beam.gamma_ms = bottom_layer.rebar.gamma_m
        fy = bottom_layer.rebar.fy
        fd = bottom_layer.rebar.fd
        d = self.D - self.clear_cover - bar_dia / 2
        dc = self.clear_cover + bar_dia / 2
        Mulim = beam.Mulim_const(fy) * fck * self.b * d**2
        if Mu < Mulim:
            ast = beam.reqd_Ast(fck, fy, self.b, d, Mu)
            asc = 0.0
        else:
            ast1 = beam.reqd_Ast(fck, fy, self.b, d, Mulim)
            Mu2 = Mu - Mulim
            ast2 = Mu2 / (fd * (d - dc))
            ast = ast1 + ast2
            xu = beam.xumax_d(fy) * d
            esc = self.strain_profile(xu).at(xu - dc)
            fsc = bottom_layer.rebar.fs(esc)
            fcc = self.csb._fc_(esc) * self.conc.fd
            asc = ast2 * fd / (fsc - fcc)
            print("---", xu, d, esc, fsc, fcc, ast1, ast2, ast, asc)
        return ast, asc


"""Class to repersent flanged section"""


@dataclass(frozen=True, init=False, repr=False)
class FlangedBeamSection(RectBeamSection):
    b: float = field(init=False)  # Same as bw
    bw: float
    bf: float
    Df: float

    def __init__(
        self,
        bw: float,
        D: float,
        bf: float,
        Df: float,
        csb: LSMStressBlock,
        conc: Concrete,
        long_steel: RebarGroup,
        shear_steel: ShearRebarGroup,
        clear_cover: float,
    ):
        super().__init__(bw, D, csb, conc, long_steel, shear_steel, clear_cover)
        object.__setattr__(self, "bw", bw)
        object.__setattr__(self, "bf", bf)
        object.__setattr__(self, "Df", Df)

    def _concrete(self, strain: StrainProfile) -> Tuple[ConcreteResult, ...]:
        """Forces in the web, over the full depth of the neutral axis, and in the flange outside the web"""
        xu = strain.xu
        return (
            concrete_force("Web", self.bw, 0, xu, strain, self.csb, self.conc),
            concrete_force("Flange", self.bf - self.bw, xu - min(xu, self.Df), xu, strain, self.csb, self.conc),
        )

    def _format(self, result: BeamResult) -> str:
        return report.flanged_beam_report(result)

    def Cw(self, xu: float, ecmax: Optional[float] = None) -> Tuple[float, float]:
        """Compression force and moment due to concrete of web"""
        web, _ = self._concrete(self.strain_profile(xu, ecmax))
        return web.F, web.M

    def Cf(self, xu: float, ecmax: Optional[float] = None) -> Tuple[float, float]:
        """Compression force and moment due to concrete of the flange outside the web"""
        _, flange = self._concrete(self.strain_profile(xu, ecmax))
        return flange.F, flange.M

    def C_M(self, xu: float, ecmax: Optional[float] = None) -> Tuple[float, float]:
        """Compression force and moment due to concrete and compression reinforcement bars, the same as ``C()``"""
        return self.C(xu, ecmax)


@dataclass(frozen=True)
class RectColumnSection:
    """Rectangular column section subjected to axial compression and bending about one axis.

    A section cannot be changed after it is created. ``long_steel`` of the section is a copy of the group given, in which
    the position of each layer in this section is known. The group given does not change.
    """

    b: float
    D: float
    csb: LSMStressBlock
    conc: Concrete
    long_steel: RebarGroup
    lat_ties: LateralTie
    clear_cover: float

    design_force_type: ClassVar[DesignForceType] = DesignForceType.COLUMN

    def __post_init__(self):
        object.__setattr__(self, "long_steel", self.long_steel.calc_xc(self.D))

    @property
    def Asc(self) -> float:
        return self.long_steel.area

    def k(self, xu: float) -> float:
        return xu / self.D

    def strain_profile(self, xu: float) -> StrainProfile:
        """Distribution of strain over the depth of the section at the limit state of collapse, for the ultimate strain
        ``ecu`` of the stress block ``csb``"""
        return self.csb.strain_profile(xu, self.D)

    def analyse(self, xu: float) -> ColumnResult:
        """Analyse the section for the given depth of the neutral axis.

        The result has the capacities ``Pu`` and ``Mu``, and the strain, stress, force and moment in the concrete and in
        each layer of bars.

        Args:
            xu (float): Depth of the neutral axis, which can be more than the depth of the section
        Returns:
            ColumnResult: Result of the analysis
        """
        strain = self.strain_profile(xu)
        concrete = concrete_force("Concrete", self.b, max(0.0, xu - self.D), xu, strain, self.csb, self.conc)
        steel = tuple(layer_force(L, strain, self.csb, self.conc) for L in self.long_steel.layers)
        return ColumnResult(self, strain, (concrete,), steel)

    def _format(self, result: ColumnResult) -> str:
        return report.rect_column_report(result)

    def C_M(self, xu: float) -> Tuple[float, float]:
        """Axial load capacity, and moment capacity about the centroidal axis"""
        result = self.analyse(xu)
        return result.Pu, result.Mu

    def __repr__(self) -> str:
        s = f"RECTANGULAR COLUMN {self.b} x {self.D}\n"
        s += f"Concrete: {self.conc} Clear Cover: {self.clear_cover}\n"
        s += f"{'fy':>6} {'Bars':>8} {'xc':>8}\n"
        for L in self.long_steel.layers:
            s += f"{L.rebar.fy:6.0f} {L.bar_list():>8} {L.xc:8.2f}\n"
        return s

    def report(self, xu: float) -> str:
        """Report of the analysis for the given depth of the neutral axis. It is the same as ``analyse(xu).report()``"""
        return self.analyse(xu).report()
