"""Measure a cantilever snap arm from FreeCAD Part geometry.

Needs FreeCAD (Part), but no GUI: give it the solid and one planar face of
the arm, and it returns length, thickness, width, taper ratios, root fillet
radius and hook depth, each flagged as confident or not.

Which face to select
--------------------
One of the two flat faces that bend (the faces whose normal is the bending
direction, spanning width b by length L). Either works. L is measured from
the base surface to where the hook starts, the convention of the Bayer and
DuPont guides (see "Arm length l" in formulas.py). The hook-side face ends
there. The back face runs on to the tip, so when the opposite (hook-side)
face ends clearly earlier, L stops at the end of that face instead and the
hook depth is measured on that side.

How it works
------------
1. The face normal n is the thickness direction.
2. The arm axis a is the in-plane direction whose cross-section (a plane
   perpendicular to a through the face centre) stays inside the face's
   width and has the smallest area. Candidates come from the face's straight
   edges and their in-plane perpendiculars. The width direction is w = n x a.
3. Root versus tip: the solid is cut by planes a short way beyond each end
   of the face. The end where the section is larger (the base) is the root;
   beyond the tip the section is empty or only the hook.
4. Root fillet: the faces that meet the selected face, and the opposite
   flat face, at their root edges. A cylinder whose axis runs along w is a
   fillet (its radius is the root radius); a plane is a sharp corner. The
   base surface is the root edge moved back by the fillet radius on the
   selected side, and L is measured from there.
5. Thickness and width come from cross-sections sampled along the arm
   (outside any fillet), fitted with a straight line and extrapolated to the
   base surface and to the tip end of the face. Their ratios are the taper.
6. Hook depth: how far the solid stands out past the selected face beyond
   its tip end. Only a hint for the deflection prompt: the real undercut
   depends on the mating part.

Units are those of the model (millimetres in FreeCAD).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import FreeCAD
import Part

Vector = FreeCAD.Vector

# Relative tolerances
_PAR = 0.999          # |cos| above which two directions count as parallel
_RECT = (0.95, 1.02)  # section area / (t * b) accepted as a rectangle
_LINEAR = 0.02        # mid sample may deviate this much from the line fit
_ROOT_RATIO = 1.5     # root-side section must be this much larger


@dataclass
class ArmMeasurement:
    length: float
    thickness: float          # at the root (base surface)
    width: float              # at the root
    h_ratio: float            # tip / root thickness
    b_ratio: float            # tip / root width
    root_radius: float | None  # 0.0 = sharp corner, None = unknown
    hook_depth: float | None   # None = no hook found past the face
    confident: dict[str, bool] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def is_confident(self, name: str) -> bool:
        return self.confident.get(name, False)

    def summary(self) -> str:
        def flag(name):
            return "" if self.is_confident(name) else "  (unsure)"
        r = ("unknown" if self.root_radius is None else
             "sharp corner" if self.root_radius == 0 else
             f"{self.root_radius:.3f} mm")
        lines = [
            f"L = {self.length:.3f} mm{flag('length')}",
            f"t = {self.thickness:.3f} mm{flag('thickness')}",
            f"b = {self.width:.3f} mm{flag('width')}",
            f"tip/root thickness = {self.h_ratio:.3f}{flag('h_ratio')}",
            f"tip/root width = {self.b_ratio:.3f}{flag('b_ratio')}",
            f"root fillet = {r}{flag('root_radius')}",
        ]
        if self.hook_depth is not None:
            lines.append(f"hook depth = {self.hook_depth:.3f} mm (hint only)")
        return "\n".join(lines)


class MeasureError(ValueError):
    """The selection cannot be read as a cantilever arm face."""


# ------------------------------------------------------------------ helpers

def _unit(v: Vector) -> Vector:
    v = Vector(v)
    if v.Length < 1e-12:
        raise MeasureError("zero-length direction")
    v.normalize()
    return v


def _points(shape, per_edge: int = 12) -> list[Vector]:
    pts = [Vector(v.Point) for v in shape.Vertexes]
    for e in shape.Edges:
        try:
            pts.extend(e.discretize(Number=per_edge))
        except Exception:  # noqa: BLE001 (degenerate edges)
            pass
    return pts


def _range(points, origin: Vector, axis: Vector) -> tuple[float, float]:
    vals = [(p - origin).dot(axis) for p in points]
    return min(vals), max(vals)


def _plane_normal(face) -> Vector | None:
    surf = face.Surface
    if not isinstance(surf, Part.Plane):
        try:
            pl = face.findPlane()
        except Exception:  # noqa: BLE001
            pl = None
        if pl is None:
            return None
    u0, u1, v0, v1 = face.ParameterRange
    return _unit(face.normalAt((u0 + u1) / 2, (v0 + v1) / 2))


@dataclass
class _Section:
    area: float
    n_range: tuple[float, float]
    w_range: tuple[float, float]

    @property
    def t(self) -> float:
        return self.n_range[1] - self.n_range[0]

    @property
    def b(self) -> float:
        return self.w_range[1] - self.w_range[0]

    def rectangular(self) -> bool:
        box = self.t * self.b
        return box > 0 and _RECT[0] <= self.area / box <= _RECT[1]


class _Frame:
    """Arm-local frame: origin on the face, n out of the face, a along the arm."""

    def __init__(self, solid, origin: Vector, n: Vector, a: Vector, tol: float):
        self.solid = solid
        self.o = origin
        self.n = n
        self.a = a
        self.w = _unit(n.cross(a))
        self.tol = tol

    def point(self, s: float, depth: float = 0.0, wpos: float = 0.0) -> Vector:
        return self.o + self.a * s - self.n * depth + self.w * wpos

    def section(self, s: float, depth: float, wpos: float = 0.0) -> _Section | None:
        """Section of the solid by the plane a = s, the piece holding the probe point."""
        q = self.point(s, depth, wpos)
        try:
            wires = self.solid.slice(self.a, q.dot(self.a))
        except Exception:  # noqa: BLE001 (plane misses the solid)
            return None
        best = None
        for wire in wires:
            if not wire.isClosed():
                continue
            try:
                f = Part.Face(wire)
            except Exception:  # noqa: BLE001
                continue
            if not f.isInside(q, self.tol, True):
                continue
            if best is None or f.Area < best.Area:
                best = f
        if best is None:
            return None
        pts = _points(best)
        return _Section(best.Area, _range(pts, self.o, self.n),
                        _range(pts, self.o, self.w))


def _straight_dirs(face, n: Vector) -> list[Vector]:
    dirs: list[Vector] = []
    for e in face.Edges:
        if not isinstance(e.Curve, (Part.Line, Part.LineSegment)):
            continue
        d = e.Vertexes[-1].Point - e.Vertexes[0].Point
        d = d - n * d.dot(n)
        if d.Length < 1e-9:
            continue
        for c in (_unit(d), _unit(n.cross(d))):
            if all(abs(c.dot(x)) < _PAR for x in dirs):
                dirs.append(c)
    if not dirs:
        pp = face.PrincipalProperties
        for key in ("FirstAxisOfInertia", "SecondAxisOfInertia", "ThirdAxisOfInertia"):
            c = Vector(pp[key])
            if abs(c.dot(n)) < 0.1 and all(abs(c.dot(x)) < _PAR for x in dirs):
                dirs.append(_unit(c))
    return dirs


def _root_edges(face, frame: _Frame, root_sign: int, tol: float):
    """Edges of face lying at its root-side extreme along the arm axis."""
    lo, hi = _range(_points(face), frame.o, frame.a)
    end = lo if root_sign < 0 else hi
    out = []
    for e in face.Edges:
        a0, a1 = _range(_points(e, 6), frame.o, frame.a)
        if abs(a0 - end) < tol and abs(a1 - end) < tol:
            out.append(e)
    return out, end


def _corner_radius(solid, face, edges, frame: _Frame) -> tuple[float | None, str]:
    """Classify the corner at the root edges of a flat arm face.

    Returns (radius, kind): radius of a cylindrical fillet whose axis runs
    along w, 0.0 for a plane meeting the arm face (sharp corner), None when
    the neighbour is something else.
    """
    found: list[tuple[float | None, str]] = []
    for e in edges:
        for nb in solid.ancestorsOfType(e, Part.Face):
            if nb.isSame(face):
                continue
            surf = nb.Surface
            if isinstance(surf, Part.Cylinder):
                if abs(_unit(surf.Axis).dot(frame.w)) > _PAR:
                    found.append((float(surf.Radius), "fillet"))
                else:
                    found.append((None, "cylinder not along the width"))
            elif _plane_normal(nb) is not None:
                found.append((0.0, "sharp"))
            else:
                found.append((None, type(surf).__name__))
    if not found:
        return None, "no neighbour at the root edge"
    radii = {round(r, 6) for r, _ in found if r is not None}
    if any(r is None for r, _ in found) or len(radii) != 1:
        return None, ", ".join(sorted({k for _, k in found}))
    return found[0][0], found[0][1]


def _opposite_face(solid, frame: _Frame, s: float, depth: float):
    p = frame.point(s, depth)
    v = Part.Vertex(p)
    best = None
    for f in solid.Faces:
        bb = FreeCAD.BoundBox(f.BoundBox)
        bb.enlarge(frame.tol * 10)
        if not bb.isInside(p):
            continue
        d = f.distToShape(v)[0]
        if d < frame.tol * 10 and (best is None or d < best[0]):
            best = (d, f)
    return None if best is None else best[1]


def _fit(xs, ys):
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    k = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else 0.0
    return lambda x: my + k * (x - mx)


# --------------------------------------------------------------- main entry

def measure_arm(solid, face, edge=None) -> ArmMeasurement:
    """Measure the arm that face belongs to. solid and face share coordinates.

    edge (optional) is a straight edge along the arm and fixes the axis
    direction when the automatic choice is ambiguous.
    """
    n = _plane_normal(face)
    if n is None:
        raise MeasureError("selected face is not flat; select a flat side face of the arm")
    fpts = _points(face)
    size = max(face.BoundBox.DiagonalLength, 1e-6)
    tol = max(1e-4 * size, 1e-5)
    c = Vector(face.CenterOfMass)
    if solid.isInside(c + n * (10 * tol), tol, True):
        n = -n  # make n point out of the material
    eps = 20 * tol
    notes: list[str] = []

    # 2. axis
    if edge is not None and isinstance(edge.Curve, (Part.Line, Part.LineSegment)):
        d = edge.Vertexes[-1].Point - edge.Vertexes[0].Point
        candidates = [_unit(d - n * d.dot(n))]
    else:
        candidates = _straight_dirs(face, n)
    if not candidates:
        raise MeasureError("could not find the arm direction on the selected face")
    scored = []
    for a in candidates:
        fr = _Frame(solid, c, n, a, tol)
        a0, a1 = _range(fpts, c, a)
        w0, w1 = _range(fpts, c, fr.w)
        sec = fr.section((a0 + a1) / 2, eps)
        if sec is None or a1 - a0 < 10 * tol:
            continue
        leak = max(w0 - sec.w_range[0], sec.w_range[1] - w1, 0.0)
        scored.append((leak > 1e-3 * size, sec.area, fr, sec, (a0, a1)))
    if not scored:
        raise MeasureError("no cross-section through the selected face")
    scored.sort(key=lambda x: (x[0], x[1]))
    _, _, fr, mid, (a0, a1) = scored[0]
    axis_sure = not scored[0][0] and (len(scored) == 1 or scored[1][0]
                                      or scored[1][1] > 1.05 * scored[0][1])
    if not axis_sure:
        notes.append("arm direction ambiguous; select an edge along the arm too")

    # 3. root end
    t_mid = mid.t
    probe = {}
    for sign, end in ((-1, a0), (+1, a1)):
        areas = []
        for k in (0.25, 0.5, 1.0, 2.0, 3.0):
            sec = fr.section(end + sign * k * t_mid, eps)
            areas.append(sec.area if sec else 0.0)
        probe[sign] = max(areas)
    root_sign = -1 if probe[-1] >= probe[+1] else +1
    big, small = probe[root_sign], probe[-root_sign]
    root_sure = big > 0 and (small == 0 or big / small >= _ROOT_RATIO)
    if not root_sure:
        notes.append("could not tell the root end from the tip end")
    if root_sign > 0:  # flip so the arm runs from root (low a) to tip (high a)
        fr = _Frame(solid, c, n, -fr.a, tol)
        a0, a1 = -a1, -a0
    # The opposite flat face. If the two faces are not parallel (a thickness
    # taper), measure in the arm's mid-plane frame instead: thickness normal
    # to the mid-plane, length along the arm's centre line.
    opp = _opposite_face(solid, fr, (a0 + a1) / 2, -mid.n_range[0])
    if opp is not None:
        n2 = _plane_normal(opp)
        if n2 is not None and abs(n2.dot(n)) > 0.9:
            if n2.dot(n) > 0:
                n2 = -n2
            if n2.dot(n) > -1 + 1e-12:
                m = _unit(n - n2)
                a_true = _unit(fr.w.cross(m))
                if a_true.dot(fr.a) < 0:
                    a_true = -a_true
                fr = _Frame(solid, c, m, a_true, tol)
        else:
            opp = None
    a0, a1 = _range(fpts, c, fr.a)
    s_root_face, s_tip = a0, a1
    end_tol = 10 * tol + 1e-3 * size
    face_n_tip = max((p - c).dot(fr.n) for p in fpts
                     if abs((p - c).dot(fr.a) - s_tip) < end_tol)

    # 4. fillets on the selected side and the opposite side
    edges_sel, _ = _root_edges(face, fr, -1, end_tol)
    r_sel, kind_sel = _corner_radius(solid, face, edges_sel, fr)
    r_opp, kind_opp = None, "opposite face not found"
    s_root_opp = s_tip_opp = None
    if opp is not None:
        s_tip_opp = _range(_points(opp), fr.o, fr.a)[1]
        edges_opp, s_root_opp = _root_edges(opp, fr, -1, end_tol)
        r_opp, kind_opp = _corner_radius(solid, opp, edges_opp, fr)
    if r_sel is None:
        notes.append(f"root corner on the selected side not recognised ({kind_sel})")
    if r_opp is None:
        notes.append(f"root corner on the opposite side not recognised ({kind_opp})")
    base = s_root_face - (r_sel or 0.0)
    length_sure = root_sure and axis_sure and r_sel is not None
    if r_opp is not None and s_root_opp is not None and r_sel is not None:
        base_opp = s_root_opp - r_opp
        # a lean of the mid-plane against the base (one-sided taper) shifts
        # the two root edges by t * tan(lean); allow 10 % of t for that
        if abs(base_opp - base) > max(end_tol, 0.1 * t_mid):
            notes.append("base surface differs between the two sides by "
                         f"{abs(base_opp - base):.3f}; L taken from the selected side")
            length_sure = False
        else:
            base = (base + base_opp) / 2  # root on the centre line
    radii = [r for r in (r_sel, r_opp) if r is not None]
    root_radius = min(radii) if radii else None
    radius_sure = root_sure and axis_sure and r_sel is not None and r_opp is not None

    # The hook sits on the opposite side when the opposite face ends clearly
    # before the selected one (the back face was selected): L then runs to
    # the hook start, as in the guides, not to the tip.
    hook_opp = (s_tip_opp is not None
                and s_tip_opp < s_tip - max(end_tol, 0.1 * t_mid))
    if hook_opp:
        opts = _points(opp)
        opp_n_tip = min((p - c).dot(fr.n) for p in opts
                        if abs((p - c).dot(fr.a) - s_tip_opp) < end_tol)
        notes.append("hook on the opposite side: L taken to where the hook "
                     "starts (end of the opposite face), not to the tip")
        s_tip = s_tip_opp

    # 5. thickness and width profile
    r_max = max(radii) if radii else 0.0
    lo = max(base + 1.05 * r_max, s_root_face, base) + 2 * eps
    hi = min(s_tip, s_tip_opp if s_tip_opp is not None else s_tip) - 2 * eps
    if s_root_opp is not None:
        lo = max(lo, s_root_opp + 2 * eps)
    if hi <= lo:
        raise MeasureError("arm too short to sample between fillet and tip")
    xs, secs = [], []
    for f in (0.0, 0.25, 0.5, 0.75, 1.0):
        s = lo + f * (hi - lo)
        sec = fr.section(s, eps)
        if sec is not None:
            xs.append(s)
            secs.append(sec)
    if len(xs) < 3:
        raise MeasureError("could not cut the arm along its length")
    ts = [x.t for x in secs]
    bs = [x.b for x in secs]
    tf, bf = _fit(xs, ts), _fit(xs, bs)
    t_root, t_tip = tf(base), tf(s_tip)
    b_root, b_tip = bf(base), bf(s_tip)
    rect = all(x.rectangular() for x in secs)
    lin_t = all(abs(tf(x) - y) <= _LINEAR * max(ts) for x, y in zip(xs, ts))
    lin_b = all(abs(bf(x) - y) <= _LINEAR * max(bs) for x, y in zip(xs, bs))
    if not rect:
        notes.append("cross-section is not a plain rectangle")
    if not (lin_t and lin_b):
        notes.append("thickness or width does not vary linearly along the arm")
    h_ratio = t_tip / t_root if t_root > 0 else 1.0
    b_ratio = b_tip / b_root if b_root > 0 else 1.0
    # snap to uniform when the variation is within sampling noise
    if abs(h_ratio - 1) < 2e-3:
        h_ratio = 1.0
    if abs(b_ratio - 1) < 2e-3:
        b_ratio = 1.0
    if h_ratio > 1 or b_ratio > 1:
        notes.append("arm gets thicker or wider towards the tip; formulas assume a taper to the tip")

    # 6. hook past the tip end of the face (or of the opposite face)
    hook = None
    step = max(t_root / 4, 10 * tol)
    s = s_tip + step / 4
    for _ in range(200):
        sec = fr.section(s, eps)
        if sec is None:
            break
        out = (opp_n_tip - sec.n_range[0] if hook_opp
               else sec.n_range[1] - face_n_tip)
        if out > tol * 10:
            hook = max(hook or 0.0, out)
        s += step

    conf = {
        "length": length_sure,
        "thickness": axis_sure and root_sure and rect and lin_t,
        "width": axis_sure and root_sure and rect and lin_b,
        "h_ratio": axis_sure and root_sure and rect and lin_t and h_ratio <= 1,
        "b_ratio": axis_sure and root_sure and rect and lin_b and b_ratio <= 1,
        "root_radius": radius_sure,
    }
    return ArmMeasurement(
        length=s_tip - base, thickness=t_root, width=b_root,
        h_ratio=h_ratio, b_ratio=b_ratio, root_radius=root_radius,
        hook_depth=hook, confident=conf, notes=notes)
