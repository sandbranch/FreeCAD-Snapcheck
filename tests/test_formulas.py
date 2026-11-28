"""Tests for snapcheck.formulas, including worked examples from the guides."""

import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from snapcheck import formulas as f  # noqa: E402


# ------------------------------------------------------ deflection constant

def test_uniform_constant_is_two_thirds():
    assert f.deflection_constant() == pytest.approx(2 / 3, rel=1e-9)


def test_thickness_taper_to_half_matches_bayer_1_09():
    assert f.deflection_constant(h_ratio=0.5) == pytest.approx(1.09, abs=0.005)


def test_width_taper_to_quarter_matches_0_86():
    assert f.deflection_constant(b_ratio=0.25) == pytest.approx(0.86, abs=0.005)


def test_thickness_taper_closed_form():
    r = 0.4
    k = 1 - r
    closed = 2 * (math.log(1 / r) - 2 * k + (1 - r * r) / 2) / k ** 3
    assert f.deflection_constant(h_ratio=r) == pytest.approx(closed, rel=1e-9)


def test_bad_taper_rejected():
    with pytest.raises(ValueError):
        f.deflection_constant(h_ratio=0)


# ------------------------------------------------------ basic relations

def test_strain_and_deflection_are_inverse():
    y = f.permissible_deflection(0.03, 20, 2)
    assert f.strain_from_deflection(y, 20, 2) == pytest.approx(0.03)


def test_root_stress_equals_modulus_times_strain():
    p = f.deflection_force(10, 2, 20, 2000, 0.02)
    assert f.root_stress(p, 20, 10, 2) == pytest.approx(2000 * 0.02)


def test_mating_factor_is_tan_of_angle_sum():
    mu, a = 0.4, 25
    expected = math.tan(math.radians(a) + math.atan(mu))
    assert f.mating_factor(mu, a) == pytest.approx(expected)


def test_self_locking_gives_infinite_mating_force():
    assert f.mating_force(10, 1.0, 50) == math.inf


def test_repeated_assembly_uses_60_percent():
    assert f.allowable_strain("PC", repeated=True) == pytest.approx(0.024)


def test_material_presets_from_bayer_de_table():
    assert f.MATERIALS["ABS"].allowable_strain == 0.025
    assert f.MATERIALS["PP"].allowable_strain == 0.06
    assert f.MATERIALS["PA (dry, as moulded)"].allowable_strain == 0.04
    assert f.MATERIALS["PA (conditioned)"].allowable_strain == 0.06


def test_verdict_bands():
    assert f.verdict(0.010, 0.025) == f.PASS
    assert f.verdict(0.022, 0.025) == f.MARGINAL
    assert f.verdict(0.026, 0.025) == f.FAIL


def test_fillet_advice():
    assert "C = 2.0" in f.fillet_advice(0.2, 2.0)
    assert "sharp corner" in f.fillet_advice(0.0, 2.0)
    w = f.fillet_advice(0.4, 2.0)
    assert "half the thickness" in w and "about 2.2" in w  # R/t 0.2 on the chart
    assert f.fillet_advice(1.0, 2.0) is None
    assert f.fillet_advice(None, 2.0) is None


def test_notch_factor_dupont():
    # DuPont Module I: C = 2.0 for poorly rounded corners, 1.0 filleted;
    # threshold is the Bayer minimum radius 0.015 in
    assert f.MIN_ROOT_RADIUS_MM == pytest.approx(0.381)
    assert f.notch_factor(0.0) == 2.0
    assert f.notch_factor(0.38) == 2.0
    assert f.notch_factor(0.39) == 1.0
    assert f.notch_factor(None) == 1.0


def test_chart_stress_concentration():
    # DuPont Fig. 3.07 / Bayer Fig. 9: about 1.5 at R/T = 0.6, the point
    # beyond which Bayer says only a marginal reduction occurs
    assert f.chart_stress_concentration(0.6) == pytest.approx(1.5, abs=0.03)
    assert f.chart_stress_concentration(0.55) == pytest.approx(1.535, abs=0.01)
    assert f.chart_stress_concentration(0.05) is None
    assert f.chart_stress_concentration(3.0) == pytest.approx(1.3)


def test_sharp_root_doubles_strain_not_force():
    kw = dict(length=20, thickness=2, width=8, deflection=1.0, material="PP",
              modulus=1200)
    fil = f.check_cantilever(root_radius=1.0, **kw)
    sharp = f.check_cantilever(root_radius=0.0, **kw)
    assert fil.notch_factor == 1.0 and sharp.notch_factor == 2.0
    assert sharp.strain == pytest.approx(2 * fil.strain)
    assert sharp.nominal_strain == pytest.approx(fil.strain)
    assert sharp.stress == pytest.approx(2 * fil.stress)
    assert sharp.force == pytest.approx(fil.force)
    assert sharp.permissible_deflection == pytest.approx(fil.permissible_deflection / 2)
    text = f.format_result(sharp, "PP", False)
    assert "nominal x C 2.0" in text
    # explicit override
    assert f.check_cantilever(root_radius=0.0, notch=1.0, **kw).strain == \
        pytest.approx(fil.strain)


