"""Distribution of strain over the depth of a section, as per IS 456:2000 clauses 38.1 and 39.1.

This is the only place where the strain profile is defined. The concrete, the layers of bars and the reports all take
their strains from it. Strains are positive in compression, and distances are measured from the neutral axis, positive
towards the compression edge.
"""

from dataclasses import dataclass


def linear_strain(x: float, x_ref: float, ec_ref: float) -> float:
    """Strain at distance ``x`` from the neutral axis, if it is ``ec_ref`` at the distance ``x_ref``. Plane sections
    remain plane, so strain is proportional to the distance from the neutral axis"""
    return ec_ref / x_ref * x


def fixed_point(xu: float, D: float, ecmax: float, ecy: float, ecu: float) -> tuple[float, float]:
    """Point of the section where the strain is known, as its distance from the neutral axis and its strain

    - Neutral axis within the section: the strain is ``ecmax`` at the compression edge.
    - Neutral axis outside the section: the strain is ``ecy`` at the depth ``(1 - ecy / ecu) * D`` from the compression
      edge, which is ``3/7 * D`` for the strains in IS 456. This is the same as the rule in clause 39.1, that the strain
      at the compression edge is 0.0035 less 0.75 times the strain at the least compressed edge. For other values of
      ``ecy`` and ``ecu``, 0.0035 becomes ``ecu`` and 0.75 becomes ``(ecu - ecy) / ecy``. The strain at the compression
      edge is then ``ecu`` when the neutral axis is at the far edge, and ``ecy`` under pure axial compression.

    If ``ecu`` is less than ``ecy``, the concrete reaches ``ecu`` first, so the strain at the compression edge remains
    ``ecu`` for all positions of the neutral axis outside the section.
    """
    if xu <= D:
        return xu, ecmax
    if ecu <= ecy:
        return xu, ecu
    return xu - (1 - ecy / ecu) * D, ecy


@dataclass(frozen=True)
class StrainProfile:
    """Straight line distribution of strain over the depth of a section, at the limit state of collapse.

    It is usually obtained from :meth:`LSMStressBlock.strain_profile()
    <rcdesign.is456.stressblock.LSMStressBlock.strain_profile>`, which supplies the strains ``ecy`` and ``ecu``.

    Attributes:
        xu (float): Depth of the neutral axis from the compression edge
        D (float): Depth of the section
        x_ref (float): Distance from the neutral axis of the point where the strain is known
        ec_ref (float): Strain at that point
    """

    xu: float
    D: float
    x_ref: float
    ec_ref: float

    @property
    def unstressed(self) -> bool:
        """True if there is no strain anywhere in the section"""
        return self.xu == 0 or self.ec_ref == 0

    @property
    def ecmax(self) -> float:
        """Strain at the compression edge"""
        return self.at(self.xu)

    @property
    def ecmin(self) -> float:
        """Strain at the opposite edge, negative if it is in tension"""
        return self.at(self.xu - self.D)

    def at(self, x: float) -> float:
        """Strain at distance ``x`` from the neutral axis"""
        if self.unstressed:
            return 0.0
        if x == self.x_ref:  # Without round-off, which could make it more than ecu
            return self.ec_ref
        return linear_strain(x, self.x_ref, self.ec_ref)

    def x_at(self, ec: float) -> float:
        """Distance from the neutral axis at which the strain is ``ec``. The point can be outside the section"""
        return ec / self.ec_ref * self.x_ref
