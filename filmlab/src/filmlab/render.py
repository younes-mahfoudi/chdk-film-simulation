"""Rendu complet d'une photo : exposition, halo, développement, grain, tirage."""

from __future__ import annotations

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, zoom

from .model import FilmModel, FilmParams


def srgb_to_linear(x: np.ndarray) -> np.ndarray:
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * x ** (1 / 2.4) - 0.055)


def load_image(path) -> np.ndarray:
    img = Image.open(path)
    img = img.convert("RGB")
    return np.asarray(img, dtype=np.float32) / 255.0


def save_image(arr: np.ndarray, path, quality: int = 95) -> None:
    Image.fromarray((np.clip(arr, 0, 1) * 255 + 0.5).astype(np.uint8)).save(path, quality=quality)


def _pixel_um(width_px: int, p: FilmParams) -> float:
    return p.frame_width_mm * 1000.0 / width_px


def add_vignette(exposure: np.ndarray, amount: float) -> np.ndarray:
    if amount <= 0:
        return exposure
    h, w = exposure.shape[:2]
    y, x = np.ogrid[-1:1:h * 1j, -1:1:w * 1j]
    r2 = (x * x * (w / h) ** 2 + y * y) / (1 + (w / h) ** 2)  # coin = 1
    return exposure * ((1.0 + amount * r2) ** -2)[..., None]


def add_halation(exposure: np.ndarray, p: FilmParams) -> np.ndarray:
    """La lumière forte traverse l'émulsion, rebondit sur le support et revient
    exposer surtout la couche rouge : halo rouge-orangé autour des hautes lumières."""
    if p.halation <= 0:
        return exposure
    h, w = exposure.shape[:2]
    pix = _pixel_um(w, p)
    sigma_px = p.halation_radius_mm * 1000.0 / pix
    k = max(1, int(sigma_px / 6))  # calcul sur une image réduite (rapide)
    lum = exposure.mean(axis=-1)
    hi = np.maximum(lum - 4.0, 0.0)  # seules les très hautes lumières (proches du blanc) diffusent
    small = hi[::k, ::k]
    blur = gaussian_filter(small, sigma_px / k, mode="nearest")
    blur = zoom(blur, (h / blur.shape[0], w / blur.shape[1]), order=1)[:h, :w]
    weights = np.array([1.0, 0.25, 0.03]) * p.halation
    return exposure + blur[..., None] * weights


def add_grain(dens: np.ndarray, dmin: np.ndarray, p: FilmParams, rng: np.random.Generator) -> np.ndarray:
    """Grain en densité, par couche. Loi de Selwyn : l'écart-type varie comme 1/racine(surface)."""
    if p.grain <= 0:
        return dens
    h, w = dens.shape[:2]
    pix = _pixel_um(w, p)
    sigma_px = max(0.35, 0.5 * p.grain_size_um / pix)
    area48 = np.pi * 24.0 ** 2
    std_px = p.grain_rms48 * np.sqrt(area48 / (pix * pix)) * p.grain

    def field():
        n = rng.standard_normal((h, w)).astype(np.float32)
        n = gaussian_filter(n, sigma_px)
        return n / (n.std() + 1e-8)

    shared = field()  # partie commune (grain « luminance »)
    out = dens.copy()
    for c in range(3):
        n = 0.55 * shared + 0.835 * field()
        level = np.sqrt(np.clip(dens[..., c] - dmin[c], 0, None) + 0.05) / np.sqrt(0.75)
        out[..., c] += std_px * level * n
    return out


class Renderer:
    def __init__(self, film: str = "kodak_gold_200", paper: str | None = None):
        self.model = FilmModel(film, paper)
        self._luts: dict[tuple, np.ndarray] = {}

    def lut(self, p: FilmParams) -> np.ndarray:
        key = (p.print_ev, p.black_lift)
        if key not in self._luts:
            self._luts[key] = self.model.build_lut(p.print_ev, p.black_lift)
        return self._luts[key]

    def render(self, srgb: np.ndarray, p: FilmParams) -> np.ndarray:
        m = self.model
        rng = np.random.default_rng(p.seed)
        lin = srgb_to_linear(srgb.astype(np.float32))
        e = m.expose(lin, p)
        e = add_vignette(e, p.vignette)
        e = add_halation(e, p)
        d = m.develop(e, p)
        d = add_grain(d, m.dmin, p, rng)
        out = m.apply_lut(self.lut(p), d)
        return linear_to_srgb(out)