def test_nonpositive_dimension_rejected():
    with pytest.raises(ValueError):
        f.strain_from_deflection(1, 0, 2)


# ------------------------------------------------------ published examples

def test_bayer_us_example_I_makrolon_hook():
    """Bayer 'Snap-Fit Joints for Plastics', calculation example I.

    PC, l = 19, b = 9.5, y = 2.4 mm, a = 30 deg, design 2 (h to h/2).
    Design strain 2 % (half of 4 %). Guide: h = 3.28 mm, P = 32.5 N with
    Es = 1815 MPa, factor 1.8 at mu = 0.6, W = 58.5 N.
    """
    k = 1.09  # the guide's rounded constant
    h = f.thickness_for_strain(0.02, 19, 2.4, k=k)
    assert h == pytest.approx(3.28, abs=0.005)
    p = f.deflection_force(9.5, 3.28, 19, 1815, 0.02)
    assert p == pytest.approx(32.5, abs=0.05)
    assert f.mating_factor(0.6, 30) == pytest.approx(1.8, abs=0.005)
    assert f.mating_force(32.5, 0.6, 30) == pytest.approx(58.5, abs=0.1)


def test_bayer_us_example_I_through_check_cantilever():
    r = f.check_cantilever(length=19, thickness=3.28, width=9.5, deflection=2.4,
                           material="PC", modulus=1815, angle_deg=30, mu=0.6,
                           h_ratio=0.5)
    # Integrated K = 1.0904 vs the guide's 1.09, so strain is 2.0 % to 3 digits.
    assert r.strain == pytest.approx(0.02, abs=0.0002)
    assert r.utilization == pytest.approx(0.5, abs=0.01)
    assert r.verdict == f.PASS
    assert r.force == pytest.approx(32.5, rel=0.01)
    assert r.mating_force == pytest.approx(58.5, rel=0.01)


def test_bayer_de_example_novodur_abs():
    """Bayer ATI 1119 d,e (2000), section 2.2: Novodur P2H-AT ABS arm.

    l = 20, b = 10, f = 2.2 mm, design strain 1.25 % (half of 2.5 %),
    constant 1.2 as printed, Es = 2400 MPa, mu = 0.69, a = 30 deg.
    Guide: h0 = 2.7 mm, Q = 18 N, F = 38 N.
    """
    h0 = f.thickness_for_strain(0.0125, 20, 2.2, k=1.2)
    assert h0 == pytest.approx(2.7, abs=0.05)
    p = f.deflection_force(10, 2.7, 20, 2400, 0.0125)
    assert p == pytest.approx(18, abs=0.5)
    assert f.mating_force(p, 0.69, 30) == pytest.approx(38, abs=0.5)


def test_machine_design_basf_example_glass_pet():
    """Machine Design / BASF method, 30 % glass PET (inch units).

    L = 0.5, t = 0.1, b = 0.25 in, eps0 = 1.5 %, Q = 2, E = 1.3e6 psi,
    mu = 0.2, a = 30 deg. Article: Ymax = 0.050 in, P = 8.1 lb, W = 7.1 lb.
    """
    y = f.permissible_deflection(0.015, 0.5, 0.1, k=1 / 1.5, q=2.0)
    assert y == pytest.approx(0.050, abs=0.0005)
    p = f.deflection_force(0.25, 0.1, 0.5, 1.3e6, 0.015, q=2.0)
    assert p == pytest.approx(8.1, abs=0.05)
    assert f.mating_force(p, 0.2, 30) == pytest.approx(7.1, abs=0.05)


def test_check_cantilever_fail_and_warnings():
    r = f.check_cantilever(length=10, thickness=2, width=5, deflection=1.5,
                           material="ABS", root_radius=0.2)
    assert r.verdict == f.FAIL
    assert any("L/t" in w for w in r.warnings)
    assert any("C = 2.0" in w for w in r.warnings)
    assert r.notch_factor == 2.0
    assert r.force is None


def test_format_result_carries_caveat():
    r = f.check_cantilever(length=20, thickness=2, width=8, deflection=1.0,
                           material="PP", repeated=True, modulus=1200,
                           angle_deg=30)
    text = f.format_result(r, "PP", True)
    assert "not FEA" in text
    assert "60 %" in text
    assert r.mating_force is not None  # mu defaulted from PP preset
