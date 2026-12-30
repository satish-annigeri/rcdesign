"""Shape of the concrete in a section, described as rectangular strips.

A rectangular section is one strip, and a flanged section is two. The forces in the concrete are calculated for each strip
by the same function, :func:`rcdesign.is456.analysis.concrete_forces`, whatever the shape of the section is.

Depths are in mm, and are measured from the compression edge of the section.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Tuple


class FlangePosition(StrEnum):
    """Edge of a flanged section that the flange is at. A string can be used instead, such as ``"bottom"``"""

    TOP = "top"
    BOTTOM = "bottom"

    @property
    def opposite(self) -> "FlangePosition":
        """Position of the flange when the section is turned upside down"""
        return FlangePosition.BOTTOM if self == FlangePosition.TOP else FlangePosition.TOP


class Edge(StrEnum):
    """Horizontal edge of a section. It is equal to the string, as in ``edge == "top"``"""

    TOP = "top"
    BOTTOM = "bottom"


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


def flanged(
    bw: float, D: float, bf: float, Df: float, flange_position: FlangePosition = FlangePosition.TOP
) -> Tuple[Strip, ...]:
    """A flanged section with compression at the top, so that a flange at the top is at the compression edge, and one at the
    bottom is at the tension edge. The strips are the web of breadth ``bw``, over the full depth ``D``, and the flange
    outside the web, of breadth ``bf - bw`` and depth ``Df``"""
    top = 0.0 if FlangePosition(flange_position) == FlangePosition.TOP else D - Df
    return (Strip("Web", bw, 0.0, D), Strip("Flange", bf - bw, top, top + Df))
