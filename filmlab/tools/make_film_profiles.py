"""Génère les profils FRW2 du module CHDK « Film » pour un modèle d'appareil.

Usage :
  python tools/make_film_profiles.py                          # IXUS 750 (données intégrées)
  python tools/make_film_profiles.py --chdk-src CHDK --platform g9
  python tools/make_film_profiles.py --chdk-src CHDK --list    # modèles disponibles
Options : --n 17 (taille de la table), --only KGOLD200, --check (fidélité, ΔE 2000)

Les profils sont écrits dans out/film_profiles/<platform>/ ; à copier dans CHDK/FILMS/
sur la carte. Le module n'affiche que les profils faits pour l'appareil qui l'exécute.

Vérification (--check) : une photo de test est ramenée en « RAW » par la chaîne Canon
inverse, traitée par le calcul entier de l'appareil (identique au C), repassée dans la
chaîne Canon, puis comparée au rendu du modèle complet.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import colour
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from filmlab.cameras import CFA_NAMES, IXUS750, list_platforms, load_camera  # noqa: E402
from filmlab.model import FilmParams  # noqa: E402
from filmlab.rawprofile import CanonPipeline, RawFilm, RawProfile, process_quads  # noqa: E402
from filmlab.render import load_image, save_image  # noqa: E402

# nom de fichier 8.3 -> (profil spektrafilm, nom affiché sur l'appareil)
STOCKS = {
    "KGOLD200": ("kodak_gold_200", "Kodak Gold 200"),
    "KULTR400": ("kodak_ultramax_400", "Kodak UltraMax 400"),
    "KPORT160": ("kodak_portra_160", "Kodak Portra 160"),
    "KPORT400": ("kodak_portra_400", "Kodak Portra 400"),
    "KEKTR100": ("kodak_ektar_100", "Kodak Ektar 100"),
    "FSUPR400": ("fujifilm_xtra_400", "Fuji Superia 400"),
    "FC200": ("fujifilm_c200", "Fuji C200"),
    "FPRO400H": ("fujifilm_pro_400h", "Fuji Pro 400H"),
}


def to_quads(x: np.ndarray, cam) -> np.ndarray:
    v = np.clip(np.round(x * cam.vmax) + cam.black, 0, cam.white).astype(np.uint16)
    return np.stack([v[..., 0], v[..., 1], v[..., 1], v[..., 2]], axis=-1)


def from_quads(q: np.ndarray, cam) -> np.ndarray:
    v = q.astype(float) - cam.black
    rgb = np.stack([v[..., 0], (v[..., 1] + v[..., 2]) / 2, v[..., 3]], axis=-1)
    return np.maximum(rgb, 0) / cam.vmax


def delta_e(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    la = colour.XYZ_to_Lab(colour.sRGB_to_XYZ(np.clip(a, 0, 1)))
    lb = colour.XYZ_to_Lab(colour.sRGB_to_XYZ(np.clip(b, 0, 1)))
    return colour.delta_E(la, lb, method="CIE 2000")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chdk-src", type=Path, help="sources CHDK (pour un autre modèle que l'IXUS 750)")
    ap.add_argument("--platform", default="ixus750_sd550")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--n", type=int, default=17)
    ap.add_argument("--only", default=None)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    if args.list:
        for p in list_platforms(args.chdk_src):
            try:
                c = load_camera(args.chdk_src, p)
                print(f"{p:22s} {c.bpp} bits  {CFA_NAMES.get(c.cfa, hex(c.cfa))}  noir {c.black}  blanc {c.white}")
            except Exception as e:  # noqa: BLE001
                print(f"{p:22s} non pris en charge : {e}")
        return

    cam = load_camera(args.chdk_src, args.platform) if args.chdk_src else IXUS750
    if not args.chdk_src and args.platform != IXUS750.platform:
        sys.exit("--chdk-src est nécessaire pour un autre modèle que l'IXUS 750")
    out = ROOT / "out" / "film_profiles" / cam.platform
    out.mkdir(parents=True, exist_ok=True)
    pipe = CanonPipeline(cam)
    print(f"{cam.platform} : {cam.bpp} bits, {CFA_NAMES.get(cam.cfa, hex(cam.cfa))}, noir {cam.black}, "
          f"blanc {cam.white}, gains lumière du jour {np.round(pipe.gains, 3)}")
    tests = {n: load_image(ROOT / "test_images" / f"{n}.jpg") for n in ("portrait", "mire")
             if (ROOT / "test_images" / f"{n}.jpg").exists()}
    report = {"camera": {"platform": cam.platform, "bpp": cam.bpp, "black": cam.black, "white": cam.white,
                         "cfa": CFA_NAMES.get(cam.cfa, hex(cam.cfa)), "wb_gains": [round(g, 4) for g in pipe.gains]}}
    for short, (stock, label) in STOCKS.items():
        if args.only and short != args.only:
            continue
        film = RawFilm(stock, pipe)
        prof = RawProfile.build(film, label, args.n)
        path = out / f"{short}.FLM"
        prof.save(path)
        prof = RawProfile.load(path)
        line = f"{short}.FLM  {label:20s} {path.stat().st_size / 1024:5.1f} Ko"
        rep = {"label": label, "stock": stock, "bytes": path.stat().st_size}
        if args.check:
            for tname, img in tests.items():
                img = img[::2, ::2]
                ref = film.renderer.render(img, FilmParams(grain=0.0, seed=0))
                raw = pipe.jpeg_to_raw(img)
                dev = pipe.raw_to_jpeg(from_quads(process_quads(prof, to_quads(raw, cam), grain=0), cam))
                de = delta_e(dev, ref)
                rep[tname] = {"dE_mean": round(float(de.mean()), 2), "dE_p95": round(float(np.percentile(de, 95)), 2)}
                line += f" | {tname}: ΔE moy {de.mean():.2f} p95 {np.percentile(de, 95):.2f}"
                if short == "KGOLD200" and tname == "portrait":
                    save_image(np.concatenate([img, ref, dev], axis=1), out / "verif_gold_portrait.jpg")
        print(line)
        report[short] = rep
    (out / "profiles.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), "utf-8")


if __name__ == "__main__":
    main()
