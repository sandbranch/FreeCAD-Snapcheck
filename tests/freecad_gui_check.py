"""Drive SnapCheck.FCMacro through its GUI path with the Qt dialogs stubbed.

Run from the repo root (offscreen, no window appears):
  QT_QPA_PLATFORM=offscreen flatpak run org.freecad.FreeCAD tests/freecad_gui_check.py
Writes the report text to tests/.gui_check_out.txt and closes FreeCAD.

Scenarios:
1. nothing selected: every value typed in the dialogs (as in 0.1.0)
2. a hooked, filleted arm, rotated, with its hook-side face selected through
   Gui.Selection.addSelection; the measured values are accepted
3. the same selection, measured values declined: every prompt must come
   prefilled with the measured value
4. annular snap chosen in the first dialog: the Bayer lamp cover values
5. torsion snap chosen: the Bayer 2000 rocker values
6. the macro file run the way the Macro menu runs it: FreeCAD's macro
   manager, through a temporary custom macro command (removed again, and
   FreeCAD exits without saving its parameters)
"""

import os
import sys
import traceback

import FreeCAD
import FreeCADGui
import Part
from PySide import QtGui

repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# SNAPCHECK_MACRO points at an installed copy to test that instead
path = os.environ.get("SNAPCHECK_MACRO") or os.path.join(repo, "SnapCheck.FCMacro")
out_path = os.path.join(repo, "tests", ".gui_check_out.txt")
sys.path.insert(0, os.path.join(repo, "tests"))

V = FreeCAD.Vector
out = []
prompts = []
answers = []
reply = [QtGui.QMessageBox.Yes]


def get_double(parent, title, label, default, *rest):
    prompts.append((label, default))
    return (answers.pop(0) if answers else default), True


QtGui.QInputDialog.getDouble = staticmethod(get_double)
items = {}  # label prefix -> item prefix to choose; default item otherwise


def get_item(parent, title, label, entries, current, *rest):
    prompts.append((label, entries[current]))
    for key, want in items.items():
        if label.startswith(key):
            return [e for e in entries if e.startswith(want)][0], True
    return entries[current], True


QtGui.QInputDialog.getItem = staticmethod(get_item)
QtGui.QMessageBox.question = staticmethod(lambda *a: reply[0])
FreeCAD.Console.PrintMessage = out.append
FreeCAD.Console.PrintWarning = out.append
FreeCAD.Console.PrintError = out.append


def hooked_filleted_arm():
    """30 x 20 x 10 block, arm L 20 t 2 b 8 along +Z, hook 1 deep x 3 long
    on +Y, root fillets r 0.8 on both bending faces, then rotated."""
    s = Part.makeBox(30, 20, 10)
    s = s.fuse(Part.makeBox(8, 2, 20, V(11, 9, 10)))
    s = s.fuse(Part.makeBox(8, 1, 3, V(11, 11, 27)))
    edges = [e for e in s.Edges
             if isinstance(e.Curve, Part.Line)
             and all(abs(v.Point.z - 10) < 1e-6 for v in e.Vertexes)
             and all(abs(v.Point.y - 9) < 1e-6 or abs(v.Point.y - 11) < 1e-6
                     for v in e.Vertexes)
             and abs(e.Vertexes[0].Point.y - e.Vertexes[1].Point.y) < 1e-6
             and 10.9 < min(v.Point.x for v in e.Vertexes) < 11.1]
    return s.makeFillet(0.8, edges)


