"""Vérifie que le code C du module (film_core.h) donne exactement le même résultat
que la référence Python (rawprofile.process_quads), bit pour bit.

Usage : python tools/check_c_module.py CHEMIN/test_film.exe
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from filmlab.rawprofile import CanonPipeline, RawProfile, process_quads  # noqa: E402
from filmlab.render import load_image  # noqa: E402


def quads_to_mosaic(q: np.ndarray) -> np.ndarray:
    h, w = q.shape[:2]
    m = np.empty((2 * h, 2 * w), dtype=np.uint16)
    m[0::2, 0::2], m[0::2, 1::2] = q[..., 0], q[..., 1]
    m[1::2, 0::2], m[1::2, 1::2] = q[..., 2], q[..., 3]
    return m


def mosaic_to_quads(m: np.ndarray) -> np.ndarray:
    return np.stack([m[0::2, 0::2], m[0::2, 1::2], m[1::2, 0::2], m[1::2, 1::2]], axis=-1)


def pack10(m: np.ndarray) -> bytes:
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
    return a.tobytes()


def unpack10(b: bytes, rows: int, rowpix: int) -> np.ndarray:
    a = np.frombuffer(b, np.uint8).reshape(rows, rowpix // 8, 10).astype(np.int64)
    p = np.empty((rows, rowpix // 8, 8), dtype=np.int64)
    p[..., 0] = (a[..., 1] << 2) | (a[..., 0] >> 6)
    p[..., 1] = ((a[..., 0] & 0x3F) << 4) | (a[..., 3] >> 4)
    p[..., 2] = ((a[..., 3] & 0x0F) << 6) | (a[..., 2] >> 2)
    p[..., 3] = ((a[..., 2] & 0x03) << 8) | a[..., 5]
    p[..., 4] = (a[..., 4] << 2) | (a[..., 7] >> 6)
    p[..., 5] = ((a[..., 7] & 0x3F) << 4) | (a[..., 6] >> 4)
    p[..., 6] = ((a[..., 6] & 0x0F) << 6) | (a[..., 9] >> 2)
    p[..., 7] = ((a[..., 9] & 0x03) << 8) | a[..., 8]
    return p.reshape(rows, rowpix).astype(np.uint16)


def main() -> None:
    exe = Path(sys.argv[1])
    prof_path = ROOT / "out" / "film_profiles" / "KGOLD200.FLM"
    prof = RawProfile.load(prof_path)
    pipe = CanonPipeline()
    img = load_image(ROOT / "test_images" / "portrait.jpg")[::8, ::8][:60, :96]
    raw = pipe.jpeg_to_raw(img)
    black = 31
    rng = np.random.default_rng(3)
    v = np.clip(np.round(raw * (1023 - black)) + black, 0, 1023)
    q = np.stack([v[..., 0], v[..., 1], v[..., 1], v[..., 2]], axis=-1)
    q = q + rng.integers(-6, 7, q.shape)  # G1 != G2, bruit, passages sous le noir
    q[0, :8] = rng.integers(0, 40, (8, 4))  # zone sombre / sous le noir
    q[1, :8] = rng.integers(990, 1024, (8, 4))  # hautes lumières écrêtées
    q = np.clip(q, 0, 1023).astype(np.uint16)
    rows, rowpix = 2 * q.shape[0], 2 * q.shape[1]
    assert rowpix % 8 == 0

    # contrôle de l'empaquetage lui-même
    m = quads_to_mosaic(q)
    assert (unpack10(pack10(m), rows, rowpix) == m).all()

    fails = 0
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "in.raw"
        dst = Path(td) / "out.raw"
        src.write_bytes(pack10(m))
        for grain in (0, 1, 2, 3):
            for vig in (0, 2):
                for black in (31, 32):
                    seed = 0x2545F491
                    r = subprocess.run([str(exe), str(prof_path), str(src), str(dst), str(rowpix), str(rows),
                                        str(black), str(grain), str(vig), hex(seed)], capture_output=True, text=True)
                    if r.returncode:
                        print("échec exécution", r.stderr)
                        sys.exit(1)
                    c_out = mosaic_to_quads(unpack10(dst.read_bytes(), rows, rowpix))
                    py_out = process_quads(prof, q, black=black, grain=grain, vignette=vig, seed=seed)
                    diff = int((c_out.astype(int) != py_out.astype(int)).sum())
                    changed = int((c_out != q).sum())
                    status = "OK" if diff == 0 else "DIFFÉRENT"
                    fails += diff > 0
                    print(f"grain={grain} vignette={vig} noir={black} : {status} "
                          f"({diff} pixels différents, {changed} pixels modifiés)")
    print("RÉSULTAT :", "identique bit pour bit" if fails == 0 else f"{fails} cas en échec")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
