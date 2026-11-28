# SnapCheck — Project Scope

## What this is

**SnapCheck** is a small FreeCAD macro (not a workbench) for validating
plastic snap-fit and living-hinge geometry directly against a Part
Design model — read dimensions off selected geometry, run the standard
cantilever-beam / strain formulas, get a pass/fail against material
limits, without leaving FreeCAD or retyping numbers into a browser tool.

## Why this is a macro, not a workbench

Unlike PaperFold (which fills a genuine gap — no free FEFCO/ECMA-aware
dieline tool exists), this domain is already well served by free,
no-install browser calculators built on the same public engineering
formulas:

- SABIC Engineering Tools (Snap Fit, Beam, Stiffness, Boss, Thread
  Failure calculators)
- Fictiv Snap-Fit Calculator (cantilever + annular, strain/safety
  factor/pass-fail)
- RD8 Snap Fit Calculator (variation-robust dimension search)
- Envalior, StudioRed (narrower, same formula family)

SnapCheck doesn't need to out-build these. Its only value-add is
convenience: reading geometry straight from the model instead of
retyping it. That means it should stay small — a single macro (or a
short collection of macros), not a task-panel/toolbar/Init.py workbench.
**Do not let this scope creep into full-workbench territory** — if it
ever needs that much UI, that's a signal to stop and reconsider, not a
reason to build it anyway.

## Explicitly out of scope

- **Living-hinge geometry generation.** SnapCheck validates a hinge you've
  already modeled; it does not build the hinge web/radius geometry for
  you. (Could be a future add, but keep it separate from validation.)
- **FEA.** This is classical-mechanics hand-calc territory (cantilever
  beam bending, published strain limits), explicitly *not* a substitute
  for real FEA on critical parts — say so in any output, the same way
  Fictiv's own calculator caveats itself.
- **Thermoform/blister design** (draft angles, wall-thickness rules for
  shells). Different geometry problem entirely (surface/shell, not
  beam mechanics) — not part of this tool.
- **Neck-finish/closure generation** (SPI/GPI bottle-neck geometry). This
  is solid-of-revolution parametric modeling, closer to PaperFold's
  "generate from a standard" pattern than to SnapCheck's "validate what
  exists" pattern. If built, it should be its own small tool, not bolted
  onto SnapCheck.

## What it actually does

1. User selects an edge/face on an existing Part Design feature
   representing the flexing beam (cantilever snap arm or hinge web).
2. Macro reads or prompts for: beam length (L), thickness at root (t),
   width (b), deflection or required engagement distance.
3. User picks a material from a small preset list (ABS, PP, nylon —
   each with its published max allowable strain).
4. Macro computes:
   - Root stress: `σ = 6FL / (b·t²)` (cantilever bending)
   - Strain from deflection, compared against the material's allowable
     strain limit
   - Pass/fail/marginal result, printed to the FreeCAD report view
5. Nothing is written back to the model — this is read-only
   analysis, not a generator.

## Reference formulas (public engineering mechanics, not proprietary)

- Cantilever root stress: σ_max = 6FL/(bt²)
- Allowable strain ranges (starting presets, confirm against current
  material datasheets before trusting for anything load-bearing):
  - ABS: ~2–4%
  - PP: ~6–8%
  - Nylon: ~4–6%
- Root fillet recommendation: 25–50% of beam thickness (flag geometry
  that looks like a sharp corner as a design smell, not just a
  stress number)
- Tapered-beam deflection constant: ~0.67 (uniform) vs. ~1.09 (tapered
  to ~half thickness at tip) — only relevant if/when tapered-beam
  support gets added; start with uniform-thickness beams only.

## Build order

1. Pure-Python calculation module (`snapcheck/formulas.py`) — no FreeCAD
   dependency, unit-testable: takes F/L/b/t/material, returns
   stress/strain/pass-fail. Mirror this against 1–2 known reference
   examples from SABIC/Fictiv's public calculators to confirm the math
   matches before trusting it.
2. Macro wrapper: selection → prompt for missing values → call formula
   module → print result. Single file, runs from Macro menu.
3. (Optional, later) Read geometry dimensions directly from selected
   edges instead of manual entry, if selection-based measurement proves
   reliable across the geometry shapes you actually use.

## Naming

"SnapCheck" is a placeholder — rename freely. The important constraint
is that the name should signal *validation*, not *generation*, to keep
scope honest as this evolves.

