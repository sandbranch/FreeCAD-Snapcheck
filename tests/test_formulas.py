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


# ------------------------------------------------------ annular snap joints

def test_annular_factor_bayer_example_value():
    """Bayer lamp cover: d0/d = 205/200 = 1.025 gives X_N = 1.7e-3."""
    assert f.annular_factor_hub(1.025) == pytest.approx(1.7e-3, abs=0.02e-3)


def test_annular_factor_against_bayer_fig_27():
    # read off Fig. 27 (Bayer US p. 22): X_N about 0.030 at d0/d = 1.2 and
    # about 0.275 at 3.0; X_W about 0.035 at d/di = 1.2 and 0.22 at 1.8
    assert f.annular_factor_hub(1.2) == pytest.approx(0.030, abs=0.003)
    assert f.annular_factor_hub(3.0) == pytest.approx(0.275, abs=0.01)
    assert f.annular_factor_shaft(1.2) == pytest.approx(0.035, abs=0.003)
    assert f.annular_factor_shaft(1.8) == pytest.approx(0.22, abs=0.01)
    assert f.annular_factor_shaft(math.inf) == pytest.approx(0.62 / 0.65)
    with pytest.raises(ValueError):
        f.annular_factor_hub(1.0)


def test_annular_bayer_lamp_cover_example():
    """Bayer US/DE annular example: Makrolon PC lamp cover, d = 200 mm,
    t = 2.5 mm both parts, undercut 2 x 1 mm, parts of equal stiffness so
    each deflects 1 mm: eps = 0.5 %, Es = 2200 MPa, X_N = 1.7e-3,
    P = 748 N, mu = 0.6, effective a = 30 deg, W = 1346 N."""
    # the guide's own steps, with its rounded X
    assert f.annular_force(1.0, 200, 2200, 1.7e-3) == pytest.approx(748)
    assert f.mating_force(748, 0.6, 30) == pytest.approx(1346, rel=0.002)
    # through check_annular, hub only flexible with its 1 mm share
    r = f.check_annular(200, 1.0, "PC", hub_outer=205, modulus=2200,
                        angle_deg=30, mu=0.6)
    assert r.strain == pytest.approx(0.005)
    assert r.verdict == f.PASS
    assert r.force == pytest.approx(748, rel=0.01)
    assert r.mating_force == pytest.approx(1346, rel=0.01)


def test_annular_both_elastic_splits_undercut():
    # nearly equal walls: about half the 2 mm undercut each, as the guide says
    r = f.check_annular(200, 2.0, "PC", flexible="both", hub_outer=205,
                        shaft_inner=195, modulus=2200)
    assert r.part_deflection == pytest.approx(1.0, abs=0.05)
    assert r.force == pytest.approx(748, rel=0.03)
    # unknown stiffness: equal split with a warning
    r = f.check_annular(200, 2.0, "PC", flexible="both")
    assert r.part_deflection == pytest.approx(1.0)
    assert r.warnings and r.force is None
    # each part may take eps_pm * d, so the total undercut doubles
    assert r.permissible_undercut == pytest.approx(2 * 0.04 * 200)


def test_annular_rigid_partner_and_remote_groove():
    r = f.check_annular(20, 0.5, "PP")
    assert r.strain == pytest.approx(0.025)
    assert r.permissible_undercut == pytest.approx(0.06 * 20)
    assert f.annular_remote_distance(200, 2.5) == pytest.approx(1.8 * math.sqrt(500))
    near = f.check_annular(200, 1.0, "PC", hub_outer=205, modulus=2200)
    far = f.check_annular(200, 1.0, "PC", hub_outer=205, modulus=2200,
                          position_factor=f.ANNULAR_REMOTE_FACTOR)
    assert far.force == pytest.approx(3 * near.force)
    assert "not FEA" in f.format_annular(far, "PC", False)


# ------------------------------------------------------ torsion snap joints

def test_torsion_relations():
    assert f.permissible_shear_strain(0.04) == pytest.approx(0.054)
    assert f.shear_modulus(1500) == pytest.approx(1500 / 2.7)
    phi = f.permissible_twist(0.054, 5, 2)
    assert f.torsion_shear_strain(phi, 5, 2) == pytest.approx(0.054)


