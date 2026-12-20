"""The battle board as a PNG, drawn from the engine's own data: the grid, terrain, tokens, hidden marks and, on a
player's own board, the teaching overlays. Deterministic: the same encounter and viewer give the same bytes."""
from __future__ import annotations

import io

from PIL import Image, ImageDraw, ImageFont

from isekai_dm.combat.board import Square
from isekai_dm.present.board_text import ZONE_TERRAIN

CELL = 64
MARGIN = 28
PAD = 12
LINE = 18
MIN_WIDTH = 560
LETTERS = "ABCDEFGHIJKL"

FLOOR = (214, 206, 192)
GRID = (170, 160, 145)
INK = (40, 36, 44)
PAPER = (246, 242, 234)
WALL = (58, 56, 62)
RUBBLE = (150, 112, 80)
RUBBLE_DOT = (104, 76, 54)
WATER = (92, 140, 196)
WAVE = (170, 205, 236)
DARKNESS = (28, 26, 34)
FOG = (236, 236, 242, 170)
TERRAIN_KEY = {"wall": "wall", "rubble": "rubble (costs double)", "water": "water (costs double)",
               "darkness": "darkness", "fog": "fog"}


def _font(size: int = 14):
    return ImageFont.load_default(size=size)


def cell_box(sq: Square) -> tuple[int, int, int, int]:
    x, y = MARGIN + sq.col * CELL, MARGIN + sq.row * CELL
    return x, y, x + CELL, y + CELL


def center(sq: Square) -> tuple[int, int]:
    x0, y0, _, _ = cell_box(sq)
    return x0 + CELL // 2, y0 + CELL // 2


def _terrain_of(enc, sq: Square, zoned: dict) -> str | None:
    t = enc.board.terrain_at(sq)
    return "wall" if t == "wall" else zoned.get(sq) or t


def _draw_terrain(img: Image.Image, enc) -> None:
    board = enc.board
    draw = ImageDraw.Draw(img)
    zoned = _zoned(enc)
    fog = Image.new("RGBA", img.size, (0, 0, 0, 0))
    fog_draw = ImageDraw.Draw(fog)
    for row in range(board.height):
        for col in range(board.width):
            sq = Square(col, row)
            x0, y0, x1, y1 = cell_box(sq)
            kind = _terrain_of(enc, sq, zoned)
            fill = {"wall": WALL, "rubble": RUBBLE, "water": WATER, "darkness": DARKNESS}.get(kind, FLOOR)
            draw.rectangle((x0, y0, x1, y1), fill=fill)
            if kind == "rubble":
                for dx, dy in ((12, 12), (44, 18), (20, 46), (50, 50), (34, 8)):
                    draw.ellipse((x0 + dx - 3, y0 + dy - 3, x0 + dx + 3, y0 + dy + 3), fill=RUBBLE_DOT)
            elif kind == "water":
                for dy in (14, 50):
                    draw.arc((x0 + 6, y0 + dy - 6, x0 + 32, y0 + dy + 6), 200, 340, fill=WAVE, width=2)
                    draw.arc((x0 + 32, y0 + dy - 6, x0 + 58, y0 + dy + 6), 200, 340, fill=WAVE, width=2)
            elif kind == "fog":
                fog_draw.rectangle((x0, y0, x1, y1), fill=FOG)
    img.alpha_composite(fog)
    draw = ImageDraw.Draw(img)
    for col in range(board.width + 1):
        x = MARGIN + col * CELL
        draw.line((x, MARGIN, x, MARGIN + board.height * CELL), fill=GRID, width=1)
    for row in range(board.height + 1):
        y = MARGIN + row * CELL
        draw.line((MARGIN, y, MARGIN + board.width * CELL, y), fill=GRID, width=1)
    font = _font(14)
    for col in range(board.width):
        draw.text((MARGIN + col * CELL + CELL // 2, MARGIN // 2), LETTERS[col], fill=INK, font=font, anchor="mm")
    for row in range(board.height):
        draw.text((MARGIN // 2, MARGIN + row * CELL + CELL // 2), str(row + 1), fill=INK, font=font, anchor="mm")


def _key_line(kinds: set[str], extra: list[str]) -> str:
    key = [TERRAIN_KEY[k] for k in TERRAIN_KEY if k in kinds] + extra
    return "Key: " + " · ".join(key) if key else ""


def _zoned(enc) -> dict:
    return {sq: ZONE_TERRAIN[z.kind] for z in getattr(enc, "zones", ()) for sq in z.squares}


def _kinds(enc) -> set[str]:
    board, zoned = enc.board, _zoned(enc)
    found = {_terrain_of(enc, Square(c, r), zoned) for c in range(board.width) for r in range(board.height)}
    return {k for k in found if k}


def _png(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG")
    return out.getvalue()


def render_board_image(enc, names: dict[str, str]) -> bytes:
    board = enc.board
    legend = [line for line in [_key_line(_kinds(enc), [])] if line]
    grid_w, grid_h = MARGIN + board.width * CELL + PAD, MARGIN + board.height * CELL
    img = Image.new("RGBA", (max(grid_w, MIN_WIDTH), grid_h + PAD + LINE * len(legend) + PAD), PAPER)
    _draw_terrain(img, enc)
    draw = ImageDraw.Draw(img)
    font = _font(14)
    for i, line in enumerate(legend):
        draw.text((MARGIN, grid_h + PAD + i * LINE), line, fill=INK, font=font)
    return _png(img)
