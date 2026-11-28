"""Hand-calculation formulas for cantilever snap-fit arms.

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
[BAYER-DE]  Bayer AG, "Schnappverbindungen und Federelemente aus Kunststoff /
            Snap Joints and Springs in Plastics", ATI 1119 d,e, 2000-09
            (A. Maszewski), mirrored at https://de.slideshare.net/mvez/bayer-snap-joints
            Table 1: guide values for permissible strain, once-only brief
            loading. Source of the MATERIALS presets below. Friction
            coefficients plastic/steel and identical partners. Section 2.2
            worked example (Novodur ABS) is mirrored in the tests.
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


# [BAYER-DE] Table 1 strain guide values; friction from [BAYER-DE] Table 2
# (plastic/steel and identical partners), only where the source gives them.
MATERIALS: dict[str, Material] = {
    m.name: m
    for m in (
        Material("PE", 0.08),
        Material("PP", 0.06, (0.25, 0.30), (0.38, 0.45)),
        Material("PA (conditioned)", 0.06, (0.30, 0.40), (0.45, 0.60),
                 "nylon after moisture uptake"),
        Material("PA (dry, as moulded)", 0.04, (0.30, 0.40), (0.45, 0.60),
                 "nylon straight from the mould"),
        Material("POM", 0.06, (0.20, 0.35), (0.30, 0.53)),
        Material("PBT", 0.05),
        Material("PC", 0.04, (0.45, 0.55), (0.54, 0.66)),
        Material("PC+ABS", 0.03),
        Material("ABS", 0.025, (0.50, 0.65), (0.60, 0.78)),
        Material("CAB", 0.025),
        Material("PVC", 0.02),
        Material("PS", 0.018),
        Material("PA6-GF (conditioned)", 0.020),
        Material("PA6-GF (dry, as moulded)", 0.015),
        Material("PC-GF", 0.018),
        Material("PBT-GF", 0.015),
        Material("ABS-GF", 0.012),
    )
}


def allowable_strain(material: str | Material, repeated: bool = False) -> float:
    """Permissible strain, reduced to 60 % for frequent separation."""
    m = MATERIALS[material] if isinstance(material, str) else material
    return m.allowable_strain * (REPEATED_ASSEMBLY_FACTOR if repeated else 1.0)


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
        f"{' (frequent separation, 60 %)' if repeated else ''}",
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


def _positive(**kw: float) -> None:
    for name, v in kw.items():
        if not v > 0:
            raise ValueError(f"{name} must be positive, got {v!r}")
