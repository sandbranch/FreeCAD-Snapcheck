"""Drive SnapCheck.FCMacro through its GUI path with the Qt dialogs stubbed.

Run from the repo root (offscreen, no window appears):
  flatpak run --env=QT_QPA_PLATFORM=offscreen org.freecad.FreeCAD tests/freecad_gui_check.py
Writes the report text to tests/.gui_check_out.txt and closes FreeCAD.
"""

import os

import FreeCAD
import FreeCADGui
from PySide import QtGui

repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
path = os.path.join(repo, "SnapCheck.FCMacro")
out_path = os.path.join(repo, "tests", ".gui_check_out.txt")

# L, t, b, y answered; later number prompts take their defaults.
answers = iter([20.0, 2.0, 8.0, 1.0])
QtGui.QInputDialog.getDouble = staticmethod(lambda *a: (next(answers, a[3]), True))
QtGui.QInputDialog.getItem = staticmethod(lambda *a: (a[3][a[4]], True))
out = []
FreeCAD.Console.PrintMessage = out.append

try:
    g = {"__name__": "__main__", "__file__": path}
    with open(path) as fh:
        exec(compile(fh.read(), path, "exec"), g)
    ok = FreeCAD.GuiUp and "SnapCheck: PASS" in "".join(out) and "0.75%" in "".join(out)
    with open(out_path, "w") as fh:
        fh.write(("SNAPCHECK-GUI-OK\n" if ok else "SNAPCHECK-GUI-FAILED\n") + "".join(out))
finally:
    FreeCADGui.getMainWindow().close()
