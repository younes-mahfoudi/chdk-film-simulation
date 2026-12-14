"""Images for the README: per-stock tone curves and an illustration of the camera menu.

    uv run python tools/make_readme_images.py            # writes ../docs/img/

Tone curves: a neutral grey ramp (-6 to +2 EV around mid grey) goes through the IXUS 750
profiles exactly as the camera module computes it (process_quads, no grain), then through
the modelled Canon JPEG pipeline. The dashed grey line is the camera without the module.
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from filmlab.cameras import IXUS750  # noqa: E402
from filmlab.rawprofile import MIDGRAY, CanonPipeline, RawProfile, process_quads  # noqa: E402
from make_film_profiles import STOCKS, from_quads, to_quads  # noqa: E402

FILMS = ROOT.parent / "chdk" / "films"
OUT = ROOT.parent / "docs" / "img"

INK = "#1f1f1f"
MUTED = "#6b6b6b"
GRID = "#e4e4e4"
CHANNELS = (("R", "#d1453b"), ("G", "#3a9a4a"), ("B", "#3a6fd1"))


def tone_curves() -> None:
    pipe = CanonPipeline(IXUS750)
    ev = np.linspace(-6, 2, 321)
    lum = MIDGRAY * 2.0 ** ev
    # neutral grey in the RAW domain (what the sensor records for a grey card in daylight)
    raw = np.clip((lum[:, None] * np.ones(3)) @ pipe.minv.T / pipe.gains, 0, 1)
    base = np.clip(pipe.raw_to_jpeg(raw), 0, 1)
    q = to_quads(raw[None, :, :], IXUS750)

    fig, axes = plt.subplots(2, 4, figsize=(13, 7.2), sharex=True, sharey=True)
    fig.patch.set_facecolor("white")
    for ax, (short, (_, label)) in zip(axes.flat, STOCKS.items()):
        prof = RawProfile.load(FILMS / f"{short}.FLM")
        out = from_quads(process_quads(prof, q, grain=0), IXUS750)[0]
        jpg = np.clip(pipe.raw_to_jpeg(out), 0, 1)

        ax.plot(ev, base[:, 1] * 255, color=MUTED, lw=1.5, ls=(0, (4, 3)), zorder=2)
        for c, (name, col) in enumerate(CHANNELS):
            ax.plot(ev, jpg[:, c] * 255, color=col, lw=2, zorder=3, solid_capstyle="round")
        # the rendered grey ramp, as a strip under the curves
        strip = np.repeat(jpg[None, :, :], 12, axis=0)
        ax.imshow(strip, extent=(ev[0], ev[-1], -34, -8), aspect="auto", zorder=5)
        ax.set_title(label, fontsize=12, color=INK, loc="left", pad=6)
        ax.set_ylim(-36, 262)
        ax.set_xlim(ev[0], ev[-1])
        ax.set_yticks([0, 64, 128, 192, 255])
        ax.set_xticks([-6, -4, -2, 0, 2])
        ax.grid(True, color=GRID, lw=0.8)
        ax.tick_params(colors=MUTED, labelsize=9, length=0)
        for s in ax.spines.values():
            s.set_visible(False)
    for ax in axes[1]:
        ax.set_xlabel("exposure relative to mid grey (EV)", fontsize=9, color=MUTED)
    for ax in axes[:, 0]:
        ax.set_ylabel("JPEG value (0–255)", fontsize=9, color=MUTED)

    handles = [plt.Line2D([], [], color=col, lw=2) for _, col in CHANNELS]
    handles.append(plt.Line2D([], [], color=MUTED, lw=1.5, ls=(0, (4, 3))))
    fig.legend(handles, ["red", "green", "blue", "camera without the module"], loc="upper center",
               ncol=4, frameon=False, fontsize=10, labelcolor=INK, bbox_to_anchor=(0.5, 1.0))
    fig.suptitle("Tone curves of a neutral grey ramp (IXUS 750 profiles, no grain)",
                 fontsize=13, color=INK, y=1.045)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(OUT / "tone-curves.png", dpi=110, bbox_inches="tight")
    plt.close(fig)


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    for name in (("consolab.ttf" if bold else "consola.ttf"), "DejaVuSansMono.ttf", "cour.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def menu_frames() -> list[Image.Image]:
    """Illustration of the CHDK menu (drawn here, not a camera screenshot), 2x the 320x240 screen."""
    W, H = 640, 480
    # neutral background standing in for the live view
    y = np.linspace(0, 1, H)[:, None, None]
    x = np.linspace(0, 1, W)[None, :, None]
    bg = (np.array([70, 92, 118]) * (1 - y) + np.array([150, 120, 86]) * y) * (0.8 + 0.2 * x)
    bg = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8))

    f_title, f_row = _font(24, True), _font(22)
    rows = [("Enable", "[x]"), ("Film stock", None), ("Grain", "Normal"),
            ("Vignetting", "Light"), ("Processing time", "—"), ("<- Back", "")]
    frames = []
    for _, label in STOCKS.values():
        im = bg.copy()
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        x0, y0, x1 = 40, 50, W - 40
        rh = 40
        d.rectangle((x0, y0, x1, y0 + 46 + rh * len(rows) + 14), fill=(16, 16, 16, 215))
        d.rectangle((x0, y0, x1, y0 + 46), fill=(36, 56, 110, 240))
        d.text(((x0 + x1) // 2, y0 + 23), "Film simulation", font=f_title, fill="white", anchor="mm")
        for i, (name, val) in enumerate(rows):
            ry = y0 + 52 + i * rh
            sel = name == "Film stock"
            if sel:
                d.rectangle((x0 + 6, ry, x1 - 6, ry + rh - 4), fill=(225, 190, 60, 255))
            ink = (20, 20, 20) if sel else (235, 235, 235)
            d.text((x0 + 18, ry + (rh - 4) // 2), name, font=f_row, fill=ink, anchor="lm")
            text = f"< {label} >" if sel else val
            d.text((x1 - 18, ry + (rh - 4) // 2), text, font=f_row, fill=ink, anchor="rm")
        d.text((W - 16, H - 14), "<ALT>", font=_font(18, True), fill=(255, 255, 255, 230), anchor="rb")
        frames.append(Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB"))
    return frames


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tone_curves()
    frames = menu_frames()
    frames[0].save(OUT / "menu.png")
    frames[0].save(OUT / "menu.gif", save_all=True, append_images=frames[1:], duration=1300, loop=0,
                   optimize=True)
    print("ok ->", OUT)


if __name__ == "__main__":
    main()