def test_torsion_bayer_de_rocker_example():
    """Bayer ATI 1119 (2000) section 3.2, Makrolon 2805 rocker: two bars
    d = 4 mm (r = 2), l = 5 mm, l1 = 15, l2 = 30 mm, undercut y1 = 2.0 mm,
    Es = 1500 MPa, G = 560 MPa, eps_pm = 4 %. Guide: sin(phi) = 0.133,
    phi = 7.7 deg, gamma = 5.4 % (= permissible), Q2 = 25 N."""
    phi = f.twist_angle(2.0, 15)
    assert math.sin(math.radians(phi)) == pytest.approx(0.133, abs=0.0005)
    assert phi == pytest.approx(7.7, abs=0.05)
    gamma = f.torsion_shear_strain(phi, 5, 2)
    assert gamma == pytest.approx(0.054, abs=0.001)
    assert f.torsion_force(0.054, 560, 2, 30, bars=2) == pytest.approx(25, abs=0.5)
    r = f.check_torsion(5, 2, 15, 2.0, "PC", lever_2=30, modulus=1500)
    assert r.allowable == pytest.approx(0.054)
    assert r.utilization == pytest.approx(1.0, abs=0.02)
    assert r.verdict in (f.MARGINAL, f.PASS)
    assert r.force == pytest.approx(25, abs=0.5)
    assert r.permissible_deflection == pytest.approx(2.0, abs=0.05)
    text = f.format_torsion(r, "PC", False)
    assert "not FEA" in text and "7.66 deg" in text


def test_torsion_single_bar_halves_force():
    two = f.check_torsion(5, 2, 15, 1.0, "PC", modulus=1500)
    one = f.check_torsion(5, 2, 15, 1.0, "PC", modulus=1500, bars=1)
    assert one.force == pytest.approx(two.force / 2)
    with pytest.raises(ValueError):
        f.twist_angle(20, 15)


# ------------------------------------------------------ material presets

def test_every_preset_names_its_source():
    for m in f.MATERIALS.values():
        assert m.source.split()[0] in ("BAYER-DE", "BAYER-US", "DUPONT"), m
        assert 0 < m.allowable_strain < 0.5
        if m.repeated_strain is not None:
            assert m.repeated_strain < m.allowable_strain


def test_bayer_us_table_2_presets():
    assert f.MATERIALS["PC+ABS (Bayblend)"].allowable_strain == 0.025
    assert f.MATERIALS["PC blend (Makroblend)"].allowable_strain == 0.035
    assert f.MATERIALS["PC-GF10 (Makrolon 10 % glass)"].allowable_strain == 0.022
    assert f.MATERIALS["PC-GF20 (Makrolon 20 % glass)"].allowable_strain == 0.020
    # Bayer example II: Bayblend, frequent separation, 0.6 x 2.5 % = 1.5 %
    assert f.allowable_strain("PC+ABS (Bayblend)", repeated=True) == pytest.approx(0.015)


def test_dupont_table_9_04_presets_use_their_own_frequent_values():
    assert f.allowable_strain("POM-H (Delrin 100)") == 0.08
    assert f.allowable_strain("POM-H (Delrin 100)", repeated=True) == 0.02
    assert f.allowable_strain("PA66 (Zytel 101, 50 % RH)", repeated=True) == 0.03
    assert f.allowable_strain("PA66-GF (Zytel GR, dry)") == 0.008  # low end of 0.8-1.2
    assert f.allowable_strain("TPC-ET (Hytrel)", repeated=True) == 0.10
    r = f.check_cantilever(length=20, thickness=2, width=8, deflection=1,
                           material="PET-GF (Rynite)", repeated=True)
    assert r.allowable == 0.005
    assert "value from the source" in f.format_result(r, "PET-GF (Rynite)", True)


def test_bayer_us_table_3_friction_added():
    assert f.MATERIALS["PE"].mu_same == (0.40, 0.50)  # 0.20-0.25 x 2.0
    assert f.MATERIALS["PS"].mu_same == pytest.approx((0.48, 0.60))
    assert f.MATERIALS["PBT"].mu_same is None
