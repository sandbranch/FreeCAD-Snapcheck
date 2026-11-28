"""Check an installed copy of SnapCheck in FreeCAD's user macro directory.

Run from the repo root after copying SnapCheck.FCMacro and snapcheck/ into
the macro directory (README "Use", step 1):
  flatpak run --command=FreeCADCmd org.freecad.FreeCAD tests/freecad_install_check.py
Prints the macro directory FreeCAD uses, loads the macro from there with
the repo kept off sys.path, runs one check of each joint type and prints
SNAPCHECK-INSTALL-OK.
"""

import importlib.machinery
import importlib.util
import os
import sys

import FreeCAD

repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
    param = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Macro")
    macro_dir = param.GetString("MacroPath", "") or FreeCAD.getUserMacroDir(True)
    macro_dir = os.path.realpath(macro_dir)
    print("macro directory:", macro_dir)
    print("macro directory on sys.path:",
          any(os.path.realpath(p) == macro_dir for p in sys.path if p))
    sys.path[:] = [p for p in sys.path
                   if p and os.path.realpath(p) not in (repo, os.path.join(repo, "tests"))]
    sys.modules.pop("snapcheck", None)
    path = os.path.join(macro_dir, "SnapCheck.FCMacro")
    assert os.path.isfile(path), "not installed: " + path
    loader = importlib.machinery.SourceFileLoader("snapcheck_installed", path)
    spec = importlib.util.spec_from_loader("snapcheck_installed", loader)
    macro = importlib.util.module_from_spec(spec)
    macro.__file__ = path
    loader.exec_module(macro)
    used = os.path.realpath(sys.modules["snapcheck"].__file__)
    print("snapcheck package loaded from:", used)
    assert used.startswith(macro_dir + os.sep), used
    print("macro version:", macro.__Version__)
    res, _ = macro.run_check(dict(length=19, thickness=3.28, width=9.5,
                                  deflection=2.4, material="PC", h_ratio=0.5))
    assert res.verdict == "PASS"
    res, _ = macro.run_check(dict(diameter=200, undercut=1.0, material="PC",
                                  hub_outer=205, modulus=2200), macro.ANNULAR)
    assert abs(res.force - 742) < 1, res.force
    res, _ = macro.run_check(dict(bar_length=5, bar_radius=2, lever_1=15,
                                  deflection_1=2.0, material="PC", lever_2=30,
                                  modulus=1500), macro.TORSION)
    assert abs(res.force - 25) < 0.5, res.force
    print("SNAPCHECK-INSTALL-OK")
except Exception as e:  # noqa: BLE001
    print("SNAPCHECK-INSTALL-FAILED:", repr(e))
