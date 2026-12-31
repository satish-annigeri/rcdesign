"""Class to represent reinforced concrete cross sections"""

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, ClassVar, List, Optional, Sequence, Tuple, Union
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
from rcdesign.is456.shape import Edge, FlangePosition, Strip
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
from rcdesign.is456.design import (
    BeamDesign,
    LSMBeam,
    arrange_bars,
    bars_centroid,
    concrete_capacity,
    rebar_layers,
    reqd_bars,
    reqd_xu,
)
from rcdesign.is456.detailing import Beam
from rcdesign.utils import bar_area, rootsearch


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

    Analysis is for a sagging moment, with compression at the top and tension at the bottom. The distance of a layer of bars
    is therefore from the top if it is positive, and from the bottom if it is negative. For a hogging moment, analyse the
    section returned by :meth:`inverted`. ``design_singly()`` accepts moments of both signs.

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

    @property
    def _flange_in_compression(self) -> bool:
        """Whether the section has a flange at the compression edge, for a sagging moment"""
        return False

    def _inverted_shape(self) -> "BeamSection":
        """The section with only its concrete turned upside down"""
        return self

    def inverted(self) -> "BeamSection":
        """The same section turned upside down, with the bars. Its analysis is that of this section for a hogging moment,
        as in ``sec.inverted().analyse()``, in which depths are from the bottom of this section.

        Raises:
            ValueError: If the distance of a layer of bars from the edge is zero, since the edge is then not known
        """
        return replace(self._inverted_shape(), long_steel=self.long_steel.inverted())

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

    def design_singly(self, bar_dia: float, Mu: float) -> BeamDesign:
        """Areas of tension and compression reinforcement required to resist a bending moment, and bars that provide them.

        The sign of the moment decides which edge is in tension: the bottom for a sagging moment, which is positive, and the
        top for a hogging moment, which is negative. If the section has a flange, its position then decides whether it is
        designed as a flanged section, with the flange in compression, or as a rectangular section of the breadth of the
        web, with the flange in tension. A flange at the tension edge has an effect only if it is so deep that the neutral
        axis is within it.

        The result can be unpacked, as in ``Ast, Asc = sec.design_singly(bar_dia, Mu)``. It also has the edge in tension, the
        effective depth and the bars in each layer.

        Compression reinforcement is required only if ``Mu`` is more than the limiting moment of the section, for which the
        concrete in all parts of the section is considered. The bars are of the same steel as the last layer of
        ``long_steel``. The areas of the bars in ``long_steel`` have no effect.

        All the bars are of one diameter. They are within the breadth of the web if the section is flanged, at the clear
        cover, and at the minimum spacings in IS 456, 26.3.2 for aggregate of 20 mm. If they do not fit in one layer, others
        are added, and the areas are those required for the effective depth to the centroid of all the tension bars. There
        are at least two bars in tension, and in compression if there are any.

        The section with these bars is analysed, with the strain in each layer at its own depth. Compression bars are added
        if the neutral axis is deeper than its limiting depth, which can occur because the number of tension bars is a whole
        number. Tension bars are added if the section does not resist the moment. The bars can therefore be more than ``Ast``
        and ``Asc`` require, and there can be compression bars even if ``Asc`` is zero.

        Design is always for a strain of 0.0035 at the compression edge, even if ``ecu`` of the stress block is less. A
        smaller strain is only for analysis.

        The areas required and the areas of the bars are within the limits in IS 456, 26.5.1. If the moment requires less
        tension reinforcement than the minimum, the minimum is returned. The limits are for the breadth of the web if the
        section is flanged.

        Args:
            bar_dia (float): Diameter of the bars
            Mu (float): Bending moment to be resisted, positive if sagging and negative if hogging
        Returns:
            BeamDesign: Areas of tension and compression reinforcement, the edge in tension, whether the flange is in
                compression, the effective depth, and the layers of bars
        Raises:
            ValueError: If the moment requires more tension or compression reinforcement than the maximum, or the bars do
                not fit, so that a larger section is necessary
        """
        hogging = Mu < 0
        sec = self._inverted_shape() if hogging else self  # The compression edge of sec is at the top
        des = sec._design_sagging(self.long_steel.layers[-1].rebar, bar_dia, abs(Mu))
        if not hogging:
            return des
        return replace(
            des,
            tension_edge=Edge.TOP,
            tension_layers=tuple(L.inverted() for L in des.tension_layers),
            compression_layers=tuple(L.inverted() for L in des.compression_layers),
        )

    def _design_sagging(self, rebar: Rebar, bar_dia: float, Mu: float) -> BeamDesign:
        """Design for a sagging moment, see :meth:`design_singly`"""
        limits = Beam()
        nt, nc = 2, 0  # Number of tension and compression bars
        # Each repetition adds at least one bar, and _check_bars() limits their number, so this always ends
        while True:
            tension = arrange_bars(nt, self.b, self.clear_cover, bar_dia)
            compression = arrange_bars(nc, self.b, self.clear_cover, bar_dia)
            self._check_bars(tension, compression, bar_dia)
            d = self.D - bars_centroid(tension)
            dc = bars_centroid(compression) if compression else self.clear_cover + bar_dia / 2

            Ast, Asc = self._reqd_steel(rebar, d, dc, Mu)
            self._check_area("required", Ast, Asc)
            Ast = max(Ast, limits.Ast_min(self.b, d, rebar.fy))
            nt_reqd, nc_reqd = reqd_bars(Ast, bar_dia), reqd_bars(Asc, bar_dia)
            if nt_reqd > nt or nc_reqd > nc:
                nt, nc = max(nt, nt_reqd), max(nc, nc_reqd)
                continue

            des = BeamDesign(
                Ast=Ast,
                Asc=Asc,
                tension_edge=Edge.BOTTOM,
                flanged=self._flange_in_compression,
                d=d,
                tension_layers=rebar_layers(tension, rebar, bar_dia, Edge.BOTTOM),
                compression_layers=rebar_layers(compression, rebar, bar_dia, Edge.TOP),
            )
            xu, Mu_bars = replace(self, csb=self._design_csb, long_steel=des.long_steel).analyse()
            if xu > self._xumax(rebar, d) * (1 + 1e-6):
                nc = max(2, nc + 1)
            elif Mu_bars < Mu * (1 - 1e-6):
                nt += 1
            else:
                return des

    def _check_area(self, what: str, Ast: float, Asc: float) -> None:
        """Raise an error if an area of steel is more than the maximum"""
        limits = Beam()
        for name, area, area_max in (
            ("tension", Ast, limits.Ast_max(self.b, self.D)),
            ("compression", Asc, limits.Asc_max(self.b, self.D)),
        ):
            if area > area_max:
                raise ValueError(
                    f"Area of {name} reinforcement {what}, {area:.0f} mm^2, is more than the maximum of "
                    f"{area_max:.0f} mm^2 in IS 456, 26.5.1. A larger section is necessary"
                )

    def _check_bars(
        self, tension: Sequence[Tuple[int, float]], compression: Sequence[Tuple[int, float]], bar_dia: float
    ) -> None:
        """Raise an error if the area of the bars is more than the maximum, or their layers do not fit in the depth"""
        nt, nc = (sum(n for n, _ in layers) for layers in (tension, compression))
        self._check_area(f"in whole bars of diameter {bar_dia:g} mm", nt * bar_area(bar_dia), nc * bar_area(bar_dia))
        # Depth up to the far face of the innermost layer, or only the cover if there are no compression bars
        depth = tension[-1][1] + bar_dia / 2
        depth += compression[-1][1] + bar_dia / 2 + Beam().min_ver_spacing(bar_dia) if compression else self.clear_cover
        if depth > self.D:
            raise ValueError(
                f"{len(tension)} layers of tension bars and {len(compression)} of compression bars of diameter {bar_dia:g} mm "
                f"do not fit in the depth of {self.D:g} mm. A larger section is necessary"
            )

    def _reqd_steel(self, rebar: Rebar, d: float, dc: float, Mu: float) -> Tuple[float, float]:
        """Areas of tension and compression steel required for strength alone, without the limits on the areas"""
        fd = rebar.fd
        xumax = self._xumax(rebar, d)
        Mulim = self._Mulim(rebar, d)
        if Mu < Mulim:
            return self._reqd_Ast(rebar, d, Mu), 0.0
        csb = self._design_csb
        esc = csb.strain_profile(xumax, self.D).at(xumax - dc)
        fsc = rebar.fs(esc)
        fcc = csb._fc_(esc) * self.conc.fd
        if fsc <= fcc:
            raise ValueError(
                f"Compression reinforcement at a depth of {dc:.0f} mm has no effect, since the limiting depth of the neutral "
                f"axis is {xumax:.0f} mm. A larger section is necessary"
            )
        ast2 = (Mu - Mulim) / (fd * (d - dc))
        ast = self._reqd_Ast(rebar, d, Mulim) + ast2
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
    """Flanged beam section subjected to bending and shear, with the flange at the top or the bottom.

    In analysis, compression is at the top, so a flange at the bottom is in tension. See :meth:`inverted` for a hogging
    moment.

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
        flange_position (FlangePosition): Edge that the flange is at, ``"top"`` (default) or ``"bottom"``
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
    flange_position: FlangePosition = FlangePosition.TOP

    def __post_init__(self):
        super().__post_init__()
        object.__setattr__(self, "flange_position", FlangePosition(self.flange_position))

    @property
    def b(self) -> float:
        """Breadth of the web, the same as ``bw``"""
        return self.bw

    @property
    def _flange_in_compression(self) -> bool:
        return self.flange_position == FlangePosition.TOP

    def _inverted_shape(self) -> "FlangedBeamSection":
        return replace(self, flange_position=self.flange_position.opposite)

    @property
    def strips(self) -> Tuple[Strip, ...]:
        """Shape of the concrete, the web and the flange outside the web"""
        return shape.flanged(self.bw, self.D, self.bf, self.Df, self.flange_position)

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
