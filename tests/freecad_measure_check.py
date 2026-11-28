"""Check snapcheck.measure against modelled arms, inside FreeCAD without the GUI.

Run from the repo root:
  flatpak run --command=FreeCADCmd org.freecad.FreeCAD tests/freecad_measure_check.py
Prints one line per case and SNAPCHECK-MEASURE-OK at the end. FreeCADCmd
exits 0 even after an exception, so look for the marker.

Every arm stands on a 30 x 20 x 10 base block, grows along +Z from z = 10,
bends in Y (thickness) and has its width along X.
"""

import os
import sys

repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, repo)

import FreeCAD  # noqa: E402
import Part  # noqa: E402

from snapcheck import measure  # noqa: E402

V = FreeCAD.Vector
BASE_Z = 10.0


def base():
    return Part.makeBox(30, 20, BASE_Z)


def box_arm(L=20.0, t=2.0, b=8.0):
    return Part.makeBox(b, t, L, V(15 - b / 2, 10 - t / 2, BASE_Z))


def rect(z, b, t, y0=None):
    y0 = 10 - t / 2 if y0 is None else y0
    pts = [V(15 - b / 2, y0, z), V(15 + b / 2, y0, z),
           V(15 + b / 2, y0 + t, z), V(15 - b / 2, y0 + t, z)]
    return Part.makePolygon(pts + [pts[0]])


def loft_arm(L, t0, t1, b0, b1, one_sided=False):
    y1 = (10 - t0 / 2) if one_sided else None
    return Part.makeLoft([rect(BASE_Z, b0, t0), rect(BASE_Z + L, b1, t1, y1)], True)


def hook(L=20.0, t=2.0, b=8.0, depth=1.0, length=3.0):
    """Block on the +Y face at the tip: the hook starts at z = BASE_Z + L - length."""
    return Part.makeBox(b, depth, length, V(15 - b / 2, 10 + t / 2, BASE_Z + L - length))


def fillet_root(shape, r, y_values):
    edges = [e for e in shape.Edges
             if isinstance(e.Curve, Part.Line)
             and abs(e.Vertexes[0].Point.z - BASE_Z) < 1e-6
             and abs(e.Vertexes[1].Point.z - BASE_Z) < 1e-6
             and abs(e.Vertexes[0].Point.x - e.Vertexes[1].Point.x) > 1e-6
             and any(abs(e.Vertexes[0].Point.y - y) < 1e-6 for y in y_values)
             and abs(e.Vertexes[0].Point.y - e.Vertexes[1].Point.y) < 1e-6]
    assert edges, "no root edges found to fillet"
    return shape.makeFillet(r, edges)


def face_by_normal(shape, normal, z_min=BASE_Z + 1e-3, placement=None):
    """Planar arm face with the given outward normal (before placement)."""
    if placement is not None:
        normal = placement.Rotation.multVec(normal)
    best = None
    for i, f in enumerate(shape.Faces):
        if not isinstance(f.Surface, Part.Plane) and f.findPlane() is None:
            continue
        u0, u1, v0, v1 = f.ParameterRange
        nn = f.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
        z = f.CenterOfMass
        if placement is not None:
            z = placement.inverse().multVec(z)
        if nn.dot(normal) > 0.99 and z.z > z_min and abs(z.x - 15) < 5:
            if best is None or f.Area > best[1].Area:
                best = (i, f)
    assert best, "face not found"
    return best


def near(a, b, tol, what):
    if a is None or abs(a - b) > tol:
        raise AssertionError(f"{what}: measured {a}, expected {b}")


def check(name, shape, normal, expect, placement=None, sure=None):
    _, face = face_by_normal(shape, normal, placement=placement)
    m = measure.measure_arm(shape, face)
    for key, (val, tol) in expect.items():
        near(getattr(m, key), val, tol, f"{name} {key}")
    for key in (sure or ("length", "thickness", "width", "h_ratio", "root_radius")):
        assert m.is_confident(key), f"{name}: {key} not confident ({m.notes})"
    print(f"{name:34s} L={m.length:.4f} t={m.thickness:.4f} b={m.width:.4f} "
          f"h={m.h_ratio:.4f} bw={m.b_ratio:.4f} r={m.root_radius} "
          f"hook={m.hook_depth} notes={m.notes}")
    return m


TOL = 1e-3

