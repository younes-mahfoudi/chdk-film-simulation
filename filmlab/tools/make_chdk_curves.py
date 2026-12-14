"""Courbes CHDK « pellicule » (version 0, sans module) pour l'IXUS 750.

CHDK sait déjà appliquer un fichier de courbes personnalisées (menu
Enhanced Photo Operations > Custom curves > Custom) : 4 courbes de 1024
valeurs uint16 (R, G1, G2, B pour un capteur RGGB), appliquées au RAW
10 bits juste avant que Canon fabrique le JPEG.

Une courbe par canal ne peut pas tout reproduire (pas de mélange entre
couleurs, pas de grain), mais elle capte la tonalité, les noirs relevés,
la dominante chaude/froide et une partie de la saturation.

Méthode :
1. Sur des images de test, on calcule le rendu complet de la pellicule
   (modèle filmlab, sans grain).
2. Pour chaque canal, on ajuste la meilleure courbe 1D entrée -> sortie
   (moyenne par tranche, lissée, rendue croissante).
3. On transpose cette courbe du domaine JPEG au domaine RAW linéaire :
   T(x) = D^-1( M( D(x) ) ), où D approxime le traitement Canon
   (balance des blancs, courbe de contraste, gamma sRGB).
"""

from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from filmlab.model import FilmParams  # noqa: E402
from filmlab.render import Renderer, linear_to_srgb, load_image, save_image, srgb_to_linear  # noqa: E402

MIDGRAY = 0.184
DECONTRAST = 0.65  # même hypothèse que le labo (courbe Canon dans les ombres)

# Capteur IXUS 750 (platform_camera.h / camera.h de CHDK)
BLACK, WHITE = 31, 1023
# Gains de balance des blancs lumière du jour, estimés (à mesurer en phase 2).
WB_GAINS = np.array([1.9, 1.0, 1.5])

# Nom 8.3 (FAT, CHDK) -> profil spektrafilm, libellé
STOCKS = {
    "KGOLD200": ("kodak_gold_200", "Kodak Gold 200"),
    "KULTR400": ("kodak_ultramax_400", "Kodak UltraMax 400"),
    "KPORT160": ("kodak_portra_160", "Kodak Portra 160"),
    "KPORT400": ("kodak_portra_400", "Kodak Portra 400"),
    "KEKTR100": ("kodak_ektar_100", "Kodak Ektar 100"),
    "FSUPR400": ("fujifilm_xtra_400", "Fujifilm Superia X-TRA 400"),
    "FC200": ("fujifilm_c200", "Fujifilm C200"),
    "FPRO400H": ("fujifilm_pro_400h", "Fujifilm Pro 400H"),
}

NBINS = 256


# ---------------------------------------------------------------- traitement Canon (approx.)
def canon_encode(lin: np.ndarray) -> np.ndarray:
    """Scène linéaire (après balance des blancs) -> valeur JPEG 0..1."""
    rel = np.maximum(lin, 0) / MIDGRAY
    jl = MIDGRAY * np.where(rel < 1, rel ** (1 / DECONTRAST), rel)
    return linear_to_srgb(jl)


def canon_decode(s: np.ndarray) -> np.ndarray:
    jl = srgb_to_linear(np.clip(s, 0, 1))
    rel = jl / MIDGRAY
    return MIDGRAY * np.where(rel < 1, np.maximum(rel, 0) ** DECONTRAST, rel)


