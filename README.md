# SnapCheck

A small FreeCAD macro that checks a snap-fit joint (cantilever arm, annular
snap or torsion snap) against published plastic strain limits. It is a hand calculation from classical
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
  permissible strain, reduced for frequent separation (see materials)
- optionally, with a secant modulus Es: deflection force
  `P = b t^2 Es eps / (6 L)`, root stress `6 P L / (b t^2)` and mating force
  `W = P (mu + tan a) / (1 - mu tan a)`
- warnings for short stubby arms (L/t < 10) and small root fillets
- a sharp root (radius below the Bayer minimum of 0.38 mm, including a
  sharp CAD corner, reported as radius 0) multiplies strain and stress by
  C = 2.0, DuPont's factor for poorly rounded corners

### Annular and torsion snaps (typed in, not measured)

Pick the type in the first dialog. Formulas from the Bayer/Covestro guide,
sections C and D, and the Bayer ATI 1119 (2000) edition:

- annular: strain `eps = y / d` on the flexible part, largest undercut
  `y = eps d`; transverse force `P = y d Es X` with the geometric factor
  `X_N` (elastic hub, rigid shaft, from d0/d) or `X_W` (elastic shaft,
  rigid hub, from d/di); mating force as for the cantilever; a groove at
  least `1.8 sqrt(d t)` from the tube end takes about 3 times the force.
  If both parts flex, the undercut is shared in proportion to their
  stiffness (half each for equal parts, as in the guide's lamp cover).
- torsion: rocker on one or two round torsion bars; twist
  `sin phi = y1 / l1`, shear strain `gamma = phi r / l` against
  `gamma_pm = 1.35 eps_pm`, force `P l = n gamma G Ip / r` with
  `G = Es / 2.7`.

### Conventions, with sources

- **Arm length L** runs from the surface the arm grows out of to where the
  hook starts, not to the ramp or contact point: Bayer/Covestro
  "Snap-Fit Joints for Plastics" (ATI 1119) Fig. 8, Table 1 and Fig. 19,
  and DuPont "General Design Principles", Module I, Fig. 9.17. A longer L
  gives a lower strain, so this is also the conservative choice.
- **Root radius:** Bayer: never below 0.015 in (0.38 mm), little gain
  beyond R/h = 0.6 (Fig. 9); Bayer ATI 1119 (2000): 0.5 mm favourable in
  practice; DuPont: R = half the wall, at least 0.5 mm, and C = 1.0 for a
  filleted snap-fit, 2.0 for a poorly rounded corner. The published strain
  limits go with the nominal strain, so a proper fillet adds no factor;
  the R/t chart value (DuPont Fig. 3.07, same curve as Bayer Fig. 9) is
  only quoted in the small-fillet warning.

Material limits come only from guides that print explicit values, and
each preset row names its source (`Material.source`):

- Bayer ATI 1119 (2000) Table 1, by polymer family: for example ABS 2.5 %,
  PP 6 %, PA 4 % dry / 6 % conditioned, POM 6 %, PC 4 %
- Bayer/Covestro US guide Table 2: Bayblend PC+ABS 2.5 %, Makroblend
  3.5 %, Makrolon with 10 % / 20 % glass 2.2 % / 2.0 %
- DuPont Module I Table 9.04, by grade, with DuPont's own values for
  frequent use: Delrin 100 / 500, Zytel 101 dry / 50 % RH, Zytel GR,
  Rynite PET GR, Crastin PBT GR, Hytrel (lower end where a range is given)

For frequent separation the DuPont rows use DuPont's value, the others
60 % of the single value (Bayer). Friction from the Bayer tables. Full
source list in the docstring of `snapcheck/formulas.py`.

## Use

1. Copy `SnapCheck.FCMacro` and the `snapcheck/` folder into your FreeCAD
   macro directory (Macro > Macros... shows the path). For the Flatpak of
   FreeCAD 1.1 that is `~/.var/app/org.freecad.FreeCAD/data/FreeCAD/v1-1/Macro`
   unless a different macro path is set in the preferences:

   ```sh
   M=~/.var/app/org.freecad.FreeCAD/data/FreeCAD/v1-1/Macro
   mkdir -p "$M/snapcheck"
   cp SnapCheck.FCMacro "$M/"
   cp snapcheck/*.py "$M/snapcheck/"
   ```

   FreeCAD puts that directory on `sys.path`, so the macro finds its
   package. `tests/freecad_install_check.py` checks an installed copy.
2. Select one of the two flat faces of the arm that bend (normal in the
   bending direction), on either side. L is measured from the base surface
   to where the hook starts, as the Bayer and DuPont guides dimension it
   (see below); from the back face the macro notices that the hook-side
   face ends earlier and stops there too.
3. Run SnapCheck from the Macro menu and pick the joint type (cantilever,
   annular, torsion). For a cantilever it measures L, root thickness t,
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
on a PartDesign Body): uniform box arms, hooked arms from either face
(both give L to the hook start),
thickness taper (symmetric or one-sided), width taper, root fillets on one
or both sides, and sharp roots (reported as radius 0, which applies the
C = 2.0 factor above). A fillet on one side only reports the smaller
radius, 0.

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

CI (`.github/workflows/test.yml`) runs pytest and the three FreeCAD
checks against the official FreeCAD 1.1.4 AppImage, extracted with
`--appimage-extract` (no FUSE) and cached per version:

```sh
./FreeCAD.AppImage --appimage-extract > /dev/null
./squashfs-root/usr/bin/freecadcmd tests/freecad_headless_check.py
./squashfs-root/usr/bin/freecadcmd tests/freecad_measure_check.py
QT_QPA_PLATFORM=offscreen ./squashfs-root/usr/bin/freecad tests/freecad_gui_check.py
```

FreeCADCmd exits 0 even after an exception, so the FreeCAD checks print a
marker (`SNAPCHECK-OK`, `SNAPCHECK-MEASURE-OK`); the GUI check writes
`SNAPCHECK-GUI-OK` to `tests/.gui_check_out.txt`.

The pytest suite mirrors worked examples from the Bayer guides (Makrolon PC
hook, Novodur ABS arm, PC lamp cover annular joint, Makrolon torsion
rocker) and the BASF method article in Machine Design. The GUI check also
runs the annular and torsion paths through the dialogs, and runs the macro
file through FreeCAD's own macro manager (a temporary custom macro
command). Set `SNAPCHECK_MACRO` to an installed `SnapCheck.FCMacro` to run
the GUI check against that copy.

## Licence

LGPL-2.1-or-later, matching FreeCAD. See `LICENSE`.
