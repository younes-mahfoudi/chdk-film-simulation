"""Caractéristiques des appareils Canon pris en charge par CHDK, lues dans ses sources.

Pour chaque modèle (dossier `platform/<nom>/` des sources CHDK), `platform_camera.h` donne :
la profondeur du RAW (10, 12 ou 14 bits), les niveaux de noir et de blanc, l'ordre des
couleurs du capteur (CFA) et la matrice couleur DNG (XYZ -> caméra). Les valeurs absentes
prennent les défauts de `include/camera.h`.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

CFA_NAMES = {0x02010100: "RGGB", 0x01020001: "GRBG", 0x01000201: "GBRG", 0x00010102: "BGGR"}


@dataclass
class Camera:
    platform: str
    bpp: int
    black: int
    white: int
    cfa: int
    colormatrix: np.ndarray  # (3,3) XYZ -> caméra
    illuminant: int  # 1 = lumière du jour, 17 = illuminant A, 21 = D65

    @property
    def vmax(self) -> int:
        return self.white - self.black


# Valeurs de l'IXUS 750 (vérifiées dans platform/ixus750_sd550/platform_camera.h)
IXUS750 = Camera(
    platform="ixus750_sd550", bpp=10, black=31, white=1023, cfa=0x02010100,
    colormatrix=np.array([[0.580280, -0.172239, -0.089707],
                          [-0.206596, 0.634926, 0.063877],
                          [0.010377, 0.062053, 0.242646]]),
    illuminant=1,
)


def _strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    return re.sub(r"//[^\n]*", " ", text)


def _defines(text: str) -> dict[str, str]:
    """#define NOM valeur (avec lignes continuées par \\). La dernière définition gagne."""
    text = _strip_comments(text).replace("\\\n", " ")
    out: dict[str, str] = {}
    for m in re.finditer(r"^\s*#\s*(define|undef)\s+(\w+)[ \t]*([^\n]*)", text, flags=re.M):
        if m.group(1) == "define":
            out[m.group(2)] = m.group(3).strip()
        else:
            out.pop(m.group(2), None)
    return out


def _read(src: Path, rel: str, rev: str | None) -> str:
    p = src / rel
    if p.exists():
        return p.read_text("latin-1")
    if rev is None:
        raise FileNotFoundError(p)
    # clone partiel : lecture directe dans l'historique git (télécharge le fichier si besoin)
    return subprocess.run(["git", "-C", str(src), "show", f"{rev}:{rel}"], capture_output=True,
                          text=True, encoding="latin-1", check=True).stdout


def list_platforms(src: Path, rev: str = "HEAD") -> list[str]:
    r = subprocess.run(["git", "-C", str(src), "ls-tree", "--name-only", f"{rev}:platform"],
                       capture_output=True, text=True, check=True)
    return sorted(n for n in r.stdout.split() if n not in ("generic",) and "." not in n)


def load_camera(src: Path, platform: str, rev: str | None = "HEAD") -> Camera:
    try:
        text = _read(src, f"platform/{platform}/platform_camera.h", rev)
    except (FileNotFoundError, subprocess.CalledProcessError):
        # quelques modèles réutilisent un autre portage (« uses SX280HS as source camera »)
        mk = _read(src, f"platform/{platform}/makefile.inc", rev)
        m = re.search(r"uses\s+(\w+)\s+as\s+source", mk, flags=re.I)
        if not m:
            raise
        cam = load_camera(src, m.group(1).lower(), rev)
        return Camera(platform, cam.bpp, cam.black, cam.white, cam.cfa, cam.colormatrix, cam.illuminant)
    d = _defines(text)

    def num(name: str, default: int) -> int:
        v = d.get(name)
        if v is None:
            return default
        m = re.match(r"\(?\s*(0x[0-9a-fA-F]+|\d+)", v)
        return int(m.group(1), 0) if m else default

    bpp = num("CAM_SENSOR_BITS_PER_PIXEL", 10)
    white = num("CAM_WHITE_LEVEL", (1 << bpp) - 1)
    black = num("CAM_BLACK_LEVEL", (1 << (bpp - 5)) - 1)
    cfa = num("cam_CFAPattern", 0x02010100)
    cm = d.get("CAM_COLORMATRIX1")
    if not cm:
        raise ValueError(f"{platform} : pas de CAM_COLORMATRIX1")
    vals = [int(x) for x in re.findall(r"-?\d+", cm)]
    if len(vals) != 18:
        raise ValueError(f"{platform} : CAM_COLORMATRIX1 illisible")
    mat = np.array([vals[i] / vals[i + 1] for i in range(0, 18, 2)]).reshape(3, 3)
    return Camera(platform, bpp, black, white, cfa, mat, num("cam_CalibrationIlluminant1", 1))
