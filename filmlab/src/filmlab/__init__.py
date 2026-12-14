"""filmlab : laboratoire de simulation de pellicule (phase 1 du projet IXUS 750)."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .model import FilmParams
from .render import Renderer, load_image, save_image

IMG_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}


def side_by_side(a: np.ndarray, b: np.ndarray, labels=("Original", "Film")) -> Image.Image:
    h, w = a.shape[:2]
    canvas = Image.new("RGB", (w * 2 + 10, h + 40), "white")
    for i, (arr, lab) in enumerate(zip((a, b), labels)):
        canvas.paste(Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8)), (i * (w + 10), 40))
        ImageDraw.Draw(canvas).text((i * (w + 10) + 8, 12), lab, fill="black")
    return canvas


def main() -> None:
    ap = argparse.ArgumentParser(description="Simulation de pellicule sur des photos")
    ap.add_argument("inputs", nargs="+", type=Path, help="photos ou dossiers")
    ap.add_argument("-o", "--out", type=Path, default=Path("out"))
    ap.add_argument("--film", default="kodak_gold_200")
    ap.add_argument("--paper", default=None)
    ap.add_argument("--exposure", type=float, default=0.0, help="IL d'exposition de la pellicule")
    ap.add_argument("--print-ev", type=float, default=0.0)
    ap.add_argument("--dir", type=float, default=0.25, help="coupleurs DIR (saturation)")
    ap.add_argument("--grain", type=float, default=1.0)
    ap.add_argument("--halation", type=float, default=0.0)
    ap.add_argument("--vignette", type=float, default=0.0)
    ap.add_argument("--black-lift", type=float, default=0.004)
    ap.add_argument("--decontrast", type=float, default=0.65, help="atténuation de la courbe JPEG (1 = aucune)")
    ap.add_argument("--max-size", type=int, default=0, help="réduire avant traitement (aperçu rapide)")
    ap.add_argument("--compare", action="store_true", help="écrire aussi une image avant/après")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()

    files = []
    for p in a.inputs:
        files += sorted(f for f in p.rglob("*") if f.suffix.lower() in IMG_EXT) if p.is_dir() else [p]
    a.out.mkdir(parents=True, exist_ok=True)

    r = Renderer(a.film, a.paper)
    params = FilmParams(exposure_ev=a.exposure, print_ev=a.print_ev, dir_couplers=a.dir, grain=a.grain,
                        halation=a.halation, vignette=a.vignette, black_lift=a.black_lift,
                        input_decontrast=a.decontrast, seed=a.seed)
    tag = a.film.replace("kodak_", "").replace("fujifilm_", "")
    for f in files:
        img = load_image(f)
        if a.max_size and max(img.shape[:2]) > a.max_size:
            s = a.max_size / max(img.shape[:2])
            im = Image.fromarray((img * 255).astype(np.uint8))
            img = np.asarray(im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)) / 255.0
        out = r.render(img, params)
        save_image(out, a.out / f"{f.stem}_{tag}.jpg")
        if a.compare:
            side_by_side(img, out, ("Original", r.model.film.name)).save(a.out / f"{f.stem}_{tag}_compare.jpg", quality=92)
        print(f"{f.name} -> {f.stem}_{tag}.jpg")