try:
    # uniform box arm, sharp root, both bending faces
    s = base().fuse(box_arm())
    exp = dict(length=(20, TOL), thickness=(2, TOL), width=(8, TOL),
               h_ratio=(1, TOL), b_ratio=(1, TOL), root_radius=(0, TOL))
    m = check("uniform, +Y face", s, V(0, 1, 0), exp)
    assert m.hook_depth is None
    check("uniform, -Y face", s, V(0, -1, 0), exp)

    # hook on the +Y face: L stops at the hook from that side
    s = base().fuse(box_arm()).fuse(hook())
    exp_h = dict(exp, length=(17, TOL), hook_depth=(1, TOL))
    check("hooked, hook-side face", s, V(0, 1, 0), exp_h)
    # back face: L still stops where the hook starts (Bayer, DuPont)
    m = check("hooked, back face", s, V(0, -1, 0), exp_h)
    assert any("opposite side" in n for n in m.notes), m.notes

    # thickness taper 2 -> 1 (symmetric loft) and one-sided
    s = base().fuse(loft_arm(20, 2, 1, 8, 8))
    check("taper t 2->1 symmetric", s, V(0, 1, 0), dict(exp, h_ratio=(0.5, TOL)))
    s = base().fuse(loft_arm(20, 2, 1, 8, 8, one_sided=True))
    # measured in the mid-plane frame, which leans by half the taper angle
    # (1.43 deg) from the construction axis: L and t differ by up to about
    # 0.1 %, far below anything that matters for a hand calc
    exp_1 = dict(exp, length=(20, 0.03), thickness=(2, 0.005), h_ratio=(0.5, 0.002))
    check("taper t 2->1 one-sided, flat face", s, V(0, -1, 0), exp_1)
    check("taper t 2->1 one-sided, slanted face", s, V(0, 1, 0), exp_1)

    # width taper 8 -> 4
    s = base().fuse(loft_arm(20, 2, 2, 8, 4))
    check("taper b 8->4", s, V(0, 1, 0), dict(exp, b_ratio=(0.5, TOL)),
          sure=("length", "thickness", "width", "b_ratio", "root_radius"))

    # root fillets
    s = fillet_root(base().fuse(box_arm()), 0.8, (9.0, 11.0))
    exp_f = dict(exp, root_radius=(0.8, TOL))
    check("fillet r0.8 both sides", s, V(0, 1, 0), exp_f)
    s = fillet_root(base().fuse(box_arm()), 0.6, (9.0,))
    m = check("fillet r0.6 on -Y only, +Y face", s, V(0, 1, 0),
              dict(exp, root_radius=(0, TOL)))
    m = check("fillet r0.6 on -Y only, -Y face", s, V(0, -1, 0),
              dict(exp, root_radius=(0, TOL)))

    # everything at an odd angle and offset: hooked, filleted arm
    s0 = fillet_root(base().fuse(box_arm()).fuse(hook()), 0.8, (9.0, 11.0))
    pl = FreeCAD.Placement(V(12.3, -40.1, 7.7), FreeCAD.Rotation(V(1, 2, 3), 37))
    s = s0.copy()
    s.Placement = pl
    s = s.copy()  # bake the placement into the geometry
    check("rotated hooked filleted, hook face", s, V(0, 1, 0),
          dict(exp_h, root_radius=(0.8, TOL)), placement=pl)
    check("rotated hooked filleted, back face", s, V(0, -1, 0),
          dict(exp_h, root_radius=(0.8, TOL)), placement=pl)

    # T-section: a rib down the back. Values still come out, but the section
    # is not a rectangle, so t and b are flagged unsure (macro prompts them)
    rib = Part.makeBox(2, 1.5, 20, V(14, 10 - 1 - 1.5, BASE_Z))
    s = base().fuse(box_arm()).fuse(rib)
    _, face = face_by_normal(s, V(0, 1, 0))
    m = measure.measure_arm(s, face)
    assert not m.is_confident("thickness") and not m.is_confident("width"), m.confident
    assert m.is_confident("length"), m.notes
    near(m.length, 20, TOL, "T-section length")
    print(f"{'T-section (falls back)':34s} t={m.thickness:.4f} notes={m.notes}")

    # arm cut from a 2 mm plate by two slots: its bending faces are the
    # plate's own faces, so the selection is the whole plate face. L, b and
    # the radius must not be trusted (the macro asks for them).
    s = Part.makeBox(40, 30, 2).cut(Part.makeBox(2, 15, 2, V(14, 0, 0)))
    s = s.cut(Part.makeBox(2, 15, 2, V(24, 0, 0)))
    face = [f for f in s.Faces if abs(f.CenterOfMass.z - 2) < 1e-6][0]
    m = measure.measure_arm(s, face)
    assert not any(m.is_confident(k) for k in ("length", "width", "root_radius")), m.confident
    print(f"{'slot arm in a plate (falls back)':34s} notes={m.notes}")

    # an edge along the arm fixes the direction
    s = base().fuse(box_arm())
    _, face = face_by_normal(s, V(0, 1, 0))
    edge = [e for e in face.Edges if abs(e.Length - 20) < 1e-6][0]
    m = measure.measure_arm(s, face, edge)
    near(m.length, 20, TOL, "with edge length")
    near(m.width, 8, TOL, "with edge width")

    # PartDesign: a Body at an odd placement with two additive boxes
    doc = FreeCAD.newDocument("measure_pd")
    body = doc.addObject("PartDesign::Body", "Body")
    body.Placement = FreeCAD.Placement(V(5, 6, 7), FreeCAD.Rotation(V(3, -1, 2), 61))
    pb = body.newObject("PartDesign::AdditiveBox", "Base")
    pb.Length, pb.Width, pb.Height = 30, 20, BASE_Z
    pa = body.newObject("PartDesign::AdditiveBox", "Arm")
    pa.Length, pa.Width, pa.Height = 6, 1.5, 24
    pa.Placement.Base = V(12, 9.25, BASE_Z)
    doc.recompute()
    shape = pa.Shape
    names = [f"Face{i + 1}" for i, f in enumerate(shape.Faces)
             if abs(f.Area - 6 * 24) < 1e-6]
    assert len(names) == 2, names
    m = measure.measure_arm(shape, shape.getElement(names[0]))
    near(m.length, 24, TOL, "PartDesign length")
    near(m.thickness, 1.5, TOL, "PartDesign thickness")
    near(m.width, 6, TOL, "PartDesign width")
    assert all(m.confident.values()), m.confident
    print(f"{'PartDesign Body, ' + names[0]:34s} L={m.length:.4f} t={m.thickness:.4f} "
          f"b={m.width:.4f} r={m.root_radius}")
    FreeCAD.closeDocument(doc.Name)

    # a curved face is refused
    try:
        measure.measure_arm(s0, Part.makeCylinder(1, 1).Faces[0])
        raise AssertionError("curved face accepted")
    except measure.MeasureError:
        pass

    print("FreeCAD", ".".join(FreeCAD.Version()[:3]))
    print("SNAPCHECK-MEASURE-OK")
except Exception as e:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    print("SNAPCHECK-MEASURE-FAILED:", repr(e))
