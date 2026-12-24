"""A map as a picture (Plan 16b): parchment, north up, an icon for each kind of place. All drawn by code, so the names
are right and it costs nothing."""
from __future__ import annotations

import functools
import io
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

from isekai_dm.present.bracket_image import fit
from isekai_dm.present.map_layout import Layout, Spot

PAPER, EDGE, STAIN = (226, 206, 166), (122, 88, 52), (216, 194, 150)
INK, FAINT, PATH, GOLD = (58, 38, 24), (140, 116, 86), (132, 92, 56), (222, 162, 32)
WALL, ROOF, STONE, WOOD = (240, 226, 196), (168, 62, 46), (134, 130, 134), (120, 80, 48)
LEAF, GRASS, BLUE, DARK = (70, 118, 62), (142, 162, 82), (70, 126, 168), (48, 40, 48)

MARGIN, TOP, FOOT = 24, 64, 34
MOST = 1900                     # pixels a side, for the places
CELL_W, CELL_H = 150, 112       # with room to spare
ROOMY = 12                      # more columns or rows than this, and distances are drawn alike


@dataclass(frozen=True)
class Tile:
    spot: Spot
    x0: int
    y0: int
    x1: int
    y1: int


# --- icons, on a 16 x 16 grid -------------------------------------------------------------------------------
def _house(d, x, y, w, h, wall=WALL, roof=ROOF):
    d.rectangle((x, y, x + w, y + h), fill=wall, outline=INK)
    d.polygon((x - 1, y, x + w + 1, y, x + w // 2, y - w // 2 - 1), fill=roof, outline=INK)


def _settlement(d):
    _house(d, 1, 8, 5, 6)
    _house(d, 9, 9, 5, 5)
    _house(d, 5, 6, 5, 8, roof=STONE)
    d.rectangle((7, 11, 8, 14), fill=WOOD)


def _building(d):
    _house(d, 3, 7, 10, 7)
    d.rectangle((7, 10, 9, 14), fill=WOOD)


def _room(d):
    d.rectangle((2, 2, 13, 14), fill=WALL, outline=INK)
    d.rectangle((5, 6, 10, 14), fill=WOOD, outline=INK)
    d.point((9, 10), fill=GOLD)


def _road(d):
    d.polygon((6, 1, 9, 1, 13, 14, 2, 14), fill=STAIN, outline=INK)
    for y in (3, 7, 11):
        d.line((7, y, 7, y + 1), fill=WOOD, width=2)


def _tree(d, x, y):
    d.rectangle((x + 2, y + 6, x + 3, y + 8), fill=WOOD)
    d.polygon((x, y + 6, x + 5, y + 6, x + 3, y, x + 2, y), fill=LEAF, outline=INK)


def _forest(d):
    _tree(d, 5, 1)
    _tree(d, 1, 6)
    _tree(d, 9, 6)


def _field(d):
    d.rectangle((1, 4, 14, 13), fill=GRASS, outline=INK)
    for x in (4, 7, 10):
        d.line((x, 5, x, 12), fill=LEAF)


def _hills(d):
    d.pieslice((5, 4, 17, 20), 180, 360, fill=LEAF, outline=INK)
    d.pieslice((-1, 6, 10, 20), 180, 360, fill=GRASS, outline=INK)


def _mountain(d):
    d.polygon((0, 14, 7, 1, 15, 14), fill=STONE, outline=INK)
    d.polygon((5, 5, 7, 1, 10, 5, 8, 7), fill=WALL)


def _water(d):
    d.ellipse((0, 3, 15, 13), fill=BLUE, outline=INK)
    d.line((4, 7, 7, 7), fill=WALL)
    d.line((8, 10, 11, 10), fill=WALL)


def _cave(d):
    d.polygon((0, 14, 3, 4, 8, 1, 13, 5, 15, 14), fill=STONE, outline=INK)
    d.pieslice((4, 6, 12, 22), 180, 360, fill=DARK)


def _ruin(d):
    d.rectangle((1, 5, 4, 14), fill=STONE, outline=INK)
    d.rectangle((7, 9, 9, 14), fill=STONE, outline=INK)
    d.rectangle((12, 3, 14, 14), fill=STONE, outline=INK)
    d.line((0, 14, 15, 14), fill=DARK)


def _other(d):
    d.line((3, 1, 3, 14), fill=WOOD, width=2)
    d.polygon((4, 1, 13, 4, 4, 7), fill=ROOF, outline=INK)


ICONS = {"settlement": _settlement, "building": _building, "room": _room, "road": _road, "forest": _forest,
         "field": _field, "hills": _hills, "mountain": _mountain, "water": _water, "cave": _cave, "ruin": _ruin,
         "other": _other}


@functools.cache
def icon(kind: str) -> Image.Image:
    img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    ICONS[kind](ImageDraw.Draw(img))
    return img


# --- the page ---------------------------------------------------------------------------------------------
def _ranks(values: list[int]) -> dict[int, int]:
    """Each column (or row) in its place from 0. A crowded map closes up its empty ones."""
    used = sorted(set(values))
    if used[-1] - used[0] < ROOMY:
        return {v: v - used[0] for v in used}
    return {v: n for n, v in enumerate(used)}


def tiles(layout: Layout) -> tuple[tuple[int, int], list[Tile]]:
    """The picture's size, and each place's own cell: its icon and its name stay inside."""
    cols, rows = _ranks([s.x for s in layout.spots]), _ranks([s.y for s in layout.spots])
    across, down = max(cols.values()) + 1, max(rows.values()) + 1
    w, h = min(CELL_W, MOST // across), min(CELL_H, MOST // down)
    width, height = max(across * w + 2 * MARGIN, 420), TOP + down * h + FOOT
    left = (width - across * w) // 2
    return (width, height), [Tile(s, left + cols[s.x] * w, TOP + rows[s.y] * h, left + (cols[s.x] + 1) * w,
                                  TOP + (rows[s.y] + 1) * h) for s in layout.spots]


def _big(t: Tile) -> int:
    return 3 if t.y1 - t.y0 >= 100 else 2


def _middle(t: Tile) -> tuple[int, int]:
    """The middle of a cell's icon."""
    return (t.x0 + t.x1) // 2, t.y0 + 8 + 8 * _big(t)


def _name_lines(draw, name: str, width: int, size: int) -> list[tuple[str, object]]:
    """A name on one line if it fits, or else on two, broken where the halves are most alike."""
    if draw.textlength(name, font=ImageFont.load_default(size=size)) <= width or " " not in name:
        return [fit(draw, name, width, size)]
    words = name.split()
    halves = [(" ".join(words[:n]), " ".join(words[n:])) for n in range(1, len(words))]
    best = min(halves, key=lambda pair: max(draw.textlength(half) for half in pair))
    return [fit(draw, half, width, size) for half in best]


def _dashed(draw, a, b, fill, width):
    length = max(1, int(((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5))
    for start in range(0, length, 12):
        ends = [(a[0] + (b[0] - a[0]) * t / length, a[1] + (b[1] - a[1]) * t / length)
                for t in (start, min(start + 6, length))]
        draw.line((*ends[0], *ends[1]), fill=fill, width=width)


def _paper(size: tuple[int, int]) -> Image.Image:
    img = Image.new("RGB", size, PAPER)
    draw = ImageDraw.Draw(img)
    for n in range(size[0] * size[1] // 2400):              # flecks, the same ones every time
        x, y = (n * 7919) % size[0], (n * 6007 + n * n * 31) % size[1]
        draw.rectangle((x, y, x + 3, y + 1 + n % 3), fill=STAIN)
    draw.rectangle((4, 4, size[0] - 5, size[1] - 5), outline=EDGE, width=4)
    draw.rectangle((11, 11, size[0] - 12, size[1] - 12), outline=EDGE, width=1)
    return img


def map_image(layout: Layout) -> bytes:
    size, cells = tiles(layout)
    img = _paper(size)
    draw = ImageDraw.Draw(img)
    text, font = fit(draw, layout.title, size[0] - 2 * MARGIN - 60, 24)
    draw.text((MARGIN, 36), text, fill=INK, font=font, anchor="lm")
    x, y = size[0] - MARGIN - 18, 38                         # the compass
    draw.polygon((x, y - 16, x + 6, y + 8, x, y + 3, x - 6, y + 8), fill=ROOF, outline=INK)
    draw.text((x - 18, y - 4), "N", fill=INK, font=ImageFont.load_default(size=16), anchor="mm")

    at = {t.spot.key: t for t in cells}
    for a, b, *_ in layout.paths:
        ends = _middle(at[a]), _middle(at[b])
        if at[a].spot.heard or at[b].spot.heard:
            _dashed(draw, *ends, FAINT, 3)
        else:
            draw.line((*ends[0], *ends[1]), fill=PATH, width=4)
    for t in cells:
        s, big, (x, y) = t.spot, _big(t), _middle(t)
        names = _name_lines(draw, s.name, t.x1 - t.x0 - 8, 14)
        half = 8 * big
        if s.here:
            r = min(half + 6, (t.x1 - t.x0) // 2 - 1)
            draw.ellipse((x - r, y - r, x + r, y + r), fill=PAPER, outline=GOLD, width=4)
        else:                                               # no path runs through an icon
            draw.ellipse((x - half, y - half, x + half, y + half), fill=PAPER)
        pic = icon(s.kind if s.kind in ICONS else "other").resize((16 * big, 16 * big), Image.Resampling.NEAREST)
        if s.heard:
            pic.putalpha(pic.getchannel("A").point(lambda v: v * 2 // 5))
        img.paste(pic, (x - half, y - half), pic)
        top = y + half + (15 if s.here else 9)
        for n, (line, font) in enumerate(names):
            draw.rectangle(draw.textbbox((x, top + n * 14), line, font=font, anchor="mm"), fill=PAPER)
            draw.text((x, top + n * 14), line, fill=FAINT if s.heard else INK, font=font, anchor="mm")
    note = "Ring: you are here.  Faded: only heard of."
    if layout.hidden:
        note += f"  {layout.hidden} more lie farther off."
    draw.text((MARGIN, size[1] - 24), note, fill=EDGE, font=ImageFont.load_default(size=13), anchor="lm")
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()
