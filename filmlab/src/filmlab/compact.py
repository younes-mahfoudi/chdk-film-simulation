"""Profil compact pour l'appareil (format .flm) et simulateur en nombres entiers.

Le processeur de l'IXUS 750 (ARM946, sans calcul flottant matériel) ne peut faire que des
opérations entières simples. Le profil réduit donc tout le modèle à des tables :

  1. MAT   : matrice 3x3 (Q12)            entrée linéaire 12 bits -> exposition des couches
  2. LOG   : table 4096 entrées (int16)   exposition -> log2 relatif au gris moyen, en 1/32 IL
  3. CURVE : 3 x 640 entrées (uint16 Q12) log exposition (-12..+8 IL) -> densité du négatif
  4. DIR   : matrice 3x3 (Q12)            coupleurs inter-couches (densité -> décalage en 1/32 IL)
  5. GRAIN : 3 x 64 entrées (uint16)      écart-type du grain selon la densité
  6. PRINT : table 3D 17^3 x 3 (uint16)   densités du négatif -> couleur du tirage (linéaire Q12)

Taille totale ~ 41 Ko. Le simulateur ci-dessous reproduit exactement les calculs prévus en C,
pour mesurer l'écart avec le modèle complet avant d'écrire le module CHDK.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .model import FilmModel, FilmParams, MIDGRAY

Q = 12
ONE = 1 << Q
LOG_STEPS = 32  # pas de 1/32 IL
LOG_MIN, LOG_MAX = -12, 8
CURVE_N = (LOG_MAX - LOG_MIN) * LOG_STEPS  # 640
PRINT_N = 17
GRAIN_N = 64
IN_MAX = 4095  # entrée 12 bits linéaire (le RAW de l'appareil sera ramené à cette échelle)
MAGIC = b"FLM1"


@dataclass
class CompactProfile:
    name: str
    mat: np.ndarray  # (3,3) int32 Q12
    log: np.ndarray  # (4096,) int16, 1/32 IL, relatif au gris moyen
    curve: np.ndarray  # (3, 640) uint16, densité Q12
    dir: np.ndarray  # (3,3) int32 : densité Q12 -> 1/32 IL (après >> 12)
    grain: np.ndarray  # (3, 64) uint16, écart-type en densité Q12 (x grain nominal)
    dmin: np.ndarray  # (3,) int32 Q12
    dlo: np.ndarray  # (3,) int32 Q12 : bornes de la table PRINT
    dhi: np.ndarray
    print_lut: np.ndarray  # (17,17,17,3) uint16, linéaire Q12

    # ------------------------------------------------------------------ export
    @classmethod
    def from_model(cls, m: FilmModel, p: FilmParams) -> "CompactProfile":
        mat = np.round(m.exposure_matrix * ONE).astype(np.int32)

        v = np.arange(4096, dtype=float)
        rel = np.maximum(v, 0.5) / (MIDGRAY * IN_MAX)
        log = np.round((np.log2(rel) + p.exposure_ev) * LOG_STEPS)
        log = np.clip(log, LOG_MIN * LOG_STEPS, LOG_MAX * LOG_STEPS - 1).astype(np.int16)

        curves = m._precorrect(p.dir_couplers) if p.dir_couplers > 0 else m.film.density_curves
        le = (np.arange(CURVE_N) / LOG_STEPS + LOG_MIN) * np.log10(2.0)
        curve = np.stack([m.film.curve(le, i, curves) for i in range(3)])
        curve = np.round(np.clip(curve, 0, None) * ONE).astype(np.uint16)

        # décalage (en log10) = a * W (d - dmin) / somme(W) / 3  ->  converti en 1/32 IL
        w = p.dir_couplers * m.dir_matrix / m.dir_matrix.sum(axis=1, keepdims=True) / 3.0
        dirm = np.round(w / np.log10(2.0) * LOG_STEPS * ONE).astype(np.int32)

        # grain : même loi que le modèle (Selwyn + racine de la densité), à l'échelle d'un pixel IXUS
        pix = p.frame_width_mm * 1000.0 / 3072
        std_px = p.grain_rms48 * np.sqrt(np.pi * 24.0 ** 2 / (pix * pix))
        dgrid = np.linspace(0, 2.0, GRAIN_N)
        g = std_px * np.sqrt(dgrid + 0.05) / np.sqrt(0.75)
        grain = np.round(np.tile(g, (3, 1)) * ONE).astype(np.uint16)

        lo, hi = m.lut_range
        n = PRINT_N
        axes = [np.linspace(lo[i], hi[i], n) for i in range(3)]
        grid = np.stack(np.meshgrid(*axes, indexing="ij"), -1).reshape(-1, 3)
        pl = m.print_negative(grid, p.print_ev, p.black_lift).reshape(n, n, n, 3)
        pl = np.round(np.clip(pl, 0, 1) * ONE).astype(np.uint16)

        q = lambda a: np.round(np.asarray(a) * ONE).astype(np.int32)
        return cls(m.film.name, mat, log, curve, dirm, grain, q(m.dmin), q(lo), q(hi), pl)

    # ------------------------------------------------------------------ fichier
    def save(self, path: Path) -> int:
        name = self.name.encode("ascii", "replace")[:31].ljust(32, b"\0")
        blob = bytearray(MAGIC + struct.pack("<HHHH", CURVE_N, PRINT_N, GRAIN_N, LOG_STEPS) + name)
        for a, t in [(self.mat, "<i4"), (self.dir, "<i4"), (self.dmin, "<i4"), (self.dlo, "<i4"),
                     (self.dhi, "<i4"), (self.log, "<i2"), (self.curve, "<u2"), (self.grain, "<u2"),
                     (self.print_lut, "<u2")]:
            blob += np.ascontiguousarray(a, dtype=t).tobytes()
        path.write_bytes(bytes(blob))
        meta = {"name": self.name, "format": "FLM1", "bytes": len(blob),
                "credits": "Données pellicule/papier : spektrafilm (Andrea Volpato), CC BY-SA 4.0. "
                           "Ce profil dérivé est aussi sous CC BY-SA 4.0."}
        path.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return len(blob)

    # ------------------------------------------------------------------ simulateur entier
    def run(self, lin12: np.ndarray, grain: float = 1.0, seed: int = 1) -> np.ndarray:
        """Entrée : linéaire 12 bits (H, W, 3) int. Sortie : linéaire Q12 (H, W, 3).
        Reproduit le calcul prévu dans l'appareil (tout en entiers, arrondis compris)."""
        x = lin12.astype(np.int64)
        e = (x @ self.mat.T.astype(np.int64)) >> Q
        e = np.clip(e, 0, 4095)
        L = self.log[e].astype(np.int64)  # 1/32 IL
        idx = np.clip(L - LOG_MIN * LOG_STEPS, 0, CURVE_N - 1)
        d0 = np.stack([self.curve[c][idx[..., c]] for c in range(3)], -1).astype(np.int64)
        shift = ((d0 - self.dmin) @ self.dir.T.astype(np.int64)) >> (2 * Q)  # Q12 x Q12
        idx = np.clip(L - shift - LOG_MIN * LOG_STEPS, 0, CURVE_N - 1)
        d = np.stack([self.curve[c][idx[..., c]] for c in range(3)], -1).astype(np.int64)

        if grain > 0:
            rng = np.random.default_rng(seed)
            gi = np.clip((d - self.dmin) * (GRAIN_N - 1) // (2 * ONE), 0, GRAIN_N - 1)
            sd = np.stack([self.grain[c][gi[..., c]] for c in range(3)], -1).astype(np.int64)
            # bruit approximativement gaussien (somme de 4 uniformes), comme en C
            u = rng.integers(-2048, 2048, size=(4,) + d.shape).sum(0)  # écart-type ~ 2365
            shared = rng.integers(-2048, 2048, size=(4,) + d.shape[:-1]).sum(0)[..., None]
            n = (u * 3 + shared * 2) // 4  # mélange commun / par couche
            d = d + (sd * n * int(grain * 256)) // (2365 * 256)

        n = PRINT_N - 1
        t = (d - self.dlo) * (n << 8) // (self.dhi - self.dlo)  # position Q8 dans la table
        t = np.clip(t, 0, (n << 8) - 1)
        i, f = t >> 8, t & 255
        out = np.zeros(d.shape, np.int64)
        for dx in (0, 1):
            wx = f[..., 0] if dx else 256 - f[..., 0]
            for dy in (0, 1):
                wy = f[..., 1] if dy else 256 - f[..., 1]
                for dz in (0, 1):
                    wz = f[..., 2] if dz else 256 - f[..., 2]
                    v = self.print_lut[i[..., 0] + dx, i[..., 1] + dy, i[..., 2] + dz].astype(np.int64)
                    out += v * ((wx * wy * wz) >> 8)[..., None]
        return out >> 16
