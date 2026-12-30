"""Results of the analysis of a section, and the functions that calculate them.

A section calls these functions from its ``analyse()`` method. Every other method that needs a force, a moment or a
capacity takes it from the result, and the functions in :mod:`rcdesign.is456.report` only print what the result holds.

Forces are in N, moments in N mm, lengths in mm and stresses in N/mm^2. Forces are positive in compression. Moments are
about the neutral axis unless stated otherwise.
"""

from dataclasses import dataclass, field
from functools import cached_property
from math import inf
from typing import TYPE_CHECKING, Any, Dict, Iterator, List, Sequence, Tuple

from rcdesign.is456.concrete import Concrete
from rcdesign.is456.rebar import LayerResult, ShearRebarGroup
from rcdesign.is456.shape import Strip
from rcdesign.is456.strain import StrainProfile
from rcdesign.is456.stressblock import LSMStressBlock

if TYPE_CHECKING:
    from rcdesign.is456.section import BeamSection, RectColumnSection


@dataclass(frozen=True)
class ConcreteResult:
    """Strains, stresses, force and moment in one rectangular part of the concrete in compression

    Attributes:
        label (str): Name of the part, such as "Web"
        b (float): Breadth of the part. For the flange of a flanged section, it is the breadth outside the web
        ec_min (float): Strain at the edge of the part nearest the neutral axis
        ec_max (float): Strain at the edge of the part farthest from the neutral axis
        fc_min (float): Stress at the strain ``ec_min``
        fc_max (float): Stress at the strain ``ec_max``
        F (float): Compression force
        M (float): Moment of the force about the neutral axis
    """

    label: str
    b: float
    ec_min: float
    ec_max: float
    fc_min: float
    fc_max: float
    F: float
    M: float


@dataclass(frozen=True)
class ShearResult:
    """Shear capacity of a beam section

    Attributes:
        d (float): Effective depth
        pt (float): Tension reinforcement, as a percentage of ``area``
        tauc (float): Design shear strength of concrete
        area (float): Area of concrete that resists shear, breadth of the web times ``d``
        Vuc (float): Shear resisted by the concrete
        bars (tuple): For each item of shear reinforcement, the dictionary given by its ``report()`` method. The shear
            that it resists is under ``"Vus"``
    """

    d: float
    pt: float
    tauc: float
    area: float
    Vuc: float
    bars: Tuple[Dict[str, Any], ...]

    @property
    def Vus(self) -> List[float]:
        """Shear resisted by each item of shear reinforcement"""
        return [bar["Vus"] for bar in self.bars]

    @property
    def Vu(self) -> float:
        """Shear capacity of the section"""
        return self.Vuc + sum(self.Vus)


@dataclass(frozen=True)
class BeamResult:
    """Result of the analysis of a beam section, for one position of the neutral axis.

    It can be unpacked into the depth of the neutral axis and the moment capacity, as in ``xu, Mu = sec.analyse()``.

    Attributes:
        section (BeamSection): The section analysed
        strain (StrainProfile): Distribution of strain over the depth of the section
        concrete (tuple): A ``ConcreteResult`` for each part of the concrete, one for a rectangular section, and the web
            and the flange for a flanged section
        steel (tuple): A ``LayerResult`` for each layer of bars, in the same order as ``section.long_steel.layers``
    """

    section: "BeamSection" = field(repr=False)
    strain: StrainProfile
    concrete: Tuple[ConcreteResult, ...]
    steel: Tuple[LayerResult, ...]

    @property
    def xu(self) -> float:
        """Depth of the neutral axis"""
        return self.strain.xu

    @property
    def ecmax(self) -> float:
        """Strain at the compression edge"""
        return self.strain.ecmax

    @property
    def k(self) -> float:
        """Depth of the neutral axis as a fraction of the depth of the section"""
        return self.xu / self.section.D

    @property
    def F(self) -> float:
        """Total force, compression less tension. It is zero if ``xu`` is the neutral axis at equilibrium"""
        return total(self.concrete)[0] + total(self.steel)[0]

    @property
    def Mu(self) -> float:
        """Moment capacity"""
        return total(self.concrete)[1] + total(self.steel)[1]

    @cached_property
    def shear(self) -> ShearResult:
        """Shear capacity. It is calculated when first asked for, since flexure can be analysed before the spacing of
        the stirrups is known"""
        return self.section._shear(self.xu)

    @property
    def Vu(self) -> float:
        """Shear capacity"""
        return self.shear.Vu

    def report(self) -> str:
        """The result as text"""
        return self.section._format(self)

    # Up to version 0.6.0, analyse() returned the tuple (xu, Mu)
    def __iter__(self) -> Iterator[float]:
        return iter((self.xu, self.Mu))

    def __len__(self) -> int:
        return 2

    def __getitem__(self, i):
        return (self.xu, self.Mu)[i]


