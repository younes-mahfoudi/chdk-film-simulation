"""Profils pellicule pour le module CHDK « Film » (format FRW1, domaine RAW).

Le module travaille directement sur le RAW 10 bits de l'IXUS 750, avant que Canon
fabrique le JPEG. Tout le modèle de pellicule est précalculé ici en une seule table 3D :

    RAW (R, G, B d'un carré 2x2, noir retiré)  ->  RAW modifié

Pour la calculer on modélise la chaîne Canon (approximation, à affiner en phase 2) :
    RAW -> balance des blancs (lumière du jour) -> matrice caméra -> sRGB linéaire
        -> courbe de contraste Canon -> JPEG
et on cherche le RAW qui, une fois passé dans cette chaîne, donne le JPEG « pellicule »
calculé par le modèle complet (filmlab).

Sur l'appareil, par carré 2x2 (R, G1, G2, B) :
    1. noir retiré, G = (G1+G2)/2, vignettage optionnel ;
    2. « shaper » : racine carrée tabulée -> coordonnée dans la table 3D (Q8) ;
    3. interpolation tétraédrique dans la table N^3 (sorties en 1/16 de niveau RAW) ;
    4. grain : bruit partagé + bruit par couche, amplitude tabulée selon le niveau ;
    5. réécriture : R' et B' directement, G1'/G2' = G' +/- (G1-G2)/2 (garde le détail).

`process_quads` ci-dessous fait exactement les mêmes calculs entiers que le code C,
ce qui permet de vérifier le C sur PC, bit pour bit.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

import colour
import numpy as np

from .model import FilmParams
from .render import Renderer, linear_to_srgb, srgb_to_linear

MAGIC = b"FRW1"
VMAX = 1023 - 31  # plage utile du RAW 10 bits, noir retiré (noir nominal 31)
OUT_SCALE = 16  # sorties en 1/16 de niveau RAW
GRAIN_BINS = 256  # table de grain indexée par sortie >> 6
MIDGRAY = 0.184
DECONTRAST = 0.65

# Matrice DNG de l'IXUS 750 (CHDK, platform_camera.h) : XYZ -> caméra, lumière du jour
CAM_COLORMATRIX1 = np.array([
    [0.580280, -0.172239, -0.089707],
    [-0.206596, 0.634926, 0.063877],
    [0.010377, 0.062053, 0.242646],
])


# ---------------------------------------------------------------- chaîne Canon (approx.)
def camera_matrices() -> tuple[np.ndarray, np.ndarray]:
    """-> (gains de balance des blancs (3,), matrice caméra équilibrée -> sRGB linéaire)."""
    xyz_d65 = colour.xy_to_XYZ(colour.CCS_ILLUMINANTS["CIE 1931 2 Degree Standard Observer"]["D65"])
    cam_white = CAM_COLORMATRIX1 @ xyz_d65
    gains = cam_white[1] / cam_white
    srgb_from_xyz = colour.models.RGB_COLOURSPACE_sRGB.matrix_XYZ_to_RGB
    m = srgb_from_xyz @ np.linalg.inv(CAM_COLORMATRIX1) @ np.diag(1.0 / gains)
    m = m / m.sum(axis=1, keepdims=True)  # un gris caméra équilibré reste gris
    return gains, m


def canon_encode(lin: np.ndarray) -> np.ndarray:
    rel = np.maximum(lin, 0) / MIDGRAY
    jl = MIDGRAY * np.where(rel < 1, rel ** (1 / DECONTRAST), rel)
    return linear_to_srgb(jl)


def canon_decode(s: np.ndarray) -> np.ndarray:
    jl = srgb_to_linear(np.clip(s, 0, 1))
    rel = jl / MIDGRAY
    return MIDGRAY * np.where(rel < 1, np.maximum(rel, 0) ** DECONTRAST, rel)


class CanonPipeline:
    def __init__(self):
        self.gains, self.m = camera_matrices()
        self.minv = np.linalg.inv(self.m)

    def raw_to_jpeg(self, x: np.ndarray) -> np.ndarray:
        """x : RAW noir retiré, normalisé (1 = écrêtage), (..., 3) R,G,B."""
        return canon_encode((x * self.gains) @ self.m.T)

    def jpeg_to_raw(self, j: np.ndarray) -> np.ndarray:
        return (canon_decode(j) @ self.minv.T) / self.gains


# ---------------------------------------------------------------- transformation pellicule
class RawFilm:
    def __init__(self, stock: str, pipe: CanonPipeline | None = None):
        self.stock = stock
        self.pipe = pipe or CanonPipeline()
        self.renderer = Renderer(stock)

    def transform(self, x: np.ndarray, p: FilmParams | None = None) -> np.ndarray:
        """RAW normalisé (..., 3) -> RAW normalisé « pellicule » (sans grain par défaut)."""
        p = p or FilmParams(grain=0.0, seed=0)
        shape = x.shape
        x = x.reshape(-1, 3)
        lin = (x * self.pipe.gains) @ self.pipe.m.T
        peak = lin.max(axis=1)
        k = np.where(peak > 1.0, 1.0 / np.maximum(peak, 1e-9), 1.0)[:, None]
        j = canon_encode(lin * k)
        # le moteur de rendu attend une image (H, W, 3)
        n = j.shape[0]
        w = 1024
        pad = (-n) % w
        jj = np.concatenate([j, np.zeros((pad, 3))]).reshape(-1, w, 3).astype(np.float32)
        jo = self.renderer.render(jj, p).reshape(-1, 3)[:n]
        y = self.pipe.jpeg_to_raw(jo)
        # au-delà de l'écrêtage : on rajoute l'excès tel quel (continuité, pas de plafond)
        y = y + (1.0 - k) * x
        return np.maximum(y, 0).reshape(shape)

    def grain_sigma(self, levels: int = 24, width: int = 1556) -> tuple[np.ndarray, np.ndarray]:
        """Écart-type du grain (en RAW normalisé) selon le niveau de sortie, par couche.

        Mesuré sur des aplats gris rendus avec le grain du modèle, à la résolution des
        carrés 2x2 de l'appareil (3112 / 2 = 1556 de large)."""
        Ls = np.geomspace(0.002, 0.9, levels)
        means, sigmas = [], []
        for i, L in enumerate(Ls):
            x = np.full((48, width, 3), L / self.pipe.gains)
            lin = (x * self.pipe.gains) @ self.pipe.m.T
            j = canon_encode(lin).astype(np.float32)
            jo = self.renderer.render(j, FilmParams(grain=1.0, seed=100 + i))
            y = self.pipe.jpeg_to_raw(jo)
            means.append(y.reshape(-1, 3).mean(0))
            sigmas.append(y.reshape(-1, 3).std(0))
        return np.array(means), np.array(sigmas)


