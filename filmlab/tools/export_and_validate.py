"""Exporte le profil compact .flm et mesure son écart avec le modèle complet (sans grain).

Écart exprimé en ΔE 2000 : < 1 invisible, 1-2 visible seulement côte à côte, > 3 nettement visible.
Usage : python tools/export_and_validate.py <dossier_images> <dossier_sortie> [film]
"""

import sys
from pathlib import Path

import colour
import numpy as np

from filmlab.compact import CompactProfile
from filmlab.model import FilmModel, FilmParams, MIDGRAY
from filmlab.render import linear_to_srgb, load_image, save_image, srgb_to_linear

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
film = sys.argv[3] if len(sys.argv) > 3 else "kodak_gold_200"
dst.mkdir(parents=True, exist_ok=True)

m = FilmModel(film)
p = FilmParams(grain=0)
prof = CompactProfile.from_model(m, p)
size = prof.save(dst / f"{film}.flm")
print(f"profil {film}.flm : {size} octets")


def lab(lin):
    return colour.XYZ_to_Lab(colour.sRGB_to_XYZ(np.clip(lin, 0, 1), apply_cctf_decoding=False))


for f in sorted(src.glob("*.jpg")):
    img = load_image(f)[::2, ::2]  # moitié de la taille : suffisant pour mesurer
    lin = srgb_to_linear(img)
    rel = np.maximum(lin, 0) / MIDGRAY
    lin = MIDGRAY * np.where(rel < 1, rel ** p.input_decontrast, rel)  # même entrée pour les deux
    p1 = FilmParams(grain=0, input_decontrast=1.0)

    # référence : modèle complet, tirage calculé en spectral pixel par pixel (pas de table)
    dens = m.develop(m.expose(lin, p1), p1)
    ref = m.print_negative(dens.reshape(-1, 3), p1.print_ev, p1.black_lift).reshape(dens.shape)

    # appareil : calcul entier
    lin12 = np.round(np.clip(lin, 0, 1) * 4095).astype(np.int64)
    out = prof.run(lin12, grain=0) / 4096.0

    de = colour.delta_E(lab(ref), lab(out), method="CIE 2000")
    print(f"{f.name:14s} ΔE2000 moyen {de.mean():.2f}  95e centile {np.percentile(de, 95):.2f}  max {de.max():.1f}")
    save_image(linear_to_srgb(out), dst / f"{f.stem}_appareil_sans_grain.jpg")
    out_g = prof.run(lin12, grain=1.0) / 4096.0
    save_image(linear_to_srgb(out_g), dst / f"{f.stem}_appareil.jpg")
