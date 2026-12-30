"""Shape of a section as strips, and the force routine that serves all shapes"""

from dataclasses import asdict, replace

import pytest

from rcdesign.is456.analysis import concrete_forces, total
from rcdesign.is456.section import BeamSection, FlangedBeamSection, RectBeamSection
from rcdesign.is456.shape import Strip, flanged, rectangular
from rcdesign.is456.stressblock import LSMStressBlock
from tests.test_reference_results import FE415, M20, column, flanged_na_in_web, rect_doubly

CSB = LSMStressBlock()


def force_moment(strips, xu, D=600):
    return total(concrete_forces(strips, CSB.strain_profile(xu, D), CSB, M20))


def test_strips_of_sections():
    assert rect_doubly().strips == rectangular(230, 450) == (Strip("Concrete", 230, 0, 450),)
    assert column(FE415, 450).strips == rectangular(230, 450)
    assert flanged_na_in_web().strips == flanged(250, 600, 700, 100)
    assert flanged(250, 600, 700, 100) == (Strip("Web", 250, 0, 600), Strip("Flange", 450, 0, 100))


@pytest.mark.parametrize(
    "xu, x1, x2",
    [(50, 0, 0), (100, 0, 0), (150, 0, 50), (300, 0, 200), (500, 200, 400)],
)
def test_part_of_strip_in_compression(xu, x1, x2):
    assert Strip("", 1, 100, 300).compressed(xu) == (x1, x2)


@pytest.mark.parametrize("xu", [0, 50, 100, 250, 600, 700, 3000])
def test_result_does_not_depend_on_how_the_shape_is_divided(xu):
    whole = force_moment(rectangular(250, 600), xu)
    layers = [Strip("", 250, top, top + 100) for top in range(0, 600, 100)]
    side_by_side = [Strip("", 100, 0, 600), Strip("", 150, 0, 600)]
    assert force_moment(layers, xu) == pytest.approx(whole)
    assert force_moment(side_by_side, xu) == pytest.approx(whole)

    # The full breadth of the flange, and the web below it
    tee = [Strip("", 700, 0, 100), Strip("", 250, 100, 600)]
    assert force_moment(tee, xu) == pytest.approx(force_moment(flanged(250, 600, 700, 100), xu))


def test_force_in_tee_by_hand():
    """Neutral axis at 7/3 of the depth of the flange, so that the strain is 0.002 at the bottom of the flange, and all
    of the flange is at the design stress"""
    xu = 100 * 7 / 3
    web, flange = concrete_forces(flanged(250, 600, 700, 100), CSB.strain_profile(xu, 600), CSB, M20)
    assert (web.F, web.M) == pytest.approx((17 / 21 * M20.fd * 250 * xu, 139 / 294 * M20.fd * 250 * xu**2))
    assert (flange.F, flange.M) == pytest.approx((M20.fd * 450 * 100, M20.fd * 450 * 100 * (xu - 50)))


def test_flanged_section_is_not_a_rectangular_section():
    rect, tee = rect_doubly(), flanged_na_in_web()
    assert isinstance(rect, BeamSection) and isinstance(tee, BeamSection)
    assert not isinstance(tee, RectBeamSection)
    assert tee.b == tee.bw
    assert "b" not in asdict(tee)
    with pytest.raises(TypeError):
        BeamSection()


@pytest.mark.parametrize("xu", [60, 200, 380])
def test_flange_as_wide_as_web_is_a_rectangular_section(xu):
    r = rect_doubly()
    t = FlangedBeamSection(r.b, r.D, r.b, 100, r.csb, r.conc, r.long_steel, r.shear_steel, r.clear_cover)
    assert t.F_M(xu) == r.F_M(xu)
    assert t.Vu(xu) == r.Vu(xu)
    wide = replace(t, bf=1000)
    in_flange = replace(r, b=1000)
    assert (wide.C(xu) == pytest.approx(in_flange.C(xu))) == (xu <= 100)


@pytest.mark.parametrize("section", [rect_doubly, flanged_na_in_web])
def test_neutral_axis_outside_beam_is_an_error(section):
    sec = section()
    assert sec.C(sec.D)[0] > 0
    with pytest.raises(ValueError, match="outside the beam section"):
        sec.analyse(xu=sec.D + 1)


def test_flange_row_of_report_has_the_breadth_that_its_force_is_for():
    sec = flanged_na_in_web()
    res = sec.analyse(xu=200)
    lines = res.report().splitlines()
    assert "Web: 250 x 600, Flange: 700 x 100" in lines[0]
    start = next(i for i, line in enumerate(lines) if "Breadth" in line) + 2
    for line, part, depth in zip(lines[start:], res.concrete, (600, 100)):
        assert [float(v) for v in line.split()[1:3]] == [part.b, depth]
        assert line.endswith(f"{part.F / 1e3:8.2f} {part.M / 1e6:8.2f}")