# ---------------------------------------------------------------- profil FRW1
@dataclass
class RawProfile:
    name: str
    n: int
    shaper: np.ndarray  # (1024,) uint16 : coordonnée Q8 dans la table
    lut: np.ndarray  # (n, n, n, 3) uint16 : sortie RAW noir retiré x16
    grain: np.ndarray  # (3, 256) uint16 : amplitude du grain (voir process_quads)

    @staticmethod
    def make_shaper(n: int) -> np.ndarray:
        v = np.arange(1024, dtype=float)
        u = np.sqrt(np.clip(v, 0, VMAX) / VMAX) * (n - 1)
        return np.round(u * 256).astype(np.uint16)

    @classmethod
    def build(cls, film: RawFilm, name: str, n: int = 25) -> "RawProfile":
        shaper = cls.make_shaper(n)
        u = np.arange(n) / (n - 1)
        node = u ** 2  # inverse du shaper (racine carrée)
        r, g, b = np.meshgrid(node, node, node, indexing="ij")
        x = np.stack([r, g, b], axis=-1)
        y = film.transform(x)
        lut = np.clip(np.round(y * VMAX * OUT_SCALE), 0, 1023 * OUT_SCALE).astype(np.uint16)

        means, sigmas = film.grain_sigma()
        grain = np.zeros((3, GRAIN_BINS), dtype=np.uint16)
        centers = (np.arange(GRAIN_BINS) + 0.5) * 64 / (VMAX * OUT_SCALE)  # sortie normalisée
        for c in range(3):
            order = np.argsort(means[:, c])
            sig = np.interp(centers, means[order, c], sigmas[order, c])
            sig_units = sig * VMAX * OUT_SCALE  # en 1/16 de niveau RAW
            amp = np.round(sig_units * 65536.0 / NOISE_STD)
            grain[c] = np.clip(amp, 0, 45000).astype(np.uint16)
        return cls(name, n, shaper, lut, grain)

    # -------------------------------------------------------------- fichier
    def save(self, path: Path) -> None:
        name = self.name.encode("latin-1")[:31].ljust(32, b"\0")
        head = MAGIC + struct.pack("<HH", 1, self.n) + name
        body = (self.shaper.astype("<u2").tobytes() + self.lut.astype("<u2").tobytes()
                + self.grain.astype("<u2").tobytes())
        path.write_bytes(head + body)

    @classmethod
    def load(cls, path: Path) -> "RawProfile":
        data = path.read_bytes()
        assert data[:4] == MAGIC
        _, n = struct.unpack_from("<HH", data, 4)
        name = data[8:40].split(b"\0")[0].decode("latin-1")
        o = 40
        shaper = np.frombuffer(data, "<u2", 1024, o); o += 2048
        lut = np.frombuffer(data, "<u2", n ** 3 * 3, o).reshape(n, n, n, 3); o += n ** 3 * 6
        grain = np.frombuffer(data, "<u2", 3 * GRAIN_BINS, o).reshape(3, GRAIN_BINS)
        return cls(name, n, shaper, lut, grain)


