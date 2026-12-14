# Roadmap

Goal: a CHDK module that applies a faithful film rendering at capture time (Kodak Gold 200 first,
then other stocks), with optional grain, vignetting, halation and date imprint. First developed on
the Canon IXUS 750, now extended to every Canon compact supported by CHDK.

Approach: build and tune the model on a computer (fast to iterate), calibrate the camera, then port
the model to the camera in a lightweight form (integer arithmetic, precomputed tables).

Status: phases 1, 3 and 4 done; on-camera validation of phase 4 in progress.

---

## Phase 0 — Prerequisites

| What | Why |
|---|---|
| Firmware version (`ver.req` + FUNC + DISP in playback) | CHDK is built for a specific version |
| A dedicated SD card (small capacity; check the camera reads it) | Cameras of that era handle large modern cards poorly |
| Existing photos from the camera | To tune the model |
| A colour chart (ColorChecker or equivalent) | Camera calibration (phase 2) |
| Optional: a roll of Kodak Gold 200 or a disposable camera | Comparison with the real thing (phase 6) |

---

## Phase 1 — Film lab on PC ✅

A Python tool that takes a photo and produces its "film" version.

1. **Data**: public datasheets (Kodak Gold 200 first): per-layer response curves, spectral
   sensitivity, granularity.
2. **Model**, step by step:
   - scene light → exposure of each film layer (from the spectral sensitivities);
   - exposure → negative density (response curves, inter-layer interactions);
   - negative → final image via scan or print;
   - grain matched to measured granularity, stronger in the midtones.
3. **Compact profile format** designed for the camera from the start. The full PC model is the
   reference; the compact profile must match it.
4. **Comparison tool**: side-by-side before/after on the camera's photos.

---

## Phase 2 — Camera calibration

The module runs before Canon builds the JPEG: that processing must be known to compensate for it.

1. Shoot the chart in RAW (DNG via CHDK) and JPEG, in daylight, at several exposures.
2. Derive: raw sensor colours → real colours, and Canon's processing (contrast, colour) between RAW and JPEG.
3. Pick base camera settings that make the job easier (e.g. neutral "My Colors", low contrast, if available).
4. Build the compensation into the profile: the final JPEG must match the phase 1 rendering.

---

## Phase 3 — CHDK environment ✅

1. Get the CHDK source code and the ARM toolchain.
2. Check the state of the camera's port for its firmware version.
3. Build CHDK as is, copy it to the card, check that it starts and that it saves RAW.

**Decision point**: if CHDK does not start or raw access does not work on the model, stop there or
fall back to "My Colors" settings + processing on a computer. (IXUS 750: passed.)

---

## Phase 4 — "Film" module (core of the project) ✅

1. Hook in at the same place as CHDK's "curves" feature: after capture, before the JPEG is built.
2. Process the image in 2×2 pixel blocks (per the sensor's colour order): rebuild a colour, apply
   the profile's 3D table, write the 4 values back.
3. Integer-only arithmetic (no fast floating point) and precomputed tables.
4. Grain: fast random generator, intensity depending on brightness.
5. Vignetting: precomputed table by distance from the centre.
6. Profiles read from the card (`CHDK/FILMS/*.FLM`), CHDK menu: film stock, grain, vignetting, on/off.
7. Measure the time added per photo.
8. Support 10/12/14-bit RAW and all sensor colour orders, with per-model profiles.

**Decision point**: if the added time is unbearable (above ~6 s), simplify (lower-resolution
grain, fewer steps) before going further.

---

## Phase 5 — Advanced effects and more stocks

- Red halation around highlights (computed on a reduced image to stay fast).
- Orange date imprint, disposable-camera style.
- New profiles: Tri-X 400 (black and white), etc. — each goes through phases 1 and 2.
- English menu labels.

---

## Phase 6 — Validation against real film (optional)

Shoot the same scenes (including the chart) on film and with the camera, have the film developed
and scanned, then adjust the profiles until both match.

---

## Phase 7 — Finishing

- Short user guide (card installation, menu, choosing a stock).
- Ready-to-use SD card image + backup of all files.

---

## Testing workflow

- Phases 1 and 2: everything happens on the computer, fast iterations.
- Phases 3 to 5: each try = build → put the card in the camera and take a few photos → bring the
  card back to the computer → analyse. Expect several round trips per phase.

## Main risks

| Risk | Mitigation |
|---|---|
| Old or incomplete CHDK port | Checked in phase 3, before any big development |
| Limited memory in the camera | Compact tables, processing the image in strips |
| Processing time too long | Measured in phase 4, simplifications planned |
| Faithful on PC but not in the camera | Phase 2 calibration, systematic comparison with the reference |
| Incomplete datasheets for some stocks | Complete with a real-film comparison (phase 6) |
