"""Crée des images de test en attendant les photos de l'IXUS :
- une mire : ColorChecker, rampe de gris, dégradés de teintes, point lumineux (halo) ;
- le portrait de test du projet spektrafilm, converti en JPEG sRGB.
Usage : python tools/make_test_images.py <dossier_sortie> [<tif_spektrafilm>]
"""

import sys
from pathlib import Path

import colour
import numpy as np
import tifffile
from PIL import Image

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
W, H = 3072, 2304  # taille d'une photo IXUS 750 (7 Mpx)
img = np.zeros((H, W, 3), np.float32)

# ColorChecker (valeurs de référence D50 -> sRGB D65)
cc = colour.CCS_COLOURCHECKERS["ColorChecker24 - After November 2014"]
xyz = colour.xyY_to_XYZ(np.array(list(cc.data.values())))
rgb = colour.XYZ_to_RGB(xyz, "sRGB", illuminant=cc.illuminant, chromatic_adaptation_transform="Bradford")
rgb = np.clip(rgb, 0, 1)
pw, ph, m = 220, 220, 24
for i, c in enumerate(rgb):
    r, k = divmod(i, 6)
    y0, x0 = 60 + r * (ph + m), 60 + k * (pw + m)
    img[y0:y0 + ph, x0:x0 + pw] = c

# rampe de gris (linéaire en IL : -8 à +2 IL autour du gris moyen)
ramp = 0.184 * 2.0 ** np.linspace(-8, 2.4, W - 120)
img[1060:1260, 60:W - 60] = np.clip(ramp, 0, 1)[None, :, None]

# dégradés de teintes à deux niveaux de saturation
hue = np.linspace(0, 1, W - 120)
for row, (s, v) in enumerate([(0.9, 0.9), (0.45, 0.75)]):
    hsv = np.stack([hue, np.full_like(hue, s), np.full_like(hue, v)], -1)
    srgb = colour.HSV_to_RGB(hsv)
    img[1320 + row * 220:1520 + row * 220, 60:W - 60] = colour.cctf_decoding(srgb)[None]

# point très lumineux sur fond sombre (halo) + tons chair
img[1800:2250, 60:1500] = 0.02
yy, xx = np.ogrid[1800:2250, 60:1500]
spot = np.exp(-(((yy - 2025) ** 2 + (xx - 780) ** 2) / (2 * 25.0 ** 2)))
img[1800:2250, 60:1500] += (spot * 1.0)[..., None]
skin = colour.cctf_decoding(np.array([[0.95, 0.76, 0.65], [0.85, 0.62, 0.48], [0.62, 0.42, 0.30], [0.40, 0.26, 0.18]]))
for i, c in enumerate(skin):
    img[1800:2250, 1600 + i * 360:1940 + i * 360] = c

# les sorties sont des JPEG sRGB comme ceux de l'appareil
srgb = colour.cctf_encoding(np.clip(img, 0, 1))
Image.fromarray((srgb * 255 + 0.5).astype(np.uint8)).save(out / "mire.jpg", quality=95)

if len(sys.argv) > 2:
    t = tifffile.imread(sys.argv[2]).astype(np.float32)[..., :3]
    lin = colour.RGB_to_RGB(t, "ProPhoto RGB", "sRGB", chromatic_adaptation_transform="Bradford", apply_cctf_decoding=False, apply_cctf_encoding=False)
    lin = lin / np.percentile(colour.sRGB_to_XYZ(np.clip(lin, 0, None), apply_cctf_decoding=False)[..., 1], 99.5) * 0.9
    s = colour.cctf_encoding(np.clip(lin, 0, 1))
    Image.fromarray((s * 255 + 0.5).astype(np.uint8)).save(out / "portrait.jpg", quality=95)
print("ok")
