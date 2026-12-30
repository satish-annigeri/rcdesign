"""Classes to represent reinforcement bars, layers of reinforcement bars
and groups of reinforcement layers
"""

from dataclasses import dataclass, field, replace
from enum import IntEnum
from math import pi, sin, cos, inf, isclose, copysign
import warnings

from typing import ClassVar, Tuple, List, Sequence, Union, Dict, Optional, Any
import numpy.typing as npt

from abc import ABC, abstractmethod
import numpy as np

from rcdesign.is456 import constants as const
from rcdesign.is456.constants import ecu
from rcdesign.is456.concrete import Concrete
from rcdesign.is456.strain import StrainProfile, linear_strain
from rcdesign.is456.stressblock import LSMStressBlock
from rcdesign.utils import deg2rad


# Rebar Enumerations


class RebarType(IntEnum):
    """Enumeration for different types of reinforcement bars.

    - REBAR_UNDEFINED: Undefined type of rebar
    - REBAR_MS: Mild Steel reinforcement
    - REBAR_HYSD: High Yield Strength Deformed bars
    - REBAR_CUSTOM: Custom type of rebar defined by user
    """

    REBAR_UNDEFINED = 0
    REBAR_MS = 1
    REBAR_HYSD = 2
    REBAR_CUSTOM = 3


RebarLabel = {
    RebarType.REBAR_UNDEFINED: "Undefined",
    RebarType.REBAR_MS: "Mild Steel",
    RebarType.REBAR_HYSD: "HYSD",
    RebarType.REBAR_CUSTOM: "Custom type",
}


class StressType(IntEnum):
    """Enumeration for different types of stress in reinforcement bars.

    - STRESS_NEUTRAL: Neutral stress
    - STRESS_COMPRESSION: Compression stress
    - STRESS_TENSION: Tension stress
    """

    STRESS_NEUTRAL = 0
    STRESS_COMPRESSION = 1
    STRESS_TENSION = 2


StressLabel = {
    StressType.STRESS_NEUTRAL: "Neutral",
    StressType.STRESS_COMPRESSION: "Compression",
    StressType.STRESS_TENSION: "Tension",
}


class ShearRebarType(IntEnum):
    """Enumeration for different types of shear reinforcement bars.

    - SHEAR_REBAR_VERTICAL_STIRRUP: Vertical stirrup
    - SHEAR_REBAR_INCLINED_STIRRUP: Inclined stirrup
    - SHEAR_REBAR_BENTUP_SINGLE: Bent-up bars in single group
    - SHEAR_REBAR_BENTUP_SERIES: Bent-up bars in series
    """

    SHEAR_REBAR_VERTICAL_STIRRUP = 1
    SHEAR_REBAR_INCLINED_STIRRUP = 2
    SHEAR_REBAR_BENTUP_SINGLE = 3
    SHEAR_REBAR_BENTUP_SERIES = 4


ShearRebarLabel = {
    ShearRebarType.SHEAR_REBAR_VERTICAL_STIRRUP: "Vertical stirrup",
    ShearRebarType.SHEAR_REBAR_INCLINED_STIRRUP: "Inclined stirrup",
    ShearRebarType.SHEAR_REBAR_BENTUP_SINGLE: "Bent-up bars in single group",
    ShearRebarType.SHEAR_REBAR_BENTUP_SERIES: "Bent-up bars in series",
}

# Rebar class


@dataclass(frozen=True)
class Rebar(ABC):  # pragma: no cover
    """Base class for reinforcement bars.

    Bars cannot be changed after they are created. To use a different value, such as another ``gamma_m``, create
    another bar, for example ``RebarHYSD("Fe 415", 415, gamma_m=1.0)``.

    Attributes:
        label (str): Label for the reinforcement bar
        fy (float): Characteristic yield strength of the reinforcement bar
        gamma_m (float): Partial safety factor for reinforcement (default: 1.15)
        density (float): Density of the reinforcement bar (default: 78.5 kg/m^3)
        Es (float): Modulus of elasticity of the reinforcement bar (default: 2e5 MPa)
        rebar_type (RebarType): Type of reinforcement bar (default: RebarType.REBAR_HYSD)
    """

    label: str
    fy: float
    gamma_m: float = float(const.gamma_s)
    density: float = 78.5
    Es: float = const.Es
    rebar_type: RebarType = RebarType.REBAR_HYSD

    @property
    def fd(self) -> float:
        return self.fy / self.gamma_m

    def es_min(self) -> float:
        return self.fd / self.Es + const.es_inel

    @abstractmethod
    def fs(self, es: float) -> float:
        pass