## Status (2026-11-28)

Steps 1 and 2 done.

- `snapcheck/formulas.py`: strain/deflection/thickness relations, taper
  constant by Euler-Bernoulli integration (0.667 uniform, 1.090 for h to
  h/2, 0.855 for b to b/4), deflection force, root stress, mating force,
  optional BASF Q factor, verdict, fillet check. Sources in its docstring.
- `SnapCheck.FCMacro`: selected edge pre-fills L, Qt input dialogs for the
  rest, result to the Report view, read-only, "not FEA" caveat in output.
- Tests: `pytest` (20, incl. Bayer US example I, Bayer DE ABS example,
  Machine Design/BASF glass PET example), `tests/freecad_headless_check.py`
  (FreeCADCmd) and `tests/freecad_gui_check.py` (offscreen GUI, dialogs
  stubbed); all pass on FreeCAD 1.1.4 flatpak.

Verified strain presets differ from the unverified ranges above: the Bayer
ATI 1119 (2000) table gives ABS 2.5 %, PP 6 %, PA 4 % dry / 6 %
conditioned (single assembly; 60 % of that for frequent separation). The
presets in `formulas.MATERIALS` follow that table, not the ranges above.

Open: the 80 % MARGINAL band is a project choice, not from a source. The
Bayer DE ABS example prints constant 1.2 for an h1:h0 = 1:2.5 taper, while
integration gives 1.26 for that ratio (1.2 matches about 1:2.3); the tests
use the printed value.

### Step 3 done (2026-11-28)

- `snapcheck/measure.py`: `measure_arm(solid, face, edge=None)` returns
  L, t, b, h_ratio, b_ratio, root radius (0 = sharp) and hook depth, each
  with a confidence flag and notes. Works on Part shapes, no GUI. Method in
  its docstring: axis from the cross-section that stays inside the face
  width with the smallest area; root end from section size just past each
  face end; mid-plane frame from the two bending faces (so tapers measure
  along the centre line); root corner from the faces adjacent to the root
  edges on both sides; t and b from a line fit of sampled sections,
  extrapolated to the base surface and the face's tip end.
- Macro 0.2.0: select a bending face (hook side preferred); measured
  values shown in a Yes/No box, sure ones used on Yes, the rest prompted
  prefilled. Deflection prefilled with hook depth. Edge-only selection
  keeps the old L-from-edge behaviour. Face and solid are taken from the
  same `obj.Shape` by element name, so Body/Part placements do not matter.
- `tests/freecad_measure_check.py` (FreeCADCmd): uniform arm (both faces),
  hooked arm (hook face L = 17, back face L = 20, hook depth 1), thickness
  taper symmetric and one-sided, width taper, fillet on both and on one
  side, rotated + offset hooked filleted arm, T-section (t, b flagged
  unsure), slot arm cut from a plate (falls back), edge-fixed axis, PartDesign Body with AdditiveBoxes at an odd
  placement. All match construction to 1e-3 mm except the one-sided taper
  (L within 0.02, t within 0.001: the mid-plane leans 1.43 deg).
- `tests/freecad_gui_check.py` now also selects the hook face of a rotated
  Part::Feature via `Gui.Selection.addSelection` and runs `main()` with
  the measured values accepted and declined.

Open: L is measured along the arm's centre line from the base surface to
the end of the selected face; for a one-sided taper that differs from the
perpendicular distance by about 0.1 %. Hook depth is only a hint for y.
Not handled with confidence: non-rectangular sections, variable or spline
fillets, arms cut from a curved wall, arms whose bending faces are split
into several faces (e.g. by a boolean seam), and arms cut from a plate by
slots (tested: the arm's bending faces are the plate's own faces, so L, b
and radius are flagged unsure and asked; supporting them would need a
different selection, e.g. the tip end face). Not tried on annular or
torsion snaps (out of scope anyway).

### Arm length and root radius settled (2026-11-28)

- L: the Bayer US guide (Fig. 8, Table 1 design 1, Fig. 19 of example I)
  and DuPont Module I (Fig. 9.17) both dimension l from the base surface to
  where the hook starts, with P drawn there. The hook-face convention was
  right. The back face used to give L to the tip; `measure.py` now sees
  that the opposite face ends earlier and stops L at the hook start there
  too (note added, hook depth measured on that side).
