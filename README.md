# CHDK film simulation

In-camera film simulation for Canon compact cameras: shoot "on Kodak Gold" directly in the camera,
with no editing on a computer afterwards.

The project adds a **"Film"** module to [CHDK](https://chdk.fandom.com/wiki/CHDK) (the free
add-on that runs from the SD card of Canon compacts): a menu to pick a film stock, and a process
applied to the raw sensor image just before the camera builds the JPEG.

It was developed on a Canon Digital IXUS 750 (PowerShot SD550, 2005) and supports every Canon
compact in CHDK 1.7.0.

Film stocks: Kodak Gold 200, Kodak UltraMax 400, Kodak Portra 160 and 400, Kodak Ektar 100,
Fuji Superia 400, Fuji C200, Fuji Pro 400H. Settings: grain (Off / Light / Normal / Strong) and
vignetting.

## Preview

<p align="center"><img src="docs/img/menu.gif" width="480" alt="Film simulation menu: Enable, Film stock, Grain, Vignetting, Processing time"></p>

The menu in the camera (ALT → MENU → Enhanced Photo Operations → Film simulation); left/right
scrolls through the stocks. *Illustration drawn from the menu's contents, not a camera screenshot.*

![Tone curves of the eight film stocks](docs/img/tone-curves.png)

What each stock does to a neutral grey ramp, computed with the IXUS 750 profiles exactly as the
module does (no grain). Lifted blacks, softer or punchier midtones, and the colour cast of the
shadows and highlights (Kodak warmer, Fuji cooler) — the strip under each chart is the rendered
ramp. Regenerate with `filmlab/tools/make_readme_images.py`.

> Status: the module runs on the IXUS 750 (about 10 s per photo before the speed-up now in v0.2.0),
> and its processing is verified bit-exact on PC. The rendering will be tuned on the camera with a
> colour chart (phase 2).

## Supported cameras

The module handles 10-, 12- and 14-bit RAW and all four sensor colour orders (RGGB, GRBG, GBRG,
BGGR), i.e. the **164 models** of CHDK 1.7.0 (list: [`chdk/CHDK-MODELS.txt`](chdk/CHDK-MODELS.txt)).
Only the IXUS 750 has been tried on a real camera; other models still need testing — feedback is
welcome.

For another model (its CHDK name, e.g. `g12`, and its firmware versions):

1. Profiles: `cd filmlab && uv run python tools/make_film_profiles.py --chdk-src CHDK --platform g12 --check`
   (output in `filmlab/out/film_profiles/g12/`; copy to `CHDK/FILMS/` on the card).
   Each profile stores the model name: the module only lists profiles made for that camera.
2. CHDK + module: `PLATFORM=g12 VERSIONS=100g chdk/build.sh`.

Profiles are computed from the colour matrix CHDK provides for each model and an approximation of
Canon's processing; calibrating with a colour chart will make them more accurate.

## How it works

1. **Film model (on PC, `filmlab/`)**: from published film data (spectral sensitivities, density
   curves, inter-layer couplers) and print paper data, the whole chain is simulated: negative
   exposure, development, grain, printing on paper.
2. **Camera profile**: the model is reduced to a 3D lookup table (17³) that transforms the sensor
   RAW directly, taking Canon's processing into account (white balance, colour matrix, contrast).
   One profile = one 32 KB `.FLM` file.
3. **CHDK module (`chdk/film_module/`)**: integer-only processing (the ARM946 has no floating-point
   unit) on each 2×2 pixel block: 3D table, grain, vignetting. The same C code is compiled on PC and
   compared against the Python reference.

## Layout

| Path | Contents |
|---|---|
| `ROADMAP.md` | Development plan in 8 phases |
| `filmlab/` | Python film model, generation and verification tools |
| `chdk/film_module/` | CHDK module (C), integration into the CHDK sources, PC test |
| `chdk/films/` | IXUS 750 `.FLM` profiles, ready for the card (`CHDK/FILMS/`) |
| `chdk/CHDK-MODELS.txt` | CHDK models and their sensor characteristics |
| `chdk/curves/` | Version 0: per-channel CHDK curves (`CHDK/CURVES/`) |
| `chdk/INSTALL.md` | Installing on the camera and test protocol |

## Building

- Profiles: `cd filmlab && uv run python tools/make_film_profiles.py --check`
- Test the C code against Python (10, 12 and 14 bits, 4 colour orders): compile
  `chdk/film_module/test/test_film.c` with gcc, then
  `uv run python tools/check_c_module.py test_film.exe`
- CHDK + module: `chdk/build.sh` (see the variables at the top of the script: CHDK 1.7.0 sources
  and GNU Arm Embedded 10.3 compiler; `PLATFORM` for another model)
- Speed: the processing loop is compiled in ARM mode with `-O2` and fully inlined (CHDK builds
  modules with `-Os -fno-inline` in Thumb mode, which turned every helper into a call per pixel).

Prebuilt packages for the IXUS 750 are in the
[Releases](https://github.com/younes-mahfoudi/chdk-film-simulation/releases).

## Licences

| Part | Licence |
|---|---|
| CHDK module (`chdk/film_module/`) | GPL-2.0, like CHDK (`LICENSE` in that folder) |
| `filmlab/` (Python code) | GPL-3.0-or-later (`filmlab/LICENSE`); the model is based on spektrafilm (GPLv3) |
| Film profiles (`filmlab/data/profiles/`, `chdk/films/`, `chdk/curves/`) | CC BY-SA 4.0, data from [spektrafilm](https://github.com/andreavolpato/spektrafilm) (Andrea Volpato) |

Compiled CHDK packages (binaries) are not in the repository. When distributed, CHDK's GPL applies:
the sources are CHDK 1.7.0 plus `chdk/film_module/`.

## Credits

- [CHDK](https://chdk.fandom.com/wiki/CHDK) and its camera ports, by the CHDK community
- [spektrafilm](https://github.com/andreavolpato/spektrafilm) by Andrea Volpato: film and paper data
  and simulation method
- [colour-science](https://www.colour-science.org/) for colorimetric computations
