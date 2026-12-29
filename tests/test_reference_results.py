"""Reference results for rectangular, flanged and column sections

The numbers were recorded when the stress block was integrated symbolically using SymPy. They are
not taken from a design handbook. They are here to show up any change in results when the way of
calculating them changes.
"""

import pytest

from rcdesign.is456.concrete import Concrete
from rcdesign.is456.rebar import LateralTie, RebarGroup, RebarHYSD, RebarLayer, ShearRebarGroup, Stirrups
from rcdesign.is456.section import FlangedBeamSection, RectBeamSection, RectColumnSection
from rcdesign.is456.stressblock import LSMStressBlock

REL_TOL = 1e-9

M20 = Concrete("M20", 20)
FE415 = RebarHYSD("Fe 415", 415)
FE500 = RebarHYSD("Fe 500", 500)


def stirrups():
    return ShearRebarGroup([Stirrups(FE415, 2, 8, 150)])


def rect_singly():
    steel = RebarGroup([RebarLayer(FE415, [20, 16, 20], -35)])
    return RectBeamSection(230, 450, LSMStressBlock(), M20, steel, stirrups(), 25)


def rect_doubly():
    c1 = RebarLayer(FE415, [16, 16], 35)
    t1 = RebarLayer(FE415, [16, 16, 16], -35)
    t2 = RebarLayer(FE415, [16, 16], -70)
    return RectBeamSection(230, 450, LSMStressBlock(), M20, RebarGroup([c1, t1, t2]), stirrups(), 25)


def flanged_na_in_flange():
    steel = RebarGroup([RebarLayer(FE415, [20, 20, 20], -35)])
    return FlangedBeamSection(230, 450, 1000, 150, LSMStressBlock(), M20, steel, stirrups(), 25)


def flanged_na_in_web():
    c1 = RebarLayer(FE415, [16, 16], 35)
    t1 = RebarLayer(FE415, [25, 25, 25], -40)
    t2 = RebarLayer(FE415, [25, 25, 25], -90)
    return FlangedBeamSection(250, 600, 700, 100, LSMStressBlock(), M20, RebarGroup([c1, t1, t2]), stirrups(), 25)


def column(steel, D):
    L1 = RebarLayer(steel, [16, 16, 16], 50)
    L2 = RebarLayer(steel, [16, 16], D / 2)
    L3 = RebarLayer(steel, [16, 16, 16], -50)
    return RectColumnSection(230, D, LSMStressBlock(), M20, RebarGroup([L1, L2, L3]), LateralTie(steel, 8, 150), 42)


# section, ecmax, xu (mm), Mu (Nmm)
BEAMS = [
    (rect_singly, 0.0035, 179.94221161251255, 101806297.70412451),
    (rect_singly, 0.0025, 194.08226044337115, 99173752.98322636),
    (rect_singly, 0.0018, 204.9468373817531, 90030572.82363528),
    (rect_doubly, 0.0035, 136.21019309778887, 127872548.02194154),
    (rect_doubly, 0.0025, 155.85144453035883, 126441819.88758019),
    (rect_doubly, 0.0018, 175.90118543530076, 117861539.64752917),
    (flanged_na_in_flange, 0.0035, 47.03035076236123, 134492676.6577541),
    (flanged_na_in_flange, 0.0025, 51.916620971437716, 134243839.4678693),
    (flanged_na_in_flange, 0.0018, 60.432045575218496, 133561023.54738608),
    (flanged_na_in_web, 0.0035, 279.9986038860538, 476510151.6102754),
    (flanged_na_in_web, 0.0025, 281.30381602784155, 455846430.0510017),
    (flanged_na_in_web, 0.0018, 283.178679651779, 412184328.7980902),
]

# grade of steel, D (mm), k = xu / D, Pu (N), Mu about the centroidal axis (Nmm)
COLUMNS = [
    (FE415, 450, 0.2, -37661.092847109394, 96869941.4105502),
    (FE415, 450, 0.4, 214542.6087080833, 118597869.11804149),
    (FE415, 450, 0.7, 695540.944574119, 105539553.18740574),
    (FE415, 450, 1.0, 1124900.363471761, 56942944.603757925),
    (FE415, 450, 1.05, 1167227.2997610313, 49847869.17859906),
    (FE415, 450, 1.5, 1337535.8356284655, 20474458.469197024),
    (FE415, 450, 5.0, 1430683.2650559566, 2090253.7482349447),
    (FE500, 600, 0.2, -15980.785446924914, 170858037.14890334),
    (FE500, 600, 0.4, 310423.4209447522, 206433591.7462736),
    (FE500, 600, 0.7, 895266.4332331425, 182611233.3182417),
    (FE500, 600, 1.0, 1419359.910147946, 104601632.01929356),
    (FE500, 600, 1.05, 1471726.8414897763, 92659408.35990825),
    (FE500, 600, 1.5, 1675372.6643196584, 42700289.835823454),
    (FE500, 600, 5.0, 1808353.6644817432, 5463667.482719809),
]


@pytest.mark.parametrize("section, ecmax, xu, Mu", BEAMS)
def test_beam(section, ecmax, xu, Mu):
    _xu, _Mu = section().analyse(ecmax)
    assert _xu == pytest.approx(xu, rel=REL_TOL)
    assert _Mu == pytest.approx(Mu, rel=REL_TOL)


@pytest.mark.parametrize("steel, D, k, Pu, Mu", COLUMNS)
def test_column(steel, D, k, Pu, Mu):
    _Pu, _Mu = column(steel, D).C_M(k * D)
    assert _Pu == pytest.approx(Pu, rel=REL_TOL)
    assert _Mu == pytest.approx(Mu, rel=REL_TOL)