- Root radius: sharp CAD corner stays radius 0 (true geometry). Sources:
  Bayer US min 0.015 in (0.38 mm), R/h 0.6 optimum with sink caveat;
  Bayer DE 2000 sec. 1.3.4 0.5 mm favourable; DuPont R = T/2, min 0.5 mm,
  and C = 1.0 filleted / 2.0 poorly rounded in sigma = C F l y / I. Below
  0.38 mm the check now multiplies strain and stress by C = 2.0 (not the
  force). The R/T chart (DuPont Fig. 3.07 = Bayer Fig. 9) is digitised in
  `formulas._SCF_CHART` and only quoted in the small-fillet warning: the
  strain limits are meant for nominal strain, DuPont uses C = 1 for any
  filleted lug. The 25 % small-fillet threshold stays a project choice.
- Macro: when the radius was measured, a typed 0 means sharp, not skip.

### Annular and torsion snaps (2026-11-28)

- `formulas.check_annular` / `check_torsion` (+ `format_*`), from Bayer US
  sections C, D, E and Bayer DE sections 3, 4. X_N and X_W follow the
  printed formulas (they have a square root that pdftotext drops); they
  match the lamp cover's X_N = 1.7e-3 and Fig. 27 within chart reading,
  except X_W near d/di = 3 where the formula gives 0.487 and the curve
  about 0.45. Both parts elastic: series springs (section E's line
  intersection with fixed secant moduli). Remote groove: factor up to 3,
  given by the user as `position_factor`.
- Tests mirror the lamp cover (P 748 N, W 1346 N) and the Bayer DE torsion
  rocker (phi 7.7 deg, gamma 5.4 %, Q2 25 N; the guide's FEM gave 21 N and
  3.8 %).
- Macro 0.3.0: first dialog picks the type; annular and torsion are typed
  in, no measurement. No dialog validation beyond the formulas' ValueError.

### More material presets (2026-11-28)

- Rows added only from tables with explicit numbers; every `Material` has
  a `source`. Bayer US Table 2 (Bayblend 2.5 %, Makroblend 3.5 %, Makrolon
  GF10 2.2 %, GF20 2.0 %); DuPont Module I Table 9.04 by grade with its
  own frequent-use values in `repeated_strain` (lower end of ranges);
  Bayer US Table 3 friction for PE, PS, PVC, PBT. Not used: BASF manual
  (page IV-4 table) and Covestro PDFs, which could not be downloaded
  (Covestro serves a bot check; Scribd/studylib show no text).

### CI (2026-11-28)

- `.github/workflows/test.yml`: job `pytest` (Python 3.12) and job
  `freecad` (official FreeCAD 1.1.4 x86_64 py311 AppImage, cached by
  version with actions/cache, extracted with `--appimage-extract`, then the
  headless, measure and offscreen GUI checks, each passing only on its
  success marker). Not run on GitHub yet (not pushed). The same commands
  were run locally on the downloaded 1.1.4 AppImage: SNAPCHECK-OK,
  SNAPCHECK-MEASURE-OK, SNAPCHECK-GUI-OK; pytest also under Python 3.12
  via uv.

### Install steps verified (2026-11-28)

- Flatpak 1.1.4 macro dir checked from FreeCAD itself (no MacroPath set,
  so `getUserMacroDir`): `~/.var/app/org.freecad.FreeCAD/data/FreeCAD/v1-1/Macro`,
  and it is on `sys.path`. Copied the macro and `snapcheck/*.py` there as
  the README says; `tests/freecad_install_check.py` (new) loaded it with
  the repo off `sys.path`: package came from the macro dir, all three
  types ran, SNAPCHECK-INSTALL-OK. The GUI check under xvfb (x11) with
  `SNAPCHECK_MACRO` set to the installed file: SNAPCHECK-GUI-OK, including
  the new scenario 6 that runs the file via FreeCAD's macro manager
  (`Gui.Command.createCustomCommand` + `runCommand`, removed afterwards;
  user.cfg holds no SnapCheck entry).
- Installed copy and its `__pycache__` removed again; the macro dir is
  empty as before. The AppImage runs for CI had created `~/.config/FreeCAD`
  and `~/.local/share/FreeCAD` (born during those runs, nothing older
  inside); both removed. The GUI checks do let FreeCAD rewrite the
  Flatpak's own user.cfg on window close (true before this session too).
