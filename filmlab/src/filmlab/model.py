"""Modèle de pellicule couleur négative + tirage papier, à partir des profils spektrafilm.

Chaîne simulée (référence « complète », calculée en spectral) :

    image linéaire  --(spectre de la scène sous D55)-->  exposition des 3 couches du film
    exposition      --(courbes de densité + coupleurs DIR)-->  densités du négatif
    négatif         --(lumière de tirage à travers le négatif, sensibilités du papier)-->  exposition du papier
    papier          --(courbes du papier, colorants, éclairage D50)-->  couleur finale (sRGB)

Le passage « densités du négatif -> couleur finale » est précalculé dans une table 3D,
ce qui rend le rendu rapide et prépare la version embarquée dans l'appareil.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import colour
import numpy as np
from colour.recovery import MSDS_BASIS_FUNCTIONS_sRGB_MALLETT2019
from scipy.ndimage import map_coordinates
from scipy.optimize import least_squares

DATA = Path(__file__).resolve().parents[2] / "data" / "profiles"
SHAPE = colour.SpectralShape(380, 780, 5)
WL = np.arange(380, 781, 5, dtype=float)
MIDGRAY = 0.184


def _sd(sd) -> np.ndarray:
    return sd.copy().align(SHAPE).values


def _msd(msd) -> np.ndarray:
    return msd.copy().align(SHAPE).values


@dataclass
class Profile:
    name: str
    info: dict
    log_sensitivity: np.ndarray  # (81, 3)
    channel_density: np.ndarray  # (81, 3)
    base_density: np.ndarray  # (81,)
    log_exposure: np.ndarray  # (256,)
    density_curves: np.ndarray  # (256, 3)

    @classmethod
    def load(cls, stock: str) -> "Profile":
        d = json.loads((DATA / f"{stock}.json").read_text(encoding="utf-8"))
        data = d["data"]
        wl = np.asarray(data["wavelengths"], float)
        assert np.allclose(wl, WL), "grille spectrale inattendue"

        def arr(key):
            return np.nan_to_num(np.asarray(data[key], float), nan=0.0)

        ls = np.asarray(data["log_sensitivity"], float)
        ls = np.where(np.isfinite(ls), ls, -np.inf)
        return cls(
            name=d["info"]["name"],
            info=d["info"],
            log_sensitivity=ls,
            channel_density=arr("channel_density"),
            base_density=arr("base_density"),
            log_exposure=arr("log_exposure"),
            density_curves=arr("density_curves"),
        )

    @property
    def sensitivity(self) -> np.ndarray:
        return 10.0 ** self.log_sensitivity

    def curve(self, log_e: np.ndarray, channel: int, curves: np.ndarray | None = None) -> np.ndarray:
        c = self.density_curves if curves is None else curves
        return np.interp(log_e, self.log_exposure, c[:, channel])


@dataclass
class FilmParams:
    """Réglages du rendu. Les valeurs par défaut visent un rendu « labo standard »."""

    exposure_ev: float = 0.0  # surexposition (+) / sous-exposition (-) de la pellicule
    print_ev: float = 0.0  # tirage plus clair (+) ou plus sombre (-)
    dir_couplers: float = 0.25  # effets inter-couches (saturation, séparation des couleurs)
    grain: float = 1.0  # 0 = sans grain, 1 = grain nominal de la pellicule
    grain_rms48: float = 0.005  # granularité RMS de référence (ouverture 48 µm), à caler en phase 6
    grain_size_um: float = 12.0  # taille des amas de grain
    frame_width_mm: float = 36.0  # l'image est traitée comme un négatif 24x36
    halation: float = 0.0  # halo rouge autour des hautes lumières (0 = désactivé)
    halation_radius_mm: float = 0.25
    vignette: float = 0.0  # assombrissement des coins (0 = désactivé)
    black_lift: float = 0.004  # noir du tirage ramené au neutre, légèrement relevé (linéaire)
    # Un JPEG contient déjà la courbe de contraste de l'appareil. On l'atténue (pente < 1 dans les
    # ombres) pour se rapprocher de la lumière de la scène. 1.0 = aucune correction (cas du RAW).
    input_decontrast: float = 0.65
    seed: int | None = None


class FilmModel:
    def __init__(self, film: str = "kodak_gold_200", paper: str | None = None, lut_size: int = 33):
        self.film = Profile.load(film)
        self.paper = Profile.load(paper or self.film.info["target_print"])
        self.lut_size = lut_size

        self.cmfs = _msd(colour.MSDS_CMFS["CIE 1931 2 Degree Standard Observer"])
        self.d55 = _sd(colour.SDS_ILLUMINANTS["D55"])
        self.d50 = _sd(colour.SDS_ILLUMINANTS["D50"])
        # lumière d'agrandisseur : halogène ~3200 K
        self.printer_light = _sd(colour.sd_blackbody(3200, SHAPE))
        basis = _msd(MSDS_BASIS_FUNCTIONS_sRGB_MALLETT2019)  # (81, 3) réflectances R, G, B

        # 1) image linéaire sRGB -> exposition des couches (matrice 3x3, normalisée sur le gris)
        m = (self.film.sensitivity * self.d55[:, None]).T @ basis  # (3 couches, 3 entrées)
        self.exposure_matrix = m / m.sum(axis=1, keepdims=True)

        # 2) coupleurs DIR : matrice d'inhibition entre couches
        self.dir_matrix = np.array([[1.0, 0.35, 0.1], [0.3, 1.0, 0.3], [0.1, 0.35, 1.0]])

        # 3) papier -> XYZ (D50) -> sRGB linéaire (D65)
        cat = colour.adaptation.matrix_chromatic_adaptation_VonKries(
            colour.xy_to_XYZ(colour.CCS_ILLUMINANTS["CIE 1931 2 Degree Standard Observer"]["D50"]),
            colour.xy_to_XYZ(colour.CCS_ILLUMINANTS["CIE 1931 2 Degree Standard Observer"]["D65"]),
            transform="Bradford",
        )
        self.xyz_to_srgb = colour.models.RGB_COLOURSPACE_sRGB.matrix_XYZ_to_RGB @ cat
        self._norm = 1.0 / (self.d50 @ self.cmfs[:, 1])
        white = self._paper_xyz(np.zeros((1, 3)), include_base=True)[0]
        self.paper_white_y = white[1]

    # ------------------------------------------------------------------ négatif
    @cached_property
    def dmin(self) -> np.ndarray:
        return self.film.density_curves[0]

    def _precorrect(self, amount: float) -> np.ndarray:
        """Courbes pré-corrigées : avec les coupleurs, un gris garde la courbe publiée."""
        le = self.film.log_exposure
        dc = self.film.density_curves
        shift = amount * ((dc - self.dmin) @ self.dir_matrix.T) / self.dir_matrix.sum(axis=1)
        shift *= 1.0 / 3.0  # échelle : densité -> log exposition
        out = np.empty_like(dc)
        for i in range(3):
            le0 = le - shift[:, i]
            out[:, i] = np.interp(le, le0, dc[:, i])
        return out

    def expose(self, lin_rgb: np.ndarray, p: FilmParams) -> np.ndarray:
        """sRGB linéaire (H, W, 3) -> exposition relative des couches (gris moyen = 1)."""
        if p.input_decontrast != 1.0:
            rel = np.maximum(lin_rgb, 0) / MIDGRAY
            lin_rgb = MIDGRAY * np.where(rel < 1, rel ** p.input_decontrast, rel)
        e = lin_rgb @ self.exposure_matrix.T / MIDGRAY
        return e * 2.0 ** p.exposure_ev

    def develop(self, exposure: np.ndarray, p: FilmParams) -> np.ndarray:
        """Exposition (H, W, 3) -> densités du négatif (H, W, 3), coupleurs DIR inclus."""
        log_e = np.log10(np.maximum(exposure, 1e-6))
        a = p.dir_couplers
        curves = self._precorrect(a) if a > 0 else self.film.density_curves
        d0 = np.stack([self.film.curve(log_e[..., i], i, curves) for i in range(3)], axis=-1)
        if a > 0:
            inhib = a * ((d0 - self.dmin) @ self.dir_matrix.T) / self.dir_matrix.sum(axis=1) / 3.0
            log_e = log_e - inhib
            d0 = np.stack([self.film.curve(log_e[..., i], i, curves) for i in range(3)], axis=-1)
        return d0

    # ------------------------------------------------------------------ tirage
    def _negative_transmittance(self, dens: np.ndarray) -> np.ndarray:
        return 10.0 ** -(dens @ self.film.channel_density.T + self.film.base_density)

    def _paper_exposure(self, dens: np.ndarray) -> np.ndarray:
        t = self._negative_transmittance(dens)
        return (t * self.printer_light) @ self.paper.sensitivity

    def _paper_xyz(self, pdens: np.ndarray, include_base: bool = True) -> np.ndarray:
        dsum = pdens @ self.paper.channel_density.T
        if include_base:
            dsum = dsum + self.paper.base_density
        refl = 10.0 ** -dsum
        return (refl * self.d50) @ self.cmfs * self._norm

    @cached_property
    def _print_balance(self) -> np.ndarray:
        """Décalages par couche (filtrage de tirage) pour qu'un gris moyen sorte neutre à 18 %."""
        base = FilmParams(grain=0)
        d_mid = self.develop(self.expose(np.full((1, 3), MIDGRAY), base), base)
        log_h_mid = np.log10(self._paper_exposure(d_mid))[0]

        target_xyz = MIDGRAY * self.paper_white_y * np.array(colour.xy_to_XYZ(
            colour.CCS_ILLUMINANTS["CIE 1931 2 Degree Standard Observer"]["D50"]))

        def resid(dp):
            return self._paper_xyz(dp[None])[0] - target_xyz

        dp = least_squares(resid, x0=np.full(3, 0.7), bounds=(0, 3)).x
        offs = np.empty(3)
        for j in range(3):
            le_needed = np.interp(dp[j], self.paper.density_curves[:, j], self.paper.log_exposure)
            offs[j] = le_needed - log_h_mid[j]
        return offs

    def _print_raw(self, dens: np.ndarray, print_ev: float) -> np.ndarray:
        log_h = np.log10(np.maximum(self._paper_exposure(dens), 1e-12))
        # négatif -> positif : plus de lumière au tirage = image plus sombre, d'où le signe moins
        log_h = log_h + self._print_balance - print_ev * np.log10(2.0)
        pd = np.stack([self.paper.curve(log_h[:, j], j) for j in range(3)], axis=-1)
        xyz = self._paper_xyz(pd) / self.paper_white_y
        return xyz @ self.xyz_to_srgb.T

    def print_negative(self, dens: np.ndarray, print_ev: float = 0.0, black_lift: float = 0.004) -> np.ndarray:
        """Densités du négatif (N, 3) -> sRGB linéaire (N, 3) du tirage (blanc papier = 1).

        Le noir maximal du papier n'est pas parfaitement neutre (il tire vers le violet) :
        comme un scanner de labo, on cale le point noir par canal sur un noir neutre légèrement relevé."""
        out = self._print_raw(dens, print_ev)
        black = self._print_raw(self.dmin[None], print_ev)[0]
        return (out - black) / (1.0 - black) * (1.0 - black_lift) + black_lift

    # ------------------------------------------------------------------ table 3D
    @cached_property
    def lut_range(self) -> tuple[np.ndarray, np.ndarray]:
        lo = self.dmin - 0.1
        hi = self.film.density_curves.max(axis=0) + 0.15
        return lo, hi

    def build_lut(self, print_ev: float = 0.0, black_lift: float = 0.004) -> np.ndarray:
        n = self.lut_size
        lo, hi = self.lut_range
        axes = [np.linspace(lo[i], hi[i], n) for i in range(3)]
        g = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 3)
        return self.print_negative(g, print_ev, black_lift).reshape(n, n, n, 3)

    def apply_lut(self, lut: np.ndarray, dens: np.ndarray) -> np.ndarray:
        n = lut.shape[0]
        lo, hi = self.lut_range
        idx = (dens - lo) / (hi - lo) * (n - 1)
        idx = np.clip(idx, 0, n - 1)
        coords = np.moveaxis(idx, -1, 0).reshape(3, -1)
        out = np.stack([map_coordinates(lut[..., c], coords, order=1, mode="nearest") for c in range(3)], -1)
        return out.reshape(dens.shape)