@dataclass(frozen=True)
class ColumnResult:
    """Result of the analysis of a column section, for one position of the neutral axis.

    Attributes:
        section (RectColumnSection): The section analysed
        strain (StrainProfile): Distribution of strain over the depth of the section
        concrete (tuple): A ``ConcreteResult`` for each part of the concrete
        steel (tuple): A ``LayerResult`` for each layer of bars, in the same order as ``section.long_steel.layers``
    """

    section: "RectColumnSection" = field(repr=False)
    strain: StrainProfile
    concrete: Tuple[ConcreteResult, ...]
    steel: Tuple[LayerResult, ...]

    @property
    def xu(self) -> float:
        """Depth of the neutral axis, which can be more than the depth of the section"""
        return self.strain.xu

    @property
    def ecmax(self) -> float:
        """Strain at the compression edge"""
        return self.strain.ecmax

    @property
    def k(self) -> float:
        """Depth of the neutral axis as a fraction of the depth of the section"""
        return self.xu / self.section.D

    @property
    def Pu(self) -> float:
        """Axial load capacity"""
        return total(self.concrete)[0] + total(self.steel)[0]

    @property
    def M_na(self) -> float:
        """Moment capacity about the neutral axis"""
        return total(self.concrete)[1] + total(self.steel)[1]

    @property
    def Mu(self) -> float:
        """Moment capacity about the centroidal axis"""
        return self.M_na - self.Pu * (self.xu - self.section.D / 2)

    @property
    def e(self) -> float:
        """Eccentricity of the axial load from the centroidal axis"""
        if self.Pu == 0:
            return inf if self.Mu else 0.0
        return self.Mu / self.Pu

    def report(self) -> str:
        """The result as text"""
        return self.section._format(self)


def total(parts: Sequence[ConcreteResult] | Sequence[LayerResult]) -> Tuple[float, float]:
    """Sum of the forces, and of their moments about the neutral axis"""
    return sum(p.F for p in parts), sum(p.M for p in parts)


def compression_tension(
    concrete: Sequence[ConcreteResult], steel: Sequence[LayerResult]
) -> Tuple[float, float, float, float]:
    """Compression force and its moment, and tension force and its moment, all positive. Moments are about the neutral
    axis"""
    Fc, Mc = total(concrete)
    Fsc, Msc = total([r for r in steel if r.x > 0])
    Fst, Mst = total([r for r in steel if r.x < 0])
    return Fc + Fsc, Mc + Msc, -Fst, Mst


def concrete_forces(
    strips: Sequence[Strip], strain: StrainProfile, csb: LSMStressBlock, conc: Concrete
) -> Tuple[ConcreteResult, ...]:
    """Force and moment in each strip of a section of any shape. Only the part of a strip on the compression side of the
    neutral axis carries a force

    Args:
        strips (Sequence[Strip]): Strips that make up the section
        strain (StrainProfile): Distribution of strain over the depth of the section
        csb (LSMStressBlock): Concrete stress block
        conc (Concrete): Concrete
    """
    return tuple(concrete_force(s.label, s.b, *s.compressed(strain.xu), strain, csb, conc) for s in strips)


def concrete_force(
    label: str, b: float, x1: float, x2: float, strain: StrainProfile, csb: LSMStressBlock, conc: Concrete
) -> ConcreteResult:
    """Force and moment in a rectangular part of the concrete

    Args:
        label (str): Name of the part
        b (float): Breadth of the part
        x1 (float): Distance of the near edge of the part from the neutral axis
        x2 (float): Distance of the far edge of the part from the neutral axis
        strain (StrainProfile): Distribution of strain over the depth of the section
        csb (LSMStressBlock): Concrete stress block
        conc (Concrete): Concrete
    """
    fd = conc.fd
    C, M = csb.force_moment(x1, x2, strain)
    return ConcreteResult(
        label=label,
        b=b,
        ec_min=strain.at(x1),
        ec_max=strain.at(x2),
        fc_min=csb.stress_at(x1, strain) * fd,
        fc_max=csb.stress_at(x2, strain) * fd,
        F=C * fd * b,
        M=M * fd * b,
    )


def shear_capacity(b: float, d: float, Ast: float, conc: Concrete, shear_steel: ShearRebarGroup) -> ShearResult:
    """Shear capacity of a beam section

    Args:
        b (float): Breadth of the web
        d (float): Effective depth
        Ast (float): Area of tension reinforcement
        conc (Concrete): Concrete
        shear_steel (ShearRebarGroup): Shear reinforcement
    """
    area = b * d
    pt = Ast / area * 100
    tauc = conc.tauc(pt)
    bars = tuple(bar.report(d) for bar in shear_steel.shear_reinforcement)
    return ShearResult(d=d, pt=pt, tauc=tauc, area=area, Vuc=tauc * area, bars=bars)
