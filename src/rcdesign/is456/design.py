from math import ceil, floor, sqrt
from typing import Iterator, List, Sequence, Tuple
from dataclasses import astuple, dataclass

from rcdesign.brent import brent
from rcdesign.is456 import constants as const
from rcdesign.is456.analysis import concrete_forces, total
from rcdesign.is456.concrete import Concrete
from rcdesign.is456.detailing import Beam
from rcdesign.is456.rebar import Rebar, RebarGroup, RebarLayer
from rcdesign.is456.shape import Edge, Strip
from rcdesign.is456.stressblock import LSMStressBlock
from rcdesign.utils import bar_area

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
        cc = float(1 / const._A) * (self.gamma_mc / const.fck_factor) * _CENTROID_INV * (Mu / (fck * b * d ** 2))
        xu_d = (-bb - sqrt(bb ** 2 - 4 * aa * cc)) / (2 * aa)
        return xu_d

    def reqd_Ast(self, fck: float, fy: float, b: float, d: float, Mu: float) -> float:
        xu = self.reqd_xu_d(fck, b, d, Mu) * d
        return Mu / ((fy / self.gamma_ms) * (d - (_CENTROID * xu)))

    @staticmethod
    def hor_spacing(b: float, cl_cov: float, bars: List[int]) -> float:
        n = len(bars)
        return (b - (2 * cl_cov) - sum(bars)) / (n - 1)


@dataclass(frozen=True)
class BeamDesign:
    """Reinforcement required in a beam section, and bars that provide it.

    ``Ast`` and ``Asc`` are the areas required, for the effective depth of the bars chosen. The bars provide at least these
    areas, and more bars than the areas require may be necessary: see ``design_singly()``.

    It can be unpacked into the two areas, as in ``Ast, Asc = sec.design_singly(bar_dia, Mu)``.

    Attributes:
        Ast (float): Area of tension reinforcement
        Asc (float): Area of compression reinforcement, which is zero if not required
        tension_edge (Edge): Edge that the tension reinforcement is near, ``"bottom"`` for a sagging moment and ``"top"`` for
            a hogging moment. The compression reinforcement is near the other edge
        flanged (bool): True if the section has a flange at the compression edge. If False, the section is in effect a
            rectangular one, with the breadth of the web if it has a flange
        d (float): Effective depth, from the compression edge to the centroid of all the tension bars
        tension_layers (Tuple[RebarLayer, ...]): Layers of tension bars, the one nearest the tension edge first
        compression_layers (Tuple[RebarLayer, ...]): Layers of compression bars, the one nearest the compression edge first.
            It is empty if there are none
    """

    Ast: float
    Asc: float
    tension_edge: Edge
    flanged: bool
    d: float
    tension_layers: Tuple[RebarLayer, ...]
    compression_layers: Tuple[RebarLayer, ...]

    @property
    def tension_bars(self) -> Tuple[int, ...]:
        """Number of tension bars in each layer, the one nearest the tension edge first"""
        return tuple(len(L.dia) for L in self.tension_layers)

    @property
    def compression_bars(self) -> Tuple[int, ...]:
        """Number of compression bars in each layer, the one nearest the compression edge first"""
        return tuple(len(L.dia) for L in self.compression_layers)

    @property
    def Ast_provided(self) -> float:
        """Area of the tension bars"""
        return RebarGroup(self.tension_layers).area

    @property
    def Asc_provided(self) -> float:
        """Area of the compression bars"""
        return RebarGroup(self.compression_layers).area

    @property
    def long_steel(self) -> RebarGroup:
        """All the bars, for use in the section that was designed, as in ``replace(sec, long_steel=des.long_steel)``"""
        return RebarGroup(self.compression_layers + self.tension_layers)

    # Up to version 0.8.0, design_singly() returned the tuple (Ast, Asc)
    def __iter__(self) -> Iterator[float]:
        return iter((self.Ast, self.Asc))

    def __len__(self) -> int:
        return 2

    def __getitem__(self, i):
        return (self.Ast, self.Asc)[i]

    def __eq__(self, other: object) -> bool:
        if isinstance(other, tuple):
            return tuple(self) == other
        if not isinstance(other, BeamDesign):
            return NotImplemented
        return astuple(self) == astuple(other)

    def __hash__(self) -> int:
        return hash(tuple(self))


