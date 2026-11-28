# SnapCheck

A small FreeCAD macro that checks a cantilever snap-fit arm against
published plastic strain limits. It is a hand calculation from classical
beam theory, **not FEA**: use it to screen a design, then confirm critical
parts with FEA and the datasheet of your actual grade.

## What it computes

For a rectangular arm of length L, root thickness t, width b and
deflection (undercut) y:

- root strain `eps = y t / (K L^2)`, with K = 0.67 for a uniform arm and
  computed by integration for arms that taper in thickness or width
  (1.09 for thickness tapering to half, as in the Bayer guide)
- the largest undercut the material allows, `y = K eps L^2 / t`
- PASS / MARGINAL (above 80 % of the limit) / FAIL against the material's
  permissible strain, reduced to 60 % for frequent separation
- optionally, with a secant modulus Es: deflection force
  `P = b t^2 Es eps / (6 L)`, root stress `6 P L / (b t^2)` and mating force
  `W = P (mu + tan a) / (1 - mu tan a)`
- warnings for short stubby arms (L/t < 10) and small root fillets

Material limits are the guide values from Bayer's snap joint guide
(ATI 1119, 2000), for example ABS 2.5 %, PP 6 %, PA 4 % dry / 6 %
conditioned, POM 6 %, PC 4 %. Full source list in the docstring of
`snapcheck/formulas.py`.

## Use

1. Copy `SnapCheck.FCMacro` and the `snapcheck/` folder into your FreeCAD
   macro directory (Macro > Macros... shows the path).
2. Select one of the two flat faces of the arm that bend (normal in the
   bending direction). Prefer the face on the hook side: it ends where the
   hook begins, so L is measured root to hook. The back face runs to the
   tip, so L then includes the hook.
3. Run SnapCheck from the Macro menu. It measures L, root thickness t,
   width b, thickness and width taper and the root fillet radius from the
   solid, shows them and offers to use the ones it is sure of. Anything it
   is unsure of (or everything, if you say No) is asked in a dialog,
   prefilled with the measured value. The deflection prompt is prefilled
   with the hook depth; check it against the real undercut of the mating
   part.
4. Read the result in the Report view. Nothing in the model is changed.

Selecting only an edge along the arm still works: its length pre-fills L
and everything else is asked.

## What it measures, and when it falls back

`snapcheck/measure.py` takes a Part solid and the selected face (no GUI
needed). It finds the arm direction from cross-sections, tells root from
tip by cutting just past each end of the face (the base gives the larger
section), reads the root corner from the faces next to the root edges on
both bending sides (a cylinder along the width is a fillet, a plane is a
sharp corner), and samples cross-sections along the arm for t and b.

Measured reliably (tested on modelled arms, also rotated and offset, and
on a PartDesign Body): uniform box arms, hooked arms from either face,
thickness taper (symmetric or one-sided), width taper, root fillets on one
or both sides, and sharp roots (reported as radius 0, which triggers the
sharp-corner warning).

Falls back to a prefilled prompt when the cross-section is not a plain
rectangle (ribs, T or U sections), when thickness or width does not vary
linearly, when the root corner is neither a plane nor a cylindrical fillet
(for example a variable fillet or a spline blend), when root and tip
cannot be told apart, or when the two bending faces disagree about where
the base is. An arm cut from a plate by two slots shares its faces with
the plate, so its L and b are asked rather than measured. A curved selected face is refused and everything is asked.

From Python (FreeCAD or plain):

```python
from snapcheck import formulas
r = formulas.check_cantilever(length=19, thickness=3.28, width=9.5,
                              deflection=2.4, material="PC", h_ratio=0.5,
                              modulus=1815, angle_deg=30, mu=0.6)
print(formulas.format_result(r, "PC", False))
```

## Tests

```sh
python3 -m pytest -q
flatpak run --command=FreeCADCmd org.freecad.FreeCAD tests/freecad_headless_check.py
flatpak run --command=FreeCADCmd org.freecad.FreeCAD tests/freecad_measure_check.py
flatpak run --env=QT_QPA_PLATFORM=offscreen org.freecad.FreeCAD tests/freecad_gui_check.py
```

FreeCADCmd exits 0 even after an exception, so the FreeCAD checks print a
marker (`SNAPCHECK-OK`, `SNAPCHECK-MEASURE-OK`); the GUI check writes
`SNAPCHECK-GUI-OK` to `tests/.gui_check_out.txt`.

The pytest suite mirrors worked examples from the Bayer guides (Makrolon PC
hook, Novodur ABS arm) and the BASF method article in Machine Design.

## Licence

LGPL-2.1-or-later, matching FreeCAD. See `LICENSE`.
