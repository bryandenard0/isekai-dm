"""A tournament bracket as a picture, over the arena: round by round from the left, winners in gold."""
from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

from isekai_dm.bot.tournament import Division, Tournament, round_name, rounds
from isekai_dm.present.house_art import house

BOX_W, BOX_H = 232, 30
ROW, COLUMN = 38, BOX_W + 30
MARGIN, TOP = 20, 84
SHADE = (24, 20, 30, 150)
GOLD, LINE, DIM = (222, 184, 60), (176, 170, 184), (96, 92, 104)
FILL, OURS, LOST = (52, 46, 62), (92, 66, 40), (38, 34, 44)
INK, FAINT = (246, 242, 234), (140, 136, 148)


@dataclass(frozen=True)
class Box:
    round: int
    name: str           # "" while nobody has got this far
    state: str          # "won", "lost" or "waiting"
    ours: bool          # someone of the party
    x0: int
    y0: int
    x1: int
    y1: int


def _seats(d: Division, rnd: int) -> list[int | None]:
    """Who stands in a round's places, from the top; None where that isn't decided."""
    if rnd <= len(d.winners):
        return list(d.alive(rnd))
    if rnd == len(d.winners) + 1:                       # the round being played: the matches already over
        return [d.results.get(str(a)) for a in d.alive(rnd - 1)[::2]]
    return [None] * (len(d.seats) >> rnd)


def boxes(d: Division) -> list[Box]:
    ours, out = d.entrants(), []
    columns = [_seats(d, n) for n in range(rounds(d) + 1)]
    for n, column in enumerate(columns):
        for i, seat in enumerate(column):
            won = columns[n + 1][i // 2] if n + 1 < len(columns) else seat
            state = "waiting" if seat is None or won is None else "won" if won == seat else "lost"
            x = MARGIN + n * COLUMN
            y = TOP + round(((i + 0.5) * 2 ** n - 0.5) * ROW)
            out.append(Box(n, "" if seat is None else d.seats[seat], state, seat in ours, x, y, x + BOX_W, y + BOX_H))
    return out


def fit(draw: ImageDraw.ImageDraw, text: str, width: int, size: int = 16):
    """(the text, a font) that fit the width: smaller letters first, then a shorter name."""
    for points in range(size, 8, -1):
        font = ImageFont.load_default(size=points)
        if draw.textlength(text, font=font) <= width:
            return text, font
    while text and draw.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text + "…", font


def bracket_image(t: Tournament, division: int) -> bytes | None:
    """One bracket over the painted arena, or None without the painting."""
    try:
        arena = Image.open(io.BytesIO(house("arena") or b"")).convert("RGB")
    except (UnidentifiedImageError, OSError):
        return None
    d = t.divisions[division]
    places = boxes(d)
    size = places[-1].x1 + MARGIN, TOP + len(d.seats) * ROW + MARGIN - (ROW - BOX_H)
    img = ImageOps.fit(arena, size, Image.Resampling.NEAREST).convert("RGBA")
    img = Image.alpha_composite(img, Image.new("RGBA", size, SHADE)).convert("RGB")
    draw = ImageDraw.Draw(img)
    whose = f"{t.name}: {d.entry}'s bracket" if t.fmt == "alone" else t.name
    text, font = fit(draw, whose, size[0] - 2 * MARGIN, 26)
    draw.text((MARGIN, 26), text, fill=GOLD, font=font, anchor="lm")
    for n in range(rounds(d) + 1):
        head = "Champion" if n == rounds(d) else round_name(n, rounds(d))
        draw.text((MARGIN + n * COLUMN + BOX_W // 2, TOP - 20), head, fill=INK, font=ImageFont.load_default(size=15),
                  anchor="mm")
    by_round = [[b for b in places if b.round == n] for n in range(rounds(d) + 1)]
    for n, column in enumerate(by_round[:-1]):
        for i, b in sorted(enumerate(column), key=lambda pair: pair[1].state == "won"):        # gold over the rest
            nxt = by_round[n + 1][i // 2]
            y, to, mid = (b.y0 + b.y1) // 2, (nxt.y0 + nxt.y1) // 2, (b.x1 + nxt.x0) // 2
            draw.line((b.x1, y, mid, y, mid, to, nxt.x0, to), fill={"won": GOLD, "lost": DIM, "waiting": LINE}[b.state],
                      width=3 if b.state == "won" else 2)
    for b in places:
        lost = b.state == "lost"
        draw.rectangle((b.x0, b.y0, b.x1, b.y1), fill=LOST if lost else OURS if b.ours else FILL,
                       outline={"won": GOLD, "lost": DIM, "waiting": LINE}[b.state], width=2)
        if b.name:
            text, font = fit(draw, b.name, BOX_W - 12)
            draw.text((b.x0 + 6, (b.y0 + b.y1) // 2), text, fill=FAINT if lost else INK, font=font, anchor="lm")
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()
