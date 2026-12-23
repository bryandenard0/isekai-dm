"""The battle board as a PNG, drawn from the engine's own data: the grid, terrain, tokens, hidden marks and, on a
player's own board, the teaching overlays. Deterministic: the same encounter and viewer give the same bytes."""
from __future__ import annotations

import io

from PIL import Image, ImageDraw, ImageFont, ImageOps

from isekai_dm.combat.board import Square
from isekai_dm.present.board_text import ZONE_TERRAIN, _hidden_spots, render_board_text, token_labels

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
GOLD = (212, 175, 55)
RED = (196, 48, 48)
PARTY_FILL = (250, 240, 215)
ENEMY_FILL = (245, 220, 215)
DUEL_COLORS = ((GOLD, PARTY_FILL), (RED, ENEMY_FILL), ((24, 40, 110), (214, 222, 246)), ((60, 170, 160), (218, 244, 240)))
GREY = (150, 150, 150)
GREY_FILL = (205, 205, 205)
GLOW = (255, 222, 90, 150)
FADED = (255, 255, 255, 150)
ICE = (206, 236, 250)
VINES, VINE = (190, 216, 170), (64, 122, 58)
BAR_BACK = (60, 56, 60)
BAR_GREEN, BAR_AMBER, BAR_RED = (70, 170, 80), (230, 160, 40), (200, 50, 50)
RADIUS, RING = 22, 4
REACH_TINT = (80, 140, 235, 70)
REACH_EDGE = (60, 130, 255)
THREAT = (200, 40, 40, 150)
ARROW = (30, 60, 160)
HEAD = (22, 8, 106, 92)          # where a portrait's face is, on its 128-pixel grid
TILE_OF = {None: "floor", "fog": "floor", "stones": "rubble", "wall": "wall", "rubble": "rubble", "water": "water",
           "ice": "ice", "vines": "vines"}          # which painted tile lies under each terrain; darkness has none
TERRAIN_KEY = {"wall": "wall", "rubble": "rubble (costs double)", "water": "water (costs double)",
               "darkness": "darkness", "fog": "fog", "stones": "loose stones (cost double)", "ice": "ice",
               "vines": "vines (cost double)"}


def _font(size: int = 14):
    return ImageFont.load_default(size=size)


def side_color(enc, side: str) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """(ring, fill) for a side: gold for the party, red for its enemies, and a color each for duelists."""
    sides = [*dict.fromkeys(c.side for c in enc.combatants.values())]
    if "party" in sides or "enemy" in sides:
        return DUEL_COLORS[0 if side == "party" else 1]
    return DUEL_COLORS[sides.index(side) % len(DUEL_COLORS)]


def cell_box(sq: Square) -> tuple[int, int, int, int]:
    x, y = MARGIN + sq.col * CELL, MARGIN + sq.row * CELL
    return x, y, x + CELL, y + CELL


def center(sq: Square) -> tuple[int, int]:
    x0, y0, _, _ = cell_box(sq)
    return x0 + CELL // 2, y0 + CELL // 2


def _terrain_of(enc, sq: Square, zoned: dict) -> str | None:
    t = enc.board.terrain_at(sq)
    return "wall" if t == "wall" else zoned.get(sq) or t


def _opened(pictures: dict[str, bytes] | None) -> dict[str, Image.Image]:
    """The pictures that can be read; a broken one is as good as none."""
    out = {}
    for key, png in (pictures or {}).items():
        try:
            out[key] = Image.open(io.BytesIO(png)).convert("RGB")
        except (OSError, ValueError):
            continue
    return out


def _draw_terrain(img: Image.Image, enc, tiles: dict[str, bytes] | None) -> None:
    painted = {k: t.resize((CELL, CELL), Image.Resampling.NEAREST) for k, t in _opened(tiles).items()}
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
            fill = {"wall": WALL, "rubble": RUBBLE, "water": WATER, "darkness": DARKNESS, "stones": RUBBLE,
                    "ice": ICE, "vines": VINES}.get(kind, FLOOR)
            draw.rectangle((x0, y0, x1, y1), fill=fill)
            tile = painted.get(TILE_OF.get(kind))
            if tile is not None:
                img.paste(tile, (x0, y0))
                if kind == "fog":
                    fog_draw.rectangle((x0, y0, x1, y1), fill=FOG)
                continue
            if kind in ("rubble", "stones"):
                for dx, dy in ((12, 12), (44, 18), (20, 46), (50, 50), (34, 8)):
                    draw.ellipse((x0 + dx - 3, y0 + dy - 3, x0 + dx + 3, y0 + dy + 3), fill=RUBBLE_DOT)
            elif kind == "water":
                for dy in (14, 50):
                    draw.arc((x0 + 6, y0 + dy - 6, x0 + 32, y0 + dy + 6), 200, 340, fill=WAVE, width=2)
                    draw.arc((x0 + 32, y0 + dy - 6, x0 + 58, y0 + dy + 6), 200, 340, fill=WAVE, width=2)
            elif kind == "vines":
                for dx in (4, 34):
                    draw.arc((x0 + dx, y0 + 6, x0 + dx + 26, y0 + 34), 90, 270, fill=VINE, width=3)
                    draw.arc((x0 + dx - 12, y0 + 32, x0 + dx + 14, y0 + 60), 270, 90, fill=VINE, width=3)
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


