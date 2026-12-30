"""Shape of the concrete in a section, described as rectangular strips.

A rectangular section is one strip, and a flanged section is two. The forces in the concrete are calculated for each strip
by the same function, :func:`rcdesign.is456.analysis.concrete_forces`, whatever the shape of the section is.

Depths are in mm, and are measured from the compression edge of the section.
"""

from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class Strip:
    """A rectangular strip of concrete, whose breadth is parallel to the neutral axis

    Attributes:
        label (str): Name of the strip, such as "Web"
        b (float): Breadth
        top (float): Depth of the edge nearest the compression edge of the section
        bottom (float): Depth of the edge farthest from the compression edge of the section
    """

    label: str
    b: float
    top: float
    bottom: float

    def compressed(self, xu: float) -> Tuple[float, float]:
        """Distances from the neutral axis to the near and far edges of the part of the strip in compression, when the
        neutral axis is at the depth ``xu``. Both are zero if no part of the strip is in compression"""
        return max(0.0, xu - self.bottom), max(0.0, xu - self.top)


def rectangular(b: float, D: float) -> Tuple[Strip, ...]:
    """A rectangular section of breadth ``b`` and depth ``D``"""
    return (Strip("Concrete", b, 0.0, D),)


def flanged(bw: float, D: float, bf: float, Df: float) -> Tuple[Strip, ...]:
    """A flanged section, with the flange at the compression edge. The strips are the web of breadth ``bw``, over the full
    depth ``D``, and the flange outside the web, of breadth ``bf - bw`` and depth ``Df``"""
    return (Strip("Web", bw, 0.0, D), Strip("Flange", bf - bw, 0.0, Df))