# ---------------------------------------------------------------- calcul « appareil »
# Bruit triangulaire (somme de deux uniformes 15 bits), mélange 9/16 partagé + 14/16 propre
NOISE_STD = 13377.0 * np.sqrt(81 + 196) / 16


def xorshift32(state: np.uint32) -> np.uint32:
    state ^= (state << np.uint32(13)) & np.uint32(0xFFFFFFFF)
    state ^= state >> np.uint32(17)
    state ^= (state << np.uint32(5)) & np.uint32(0xFFFFFFFF)
    return state


def tetra(lut: np.ndarray, n: int, cr, cg, cb) -> np.ndarray:
    """Interpolation tétraédrique entière. c* : coordonnées Q8 (int64 arrays)."""
    def split(c):
        i = c >> 8
        f = c & 255
        top = i >= n - 1
        i = np.where(top, n - 2, i)
        f = np.where(top, 256, f)
        return i, f

    ir, fr = split(cr)
    ig, fg = split(cg)
    ib, fb = split(cb)
    L = lut.reshape(-1, 3).astype(np.int64)
    s_r, s_g, s_b = n * n, n, 1
    base = ir * s_r + ig * s_g + ib * s_b
    c000 = L[base]
    c111 = L[base + s_r + s_g + s_b]
    out = np.empty_like(c000)
    # 6 tétraèdres selon l'ordre des fractions
    conds = [
        (fr >= fg) & (fg >= fb), (fr >= fb) & (fb > fg), (fb > fr) & (fr >= fg),
        (fg > fr) & (fr >= fb), (fg >= fb) & (fb > fr), (fb > fg) & (fg > fr),
    ]
    # pour chaque cas : (premier axe, second axe), fractions (f1 >= f2 >= f3)
    cases = [
        ((s_r,), (s_r + s_g,), fr, fg, fb),
        ((s_r,), (s_r + s_b,), fr, fb, fg),
        ((s_b,), (s_b + s_r,), fb, fr, fg),
        ((s_g,), (s_g + s_r,), fg, fr, fb),
        ((s_g,), (s_g + s_b,), fg, fb, fr),
        ((s_b,), (s_b + s_g,), fb, fg, fr),
    ]
    for cond, (a1, a2, f1, f2, f3) in zip(conds, cases):
        if not cond.any():
            continue
        bb = base[cond]
        p0 = c000[cond]
        p1 = L[bb + a1[0]]
        p2 = L[bb + a2[0]]
        p3 = c111[cond]
        F1, F2, F3 = f1[cond][:, None], f2[cond][:, None], f3[cond][:, None]
        out[cond] = (p0 * 256 + (p1 - p0) * F1 + (p2 - p1) * F2 + (p3 - p2) * F3) >> 8
    return out


