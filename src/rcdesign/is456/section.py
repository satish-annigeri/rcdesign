"""Class to represent reinforced concrete cross sections"""

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, ClassVar, List, Optional, Tuple, Union
from dataclasses import dataclass, replace

# from scipy.optimize import brentq  # type: ignore
from rcdesign.brent import brent

from rcdesign.is456 import constants as const, report, shape
from rcdesign.is456.analysis import (
    BeamResult,
    ColumnResult,
    ConcreteResult,
    ShearResult,
    compression_tension,
    concrete_forces,
    shear_capacity,
)
from rcdesign.is456.shape import Strip
from rcdesign.is456.strain import StrainProfile
from rcdesign.is456.stressblock import LSMStressBlock
from rcdesign.is456.concrete import Concrete
from rcdesign.is456.rebar import (
    LayerResult,
    Rebar,
    RebarGroup,
    ShearRebarGroup,
    LateralTie,
    StressType,
    layer_force,
)
from rcdesign.is456.design import LSMBeam, concrete_capacity, reqd_xu
from rcdesign.is456.detailing import Beam
from rcdesign.utils import rootsearch


# DesignForce class


class DesignForceType(Enum):
    """DesignForceType object is an enumeration"""

    BEAM = 1
    COLUMN = 2
    SLAB = 3
    SHEARWALL = 4