def concrete_capacity(
    strips: Sequence[Strip], xu: float, d: float, D: float, csb: LSMStressBlock, conc: Concrete
) -> Tuple[float, float]:
    """Compression force in the concrete of a section of any shape, and its moment about the tension steel. The stress block
    is integrated over each strip, instead of using the approximate formulas for flanged sections in IS 456 Annex G

    Args:
        strips (Sequence[Strip]): Strips that make up the section
        xu (float): Depth of the neutral axis
        d (float): Effective depth
        D (float): Overall depth
        csb (LSMStressBlock): Concrete stress block
        conc (Concrete): Concrete
    """
    C, M = total(concrete_forces(strips, csb.strain_profile(xu, D), csb, conc))
    return C, M + C * (d - xu)


def reqd_xu(
    strips: Sequence[Strip], Mu: float, xumax: float, d: float, D: float, csb: LSMStressBlock, conc: Concrete
) -> float:
    """Depth of the neutral axis at which the concrete resists the moment ``Mu``. It must be from zero to the moment
    resisted when the neutral axis is at the limiting depth ``xumax``. The other arguments are those of
    :func:`concrete_capacity`"""
    Mulim = concrete_capacity(strips, xumax, d, D, csb, conc)[1]
    if not 0 <= Mu <= Mulim:
        raise ValueError(f"Mu = {Mu} must be from 0 to the limiting moment, {Mulim}")

    def excess(xu: float) -> float:
        return (concrete_capacity(strips, xu, d, D, csb, conc)[1] - Mu) / Mulim

    return brent(excess, 0.0, xumax, abs_tol=1e-12, maxiter=100)


def reqd_bars(area: float, bar_dia: float) -> int:
    """Number of bars that provide an area of longitudinal reinforcement: none if no area is required, and otherwise at
    least two, one at each corner of the stirrups"""
    n = ceil(area / bar_area(bar_dia) - 1e-9)  # An area that is only round-off does not require a bar
    return max(n, 2) if n > 0 else 0


def max_bars_in_layer(b: float, clear_cover: float, bar_dia: float) -> int:
    """Number of bars that fit in a layer, at the minimum horizontal spacing

    Args:
        b (float): Breadth of the section, or of its web
        clear_cover (float): Clear cover to the bars
        bar_dia (float): Diameter of the bars
    """
    gap = Beam().min_hor_spacing(bar_dia)
    return max(0, floor((b - 2 * clear_cover + gap) / (bar_dia + gap) + 1e-9))


def arrange_bars(n: int, b: float, clear_cover: float, bar_dia: float) -> Tuple[Tuple[int, float], ...]:
    """Arrange bars in layers, filling the layer nearest the edge first. The layers are at the minimum vertical spacing

    Args:
        n (int): Number of bars
        b (float): Breadth of the section, or of its web
        clear_cover (float): Clear cover to the bars
        bar_dia (float): Diameter of the bars
    Returns:
        Tuple[Tuple[int, float], ...]: Number of bars in each layer, and the distance of its centre from the edge
    Raises:
        ValueError: If two bars do not fit side by side
    """
    n_max = max_bars_in_layer(b, clear_cover, bar_dia)
    if n_max < 2:
        raise ValueError(
            f"Two bars of diameter {bar_dia:g} mm do not fit side by side in a breadth of {b:g} mm with a clear cover of "
            f"{clear_cover:g} mm. Smaller bars or a wider section is necessary"
        )
    pitch = bar_dia + Beam().min_ver_spacing(bar_dia)
    return tuple(
        (min(n_max, n - first), clear_cover + bar_dia / 2 + i * pitch) for i, first in enumerate(range(0, n, n_max))
    )


def bars_centroid(layers: Sequence[Tuple[int, float]]) -> float:
    """Distance from the edge to the centroid of bars of one diameter, arranged by :func:`arrange_bars`"""
    return sum(n * x for n, x in layers) / sum(n for n, _ in layers)


def rebar_layers(layers: Sequence[Tuple[int, float]], rebar: Rebar, bar_dia: float, edge: Edge) -> Tuple[RebarLayer, ...]:
    """Layers of bars near an edge of a section, from the arrangement given by :func:`arrange_bars`"""
    sign = 1 if edge == Edge.TOP else -1
    return tuple(RebarLayer(rebar, [bar_dia] * n, sign * x) for n, x in layers)
