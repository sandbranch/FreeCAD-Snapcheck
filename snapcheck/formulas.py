"""Hand-calculation formulas for snap-fit joints: cantilever, annular, torsion.

Pure Python, no FreeCAD dependency. Classical beam theory only: this is a
hand calc for screening a design, not FEA, and the published strain limits
are guide values, not datasheet guarantees for a particular grade.

Units: millimetres, newtons, megapascals (N/mm^2), degrees. Strains are
absolute (0.025 means 2.5 %).

Sources (all checked 2026-11-28)
--------------------------------
[BAYER-US]  Bayer MaterialScience / Covestro, "Snap-Fit Joints for Plastics:
            A Design Guide" (US edition, ATI 1119), mirrored at
            https://fab.cba.mit.edu/classes/S62.12/people/vernelle.noel/Plastic_Snap_fit_design.pdf
            Table 1: deflection y = K * eps * l^2 / h with K = 0.67 (uniform
            rectangle, design 1) and 1.09 (thickness tapering to h/2, design 2);
            deflection force P = (b h^2 / 6) * Es * eps / l.
            Mating force W = P * (mu + tan a) / (1 - mu tan a).
            Table 2: permissible short-term strain (single joining) and "for
            frequent separation and rejoining, use about 60% of these values".
            Calculation example I (Makrolon PC hook) is mirrored in the tests.
            Also: root radius should never be less than 0.015 in (0.38 mm).
            Section C torsion snap joints, section D annular snap joints
            (formulas for X_N, X_W and Fig. 27; lamp cover example mirrored
            in the tests), section E both parts elastic.
[BAYER-DE]  Bayer AG, "Schnappverbindungen und Federelemente aus Kunststoff /
            Snap Joints and Springs in Plastics", ATI 1119 d,e, 2000-09
            (A. Maszewski), mirrored at https://de.slideshare.net/mvez/bayer-snap-joints
            Table 1: guide values for permissible strain, once-only brief
            loading. Source of the MATERIALS presets below. Friction
            coefficients plastic/steel and identical partners. Section 2.2
            worked example (Novodur ABS), section 3.2 torsion rocker example
            (Makrolon 2805) and section 4.2 annular example are mirrored in
            the tests.
[MD]        Machine Design, "New equations make fastening plastic components
            a snap" (BASF method), https://www.machinedesign.com/archive/article/21818595/
            eps = 1.5 t Y / (L^2 Q) and P = b t^2 E eps / (6 L Q), where Q is a
            deflection magnification factor for wall compliance (Q = 1 for a
            rigid wall). 1/1.5 = 0.67, so with Q = 1 this is the Bayer formula.
            The 30 % glass PET worked example is mirrored in the tests.
[DUPONT]    DuPont, "General Design Principles for DuPont Engineering
            Polymers", Module I (2000), mirrored at
            https://academic.sun.ac.za/mad/catalogs/dfmguidelines/dupontgeneraldesignprinciples.pdf
            Fig. 9.17 (cantilevered lug): l runs from the base surface to the
            underside of the hook. Snap-fit stress sigma = C F l y / I with
            "C = 1,0 for filleted snap-fits, C = 2,0 for poorly rounded off
            corners at the critical cross section". Fig. 3.07: stress
            concentration factor against R/T for a cantilever; "fillet radius
            should equal one-half the wall thickness", "minimum recommended
            radius for corners is 0,5 mm". Table 9.04: allowable strains for
            lug type snap-fits, used once and used frequently.
[FICTIV]    Fictiv, "How to Design Snap Fit Components",
            https://www.fictiv.com/articles/how-to-design-snap-fit-components
            Same strain and mating force equations; root fillet about half the
            wall thickness.

Arm length l: in every figure that dimensions it, l runs from the surface
the arm grows out of to the point where the hook starts (the step to the
hook's retaining face), and the deflection force P is drawn there:
[BAYER-US] Fig. 8, Table 1 design 1 and Fig. 19 (example I), [DUPONT]
Fig. 9.17. Not to the ramp or the contact point further out. A longer l
would lower the computed strain (it goes with 1/l^2), so the guides'
convention is also the conservative one.

Root radius: [BAYER-US] says the radius "should not be less than 0.015 in.
in any instance" and shows little gain beyond R/h = 0.6 (Fig. 9); [BAYER-DE]
section 1.3.4 calls 0.5 mm favourable in practice; [DUPONT] recommends
R = T/2 and at least 0.5 mm. The published strain limits are used with the
nominal strain (C = 1 in [DUPONT] for a filleted root, no factor at all in
the Bayer examples), so a proper fillet adds no factor here. A root below
the Bayer minimum (including a sharp CAD corner, radius 0) gets the
[DUPONT] factor C = 2.0 on strain and stress.

Tapered beams: the constant K is computed here by integrating the
Euler-Bernoulli curvature along a beam whose thickness and/or width vary
linearly from root to tip. That reproduces 0.667 (uniform), 1.090
(thickness to 1/2, matches [BAYER-US] 1.09) and 0.855 (width to 1/4,
matches the 0.86 commonly quoted for Bayer design 3).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

HAND_CALC_CAVEAT = (
    "Hand calculation from classical beam theory and published guide values, "
    "not FEA. Check critical parts with FEA and with the datasheet of the "
    "actual grade, temperature and moisture state."
)

# Fraction of the single-assembly limit to use for frequent separation and
# rejoining [BAYER-US Table 2, BAYER-DE Table 1].
REPEATED_ASSEMBLY_FACTOR = 0.6

# Minimum root radius from [BAYER-US] ("not less than 0.015 in.").
MIN_ROOT_RADIUS_MM = 0.015 * 25.4

# [DUPONT] stress concentration factor C for a poorly rounded root corner.
SHARP_ROOT_FACTOR = 2.0

# [DUPONT] Fig. 3.07, stress concentration factor against R/T, digitised
# from the 300 dpi page (+-0.03). [BAYER-US] Fig. 9 shows the same curve.
# Reported for information only; see "Root radius" above.
_SCF_CHART = ((0.12, 2.85), (0.15, 2.51), (0.2, 2.20), (0.25, 2.00),
              (0.3, 1.86), (0.4, 1.68), (0.5, 1.57), (0.6, 1.50),
              (0.7, 1.45), (0.8, 1.41), (0.9, 1.39), (1.0, 1.37),
              (1.2, 1.33), (1.4, 1.30))


@dataclass(frozen=True)
class Material:
    name: str
    allowable_strain: float  # single, brief joining operation, absolute
    mu_steel: tuple[float, float] | None = None  # friction against steel
    mu_same: tuple[float, float] | None = None  # identical partners
    note: str = ""
    source: str = "BAYER-DE Table 1"  # where allowable_strain comes from
    repeated_strain: float | None = None  # frequent separation, if the source gives it


# Friction: [BAYER-DE] Table 2 (plastic/steel and identical partners) where
# it lists the polymer; marked "friction BAYER-US T3" where only [BAYER-US]
# Table 3 has it (steel range times the printed factor for identical
# partners). Where a source gives a range of strain, the lower end is used
# and the range is in the note.
_US3 = "friction BAYER-US Table 3"
_DP = "DUPONT Table 9.04 (grade named)"
_DPF = _DP + "; friction BAYER-DE Table 2 (polymer family)"
MATERIALS: dict[str, Material] = {
    m.name: m
    for m in (
        # [BAYER-DE] Table 1, once-only brief loading
        Material("PE", 0.08, (0.20, 0.25), (0.40, 0.50), "rigid PE",
                 "BAYER-DE Table 1; " + _US3),
        Material("PP", 0.06, (0.25, 0.30), (0.38, 0.45)),
        Material("PA (conditioned)", 0.06, (0.30, 0.40), (0.45, 0.60),
                 "nylon after moisture uptake"),
        Material("PA (dry, as moulded)", 0.04, (0.30, 0.40), (0.45, 0.60),
                 "nylon straight from the mould"),
        Material("POM", 0.06, (0.20, 0.35), (0.30, 0.53)),
        Material("PBT", 0.05, (0.35, 0.40), None, "",
                 "BAYER-DE Table 1; " + _US3 + " (no factor for PBT/PBT)"),
        Material("PC", 0.04, (0.45, 0.55), (0.54, 0.66)),
        Material("PC+ABS", 0.03),
        Material("ABS", 0.025, (0.50, 0.65), (0.60, 0.78)),
        Material("CAB", 0.025),
        Material("PVC", 0.02, (0.55, 0.60), (0.55, 0.60), "",
                 "BAYER-DE Table 1; " + _US3),
        Material("PS", 0.018, (0.40, 0.50), (0.48, 0.60), "",
                 "BAYER-DE Table 1; " + _US3),
        Material("PA6-GF (conditioned)", 0.020),
        Material("PA6-GF (dry, as moulded)", 0.015),
        Material("PC-GF", 0.018),
        Material("PBT-GF", 0.015),
        Material("ABS-GF", 0.012),
        # [BAYER-US] Table 2, single joining, 23 C
        Material("PC+ABS (Bayblend)", 0.025, note="value of the US guide",
                 source="BAYER-US Table 2"),
        Material("PC blend (Makroblend)", 0.035, source="BAYER-US Table 2"),
        Material("PC-GF10 (Makrolon 10 % glass)", 0.022,
                 source="BAYER-US Table 2"),
        Material("PC-GF20 (Makrolon 20 % glass)", 0.020,
                 source="BAYER-US Table 2"),
        # [DUPONT] Table 9.04, lug type snap-fits: used once / used frequently
        Material("POM-H (Delrin 100)", 0.08, (0.20, 0.35), (0.30, 0.53),
                 "frequent use 2-4 %", _DPF, 0.02),
        Material("POM-H (Delrin 500)", 0.06, (0.20, 0.35), (0.30, 0.53),
                 "frequent use 2-3 %", _DPF, 0.02),
        Material("PA66 (Zytel 101, dry)", 0.04, (0.30, 0.40), (0.45, 0.60),
                 "", _DPF, 0.02),
        Material("PA66 (Zytel 101, 50 % RH)", 0.06, (0.30, 0.40), (0.45, 0.60),
                 "", _DPF, 0.03),
        Material("PA66-GF (Zytel GR, dry)", 0.008, note="once 0.8-1.2 %, "
                 "frequent use 0.5-0.7 %", source=_DP, repeated_strain=0.005),
        Material("PA66-GF (Zytel GR, 50 % RH)", 0.015, note="once 1.5-2.0 %",
                 source=_DP, repeated_strain=0.010),
        Material("PET-GF (Rynite)", 0.010, source=_DP, repeated_strain=0.005),
        Material("PBT-GF (Crastin)", 0.012, source=_DP, repeated_strain=0.006),
        Material("TPC-ET (Hytrel)", 0.20, note="thermoplastic polyester "
                 "elastomer", source=_DP, repeated_strain=0.10),
    )
}


def allowable_strain(material: str | Material, repeated: bool = False) -> float:
    """Permissible strain. For frequent separation: the source's own value
    if it gives one ([DUPONT]), else 60 % of the single value ([BAYER-US])."""
    m = MATERIALS[material] if isinstance(material, str) else material
    if not repeated:
        return m.allowable_strain
    if m.repeated_strain is not None:
        return m.repeated_strain
    return m.allowable_strain * REPEATED_ASSEMBLY_FACTOR


def repeated_note(material: str | Material) -> str:
    m = MATERIALS.get(material) if isinstance(material, str) else material
    if m is not None and m.repeated_strain is not None:
        return " (frequent separation, value from the source)"
    return " (frequent separation, 60 % of the single value)"


# ---------------------------------------------------------------- geometry

def deflection_constant(h_ratio: float = 1.0, b_ratio: float = 1.0,
                        steps: int = 2000) -> float:
    """Constant K in y = K * eps * L^2 / h for a rectangular cantilever.

    h_ratio = tip thickness / root thickness, b_ratio = tip width / root
    width, both tapering linearly. eps is the outer-fibre strain at the root.
    Derivation: y = integral of curvature * lever arm; with M = P (L - x) and
    I = b h^3 / 12 this gives K = 2 * int_0^1 (1-s)^2 / (g_h^3 g_b) ds where
    g_h, g_b are the local thickness and width relative to the root.
    """
    if not (0 < h_ratio <= 1 and 0 < b_ratio <= 1):
        raise ValueError("taper ratios must be in (0, 1]")
    if steps % 2:
        steps += 1

    def f(s: float) -> float:
        gh = 1 - (1 - h_ratio) * s
        gb = 1 - (1 - b_ratio) * s
        return (1 - s) ** 2 / (gh ** 3 * gb)

    hstep = 1.0 / steps
    total = f(0.0) + f(1.0)
    for i in range(1, steps):
        total += (4 if i % 2 else 2) * f(i * hstep)
    return 2 * total * hstep / 3


# ---------------------------------------------------------------- formulas

def strain_from_deflection(y: float, length: float, thickness: float,
                           k: float = 2 / 3, q: float = 1.0) -> float:
    """Root strain for tip deflection y: eps = y h / (K L^2 Q)."""
    _positive(length=length, thickness=thickness, k=k, q=q)
    return y * thickness / (k * length ** 2 * q)


def permissible_deflection(strain: float, length: float, thickness: float,
                           k: float = 2 / 3, q: float = 1.0) -> float:
    """Tip deflection (undercut) that gives root strain eps: y = K eps L^2 Q / h."""
    _positive(length=length, thickness=thickness, k=k, q=q)
    return k * strain * length ** 2 * q / thickness


def thickness_for_strain(strain: float, length: float, deflection: float,
                         k: float = 2 / 3, q: float = 1.0) -> float:
    """Root thickness at which deflection y gives strain eps: h = K eps L^2 Q / y."""
    _positive(length=length, deflection=deflection, k=k, q=q)
    return k * strain * length ** 2 * q / deflection


def deflection_force(width: float, thickness: float, length: float,
                     modulus: float, strain: float, q: float = 1.0) -> float:
    """Force at the hook to deflect the arm: P = b h^2 Es eps / (6 L Q).

    modulus should be the secant modulus at the strain used [BAYER-US]. The
    expression depends only on root section and root strain, so it holds for
    tapered arms too.
    """
    _positive(width=width, thickness=thickness, length=length, q=q)
    return width * thickness ** 2 * modulus * strain / (6 * length * q)


def root_stress(force: float, length: float, width: float,
                thickness: float) -> float:
    """Bending stress at the root: sigma = 6 F L / (b t^2)."""
    _positive(length=length, width=width, thickness=thickness)
    return 6 * force * length / (width * thickness ** 2)


def mating_factor(mu: float, angle_deg: float) -> float:
    """(mu + tan a) / (1 - mu tan a) = tan(a + rho), rho = atan(mu)."""
    t = math.tan(math.radians(angle_deg))
    denom = 1 - mu * t
    if denom <= 0:
        # Self-locking: friction angle plus ramp angle reach 90 degrees.
        return math.inf
    return (mu + t) / denom


def mating_force(deflection_force_n: float, mu: float, angle_deg: float) -> float:
    """Push-on force W = P (mu + tan a) / (1 - mu tan a).

    Use the return angle a' instead of the lead angle for separation force.
    """
    return deflection_force_n * mating_factor(mu, angle_deg)


# ---------------------------------------------------------------- verdict

PASS, MARGINAL, FAIL = "PASS", "MARGINAL", "FAIL"


def verdict(strain: float, allowable: float, marginal_from: float = 0.8) -> str:
    """Compare strain with the allowable.

    FAIL above the published limit. MARGINAL from marginal_from (default
    80 %) up to the limit: a project choice, since the limits are guide
    values with scatter. Note that the Bayer worked examples design to 50 %
    of the permissible strain.
    """
    u = strain / allowable
    if u > 1.0:
        return FAIL
    if u > marginal_from:
        return MARGINAL
    return PASS


def chart_stress_concentration(r_over_t: float) -> float | None:
    """Stress concentration factor read from [DUPONT] Fig. 3.07.

    Linear interpolation of the digitised curve; None below R/T = 0.12,
    where the curve leaves the chart (above 2.9). Information only.
    """
    pts = _SCF_CHART
    if r_over_t < pts[0][0]:
        return None
    if r_over_t >= pts[-1][0]:
        return pts[-1][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= r_over_t <= x1:
            return y0 + (y1 - y0) * (r_over_t - x0) / (x1 - x0)
    return None  # not reached


def notch_factor(radius: float | None) -> float:
    """[DUPONT] C: 2.0 below the Bayer minimum radius (sharp), else 1.0.

    radius None (not known) counts as filleted, as before.
    """
    if radius is not None and radius < MIN_ROOT_RADIUS_MM:
        return SHARP_ROOT_FACTOR
    return 1.0


def fillet_advice(radius: float | None, thickness: float) -> str | None:
    """Return a warning string for a suspicious root fillet, else None.

    The 25 % threshold is a project choice: the chart factor is about 2.0
    there against about 1.5 at the R/t = 0.5 to 0.6 the guides recommend.
    """
    if radius is None:
        return None
    if radius < MIN_ROOT_RADIUS_MM:
        what = ("sharp corner" if radius == 0 else
                f"root radius {radius:.2f} mm, below the 0.38 mm (0.015 in) "
                "Bayer minimum")
        return (f"{what}: strain and stress multiplied by C = 2.0 as DuPont "
                "does for poorly rounded corners. Add a root fillet of about "
                "half the thickness (DuPont), at least 0.5 mm (DuPont, Bayer "
                "2000)")
    ratio = radius / thickness
    if ratio < 0.25:
        scf = chart_stress_concentration(ratio)
        chart = f" (peak factor about {scf:.1f} on the DuPont/Bayer chart)" if scf else ""
        return (f"root radius is {ratio:.0%} of thickness{chart}; aim for about "
                "half the thickness (DuPont; Bayer shows little gain beyond "
                "60 % and warns of sinks from thick sections)")
    return None


@dataclass
class Result:
    strain: float
    allowable: float
    utilization: float
    verdict: str
    k: float
    permissible_deflection: float
    nominal_strain: float = 0.0  # before the notch factor
    notch_factor: float = 1.0
    force: float | None = None
    stress: float | None = None
    mating_force: float | None = None
    warnings: list[str] = field(default_factory=list)


def check_cantilever(length: float, thickness: float, width: float,
                     deflection: float, material: str | Material,
                     repeated: bool = False, modulus: float | None = None,
                     angle_deg: float | None = None, mu: float | None = None,
                     h_ratio: float = 1.0, b_ratio: float = 1.0,
                     q: float = 1.0, root_radius: float | None = None,
                     marginal_from: float = 0.8,
                     notch: float | None = None) -> Result:
    """Run the full check for a rectangular cantilever snap arm.

    Force, stress and mating force are only computed when modulus is given;
    mating force additionally needs angle_deg (mu defaults to the upper
    identical-partner value of the material if known). notch is the
    stress concentration factor C applied to strain and stress; None takes
    it from root_radius (2.0 for a sharp root, else 1.0, see notch_factor).
    The deflection force is not scaled: C raises the local peak, not the
    beam's stiffness.
    """
    m = MATERIALS[material] if isinstance(material, str) else material
    k = deflection_constant(h_ratio, b_ratio)
    c = notch_factor(root_radius) if notch is None else notch
    eps0 = strain_from_deflection(deflection, length, thickness, k, q)
    eps = c * eps0
    allow = allowable_strain(m, repeated)
    res = Result(
        strain=eps, allowable=allow, utilization=eps / allow,
        verdict=verdict(eps, allow, marginal_from), k=k,
        permissible_deflection=permissible_deflection(allow / c, length,
                                                      thickness, k, q),
        nominal_strain=eps0, notch_factor=c,
    )
    if length / thickness < 10 and q == 1.0:
        res.warnings.append(
            f"L/t = {length / thickness:.1f} < 10: classical formulas lose "
            "accuracy for stubby arms (BASF/Machine Design); wall compliance "
            "not included")
    fw = fillet_advice(root_radius, thickness)
    if fw:
        res.warnings.append(fw)
    if modulus:
        res.force = deflection_force(width, thickness, length, modulus, eps0, q)
        # sigma = 6 P L / (b t^2), which equals Es * eps when Q = 1. With
        # Q > 1 part of P goes into the wall, so use Es * eps directly.
        res.stress = c * (root_stress(res.force, length, width, thickness)
                          if q == 1.0 else modulus * eps0)
        if angle_deg is not None:
            if mu is None and m.mu_same:
                mu = m.mu_same[1]
            if mu is not None:
                res.mating_force = mating_force(res.force, mu, angle_deg)
    return res


def format_result(r: Result, material: str, repeated: bool) -> str:
    lines = [
        f"SnapCheck: {r.verdict}",
        f"  material          {material}"
        f"{repeated_note(material) if repeated else ''}",
        f"  root strain       {r.strain:.2%} of allowable {r.allowable:.2%}"
        f"  ({r.utilization:.0%} used)",
    ]
    if r.notch_factor != 1.0:
        lines.append(f"                    = {r.nominal_strain:.2%} nominal"
                     f" x C {r.notch_factor:.1f} for the root corner")
    lines += [
        f"  max undercut      {r.permissible_deflection:.2f} mm at the allowable strain"
        f"  (K = {r.k:.3f})",
    ]
    if r.force is not None:
        lines.append(f"  deflection force  {r.force:.1f} N")
        lines.append(f"  root stress       {r.stress:.1f} MPa")
    if r.mating_force is not None:
        lines.append(f"  mating force      {r.mating_force:.1f} N")
    for w in r.warnings:
        lines.append(f"  warning: {w}")
    lines.append("  " + HAND_CALC_CAVEAT)
    return "\n".join(lines)


# ------------------------------------------------------- annular snap joints
#
# [BAYER-US] section D and [BAYER-DE] section 4. One part is assumed rigid:
# the flexible one takes the whole undercut y, strain eps = y / d, so the
# permissible undercut is y = eps_pm * d. Transverse (deflection) force for
# a groove near the end of the tube: P = y d Es X, with geometric factor
#   hub elastic, shaft rigid:  X_N = 0.62 sqrt((k-1)/(k+1)) / ((k^2+1)/(k^2-1) + nu), k = d0/d
#   shaft elastic, hub rigid:  X_W = 0.62 sqrt((k-1)/(k+1)) / ((k^2+1)/(k^2-1) - nu), k = d/di
# (the square root is on the printed page; text extraction drops it). A
# groove at least delta = 1.8 sqrt(d t) from the end takes up to 3 times
# the force (theory 4, tests "rarely exceed the factor 3"); between, 1 to 3.
# Both parts elastic: [BAYER-US] section E intersects the two force/
# deflection lines; with a fixed secant modulus each line is straight, so
# the undercut splits like two springs in series. Equal stiffness halves
# the strain, as in the lamp cover example.

POISSON_PLASTICS = 0.35  # [BAYER-US] "for plastics approx. 0.35"


def annular_factor_hub(d_outer_over_d: float, nu: float = POISSON_PLASTICS) -> float:
    """X_N for an elastic hub (tube) on a rigid shaft. k = d0 / d > 1."""
    k = d_outer_over_d
    if not k > 1:
        raise ValueError("hub outer diameter must exceed the joint diameter")
    return 0.62 * math.sqrt((k - 1) / (k + 1)) / ((k * k + 1) / (k * k - 1) + nu)


def annular_factor_shaft(d_over_d_inner: float, nu: float = POISSON_PLASTICS) -> float:
    """X_W for an elastic hollow shaft in a rigid hub. k = d / di > 1.

    math.inf (solid shaft) gives the limit 0.62 / (1 - nu).
    """
    k = d_over_d_inner
    if not k > 1:
        raise ValueError("joint diameter must exceed the shaft bore")
    if math.isinf(k):
        return 0.62 / (1 - nu)
    return 0.62 * math.sqrt((k - 1) / (k + 1)) / ((k * k + 1) / (k * k - 1) - nu)


def annular_force(undercut: float, diameter: float, modulus: float,
                  x: float) -> float:
    """Transverse force P = y d Es X, groove near the end of the tube."""
    return undercut * diameter * modulus * x


def annular_remote_distance(diameter: float, wall: float) -> float:
    """Groove distance from the tube end beyond which it counts as remote."""
    return 1.8 * math.sqrt(diameter * wall)


ANNULAR_REMOTE_FACTOR = 3.0


@dataclass
class AnnularResult:
    strain: float              # of the part checked (the flexible one)
    allowable: float
    utilization: float
    verdict: str
    permissible_undercut: float  # total undercut at the allowable strain
    part_deflection: float     # share of the undercut taken by that part
    x: float | None = None
    force: float | None = None
    mating_force: float | None = None
    warnings: list[str] = field(default_factory=list)


def check_annular(diameter: float, undercut: float, material: str | Material,
                  flexible: str = "hub", repeated: bool = False,
                  hub_outer: float | None = None,
                  shaft_inner: float | None = None,
                  modulus: float | None = None,
                  modulus_shaft: float | None = None,
                  angle_deg: float | None = None, mu: float | None = None,
                  position_factor: float = 1.0, nu: float = POISSON_PLASTICS,
                  marginal_from: float = 0.8) -> AnnularResult:
    """Check an annular (ring) snap joint.

    flexible: "hub" (rigid shaft), "shaft" (rigid hub) or "both" (same
    material). hub_outer is the hub's outer diameter d0, shaft_inner the
    bore di of a hollow shaft (0 for solid). modulus is the secant modulus
    of the hub (or of the shaft when only the shaft flexes); modulus_shaft
    defaults to modulus. position_factor scales P and W: 1 for a groove at
    the tube end, up to 3 when remote (see annular_remote_distance).
    """
    if flexible not in ("hub", "shaft", "both"):
        raise ValueError("flexible must be 'hub', 'shaft' or 'both'")
    _positive(diameter=diameter, position_factor=position_factor)
    m = MATERIALS[material] if isinstance(material, str) else material
    allow = allowable_strain(m, repeated)
    warnings: list[str] = []
    xn = annular_factor_hub(hub_outer / diameter, nu) if hub_outer else None
    xw = None
    if shaft_inner is not None:
        xw = annular_factor_shaft(diameter / shaft_inner if shaft_inner > 0
                                  else math.inf, nu)
    e_hub = modulus
    e_shaft = modulus_shaft or modulus
    if flexible == "hub":
        y, x, e = undercut, xn, e_hub
        share = 1.0
    elif flexible == "shaft":
        y, x, e = undercut, xw, e_shaft
        share = 1.0
    else:
        if xn and xw and e_hub and e_shaft:
            k_hub, k_shaft = diameter * e_hub * xn, diameter * e_shaft * xw
            share = k_shaft / (k_hub + k_shaft)  # hub's part of the undercut
        else:
            share = 0.5
            warnings.append("both parts elastic, stiffness unknown: undercut "
                            "split equally (Bayer lamp cover example)")
        # check the part that bends more, at its share
        if share >= 0.5:
            y, x, e = undercut * share, xn, e_hub
        else:
            share = 1 - share
            y, x, e = undercut * share, xw, e_shaft
    eps = y / diameter
    res = AnnularResult(
        strain=eps, allowable=allow, utilization=eps / allow,
        verdict=verdict(eps, allow, marginal_from),
        permissible_undercut=allow * diameter / share,
        part_deflection=y, x=x, warnings=warnings)
    if e and x:
        res.force = position_factor * annular_force(y, diameter, e, x)
        if angle_deg is not None:
            if mu is None and m.mu_same:
                mu = m.mu_same[1]
            if mu is not None:
                res.mating_force = mating_force(res.force, mu, angle_deg)
    return res


# -------------------------------------------------------- torsion snap joints
#
# [BAYER-US] section C and [BAYER-DE] section 3: a rocker arm on a torsion
# bar of circular section. sin(phi) = y1 / l1 = y2 / l2; shear strain
# gamma = phi r / l (phi in radians) must stay below gamma_pm = (1 + nu)
# eps_pm, about 1.35 eps_pm; phi_pm = 180 gamma_pm l / (pi r) degrees.
# Force: P1 l1 = P2 l2 = gamma G Ip / r (times 2 for two torsion bars),
# Ip = pi r^4 / 2, G = Es / (2 (1 + nu)).


def shear_modulus(modulus: float, nu: float = POISSON_PLASTICS) -> float:
    return modulus / (2 * (1 + nu))


def permissible_shear_strain(strain: float, nu: float = POISSON_PLASTICS) -> float:
    return (1 + nu) * strain


def twist_angle(deflection: float, lever: float) -> float:
    """Twist in degrees for deflection y at lever length l: sin phi = y / l."""
    _positive(lever=lever)
    if not 0 <= deflection <= lever:
        raise ValueError("deflection must be between 0 and the lever length")
    return math.degrees(math.asin(deflection / lever))


def torsion_shear_strain(angle_deg: float, bar_length: float,
                         bar_radius: float) -> float:
    _positive(bar_length=bar_length, bar_radius=bar_radius)
    return math.radians(angle_deg) * bar_radius / bar_length


def permissible_twist(shear_strain: float, bar_length: float,
                      bar_radius: float) -> float:
    """phi_pm = 180 gamma_pm l / (pi r), degrees."""
    _positive(bar_length=bar_length, bar_radius=bar_radius)
    return 180 * shear_strain * bar_length / (math.pi * bar_radius)


def torsion_force(shear_strain: float, shear_mod: float, bar_radius: float,
                  lever: float, bars: int = 2) -> float:
    """Force at lever length l: P l = bars * gamma G Ip / r."""
    _positive(bar_radius=bar_radius, lever=lever)
    ip = math.pi * bar_radius ** 4 / 2
    return bars * shear_strain * shear_mod * ip / bar_radius / lever


@dataclass
class TorsionResult:
    angle_deg: float
    shear_strain: float
    allowable: float           # permissible shear strain
    utilization: float
    verdict: str
    permissible_deflection: float  # at lever_1
    force: float | None = None     # at lever_2 (or lever_1)
    warnings: list[str] = field(default_factory=list)


def check_torsion(bar_length: float, bar_radius: float, lever_1: float,
                  deflection_1: float, material: str | Material,
                  repeated: bool = False, lever_2: float | None = None,
                  modulus: float | None = None, bars: int = 2,
                  nu: float = POISSON_PLASTICS,
                  marginal_from: float = 0.8) -> TorsionResult:
    """Check a torsion snap: rocker deflected y1 at lever l1, round bar(s).

    bar_length is the length of one torsion bar, bars the number of bars
    (2 when the rocker sits between two, as in the guides' figures). The
    force is given at lever_2 if set (the other end of the rocker),
    otherwise at lever_1. modulus is the secant modulus; G = Es/(2(1+nu)).
    """
    m = MATERIALS[material] if isinstance(material, str) else material
    phi = twist_angle(deflection_1, lever_1)
    gamma = torsion_shear_strain(phi, bar_length, bar_radius)
    allow = permissible_shear_strain(allowable_strain(m, repeated), nu)
    phi_pm = permissible_twist(allow, bar_length, bar_radius)
    y_pm = lever_1 * math.sin(math.radians(min(phi_pm, 90.0)))
    res = TorsionResult(
        angle_deg=phi, shear_strain=gamma, allowable=allow,
        utilization=gamma / allow, verdict=verdict(gamma, allow, marginal_from),
        permissible_deflection=y_pm)
    if modulus:
        res.force = torsion_force(gamma, shear_modulus(modulus, nu), bar_radius,
                                  lever_2 or lever_1, bars)
    return res


def format_annular(r: AnnularResult, material: str, repeated: bool) -> str:
    lines = [
        f"SnapCheck annular snap: {r.verdict}",
        f"  material          {material}{repeated_note(material) if repeated else ''}",
        f"  strain y/d        {r.strain:.2%} of allowable {r.allowable:.2%}"
        f"  ({r.utilization:.0%} used)",
        f"  part deflection   {r.part_deflection:.3f} mm",
        f"  max undercut      {r.permissible_undercut:.3f} mm at the allowable strain",
    ]
    if r.x is not None:
        lines.append(f"  geometric factor  X = {r.x:.4g}")
    if r.force is not None:
        lines.append(f"  transverse force  {r.force:.1f} N")
    if r.mating_force is not None:
        lines.append(f"  mating force      {r.mating_force:.1f} N")
    lines += [f"  warning: {w}" for w in r.warnings]
    lines.append("  " + HAND_CALC_CAVEAT)
    return "\n".join(lines)


def format_torsion(r: TorsionResult, material: str, repeated: bool) -> str:
    lines = [
        f"SnapCheck torsion snap: {r.verdict}",
        f"  material          {material}{repeated_note(material) if repeated else ''}",
        f"  twist             {r.angle_deg:.2f} deg",
        f"  shear strain      {r.shear_strain:.2%} of allowable {r.allowable:.2%}"
        f"  ({r.utilization:.0%} used)",
        f"  max deflection    {r.permissible_deflection:.2f} mm at lever 1",
    ]
    if r.force is not None:
        lines.append(f"  deflection force  {r.force:.1f} N")
    lines += [f"  warning: {w}" for w in r.warnings]
    lines.append("  " + HAND_CALC_CAVEAT)
    return "\n".join(lines)


def _positive(**kw: float) -> None:
    for name, v in kw.items():
        if not v > 0:
            raise ValueError(f"{name} must be positive, got {v!r}")