class BeamSection(ABC):
    """Base class of the beam sections, which are subjected to bending and shear.

    It has everything that does not depend on the shape of the section. A class derived from it is a frozen dataclass that
    has the attributes below, and gives the shape as :attr:`strips`.

    A section cannot be changed after it is created. ``long_steel`` of the section is a copy of the group given, in which
    the position of each layer in this section is known. The group given does not change.

    Attributes:
        b (float): Breadth that resists shear. It is the breadth of the web for a flanged section
        D (float): Overall depth
        csb (LSMStressBlock): Concrete stress block
        conc (Concrete): Concrete
        long_steel (RebarGroup): Longitudinal reinforcement
        shear_steel (ShearRebarGroup): Shear reinforcement
        clear_cover (float): Clear cover to the reinforcement
    """

    b: float
    D: float
    csb: LSMStressBlock
    conc: Concrete
    long_steel: RebarGroup
    shear_steel: ShearRebarGroup
    clear_cover: float

    design_force_type: ClassVar[DesignForceType] = DesignForceType.BEAM

    @property
    @abstractmethod
    def strips(self) -> Tuple[Strip, ...]:
        """Shape of the concrete, as rectangular strips"""

    @abstractmethod
    def _format(self, result: BeamResult) -> str:
        """The result as text"""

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
        return compression_tension(self._concrete(strain), self._steel(strain))

    def strain_profile(self, xu: float, ecmax: Optional[float] = None) -> StrainProfile:
        """Distribution of strain over the depth of the section"""
        return self.csb.strain_profile(xu, self.D, ecmax)

    def _concrete(self, strain: StrainProfile) -> Tuple[ConcreteResult, ...]:
        """Forces in the strips of concrete"""
        if strain.xu > self.D:
            raise ValueError(f"Neutral axis at a depth of {strain.xu} is outside the beam section of depth {self.D}")
        return concrete_forces(self.strips, strain, self.csb, self.conc)

    def _steel(self, strain: StrainProfile) -> Tuple[LayerResult, ...]:
        """Forces in the layers of longitudinal steel"""
        return tuple(layer_force(L, strain, self.csb, self.conc) for L in self.long_steel.layers)

    def _shear(self, xu: float) -> ShearResult:
        return shear_capacity(self.b, self.eff_d(xu), self.long_steel.Ast(xu), self.conc, self.shear_steel)

    def xu(self, ecmax: Optional[float] = None) -> Union[float, Any]:
        """Depth of the neutral axis at which compression and tension balance

        Args:
            ecmax (float): Strain at the compression edge (default: ``ecu`` of the stress block ``csb``)
        Raises:
            ValueError: If there is no such depth, for example if the section has no tension reinforcement
        """
        dc_max = 10
        x1: Optional[float]
        x2: Optional[float]

        if self.C_T(dc_max, ecmax) > 0:  # The neutral axis is at a smaller depth
            # Not from zero, where the section is unstressed and the forces balance without being the solution
            x1, x2 = 1e-6, dc_max
            if self.C_T(x1, ecmax) > 0:
                x1 = x2 = None
        else:
            x1, x2 = rootsearch(self.C_T, dc_max, self.D, 10, ecmax)
        if x1 is None or x2 is None:
            raise ValueError("Compression and tension do not balance for any depth of the neutral axis within the section")
        return brent(self.C_T, x1, x2, ecmax, maxiter=100)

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
        """Areas of tension and compression reinforcement required to resist a bending moment.

        Compression reinforcement is required only if ``Mu`` is more than the limiting moment of the section, for which the
        concrete in all parts of the section is considered. Both are assumed to be one layer of bars at the clear cover, of
        the same steel as the last layer of ``long_steel``. The areas of the bars in ``long_steel`` have no effect.

        Design is always for a strain of 0.0035 at the compression edge, even if ``ecu`` of the stress block is less. A
        smaller strain is only for analysis.

        The areas are within the limits in IS 456, 26.5.1. If the moment requires less tension reinforcement than the
        minimum, the minimum is returned. The limits are for the breadth of the web if the section is flanged.

        Args:
            bar_dia (float): Diameter of the bars, from which the effective depth is calculated
            Mu (float): Bending moment to be resisted, not negative
        Returns:
            tuple: Area of tension reinforcement, and area of compression reinforcement, which is zero if not required
        Raises:
            ValueError: If the moment is negative, or requires more tension or compression reinforcement than the maximum,
                so that a larger section is necessary
        """
        if Mu < 0:
            raise ValueError(f"Bending moment {Mu} is negative. It must be zero or more")
        rebar = self.long_steel.layers[-1].rebar
        d = self.D - self.clear_cover - bar_dia / 2
        Ast, Asc = self._reqd_steel(rebar, d, self.clear_cover + bar_dia / 2, Mu)
        limits = Beam()
        for name, area, area_max in (
            ("tension", Ast, limits.Ast_max(self.b, self.D)),
            ("compression", Asc, limits.Asc_max(self.b, self.D)),
        ):
            if area > area_max:
                raise ValueError(
                    f"Area of {name} reinforcement required, {area:.0f} mm^2, is more than the maximum of "
                    f"{area_max:.0f} mm^2 in IS 456, 26.5.1. A larger section is necessary"
                )
        return max(Ast, limits.Ast_min(self.b, d, rebar.fy)), Asc

    def _reqd_steel(self, rebar: Rebar, d: float, dc: float, Mu: float) -> Tuple[float, float]:
        """Areas of tension and compression steel required for strength alone, without the limits on the areas"""
        fd = rebar.fd
        xumax = self._xumax(rebar, d)
        Mulim = self._Mulim(rebar, d)
        if Mu < Mulim:
            return self._reqd_Ast(rebar, d, Mu), 0.0
        ast2 = (Mu - Mulim) / (fd * (d - dc))
        ast = self._reqd_Ast(rebar, d, Mulim) + ast2
        csb = self._design_csb
        esc = csb.strain_profile(xumax, self.D).at(xumax - dc)
        fsc = rebar.fs(esc)
        fcc = csb._fc_(esc) * self.conc.fd
        return ast, ast2 * fd / (fsc - fcc)

    @property
    def _design_csb(self) -> LSMStressBlock:
        """Stress block for design, the same as ``csb`` but with the ultimate strain in IS 456"""
        return replace(self.csb, ecu=const.ecu)

    # Design of the concrete and the tension steel that balances it, for any shape
    def _xumax(self, rebar: Rebar, d: float) -> float:
        """Limiting depth of the neutral axis"""
        beam = LSMBeam()
        beam.gamma_ms = rebar.gamma_m
        return beam.xumax_d(rebar.fy) * d

    def _Mulim(self, rebar: Rebar, d: float) -> float:
        """Limiting moment without compression steel"""
        return concrete_capacity(self.strips, self._xumax(rebar, d), d, self.D, self._design_csb, self.conc)[1]

    def _reqd_Ast(self, rebar: Rebar, d: float, Mu: float) -> float:
        """Tension steel required for a moment not more than the limiting moment"""
        xu = reqd_xu(self.strips, Mu, self._xumax(rebar, d), d, self.D, self._design_csb, self.conc)
        return concrete_capacity(self.strips, xu, d, self.D, self._design_csb, self.conc)[0] / rebar.fd