def token_center(sq: Square) -> tuple[int, int]:
    x, y = center(sq)
    return x, y - 4


def _bar_color(hp: int, max_hp: int):
    if hp * 4 <= max_hp:
        return BAR_RED
    return BAR_AMBER if hp * 2 <= max_hp else BAR_GREEN


def _dashed_ring(draw, box, color, width):
    for start in range(0, 360, 30):
        draw.arc(box, start, start + 18, fill=color, width=width)


def _draw_face(img: Image.Image, face: Image.Image, x: int, y: int, grey: bool) -> None:
    """The head from a portrait, in a circle inside the ring."""
    r = RADIUS - RING + 1
    side = 2 * r + 1
    box = tuple(v * face.width // 128 for v in HEAD)
    head = face.crop(box).resize((side, side), Image.Resampling.LANCZOS)
    if grey:
        head = ImageOps.grayscale(head).convert("RGB")
    mask = Image.new("L", (side * 4, side * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, side * 4 - 1, side * 4 - 1), fill=255)
    img.paste(head, (x - r, y - r), mask.resize((side, side), Image.Resampling.LANCZOS))


def _draw_tag(draw, x: int, y: int, label: str, ring) -> None:
    """The initials on a small tag at the token's upper left, so the legend and plans still make sense."""
    font = _font(12)
    half = draw.textlength(label, font=font) / 2 + 3
    cx, cy = x - RADIUS + 5, y - RADIUS + 3
    draw.rounded_rectangle((cx - half, cy - 8, cx + half, cy + 8), radius=4, fill=PAPER, outline=ring, width=1)
    draw.text((cx, cy), label, fill=INK, font=font, anchor="mm")


def _draw_tokens(img: Image.Image, enc, viewer, waiting, faces: dict[str, bytes] | None) -> bool:
    """Tokens, bars, glows and hidden marks. True when a '?' was drawn."""
    board = enc.board
    labels = token_labels(enc)
    spots = _hidden_spots(enc, viewer)
    font = _font(16)
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    for cid in waiting:
        c = enc.combatants.get(cid)
        if c is not None and c.conscious and cid in board.positions and cid not in spots:
            x, y = token_center(board.positions[cid])
            glow_draw.ellipse((x - RADIUS - 8, y - RADIUS - 8, x + RADIUS + 8, y + RADIUS + 8), fill=GLOW)
    img.alpha_composite(glow)
    faded = Image.new("RGBA", img.size, (0, 0, 0, 0))
    faded_draw = ImageDraw.Draw(faded)
    marked = False
    for cid, sq in spots.items():
        if sq is None:
            continue
        x, y = token_center(sq)
        faded_draw.ellipse((x - RADIUS, y - RADIUS, x + RADIUS, y + RADIUS), fill=FADED, outline=(*GREY, 180),
                           width=RING)
        faded_draw.text((x, y), "?", fill=(*INK, 160), font=font, anchor="mm")
        marked = True
    img.alpha_composite(faded)
    draw = ImageDraw.Draw(img)
    portraits = _opened(faces)
    for cid, c in enc.combatants.items():
        if cid not in board.positions or cid in spots:
            continue
        x, y = token_center(board.positions[cid])
        box = (x - RADIUS, y - RADIUS, x + RADIUS, y + RADIUS)
        down = c.dead or not c.conscious
        ring, fill = (GREY, GREY_FILL) if down else side_color(enc, c.side)
        draw.ellipse(box, fill=fill)
        if cid in portraits:
            _draw_face(img, portraits[cid], x, y, grey=down)
        if cid == viewer and cid in getattr(enc, "hide_totals", {}):
            _dashed_ring(draw, box, ring, RING)
        else:
            draw.ellipse(box, outline=ring, width=RING)
        if cid in portraits:
            _draw_tag(draw, x, y, labels[cid], ring)
        else:
            draw.text((x, y), labels[cid], fill=INK, font=font, anchor="mm")
        if down:
            mark = "x" if c.dead or (c.side == "enemy" and c.down) else "z"
            draw.text((x + RADIUS - 2, y - RADIUS + 2), mark, fill=INK, font=_font(14), anchor="mm")
        if not c.dead:
            bx0, by0 = x - RADIUS, y + RADIUS + 4
            draw.rectangle((bx0, by0, bx0 + 2 * RADIUS, by0 + 5), fill=BAR_BACK)
            filled = round(2 * RADIUS * max(0, c.hp) / max(1, c.max_hp))
            if filled:
                draw.rectangle((bx0, by0, bx0 + filled, by0 + 5), fill=_bar_color(c.hp, c.max_hp))
    return marked


def _draw_overlay(img: Image.Image, enc, viewer: str, overlay) -> None:
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    for sq in sorted(overlay.reach):
        x0, y0, x1, y1 = cell_box(sq)
        draw.rectangle((x0 + 1, y0 + 1, x1 - 1, y1 - 1), fill=REACH_TINT)
        draw.rectangle((x0 + 3, y0 + 3, x1 - 3, y1 - 3), outline=(*REACH_EDGE, 255), width=2)
    for sq in sorted(overlay.threat):
        x0, y0, x1, y1 = cell_box(sq)
        for k in range(-CELL, CELL, 12):              # diagonal stripes, clipped to the square
            a = (x0 + max(0, k), y0 + max(0, -k))
            b = (x0 + min(CELL, CELL + k), y0 + min(CELL, CELL - k))
            draw.line((a, b), fill=THREAT, width=3)
    img.alpha_composite(layer)
    if overlay.path:
        draw = ImageDraw.Draw(img)
        points = [center(enc.board.positions[viewer])] + [center(sq) for sq in overlay.path]
        base = _arrowhead(draw, points[-2], points[-1])
        for a, b in zip(points[:-1], [*points[1:-1], base], strict=True):
            _dashed_line(draw, a, b)
        bx, by = points[-1]
        label = f"{overlay.cost} ft"
        font = _font(14)
        width = draw.textlength(label, font=font)
        draw.rectangle((bx - width / 2 - 3, by + 12, bx + width / 2 + 3, by + 29), fill=PAPER)
        draw.text((bx, by + 20), label, fill=ARROW, font=font, anchor="mm")


def _dashed_line(draw, a, b, dash=8, gap=6):
    (ax, ay), (bx, by) = a, b
    length = max(1.0, ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5)
    t = 0.0
    while t < length:
        t1 = min(length, t + dash)
        draw.line((ax + (bx - ax) * t / length, ay + (by - ay) * t / length,
                   ax + (bx - ax) * t1 / length, ay + (by - ay) * t1 / length), fill=ARROW, width=4)
        t = t1 + gap


def _arrowhead(draw, a, b, size=16):
    """A solid head whose tip is at `b`, pointing from `a`. Returns where the shaft should stop."""
    (ax, ay), (bx, by) = a, b
    length = max(1.0, ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5)
    ux, uy = (bx - ax) / length, (by - ay) / length
    base = (bx - ux * size, by - uy * size)
    px, py = -uy * size * 0.55, ux * size * 0.55
    draw.polygon([(bx, by), (base[0] + px, base[1] + py), (base[0] - px, base[1] - py)], fill=ARROW)
    return base


def _wrap(draw, text: str, width: int, font) -> list[str]:
    """Split a ' · ' list over lines that fit `width` pixels."""
    lines, current = [], ""
    for part in text.split(" · "):
        candidate = f"{current} · {part}" if current else part
        if current and draw.textlength(candidate, font=font) > width:
            lines.append(current)
            current = part
        else:
            current = candidate
    return [*lines, current] if current else lines


def legend_lines(enc, names: dict[str, str], viewer: str | None) -> list[str]:
    """The text board's lines under the grid for the same viewer, without its key and turn lines."""
    text = render_board_text(enc, names, viewer)
    tail = text.split("\n\n", 1)[1].split("\n") if "\n\n" in text else []
    return [line for line in tail if line and not line.startswith(("Key: ", "Turn: "))]


def render_board_image(enc, names: dict[str, str], *, viewer: str | None = None, waiting=(), overlay=None,
                       faces: dict[str, bytes] | None = None, tiles: dict[str, bytes] | None = None) -> bytes:
    """The public board, or with `viewer` that creature's own (its true square while hidden). `waiting`: fighters
    who still have to post a plan; they glow. `overlay` (with `viewer`): the teaching overlays. `faces`: portraits by
    combatant. `tiles`: painted ground by terrain. What has no picture is drawn as it is without them."""
    board = enc.board
    extra = []
    if _hidden_spots(enc, viewer) and any(v is not None for v in _hidden_spots(enc, viewer).values()):
        extra.append("? last seen or heard")
    if any(enc.combatants[c].conscious for c in waiting if c in enc.combatants):
        extra.append("glow: still to post a plan")
    legend = legend_lines(enc, names, viewer)
    if overlay is not None:
        extra += ["blue: you can reach", "red stripes: enemy reach"]
    grid_w, grid_h = MARGIN + board.width * CELL + PAD, MARGIN + board.height * CELL
    key = _key_line(_kinds(enc), extra)
    if key:
        probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        legend += _wrap(probe, key, max(grid_w, MIN_WIDTH) - MARGIN - PAD, _font(14))
    if overlay is not None and overlay.hide_line:
        legend.append(overlay.hide_line)
    img = Image.new("RGBA", (max(grid_w, MIN_WIDTH), grid_h + PAD + LINE * len(legend) + PAD), PAPER)
    _draw_terrain(img, enc, tiles)
    if overlay is not None and viewer is not None:
        _draw_overlay(img, enc, viewer, overlay)
    _draw_tokens(img, enc, viewer, waiting, faces)
    draw = ImageDraw.Draw(img)
    font = _font(14)
    for i, line in enumerate(legend):
        draw.text((MARGIN, grid_h + PAD + i * LINE), line, fill=INK, font=font)
    return _png(img)