results = []
try:
    g = {"__name__": "snapcheck_gui_check", "__file__": path}
    with open(path) as fh:
        exec(compile(fh.read(), path, "exec"), g)

    # 1. no selection: L, t, b, y typed; later prompts take their defaults
    FreeCADGui.Selection.clearSelection()
    answers[:] = [20.0, 2.0, 8.0, 1.0]
    g["main"]()
    text = "".join(out)
    results.append(("typed", "SnapCheck: PASS" in text and "0.75%" in text))

    # 2. face selected, measured values accepted
    doc = FreeCAD.newDocument("snapcheck_gui")
    obj = doc.addObject("Part::Feature", "Arm")
    obj.Shape = hooked_filleted_arm()
    obj.Placement = FreeCAD.Placement(V(3, 4, 5), FreeCAD.Rotation(V(1, 1, 0), 50))
    doc.recompute()
    shape = obj.Shape
    rot = obj.Placement.Rotation
    hook_face = None
    for i, f in enumerate(shape.Faces):
        if not isinstance(f.Surface, Part.Plane):
            continue
        u0, u1, v0, v1 = f.ParameterRange
        if (f.normalAt((u0 + u1) / 2, (v0 + v1) / 2).dot(rot.multVec(V(0, 1, 0))) > 0.99
                and abs(f.Area - 8 * (17 - 0.8)) < 1e-6):
            hook_face = "Face%d" % (i + 1)
    assert hook_face, "hook-side face not found"
    FreeCADGui.Selection.clearSelection()
    FreeCADGui.Selection.addSelection(doc.Name, obj.Name, hook_face)
    out.clear()
    prompts.clear()
    reply[0] = QtGui.QMessageBox.Yes
    g["main"]()
    text = "".join(out)
    labels = " | ".join(lbl for lbl, _ in prompts)
    # y prefilled with the 1.0 mm hook depth: eps = 1 * 2 / (0.667 * 17^2)
    ok2 = ("L = 17.000 mm" in text and "root fillet = 0.800 mm" in text
           and "SnapCheck: PASS" in text and "1.04%" in text
           and "Arm length" not in labels and "Thickness" not in labels
           and "Deflection" in labels and "hook depth" in labels)
    results.append(("measured, accepted", ok2))

    # 3. same selection, declined: prompts come prefilled with measurements
    out.clear()
    prompts.clear()
    reply[0] = QtGui.QMessageBox.No
    g["main"]()
    text = "".join(out)
    pre = {lbl.split(" (")[0]: d for lbl, d in prompts if "[measured" in lbl}
    ok3 = (abs(pre.get("Arm length L, root to hook", 0) - 17) < 1e-3
           and abs(pre.get("Thickness at root t", 0) - 2) < 1e-3
           and abs(pre.get("Width b", 0) - 8) < 1e-3
           and abs(pre.get("Root fillet radius", 0) - 0.8) < 1e-3
           and "SnapCheck: PASS" in text and "1.04%" in text)
    results.append(("measured, declined, prefilled", ok3))
    FreeCAD.closeDocument(doc.Name)

    # 4. annular: d, y, hub d0, Es, angle, mu typed; hub flexes, PC, single
    out.clear()
    prompts.clear()
    items.clear()
    items.update({"Snap-fit type": "Annular", "Material": "PC",
                  "Which part": "Hub"})
    answers[:] = [200.0, 1.0, 205.0, 2200.0, 30.0, 0.6]
    g["main"]()
    text = "".join(out)
    results.append(("annular", "annular snap: PASS" in text
                    and "0.50%" in text and "transverse force  741.9 N" in text))

    # 5. torsion: l, r, l1, y1, l2, Es typed; two bars, PC, single
    out.clear()
    prompts.clear()
    items.clear()
    items.update({"Snap-fit type": "Torsion", "Material": "PC"})
    answers[:] = [5.0, 2.0, 15.0, 2.0, 30.0, 1500.0]
    g["main"]()
    text = "".join(out)
    results.append(("torsion", "torsion snap:" in text and "7.66 deg" in text
                    and "deflection force  24.9 N" in text))

    # 6. through FreeCAD's macro manager (__name__ == "__main__" path)
    out.clear()
    prompts.clear()
    items.clear()
    items.update({"Snap-fit type": "Torsion", "Material": "PC"})
    answers[:] = [5.0, 2.0, 15.0, 2.0, 30.0, 1500.0]
    cmd = FreeCADGui.Command.createCustomCommand(path, "SnapCheck test")
    try:
        FreeCADGui.runCommand(cmd)
    finally:
        FreeCADGui.Command.removeCustomCommand(cmd)
    text = "".join(out)
    results.append(("macro manager run", "deflection force  24.9 N" in text))
except Exception:  # noqa: BLE001
    out.append("\n" + traceback.format_exc())
    results.append(("exception", False))

try:
    ok = all(r for _, r in results) and len(results) == 6
    with open(out_path, "w") as fh:
        fh.write(("SNAPCHECK-GUI-OK\n" if ok else "SNAPCHECK-GUI-FAILED\n"))
        fh.write("macro: %s\nsnapcheck package: %s\n" % (
            path, getattr(sys.modules.get("snapcheck"), "__file__", None)))
        for name, r in results:
            fh.write("%-32s %s\n" % (name, "ok" if r else "FAILED"))
        fh.write("prompts in the last run: %r\n" % (prompts,))
        fh.write("".join(out))
finally:
    FreeCADGui.getMainWindow().close()
    os._exit(0)
