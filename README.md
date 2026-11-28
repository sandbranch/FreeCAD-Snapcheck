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
2. Optionally select an edge along the arm; its length pre-fills L.
3. Run SnapCheck from the Macro menu, answer the prompts, read the result
   in the Report view. Nothing in the model is changed.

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
flatpak run --env=QT_QPA_PLATFORM=offscreen org.freecad.FreeCAD tests/freecad_gui_check.py
```

The pytest suite mirrors worked examples from the Bayer guides (Makrolon PC
hook, Novodur ABS arm) and the BASF method article in Machine Design.

## Licence

LGPL-2.1-or-later, matching FreeCAD.
