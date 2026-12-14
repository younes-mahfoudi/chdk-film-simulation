"""Vérifie que le code C du module (film_core.h) donne exactement le même résultat
que la référence Python (rawprofile.process_quads), bit pour bit.

Couvre les RAW 10, 12 et 14 bits, les 4 ordres de couleurs du capteur (RGGB, GRBG,
GBRG, BGGR), le grain (0 à 3), le vignettage et deux niveaux de noir.

Usage : python tools/check_c_module.py CHEMIN/test_film.exe
"""

from __future__ import annotations

import dataclasses
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from filmlab.cameras import CFA_NAMES, IXUS750  # noqa: E402
from filmlab.rawprofile import CanonPipeline, RawFilm, RawProfile, process_quads  # noqa: E402
from filmlab.render import load_image  # noqa: E402

# positions R, G1, G2, B dans le carré (x + 2*y), comme camera_sensor.cfa_offsets
CFA_POS = {0x02010100: (0, 1, 2, 3), 0x01020001: (1, 0, 3, 2), 0x01000201: (2, 0, 3, 1), 0x00010102: (3, 1, 2, 0)}


def quads_to_mosaic(q: np.ndarray, cfa: int) -> np.ndarray:
    h, w = q.shape[:2]
    m = np.empty((2 * h, 2 * w), dtype=np.uint16)
    for ch, pos in enumerate(CFA_POS[cfa]):
        m[pos // 2::2, pos % 2::2] = q[..., ch]
    return m


def mosaic_to_quads(m: np.ndarray, cfa: int) -> np.ndarray:
    return np.stack([m[pos // 2::2, pos % 2::2] for pos in CFA_POS[cfa]], axis=-1)


def pack(m: np.ndarray, bpp: int) -> bytes:
    if bpp == 10:
        p = m.reshape(m.shape[0], -1, 8).astype(np.int64)
        a = np.empty(p.shape[:2] + (10,), dtype=np.uint8)
        a[..., 1] = p[..., 0] >> 2
        a[..., 0] = ((p[..., 0] & 3) << 6) | (p[..., 1] >> 4)
        a[..., 3] = ((p[..., 1] & 0xF) << 4) | (p[..., 2] >> 6)
        a[..., 2] = ((p[..., 2] & 0x3F) << 2) | (p[..., 3] >> 8)
        a[..., 5] = p[..., 3] & 0xFF
        a[..., 4] = p[..., 4] >> 2
        a[..., 7] = ((p[..., 4] & 3) << 6) | (p[..., 5] >> 4)
        a[..., 6] = ((p[..., 5] & 0xF) << 4) | (p[..., 6] >> 6)
        a[..., 9] = ((p[..., 6] & 0x3F) << 2) | (p[..., 7] >> 8)
        a[..., 8] = p[..., 7] & 0xFF
    elif bpp == 12:
        p = m.reshape(m.shape[0], -1, 4).astype(np.int64)
        a = np.empty(p.shape[:2] + (6,), dtype=np.uint8)
        a[..., 0] = ((p[..., 0] & 0xF) << 4) | (p[..., 1] >> 8)
        a[..., 1] = p[..., 0] >> 4
        a[..., 2] = p[..., 2] >> 4
        a[..., 3] = p[..., 1] & 0xFF
        a[..., 4] = p[..., 3] & 0xFF
        a[..., 5] = ((p[..., 2] & 0xF) << 4) | (p[..., 3] >> 8)
    else:
        p = m.reshape(m.shape[0], -1, 8).astype(np.int64)
        a = np.empty(p.shape[:2] + (14,), dtype=np.uint8)
        a[..., 0] = ((p[..., 0] & 0x3F) << 2) | (p[..., 1] >> 12)
        a[..., 1] = p[..., 0] >> 6
        a[..., 2] = ((p[..., 1] & 0xF) << 4) | (p[..., 2] >> 10)
        a[..., 3] = (p[..., 1] >> 4) & 0xFF
        a[..., 4] = ((p[..., 2] & 3) << 6) | (p[..., 3] >> 8)
        a[..., 5] = (p[..., 2] >> 2) & 0xFF
        a[..., 6] = p[..., 4] >> 6
        a[..., 7] = p[..., 3] & 0xFF
        a[..., 8] = (p[..., 5] >> 4) & 0xFF
        a[..., 9] = ((p[..., 4] & 0x3F) << 2) | (p[..., 5] >> 12)
        a[..., 10] = (p[..., 6] >> 2) & 0xFF
        a[..., 11] = ((p[..., 5] & 0xF) << 4) | (p[..., 6] >> 10)
        a[..., 12] = p[..., 7] & 0xFF
        a[..., 13] = ((p[..., 6] & 3) << 6) | (p[..., 7] >> 8)
    return a.tobytes()


def unpack(b: bytes, rows: int, rowpix: int, bpp: int) -> np.ndarray:
    """Lecture indépendante, d'après get_raw_pixel de CHDK (core/raw.c)."""
    nb = {10: 10, 12: 6, 14: 14}[bpp]
    npx = {10: 8, 12: 4, 14: 8}[bpp]
    a = np.frombuffer(b, np.uint8).reshape(rows, rowpix // npx, nb).astype(np.int64)
    p = np.empty((rows, rowpix // npx, npx), dtype=np.int64)
    if bpp == 10:
        p[..., 0] = (a[..., 1] << 2) | (a[..., 0] >> 6)
        p[..., 1] = ((a[..., 0] & 0x3F) << 4) | (a[..., 3] >> 4)
        p[..., 2] = ((a[..., 3] & 0x0F) << 6) | (a[..., 2] >> 2)
        p[..., 3] = ((a[..., 2] & 0x03) << 8) | a[..., 5]
        p[..., 4] = (a[..., 4] << 2) | (a[..., 7] >> 6)
        p[..., 5] = ((a[..., 7] & 0x3F) << 4) | (a[..., 6] >> 4)
        p[..., 6] = ((a[..., 6] & 0x0F) << 6) | (a[..., 9] >> 2)
        p[..., 7] = ((a[..., 9] & 0x03) << 8) | a[..., 8]
    elif bpp == 12:
        p[..., 0] = (a[..., 1] << 4) | (a[..., 0] >> 4)
        p[..., 1] = ((a[..., 0] & 0x0F) << 8) | a[..., 3]
        p[..., 2] = (a[..., 2] << 4) | (a[..., 5] >> 4)
        p[..., 3] = ((a[..., 5] & 0x0F) << 8) | a[..., 4]
    else:
        p[..., 0] = (a[..., 1] << 6) | (a[..., 0] >> 2)
        p[..., 1] = ((a[..., 0] & 0x03) << 12) | (a[..., 3] << 4) | (a[..., 2] >> 4)
        p[..., 2] = ((a[..., 2] & 0x0F) << 10) | (a[..., 5] << 2) | (a[..., 4] >> 6)
        p[..., 3] = ((a[..., 4] & 0x3F) << 8) | a[..., 7]
        p[..., 4] = (a[..., 6] << 6) | (a[..., 9] >> 2)
        p[..., 5] = ((a[..., 9] & 0x03) << 12) | (a[..., 8] << 4) | (a[..., 11] >> 4)
        p[..., 6] = ((a[..., 11] & 0x0F) << 10) | (a[..., 10] << 2) | (a[..., 13] >> 6)
        p[..., 7] = ((a[..., 13] & 0x3F) << 8) | a[..., 12]
    return p.reshape(rows, rowpix).astype(np.uint16)


def test_camera(bpp: int):
    if bpp == 10:
        return IXUS750
    white = (1 << bpp) - 1
    return dataclasses.replace(IXUS750, platform=f"test{bpp}", bpp=bpp, white=white,
                               black=(1 << (bpp - 5)) - 1)


def main() -> None:
    exe = Path(sys.argv[1])
    img = load_image(ROOT / "test_images" / "mire.jpg")[::8, ::8][:30, :48]
    rng = np.random.default_rng(3)
    seed = 0x2545F491
    fails = runs = 0
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for bpp in (10, 12, 14):
            cam = test_camera(bpp)
            pipe = CanonPipeline(cam)
            prof_path = td / f"p{bpp}.FLM"
            if bpp == 10 and (ROOT / "out/film_profiles/ixus750_sd550/KGOLD200.FLM").exists():
                prof_path = ROOT / "out/film_profiles/ixus750_sd550/KGOLD200.FLM"
            else:
                RawProfile.build(RawFilm("kodak_gold_200", pipe), "Kodak Gold 200").save(prof_path)
            prof = RawProfile.load(prof_path)
            raw = pipe.jpeg_to_raw(img)
            v = np.clip(np.round(raw * cam.vmax) + cam.black, 0, cam.white)
            q = np.stack([v[..., 0], v[..., 1], v[..., 1], v[..., 2]], axis=-1)
            spread = 6 << (bpp - 10)
            q = q + rng.integers(-spread, spread + 1, q.shape)  # G1 != G2, bruit, sous le noir
            q[0, :8] = rng.integers(0, cam.black + 10, (8, 4))
            q[1, :8] = rng.integers(cam.white - 30, cam.white + 1, (8, 4))
            q = np.clip(q, 0, cam.white).astype(np.uint16)
            rows, rowpix = 2 * q.shape[0], 2 * q.shape[1]
            for cfa in CFA_POS:
                m = quads_to_mosaic(q, cfa)
                assert (unpack(pack(m, bpp), rows, rowpix, bpp) == m).all(), "empaquetage"
                src, dst = td / "in.raw", td / "out.raw"
                src.write_bytes(pack(m, bpp))
                for grain, vig, dblack in ((0, 0, 0), (2, 0, 1), (1, 2, 0), (3, 3, 1)):
                    black = cam.black + dblack
                    r = subprocess.run([str(exe), str(prof_path), str(src), str(dst), str(rowpix), str(rows),
                                        str(bpp), str(black), str(cam.white), hex(cfa), str(grain), str(vig),
                                        hex(seed)], capture_output=True, text=True)
                    if r.returncode:
                        print("échec exécution", r.returncode, r.stdout, r.stderr)
                        sys.exit(1)
                    c_out = mosaic_to_quads(unpack(dst.read_bytes(), rows, rowpix, bpp), cfa)
                    py_out = process_quads(prof, q, black=black, grain=grain, vignette=vig, seed=seed)
                    diff = int((c_out.astype(int) != py_out.astype(int)).sum())
                    runs += 1
                    fails += diff > 0
                    if diff:
                        print(f"{bpp} bits {CFA_NAMES[cfa]} grain={grain} vignette={vig} : {diff} pixels différents")
            print(f"{bpp} bits : 4 ordres de couleurs x 4 réglages testés")
    print("RÉSULTAT :", f"identique bit pour bit ({runs} cas)" if fails == 0 else f"{fails}/{runs} cas en échec")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
