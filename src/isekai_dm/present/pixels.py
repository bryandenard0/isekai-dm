"""Pixel art out of a painting: one pixel grid and one small palette for every picture, so they all look alike.
Deterministic: the same painting gives the same bytes."""
from __future__ import annotations

import io

from PIL import Image

GRID, COLORS, TIMES = 128, 128, 4


def _png(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def pixelate(png: bytes, grid: int = GRID, colors: int = COLORS) -> bytes:
    """The painting's middle square on a `grid` x `grid` pixel grid, with at most `colors` colors."""
    img = Image.open(io.BytesIO(png)).convert("RGB")
    side = min(img.size)
    left, top = (img.width - side) // 2, (img.height - side) // 2
    small = img.crop((left, top, left + side, top + side)).resize((grid, grid), Image.Resampling.BOX)
    # MAXCOVERAGE, not MEDIANCUT: that one shares the palette out by area, and gave eyes the color of a cloak or armor.
    return _png(small.quantize(colors, method=Image.Quantize.MAXCOVERAGE, kmeans=8, dither=Image.Dither.NONE))


def side_by_side(left: bytes, right: bytes, times: int = TIMES) -> bytes:
    """Two pictures in one, enlarged, with a gap between them."""
    a, b = (Image.open(io.BytesIO(p)).convert("RGB") for p in (left, right))
    gap = a.width // 8
    both = Image.new("RGB", (a.width + gap + b.width, max(a.height, b.height)), (30, 31, 34))
    both.paste(a, (0, 0))
    both.paste(b, (a.width + gap, 0))
    return enlarge(_png(both), times)


def enlarge(png: bytes, times: int = TIMES) -> bytes:
    """The same picture with every pixel `times` as wide and as tall, edges hard."""
    img = Image.open(io.BytesIO(png))
    return _png(img.resize((img.width * times, img.height * times), Image.Resampling.NEAREST))