# ---------------------------------------------------------------- ajustement 1D
def fit_curves(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """src, dst : (N, 3) en valeurs JPEG 0..1 -> (3, NBINS) courbes M_c."""
    x = np.linspace(0, 1, NBINS)
    curves = np.empty((3, NBINS))
    for c in range(3):
        idx = np.clip((src[:, c] * (NBINS - 1) + 0.5).astype(int), 0, NBINS - 1)
        s = np.bincount(idx, weights=dst[:, c], minlength=NBINS)
        n = np.bincount(idx, minlength=NBINS).astype(float)
        have = n > 20
        y = np.interp(x, x[have], s[have] / n[have])
        # extrémités : on prolonge avec la pente observée
        y = gaussian_filter1d(y, 3, mode="nearest")
        y = np.maximum.accumulate(y)  # courbe croissante
        curves[c] = np.clip(y, 0, 1)
    return curves


def apply_curves_jpeg(img: np.ndarray, curves: np.ndarray) -> np.ndarray:
    x = np.linspace(0, 1, NBINS)
    return np.stack([np.interp(img[..., c], x, curves[c]) for c in range(3)], axis=-1)


# ---------------------------------------------------------------- domaine RAW
def raw_curves(curves: np.ndarray) -> np.ndarray:
    """(3, NBINS) M_c JPEG -> (4, 1024) uint16 pour CHDK (ordre R, G1, G2, B)."""
    xs = np.linspace(0, 1, NBINS)
    raw = np.arange(1024, dtype=float)
    out = {}
    for c in range(3):
        g = WB_GAINS[c]
        lin = np.maximum(raw - BLACK, 0) / (WHITE - BLACK) * g  # scène linéaire équilibrée
        s = canon_encode(lin)
        m = np.interp(s, xs, curves[c])
        lin2 = canon_decode(m)
        r = BLACK + lin2 / g * (WHITE - BLACK)
        # Au-delà du blanc (couleurs saturées très claires, possible pour R et B à cause
        # des gains de balance), on ne plafonne pas : rampe continue jusqu'à 1023 pour
        # garder le détail.
        over = lin >= 1.0
        if over.any():
            t = int(np.argmax(over))
            r[t:] = r[t] + (raw[t:] - t) * (1023 - r[t]) / max(1023 - t, 1)
        r = np.where(raw <= BLACK, raw, r)  # sous le noir : inchangé
        r = np.maximum.accumulate(np.clip(np.round(r), 0, 1023))
        out[c] = r.astype(np.uint16)
    return np.stack([out[0], out[1], out[1], out[2]])


def save_cv(curves4: np.ndarray, path: Path) -> None:
    assert curves4.shape == (4, 1024) and curves4[0, 0] <= 1023
    path.write_bytes(struct.pack("<4096H", *curves4.ravel().tolist()))


def main() -> None:
    out_dir = ROOT / "out" / "chdk_curves"
    out_dir.mkdir(parents=True, exist_ok=True)
    tests = [load_image(ROOT / "test_images" / n) for n in ("portrait.jpg", "mire.jpg")]
    # Ajustement sur une rampe de gris : la courbe de chaque canal reproduit exactement
    # le rendu de la pellicule sur les neutres (tonalité, noirs, teinte des ombres et des
    # hautes lumières). Ajuster sur des photos ou des couleurs au hasard crée des
    # dominantes (une courbe par canal ne sait pas représenter le mélange des couleurs).
    ramp = np.repeat(np.linspace(0, 1, 1024, dtype=np.float32)[:, None], 3, axis=1)
    fit_imgs = [np.tile(ramp, (64, 1)).reshape(256, 256, 3)]
    preview_src = tests[0]

    p = FilmParams(grain=0.0, seed=0)
    previews = [preview_src]
    labels = ["Original"]
    manifest = {}
    for short, (stock, label) in STOCKS.items():
        r = Renderer(stock)
        src = np.concatenate([f.reshape(-1, 3) for f in fit_imgs])
        dst = np.concatenate([r.render(f, p).reshape(-1, 3) for f in fit_imgs])
        curves = fit_curves(src, dst)
        cv = raw_curves(curves)
        save_cv(cv, out_dir / f"{short}.CV")
        prev = apply_curves_jpeg(preview_src, curves)
        full = r.render(preview_src, p)
        err = float(np.sqrt(np.mean((prev - full) ** 2)) * 255)
        manifest[short] = {"stock": stock, "label": label, "rms_vs_full_model_8bit": round(err, 1)}
        if short == "KGOLD200":
            previews.append(full)
            labels.append("Gold 200 (modèle complet, réf.)")
        previews.append(prev)
        labels.append(label)
        print(f"{short}.CV  {label:28s}  écart moyen vs modèle complet : {err:4.1f}/255")

    (out_dir / "curves.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), "utf-8")
    contact_sheet(previews, labels, out_dir / "apercu_courbes.jpg")


def contact_sheet(imgs, labels, path: Path, cols: int = 5) -> None:
    from PIL import Image, ImageDraw, ImageFont

    h, w = imgs[0].shape[:2]
    scale = 420 / w
    tw, th = int(w * scale), int(h * scale)
    rows = (len(imgs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * (th + 30)), "white")
    try:
        font = ImageFont.truetype("arial.ttf", 18)
    except OSError:
        font = ImageFont.load_default()
    for i, (im, lab) in enumerate(zip(imgs, labels)):
        tile = Image.fromarray((np.clip(im, 0, 1) * 255 + 0.5).astype(np.uint8)).resize((tw, th))
        x, y = (i % cols) * tw, (i // cols) * (th + 30)
        sheet.paste(tile, (x, y + 30))
        ImageDraw.Draw(sheet).text((x + 8, y + 5), lab, fill="black", font=font)
    sheet.save(path, quality=92)


if __name__ == "__main__":
    main()
