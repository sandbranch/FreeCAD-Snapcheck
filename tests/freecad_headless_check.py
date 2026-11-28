"""Smoke test for SnapCheck.FCMacro inside FreeCAD, without the GUI.

Run:  flatpak run --command=FreeCADCmd org.freecad.FreeCAD tests/freecad_headless_check.py
(from the repo root; the flatpak can see the home directory but not /tmp).
Prints SNAPCHECK-OK on success and exits non-zero on failure.
"""

import importlib.machinery
import importlib.util
import os
import sys

repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
path = os.path.join(repo, "SnapCheck.FCMacro")
loader = importlib.machinery.SourceFileLoader("snapcheck_macro", path)
spec = importlib.util.spec_from_loader("snapcheck_macro", loader)
macro = importlib.util.module_from_spec(spec)
macro.__file__ = path
loader.exec_module(macro)

import FreeCAD  # noqa: E402

try:
    assert not FreeCAD.GuiUp
    res, text = macro.run_check(dict(
        length=19, thickness=3.28, width=9.5, deflection=2.4, material="PC",
        modulus=1815, angle_deg=30, mu=0.6, h_ratio=0.5))
    assert res.verdict == "PASS", res.verdict
    assert abs(res.force - 32.5) < 0.5, res.force
    assert abs(res.mating_force - 58.5) < 1.0, res.mating_force
    assert "not FEA" in text
    res, _ = macro.run_check(dict(length=10, thickness=2, width=5,
                                  deflection=1.5, material="ABS"))
    assert res.verdict == "FAIL"
    assert macro.selected_edge_length() is None
    print("FreeCAD", ".".join(FreeCAD.Version()[:3]), "python", sys.version.split()[0])
    print("SNAPCHECK-OK")
except Exception as e:  # noqa: BLE001
    print("SNAPCHECK-FAILED:", repr(e))
    sys.exit(1)