@dataclass(frozen=True)
class RebarMS(Rebar):
    """Mild steel reinforcement bars as defined in IS456:2000 with linear stress-strain relation

    Attributes:
        label (str): Label for the reinforcement bar
        fy (float): Characteristic yield strength of the reinforcement bar
        gamma_m (float): Partial safety factor for reinforcement (default: 1.15)
        density (float): Density of the reinforcement bar (default: 78.5 kN/m^3)
        Es (float): Modulus of elasticity of the reinforcement bar (default: 2e5 N/mm^2)
    """

    rebar_type: RebarType = field(default=RebarType.REBAR_MS, init=False)

    def __repr__(self):
        return f"{self.label:>6}: Type={RebarLabel[self.rebar_type]} fy={self.fy} fd={self.fd:.2f}"

    def fs(self, es: float) -> float:
        """Calculate the stress in the reinforcement bar based on the strain.

        Args:
            es (float): Strain in the reinforcement bar
        Returns:
            float: Stress in the reinforcement bar
        """
        _es = abs(es)
        _esy = self.fd / self.Es

        if _es < _esy:
            return es * self.Es
        else:
            return copysign(self.fd, es)


@dataclass(frozen=True)
class RebarHYSD(Rebar):
    """High Yield Strength Deformed (HYSD) reinforcement bars as defined in IS456:2000 with non-linear stress-strain relation

    Attributes:
        label (str): Label for the reinforcement bar
        fy (float): Characteristic yield strength of the reinforcement bar
        gamma_m (float): Partial safety factor for reinforcement (default: 1.15)
        density (float): Density of the reinforcement bar (default: 78.5 kN/m^3)
        Es (float): Modulus of elasticity of the reinforcement bar (default: 2e5 N/mm^2)
    """

    inel: ClassVar[npt.NDArray[np.float64]] = const.inel_strain.copy()

    rebar_type: RebarType = field(default=RebarType.REBAR_HYSD, init=False)

    def __post_init__(self):
        # Points on the stress-strain curve, as rows of stress and strain
        es = RebarHYSD.inel.copy()
        es[:, 0] = es[:, 0] * self.fy / self.gamma_m
        es[:, 1] = es[:, 0] / self.Es + es[:, 1]
        es.setflags(write=False)
        object.__setattr__(self, "es", es)

    def __repr__(self) -> str:
        return f"{self.label:>6}: Type={RebarLabel[self.rebar_type]} fy={self.fy} fd={self.fd:.2f}"

    def fs(self, es: float) -> float:
        """Calculate the stress in the reinforcement bar based on the strain.

        Args:
            es (float): Strain in the reinforcement bar
        Returns:
            float: Stress in the reinforcement bar
        """
        x = abs(es)
        if x < self.es[0, 1]:
            return es * self.Es
        if x > self.es[-1, 1]:
            return copysign(self.es[-1, 0], es)
        i1 = np.searchsorted(self.es[:, 1], x) - 1
        i2 = i1 + 1
        y1, x1 = self.es[i1]
        y2, x2 = self.es[i2]
        m = (y2 - y1) / (x2 - x1)
        y = y1 + m * (x - x1)
        return copysign(y, es)