def vignette_tables(width_q: int, height_q: int, strength: int) -> tuple[np.ndarray, np.ndarray]:
    """Gains Q12 séparables par colonne et par ligne de carrés. strength : 0..3."""
    k = [0, 1200, 2000, 2800][strength]  # assombrissement aux bords (Q12)

    def axis(n):
        i = np.arange(n, dtype=np.int64)
        t = (2 * i - (n - 1)) * 4096
        d = np.sign(t) * (np.abs(t) // max(n - 1, 1))  # -4096..4096, division tronquée comme en C
        return 4096 - ((k * ((d * d) >> 12)) >> 12)

    return axis(width_q), axis(height_q)


def process_quads(prof: RawProfile, quads: np.ndarray, black: int = 31, grain: int = 2,
                  vignette: int = 0, seed: int = 0x2545F491) -> np.ndarray:
    """Calcul entier identique au C. quads : (H, W, 4) uint16 R,G1,G2,B -> même forme."""
    q = quads.astype(np.int64)
    h, w = q.shape[:2]
    vmax = 1023 - black
    v = np.clip(q - black, 0, vmax)
    r, g1, g2, b = v[..., 0], v[..., 1], v[..., 2], v[..., 3]
    g = (g1 + g2) >> 1
    if vignette:
        vc, vr = vignette_tables(w, h, vignette)
        gain = (vr[:, None] * vc[None, :]) >> 12
        r, g, b = (r * gain) >> 12, (g * gain) >> 12, (b * gain) >> 12
    sh = prof.shaper.astype(np.int64)
    out = tetra(prof.lut, prof.n, sh[r].ravel(), sh[g].ravel(), sh[b].ravel()).reshape(h, w, 3)

    if grain:
        # bruit : un générateur par ligne (graine dépend de la ligne), 4 tirages par carré
        st = (np.uint32(seed) ^ (np.arange(h, dtype=np.uint32) * np.uint32(0x9E3779B9))) | np.uint32(1)
        noise = np.empty((h, w, 4), dtype=np.int64)
        with np.errstate(over="ignore"):
            for x in range(w):
                for k in range(4):
                    st = xorshift32(st)
                    a = (st >> np.uint32(17)).astype(np.int64)
                    st = xorshift32(st)
                    bb = (st >> np.uint32(17)).astype(np.int64)
                    noise[:, x, k] = a + bb - 32767
        gt = prof.grain.astype(np.int64)
        for c in range(3):
            nc = (9 * noise[..., 0] + 14 * noise[..., 1 + c]) >> 4
            amp = gt[c][np.clip(out[..., c] >> 6, 0, GRAIN_BINS - 1)]
            d = (nc * amp) >> 16
            d = d >> 1 if grain == 1 else (d << 1 if grain == 3 else d)
            out[..., c] = out[..., c] + d

    o = (out + OUT_SCALE // 2) >> 4  # vers niveaux RAW
    det = (q[..., 1] - q[..., 2]) >> 1  # détail entre les deux verts
    res = np.empty_like(q)
    res[..., 0] = o[..., 0]
    res[..., 1] = o[..., 1] + det
    res[..., 2] = o[..., 1] - det
    res[..., 3] = o[..., 2]
    res = np.clip(res + black, 0, 1023)
    # sous le noir : inchangé
    res = np.where(q <= black, q, res)
    return res.astype(np.uint16)