@dataclass(frozen=True, repr=False)
class RectBeamSection(BeamSection):
    """Rectangular beam section subjected to bending and shear.

    Attributes:
        b (float): Breadth
        D (float): Overall depth
        csb (LSMStressBlock): Concrete stress block
        conc (Concrete): Concrete
        long_steel (RebarGroup): Longitudinal reinforcement
        shear_steel (ShearRebarGroup): Shear reinforcement
        clear_cover (float): Clear cover to the reinforcement
    """

    b: float
    D: float
    csb: LSMStressBlock
    conc: Concrete
    long_steel: RebarGroup
    shear_steel: ShearRebarGroup
    clear_cover: float

    @property
    def strips(self) -> Tuple[Strip, ...]:
        """Shape of the concrete, one strip"""
        return shape.rectangular(self.b, self.D)

    def _format(self, result: BeamResult) -> str:
        return report.rect_beam_report(result)

    # Formulas for a rectangular section and the stress block in IS 456
    def _lsm_beam(self, rebar: Rebar) -> LSMBeam:
        beam = LSMBeam()
        beam.gamma_mc = self.conc.gamma_m
        beam.gamma_ms = rebar.gamma_m
        return beam

    def _Mulim(self, rebar: Rebar, d: float) -> float:
        return self._lsm_beam(rebar).Mulim_const(rebar.fy) * self.conc.fck * self.b * d**2

    def _reqd_Ast(self, rebar: Rebar, d: float, Mu: float) -> float:
        return self._lsm_beam(rebar).reqd_Ast(self.conc.fck, rebar.fy, self.b, d, Mu)


@dataclass(frozen=True, repr=False)
class FlangedBeamSection(BeamSection):
    """Flanged beam section subjected to bending and shear, with the flange at the compression edge.

    Attributes:
        bw (float): Breadth of the web. It is also available as ``b``
        D (float): Overall depth, including the flange
        bf (float): Breadth of the flange, including the web
        Df (float): Depth of the flange
        csb (LSMStressBlock): Concrete stress block
        conc (Concrete): Concrete
        long_steel (RebarGroup): Longitudinal reinforcement
        shear_steel (ShearRebarGroup): Shear reinforcement
        clear_cover (float): Clear cover to the reinforcement
    """

    bw: float
    D: float
    bf: float
    Df: float
    csb: LSMStressBlock
    conc: Concrete
    long_steel: RebarGroup
    shear_steel: ShearRebarGroup
    clear_cover: float

    @property
    def b(self) -> float:
        """Breadth of the web, the same as ``bw``"""
        return self.bw

    @property
    def strips(self) -> Tuple[Strip, ...]:
        """Shape of the concrete, the web and the flange outside the web"""
        return shape.flanged(self.bw, self.D, self.bf, self.Df)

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
    def strips(self) -> Tuple[Strip, ...]:
        """Shape of the concrete, one strip"""
        return shape.rectangular(self.b, self.D)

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
        concrete = concrete_forces(self.strips, strain, self.csb, self.conc)
        steel = tuple(layer_force(L, strain, self.csb, self.conc) for L in self.long_steel.layers)
        return ColumnResult(self, strain, concrete, steel)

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