@dataclass(frozen=True, eq=False)  # Layers are compared by depth, see __eq__
class RebarLayer:
    """Class to represent a layer of reinforcement bars.

    A layer cannot be changed after it is created. The position of a layer measured from the tension edge is known
    only when the depth of the section is known. A section works it out for its own copy of the layers, so the same
    layer can be used in any number of sections. To use a layer without a section, get a copy from ``calc_xc()``.

    Attributes:
        rebar (Rebar): The type of reinforcement bar used in this layer
        dia (Sequence[float]): Diameters of the bars in this layer, stored as a tuple
        _dc (float): Distance of the centroid of the layer from the compression edge if positive, or from the
            tension edge if negative
        D (float): Overall depth of the section that the layer is in, or None if it is not in a section
    """

    rebar: Rebar
    dia: Sequence[float] = ()
    _dc: float = 0.0
    D: Optional[float] = field(default=None, kw_only=True)

    def __post_init__(self):
        object.__setattr__(self, "dia", tuple(self.dia))

    @property
    def max_dia(self) -> float:
        """Return the maximum diameter of the bars in this layer."""
        return max(self.dia)

    @property
    def area(self) -> float:
        """Calculate the total cross-sectional area of the bars in this layer."""
        return sum([d**2 for d in self.dia]) * pi / 4

    @property
    def dc(self) -> float:
        """Return the distance of the centroid of the layer from the compression edge if positive, or from the
        tension edge if negative."""
        return self._dc

    def calc_xc(self, D: float) -> "RebarLayer":
        """Return a copy of this layer in a section of the given depth. This layer does not change.

        Args:
            D (float): Overall depth of the section
        Returns:
            RebarLayer: A copy of this layer for which ``xc`` is known
        """
        return replace(self, D=D)

    def inverted(self) -> "RebarLayer":
        """Return a copy of this layer at the same distance from the opposite edge of the section.

        Raises:
            ValueError: If the distance is zero, since the edge that it is from is then not known
        """
        if self._dc == 0:
            raise ValueError("A layer of bars with dc = 0 cannot be inverted, since the edge that it is near is not known")
        return replace(self, _dc=-self._dc)

    @property
    def xc(self) -> float:
        """Return the distance from the compression edge to the centroid of the layer.

        Raises:
            ValueError: If the position is measured from the tension edge and the depth of the section is not known
        """
        if self._dc > 0:
            return self._dc
        if self.D is None:
            raise ValueError(
                f"xc of a layer with dc = {self._dc} depends on the depth D of the section, which is not known. Use the "
                "layers of a section, or the copy returned by calc_xc(D), as in steel = steel.calc_xc(D)"
            )
        return self.D + self._dc

    def stress_type(self, xu: float) -> StressType:
        """Determine the type of stress in this layer based on the distance from the compression edge to the neutral axis.

        Args:
            xu (float): Distance from the compression edge to the neutral axis
        Returns:
            StressType: The type of stress in this layer (STRESS_NEUTRAL, STRESS_COMPRESSION, or STRESS_TENSION)
        """
        xc = self.xc
        if isclose(xc, xu):
            return StressType.STRESS_NEUTRAL
        if xc < xu:
            return StressType.STRESS_COMPRESSION
        return StressType.STRESS_TENSION

    def x(self, xu: float) -> float:
        """Calculate the distance from the compression edge to the centroid of the layer based on the distance from the compression edge to the neutral axis.

        Args:
            xu (float): Distance from the compression edge to the neutral axis
        Returns:
            float: The distance from the compression edge to the centroid of the layer
        """
        return xu - self.xc

    def __repr__(self) -> str:
        s = "Dia: "
        b = ""
        for bardia in self.dia:
            b += f"{bardia:.0f}, "
        b = "[" + b[:-2] + "]"
        s += f"{b} at {self.dc}. Area: {self.area:.2f}"
        if self._xc_known:
            s += f" (xc = {self.xc:.2f})"
        return s

    def _strain_profile(self, xu: float, csb: LSMStressBlock, ecmax: Optional[float]) -> StrainProfile:
        # If the depth of the section is not known, the neutral axis is taken to be within it
        return csb.strain_profile(xu, inf if self.D is None else self.D, ecmax)

    def es(self, xu: float, ecmax: float = ecu) -> float:
        """Calculate the strain in the reinforcement bar based on the distance from the compression edge to the neutral axis.

        Args:
            xu (float): Distance from the compression edge to the neutral axis
            ecmax (float): Strain at the compression edge (default: ecu)
        Returns:
            float: The strain in the reinforcement bar
        """
        return linear_strain(self.x(xu), xu, ecmax)

    def fs(self, xu: float, ecmax: float = ecu) -> float:
        """Calculate the stress in the reinforcement bar based on the distance from the compression edge to the neutral axis.

        Args:
            xu (float): Distance from the compression edge to the neutral axis
            ecmax (float): Strain at the compression edge (default: ecu)
        Returns:
            float: The stress in the reinforcement bar
        """
        return self.rebar.fs(self.es(xu, ecmax))

    def force_compression(
        self,
        xu: float,
        csb: LSMStressBlock,
        conc: Concrete,
        ecmax: Optional[float] = None,
    ) -> Tuple[float, float, Dict]:
        """Calculate the force and moment in the compression reinforcement.

        Args:
            xu (float): Distance from the compression edge to the neutral axis
            csb (LSMStressBlock): Concrete stress block
            conc (Concrete): Concrete properties
            ecmax (float): Maximum strain in the concrete (default: ``ecu`` of the stress block)
        Returns:
            Tuple[float, float, Dict]: A tuple containing the force in the compression reinforcement,
            the moment about the neutral axis, and a dictionary with detailed results.
        """
        r = layer_force(self, self._strain_profile(xu, csb, ecmax), csb, conc)
        result = {"x": r.x, "esc": r.strain, "f_s": r.fs, "f_c": r.fc, "C": r.F, "M": r.M}
        return r.F, r.M, result

    def force_tension(self, xu: float, ecmax: float = ecu) -> Tuple[float, float, Dict]:
        """Calculate the force and moment in the tension reinforcement.

        Args:
            xu (float): Distance from the compression edge to the neutral axis
            ecmax (float): Strain at the compression edge (default: ecu)
        Returns:
            Tuple[float, float, Dict]: A tuple containing the force in the tension reinforcement,
            the moment about the neutral axis, and a dictionary with detailed results.
        """
        x = abs(self.x(xu))
        est = abs(self.es(xu, ecmax))
        fst = self.rebar.fs(est)

        _f = self.area * fst
        _m = _f * x
        result = {"x": x, "est": est, "f_st": fst, "T": _f, "M": _m}
        return _f, _m, result

    def report(
        self,
        xu: float,
        csb: LSMStressBlock,
        conc: Concrete,
        rebar: Rebar,
        ecmax: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Generate a report for the reinforcement layer.

        Args:
            xu (float): Distance from the compression edge to the neutral axis
            csb (LSMStressBlock): Concrete stress block
            conc (Concrete): Concrete properties
            rebar (Rebar): The type of reinforcement bar used in this layer
            ecmax (float): Maximum strain in the concrete (default: ``ecu`` of the stress block)
        Returns:
            Dict[str, Any]: A dictionary containing detailed results of the reinforcement layer
        """
        r = layer_force(replace(self, rebar=rebar), self._strain_profile(xu, csb, ecmax), csb, conc)
        tension = r.x < 0
        # Here, strain, stress and force in tension are given as positive
        sign = -1 if tension else 1
        return {
            "type": "T" if tension else "C",
            "dc": self._dc,
            "xc": self.xc,
            "bars": self.bar_list(),
            "area": self.area,
            "x": r.x,
            "es": sign * r.strain,
            "fs": sign * r.fs,
            "fc": r.fc,
            "F": sign * r.F,
            "M": r.M,
        }

    def bar_list(self, sep=";") -> str:
        """Generate a string representation of the bars in this layer.

        Args:
            sep (str): Separator to use between different bar diameters (default: ";")
        Returns:
            str: A string representation of the bars in this layer, showing the count and diameter.
        """
        from collections import Counter

        d = Counter(self.dia)
        s = ""
        for k in sorted(d):
            s += f"{d[k]}-{k:.0f} "
        s = s.rstrip().replace(" ", sep)
        return s

    @property
    def _xc_known(self) -> bool:
        return self._dc > 0 or self.D is not None

    @property
    def _order(self) -> float:
        """Value used to compare layers, which must not fail for a layer that is not in a section"""
        return self.xc if self._xc_known else self._dc

    def __lt__(self, b) -> bool:
        return self._order < b._order

    def __le__(self, b) -> bool:
        return self._order <= b._order

    def __eq__(self, b) -> bool:
        return self._order == b._order

    def __ne__(self, b) -> bool:
        return self._order != b._order

    def __gt__(self, b) -> bool:
        return self._order > b._order

    def __ge__(self, b) -> bool:
        return self._order >= b._order

    def spacing(self, b: float, clear_cover: float) -> float:
        """Calculate the spacing between the bars in this layer based on the total width and clear cover.

        Args:
            b (float): Total width available for the bars in this layer
            clear_cover (float): Clear cover distance from the edge of the concrete to the nearest bar
        Returns:
            float: The spacing between the bars in this layer
        """
        return (b - (2 * clear_cover) - sum(self.dia)) / (len(self.dia) - 1)

    def asdict(self, xu: float, sb: LSMStressBlock, conc: Concrete, ecmax: Optional[float] = None) -> dict:
        """Generate a dictionary representation of the reinforcement layer.

        Args:
            xu (float): Distance from the compression edge to the neutral axis
            sb (LSMStressBlock): Concrete stress block
            conc (Concrete): Concrete properties
            ecmax (float): Maximum strain in the concrete (default: ``ecu`` of the stress block)
        Returns:
            dict: A dictionary containing detailed results of the reinforcement layer
        """
        r = layer_force(self, self._strain_profile(xu, sb, ecmax), sb, conc)
        return {
            "fy": self.rebar.fy,
            "Bars": self.bar_list(),
            "xc": self.xc,
            "Strain": r.strain,
            "Type": StressLabel[r.stress_type][0].capitalize(),
            "f_s": r.fs,
            "f_c": r.fc,
            "F": r.F,
            "M": r.M,
        }


@dataclass(frozen=True)
class LayerResult:
    """Strain, stresses, force and moment in one layer of bars. They are positive in compression.

    Attributes:
        layer (RebarLayer): The layer of bars
        x (float): Distance of the layer from the neutral axis, positive on the compression side
        stress_type (StressType): Type of stress in the layer
        strain (float): Strain in the bars
        fs (float): Stress in the bars
        fc (float): Stress in the concrete that the bars displace, zero if the layer is in tension
        F (float): Force in the bars, less the force in the concrete that they displace
        M (float): Moment of the force about the neutral axis
    """

    layer: RebarLayer
    x: float
    stress_type: StressType
    strain: float
    fs: float
    fc: float
    F: float
    M: float


def layer_force(layer: RebarLayer, strain: StrainProfile, csb: LSMStressBlock, conc: Concrete) -> LayerResult:
    """Force and moment in a layer of bars.

    Args:
        layer (RebarLayer): Layer of bars in a section
        strain (StrainProfile): Distribution of strain over the depth of the section
        csb (LSMStressBlock): Concrete stress block
        conc (Concrete): Concrete
    """
    x = layer.x(strain.xu)
    es = strain.at(x)
    fs = layer.rebar.fs(es)
    fc = csb._fc_(es) * conc.fd  # Zero in tension
    F = layer.area * (fs - fc)
    return LayerResult(layer=layer, x=x, stress_type=layer.stress_type(strain.xu), strain=es, fs=fs, fc=fc, F=F, M=F * x)


@dataclass(frozen=True)
class RebarGroup:
    """Class to represent a group of reinforcement layers.

    A group cannot be changed after it is created, so it can be used in any number of sections.

    Attributes:
        layers (Sequence[RebarLayer]): Layers of bars, in no particular order of distance from compression edge, stored
            as a tuple
    """

    layers: Sequence[RebarLayer] = ()

    def __post_init__(self):
        object.__setattr__(self, "layers", tuple(self.layers))

    @property
    def area(self) -> float:
        """Calculate the total cross-sectional area of all layers in the group."""
        return sum([L.area for L in self.layers])

    def calc_xc(self, D: float) -> "RebarGroup":
        """Return a copy of this group in a section of the given depth. This group does not change.

        Args:
            D (float): Overall depth of the section
        Returns:
            RebarGroup: A copy of this group for which ``xc`` of each layer is known
        """
        return replace(self, layers=tuple(L.calc_xc(D) for L in self.layers))

    def inverted(self) -> "RebarGroup":
        """Return a copy of this group with each layer at the same distance from the opposite edge of the section."""
        return replace(self, layers=tuple(L.inverted() for L in self.layers))

    def centroid(self, xu: float) -> Tuple[float, float]:
        """Calculate the centroids of the compression and tension reinforcement layers.

        Args:
            xu (float): Distance from the compression edge to the neutral axis
        Returns:
            Tuple[float, float]: A tuple containing the centroid of the compression reinforcement and the centroid of the tension reinforcement
        """
        a1 = m1 = a2 = m2 = 0.0

        for L in self.layers:
            if L.stress_type(xu) == StressType.STRESS_COMPRESSION:
                a1 += L.area
                m1 += L.area * L.xc
            elif L.stress_type(xu) == StressType.STRESS_TENSION:
                a2 += L.area
                m2 += L.area * L.xc
        x1 = x2 = 0.0
        if a1 > 0:
            x1 = m1 / a1
        if a2 > 0:
            x2 = m2 / a2
        return x1, x2

    def has_comp_steel(self, xu: float) -> bool:
        """Check if there is any compression reinforcement in the group.

        Args:
            xu (float): Distance from the compression edge to the neutral axis
        Returns:
            bool: True if there is compression reinforcement in the group, False otherwise
        """
        for L in self.layers:
            if L.xc < xu:
                return True
        return False

    def Asc(self, xu: float) -> float:
        """Calculate the total cross-sectional area of compression reinforcement layers.

        Args:
            xu (float): Distance from the compression edge to the neutral axis
        Returns:
            float: The total cross-sectional area of compression reinforcement layers
        """
        a = 0.0
        for L in self.layers:
            if L.xc < xu:
                a += L.area
        return a

    def Ast(self, xu: float) -> float:
        """Calculate the total cross-sectional area of tension reinforcement layers.

        Args:
            xu (float): Distance from the compression edge to the neutral axis
        Returns:
            float: The total cross-sectional area of tension reinforcement layers
        """
        a = 0.0
        for L in self.layers:
            if L.xc > xu:
                a += L.area
        return a

    def get_stress_type(self, xu: float) -> List[StressType]:
        """Determine the stress type of each layer based on the distance from the compression edge to the neutral axis.

        Args:
            xu (float): Distance from the compression edge to the neutral axis
        Returns:
            List[StressType]: The stress type of each layer, in the same order as ``layers``
        """
        return [L.stress_type(xu) for L in self.layers]

    def force_moment(
        self,
        xu: float,
        csb: LSMStressBlock,
        conc: Concrete,
        ecmax: Optional[float] = None,
    ) -> Tuple[float, float, float, float]:
        """Calculate the forces and moments in the reinforcement layers.

        Args:
            xu (float): Distance from the compression edge to the neutral axis
            csb (LSMStressBlock): Concrete stress block
            conc (Concrete): Concrete properties
            ecmax (float): Maximum strain in the concrete (default: ``ecu`` of the stress block)
        Returns:
            Tuple[float, float, float, float]: A tuple containing the force and moment in compression reinforcement,
            the force and moment in tension reinforcement
        """
        fc, mc = self.force_compression(xu, csb, conc, ecmax)
        ft, mt = self.force_tension(xu, csb.ecu if ecmax is None else ecmax)
        return fc, mc, ft, mt

    def force_tension(self, xu: float, ecmax: float = ecu) -> Tuple[float, float]:
        """Calculate the force and moment in the tension reinforcement layers.

        Args:
            xu (float): Distance from the compression edge to the neutral axis
            ecmax (float): Strain at the compression edge (default: ecu)
        Returns:
            Tuple[float, float]: A tuple containing the total force and moment in the tension reinforcement layers
        """
        f = m = 0.0
        for L in self.layers:
            if L.xc > xu:
                # D_xu = L.xc - xu
                _f, _m, _ = L.force_tension(xu, ecmax)
                f += _f
                m += _m
        return f, m

    def force_compression(
        self,
        xu: float,
        csb: LSMStressBlock,
        conc: Concrete,
        ecmax: Optional[float] = None,
    ) -> Tuple[float, float]:
        """Calculate the force and moment in the compression reinforcement layers.

        Args:
            xu (float): Distance from the compression edge to the neutral axis
            csb (LSMStressBlock): Concrete stress block
            conc (Concrete): Concrete properties
            ecmax (float): Maximum strain in the concrete (default: ``ecu`` of the stress block)
        Returns:
            Tuple[float, float]: A tuple containing the total force and moment in the compression reinforcement layers
        """
        _f = _m = 0.0
        for L in self.layers:
            if L.xc < xu:
                __f, __m, _ = L.force_compression(xu, csb, conc, ecmax)
                _f += __f
                _m += __m
        return _f, _m

    def __repr__(self) -> str:
        sl = "layers" if len(self.layers) > 1 else "layer"
        s = f"{len(self.layers)} {sl}\n"
        s += f"{'dc':>10}{'xc':>10}{'Bars':>12}{'Area':>10}\n"
        for L in sorted(self.layers):
            xc = f"{L.xc:.2f}" if L._xc_known else "-"
            s += f"{L._dc:10.2f}{xc:>10}{L.bar_list():>12}{L.area:10.2f}\n"
        s += " " * 32 + "-" * 10 + "\n"
        s += f"{self.area:42.2f}\n"
        return s

    def report(
        self,
        xu: float,
        csb: LSMStressBlock,
        conc: Concrete,
        ecmax: float,
    ) -> List[Dict[str, Union[str, int, float]]]:  # pragma: no cover
        """Generate a report for the reinforcement group.

        Args:
            xu (float): Distance from the compression edge to the neutral axis
            csb (LSMStressBlock): Concrete stress block
            conc (Concrete): Concrete properties
            ecmax (float): Maximum strain in the concrete (default: ``ecu`` of the stress block)
        Returns:
            List[Dict[str, Union[str, int, float]]]: A list of dictionaries containing detailed results for each layer in the group
        """
        result = []
        for L in sorted(self.layers):
            result.append(L.report(xu, csb, conc, L.rebar, ecmax))
        return result


@dataclass(frozen=True)
class ShearReinforcement(ABC):  # pragma: no cover
    """Base class for shear reinforcement, which cannot be changed after it is created.

    Attributes:
        rebar (Rebar): The type of reinforcement bar used for shear reinforcement
    """

    rebar: Rebar

    @abstractmethod
    def _Asv(self) -> float:
        pass

    @abstractmethod
    def Vus(self, d: float) -> float:
        pass

    @abstractmethod
    def get_type(self):
        pass

    @abstractmethod
    def report(self, d: float) -> dict:
        pass


@dataclass(frozen=True)
class Stirrups(ShearReinforcement):
    """Class to represent vertical or inclined stirrups as shear reinforcement.
    This class is used to calculate the area of shear reinforcement, spacing, and shear capacity.
    It can handle both vertical and inclined stirrups with specified number of legs and bar diameter.

    Attributes:
        rebar (Rebar): The type of reinforcement bar used for stirrups
        _nlegs (int): Number of legs in the stirrup
        _bar_dia (float): Diameter of the stirrup bar
        _sv (float): Spacing of the stirrup
        _alpha_deg (float): Angle of inclination of the stirrup in degrees (default: 90 for vertical stirrups)
    """

    _nlegs: int
    _bar_dia: float
    _sv: float = 0.0
    _alpha_deg: float = 90

    def __post_init__(self):
        if self._alpha_deg not in [45, 90]:
            raise ValueError

    def _Asv(self) -> float:
        """Calculate the area of shear reinforcement per unit length."""

        return self.nlegs * pi * self.bar_dia**2 / 4

    @property
    def Asv(self):
        """Return the area of shear reinforcement per unit length."""
        return self.nlegs * pi * self.bar_dia**2 / 4

    @property
    def nlegs(self) -> int:
        """Return the number of legs in the stirrup."""
        return self._nlegs

    @property
    def bar_dia(self) -> float:
        """Return the diameter of the stirrup bar."""
        return self._bar_dia

    @property
    def sv(self) -> float:
        """Return the spacing of the stirrup."""
        return self._sv

    def calc_sv(self, Vus: float, d: float) -> float:
        """Calculate the spacing of the stirrup based on the shear force and effective depth.

        The spacing of this stirrup does not change. To use the calculated spacing, create another stirrup with it.

        Args:
            Vus (float): Shear force to be resisted by the stirrup
            d (float): Effective depth of the section
        Returns:
            float: The calculated spacing of the stirrup
        """
        sind = sin(deg2rad(self._alpha_deg))
        cosd = cos(deg2rad(self._alpha_deg))
        sv = self.rebar.fd * self.Asv * d / Vus * (sind + cosd)
        if self._sv != 0 and not isclose(self._sv, sv):
            # Up to version 0.5.1, this method also changed the spacing. Code that relies on it would go on, without
            # any error, with the spacing given when the stirrup was created, which may be too large
            warnings.warn(
                f"calc_sv() no longer changes the spacing of the stirrup, which remains {self._sv}. To use the calculated "
                f"spacing of {sv:.2f}, create another Stirrups object with it",
                FutureWarning,
                stacklevel=2,
            )
        return sv

    def __repr__(self) -> str:
        sh_rein = "Vertical" if self._alpha_deg == 90 else "Inclined"
        s = f"{sh_rein} Stirrups: {self.rebar.label} "
        s += f"{self._nlegs}-{self._bar_dia} @ {self._sv} c/c"
        if self._alpha_deg != 90:
            s += f" inclined at {self._alpha_deg} degrees"
        s += f" (Asv = {self.Asv:.2f})"
        return s

    def Vus(self, d: float) -> float:
        """Calculate the shear capacity provided by the stirrup based on the effective depth.

        Args:
            d (float): Effective depth of the section
        Returns:
            float: The shear capacity provided by the stirrup
        """
        if self._sv == 0:
            raise ValueError("The spacing of the stirrups is not set. Give it when creating the Stirrups object")
        alpha_rad = deg2rad(self._alpha_deg)
        sind = sin(alpha_rad)
        cosd = cos(alpha_rad)
        V_us = self.rebar.fd * self.Asv * d / self._sv * (sind + cosd)
        return V_us

    def get_type(self) -> int:
        """Return the type of shear reinforcement based on the angle of inclination."""
        if self._alpha_deg == 90:
            return ShearRebarType.SHEAR_REBAR_VERTICAL_STIRRUP
        else:
            return ShearRebarType.SHEAR_REBAR_INCLINED_STIRRUP

    def report(self, d: float) -> dict:
        """Generate a report for the stirrup reinforcement.

        Args:
            d (float): Effective depth of the section
        Returns:
            dict: A dictionary containing detailed results of the stirrup reinforcement
        """
        data = {
            "sh_type": self.get_type(),
            "label": "Stirrups",
            "type": "Vertical" if self._alpha_deg == 90 else "Inclined",
            "fy": self.rebar.fy,
            "bar_dia": self.bar_dia,
            "legs": self.nlegs,
            "sv": self._sv,
            "alpha": self._alpha_deg,
            "Asv": self.Asv,
            "Vus": self.Vus(d),
        }
        return data


@dataclass(frozen=True)
class BentupBars(ShearReinforcement):
    """Class to represent a single group of bent-up bars as shear reinforcement.

    This class is used to calculate the area of shear reinforcement, spacing, and shear capacity for bent-up bars.
    It can handle both single groups of parallel bars and series of bars bent-up at different sections.

    Attributes:
        rebar (Rebar): The type of reinforcement bar used for bent-up bars
        bars (Sequence[int]): Diameters of the bent-up bars, stored as a tuple
        _alpha_deg (float): Angle of inclination of the bent-up bars in degrees (default: 45)
        _sv (float): Spacing of the bent-up bars (default: 0.0, indicating a single group of parallel bars)
    """

    bars: Sequence[int]
    _alpha_deg: float = 45
    _sv: float = 0.0

    def __post_init__(self):
        object.__setattr__(self, "bars", tuple(self.bars))

    def _Asv(self) -> float:
        """Calculate the area of shear reinforcement per unit length for bent-up bars."""
        area = 0.0
        for bar_dia in self.bars:
            area += bar_dia**2
        return pi / 4 * area

    @property
    def Asv(self) -> float:
        """Return the area of shear reinforcement per unit length for bent-up bars."""
        return self._Asv()

    def Vus(self, d: float = 0.0) -> float:
        """Calculate the shear capacity provided by the bent-up bars based on the effective depth.

        Args:
            d (float): Effective depth of the section (default: 0.0)
        Returns:
            float: The shear capacity provided by the bent-up bars
        """
        V_us = self.rebar.fd * self.Asv
        alpha_rad = deg2rad(self._alpha_deg)
        if self._sv == 0:  # Single group of parallel bars
            V_us *= sin(alpha_rad)
        else:  # Series of bars bent-up at different sections
            V_us *= d / self._sv * (sin(alpha_rad) + cos(alpha_rad))
        return V_us

    def get_type(self) -> int:
        """Return the type of shear reinforcement based on the spacing of the bent-up bars."""
        if self._sv == 0:
            return ShearRebarType.SHEAR_REBAR_BENTUP_SINGLE
        else:
            return ShearRebarType.SHEAR_REBAR_BENTUP_SERIES

    def __repr__(self) -> str:
        if self._sv == 0:
            s = f"Single group of parallel bent-up bars: {self.rebar.label}-[{list(self.bars)}]"
        else:
            s = f"Series of parallel bent-up bars: {self.rebar.label}-{list(self.bars)} @ {self._sv} c/c"
        if self._alpha_deg != 90:
            s += f" inclined at {self._alpha_deg} degrees"
        s += f" (Asv = {self.Asv:.2f})"
        return s

    def report(self, d: float) -> dict:
        """Generate a report for the bent-up bars reinforcement.

        Args:
            d (float): Effective depth of the section
        Returns:
            dict: A dictionary containing detailed results of the bent-up bars reinforcement
        """
        if self._sv == 0:
            bupbar_type = "Single group"
        else:
            bupbar_type = "Series"
        data = {
            "sh_type": self.get_type(),
            "label": "Bentup bars",
            "type": bupbar_type,
            "fy": self.rebar.fy,
            "bars": list(self.bars),
            "sv": self._sv,
            "alpha": self._alpha_deg,
            "Asv": self.Asv,
            "Vus": self.Vus(d),
        }
        return data


@dataclass(frozen=True)
class ShearRebarGroup:
    """Class to represent a group of shear reinforcement.

    This class is used to manage multiple shear reinforcement elements, such as stirrups and bent-up bars.
    It provides methods to calculate the total area of shear reinforcement, shear capacity, and check the type of reinforcement.

    Attributes:
        shear_reinforcement (Sequence[ShearReinforcement]): Shear reinforcement elements (stirrups, bent-up bars, etc.),
            stored as a tuple
    """

    shear_reinforcement: Sequence[ShearReinforcement]

    def __post_init__(self):
        object.__setattr__(self, "shear_reinforcement", tuple(self.shear_reinforcement))

    def _Asv(self) -> List[float]:
        """Calculate the area of shear reinforcement for each element in the group.

        Returns:
            List[float]: A list containing the area of shear reinforcement for each element in the group
        """
        asv = []
        for reinf in self.shear_reinforcement:
            asv.append(reinf._Asv())
        return asv

    @property
    def Asv(self) -> List[float]:
        """Return the area of shear reinforcement for each element in the group."""
        return self._Asv()

    def Vus(self, d: float) -> List[float]:
        """Calculate the shear capacity provided by each element in the group based on the effective depth.

        Args:
            d (float): Effective depth of the section
        Returns:
            List[float]: A list containing the shear capacity provided by each element in the group
        """
        vus = []
        for reinf in self.shear_reinforcement:
            vus.append(reinf.Vus(d))
        return vus

    def get_type(self) -> Dict[ShearRebarType, int]:
        """Get the count of each type of shear reinforcement in the group.

        Returns:
            Dict[ShearRebarType, int]: A dictionary with the count of each type of shear reinforcement
        """
        d = {
            ShearRebarType.SHEAR_REBAR_VERTICAL_STIRRUP: 0,
            ShearRebarType.SHEAR_REBAR_INCLINED_STIRRUP: 0,
            ShearRebarType.SHEAR_REBAR_BENTUP_SINGLE: 0,
            ShearRebarType.SHEAR_REBAR_BENTUP_SERIES: 0,
        }
        for reinf in self.shear_reinforcement:
            if reinf.get_type() == ShearRebarType.SHEAR_REBAR_VERTICAL_STIRRUP:
                d[ShearRebarType.SHEAR_REBAR_VERTICAL_STIRRUP] += 1
            elif reinf.get_type() == ShearRebarType.SHEAR_REBAR_INCLINED_STIRRUP:
                d[ShearRebarType.SHEAR_REBAR_INCLINED_STIRRUP] += 1
            elif reinf.get_type() == ShearRebarType.SHEAR_REBAR_BENTUP_SINGLE:
                d[ShearRebarType.SHEAR_REBAR_BENTUP_SINGLE] += 1
            elif reinf.get_type() == ShearRebarType.SHEAR_REBAR_BENTUP_SERIES:
                d[ShearRebarType.SHEAR_REBAR_BENTUP_SERIES] += 1
        return d

    def check(self) -> bool:
        """Check if the shear reinforcement is sufficient based on the type and count of reinforcement.

        Returns:
            bool: True if the shear reinforcement is sufficient, False otherwise
        """
        d = self.get_type()
        print("***", d)
        if (
            (d[ShearRebarType.SHEAR_REBAR_VERTICAL_STIRRUP] < 2)
            and (d[ShearRebarType.SHEAR_REBAR_INCLINED_STIRRUP] < 2)
            and (d[ShearRebarType.SHEAR_REBAR_BENTUP_SINGLE] < 2)
            and (d[ShearRebarType.SHEAR_REBAR_BENTUP_SERIES] < 2)
        ):
            return True
        else:
            return False

    def __repr__(self):
        s = ""
        for sh_reinf in self.shear_reinforcement:
            s += f"{sh_reinf}\n"
        return s


@dataclass(frozen=True)
class LateralTie:
    """Class to represent lateral ties in reinforced concrete columns.

    Attributes:
        rebar (Rebar): The type of reinforcement bar used for the lateral ties
        bar_dia (int): Diameter of the lateral tie bar
        spacing (float): Spacing between the lateral ties
    """

    rebar: Rebar
    bar_dia: int
    spacing: float

    def __repr__(self):
        s = f"Lateral Ties: {self.rebar} - {self.bar_dia} @ {self.spacing:.0f}"
        return s
