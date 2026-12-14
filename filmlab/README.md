# filmlab — film lab on PC

Simulation of Kodak Gold 200 (and other stocks) from datasheet data, with export of compact
profiles for the CHDK "Film" module.

## Simulated chain

1. Scene light (spectrum reconstructed under D55) → exposure of the film's 3 layers (published spectral sensitivities)
2. Exposure → negative densities (published curves + DIR couplers between layers)
3. Negative → print on Kodak Portra Endura paper (enlarger light, paper sensitivities and dyes)
4. Paper under D50 light → sRGB; black point set like a lab scanner
5. Effects: grain (Selwyn's law, stronger in the midtones), red halation, vignetting

## Usage

With [uv](https://docs.astral.sh/uv/) (installs Python and the dependencies):

```powershell
uv run filmlab PATH\TO\DCIM\104CANON -o output --compare --halation 0.6 --vignette 0.2
```

On Windows, if the project folder has a very long path, numpy may fail to import (MAX_PATH
limit): put the environment elsewhere with `$env:UV_PROJECT_ENVIRONMENT = "C:\venvs\filmlab"`.

Options: `--film` (kodak_gold_200, kodak_portra_400, kodak_ultramax_400, fujifilm_c200),
`--exposure` / `--print-ev` (EV), `--grain`, `--dir` (saturation), `--halation`, `--vignette`,
`--decontrast` (softens the contrast curve already present in a JPEG; 1 for RAW).

Compact profile + fidelity check:

```powershell
uv run python tools/export_and_validate.py test_images out/compact kodak_gold_200
```

## Compact profile (.flm, ~42 KB)

3×3 matrix, log table, density curves, DIR matrix, grain table and 17³ 3D print table, all in
integers (the camera's processor has no floating point). `compact.py` contains a simulator that
performs exactly the computations planned in C.

Measured fidelity against the full model (no grain): mean ΔE2000 0.4 (chart) and 0.6 (portrait),
95th percentile ≈ 1.1–1.3 → invisible difference.

## Camera profiles

- `tools/make_film_profiles.py`: FRW2 profiles for the CHDK "Film" module, for any CHDK model
  (`--chdk-src`, `--platform`, `--list`) (RAW domain, 17³ 3D table), with a fidelity check
  (`--check`). Code: `src/filmlab/rawprofile.py`, camera data: `src/filmlab/cameras.py`.
- `tools/check_c_module.py`: compares the module's C code with the Python reference, bit for bit.
- `tools/make_chdk_curves.py`: per-channel CHDK curves (version 0, no module).
- `tools/make_test_images.py`: test chart; the test portrait is generated from spektrafilm's
  sample image (not included here).

## Credits and licence

Code: GPL-3.0-or-later (see `LICENSE`) — the model follows the methods of spektrafilm, published under GPLv3.

Film/paper data: [spektrafilm](https://github.com/andreavolpato/spektrafilm) (Andrea Volpato), CC BY-SA 4.0.
Derived profiles (.flm, .FLM, .CV, tables) remain under CC BY-SA 4.0. See `data/profiles/CREDITS.txt`.

## To do (next phases)

- Phase 2: calibrate the camera (colour chart) to replace the modelled Canon processing
- Match grain and contrast to a real roll of Gold (phase 6)
