"""The card for a level-up: the character's portrait, the new level, and what's worth celebrating. It's drawn on a
small grid and enlarged, so its pixels are as big as the portrait's. Deterministic: the same level gives the same
bytes."""
from __future__ import annotations

import io
import unicodedata

from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError

from isekai_dm.present.status_update import NOT_YET, _features
from isekai_dm.rules.abilities import proficiency_bonus
from isekai_dm.rules.character import Character
from isekai_dm.rules.features import feature_indexes
from isekai_dm.srd import Srd

W, H, TIMES = 280, 148, 4
MOST = 3                         # highlights on a card
FACE, LEFT, RIGHT = 128, 150, W - 11      # a portrait's side; where the words begin and end
MARK = 5                         # the room a line's gold mark takes
GAP = 24                         # between two cards in one picture
INK, NIGHT, EDGE, BACK = (24, 20, 34), (34, 28, 52), (92, 78, 130), (49, 51, 56)
GOLD, PALE, WHITE, DIM = (240, 200, 80), (255, 236, 160), (244, 240, 232), (168, 156, 196)
GREEN, LIME, RED, ROSE = (110, 220, 110), (190, 255, 180), (200, 60, 70), (240, 120, 120)
VIOLET, LILAC = (170, 90, 240), (214, 170, 255)
GLOW = ((6, (52, 36, 86)), (5, (76, 46, 124)), (4, (112, 62, 170)))
SPARKS = ((16, 22), (126, 18), (131, 64), (14, 92), (120, 116), (24, 124))
CHECKS = ((58, 48, 88), (64, 54, 96))
PLAIN = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                       "Ł": "L", "ł": "l", "Đ": "D", "đ": "d", "ı": "i", "Œ": "OE", "œ": "oe"})
COLORS = {"subclass": PALE, "score": WHITE, "feature": WHITE, "bonus": WHITE, "gift": LILAC}


def highlights(srd: Srd, before: Character, after: Character, gift: str | None = None) -> list[tuple[str, str]]:
    """(kind, words) for the card's lines, the biggest news first. An awakened `gift` always has the last one."""
    out = []
    if after.subclass and after.subclass != before.subclass:
        out.append(("subclass", srd.subclass(after.subclass)["name"]))
    out += [("score", f"{a.upper()} {old} → {after.ability_scores[a]}") for a, old in before.ability_scores.items()
            if after.ability_scores[a] != old]
    new = feature_indexes(srd, after, "class") - feature_indexes(srd, before, "class")
    out += [("feature", name) for name, _ in _features(srd, new) if name not in NOT_YET]
    old, now = proficiency_bonus(before.level), proficiency_bonus(after.level)
    if now != old:
        out.append(("bonus", f"Proficiency +{old} → +{now}"))
    if gift is None:
        return out[:MOST]
    awakens = f"{gift} awakens"
    return [*out[:MOST - 1], ("gift", awakens if _mask(awakens).width <= RIGHT - LEFT else gift)]


def plain(text: str) -> str:
    """The words in letters the pixel font has, Western European ones: others lose their accents, or are left out."""
    out = []
    for c in text.translate(PLAIN):
        if ord(c) > 255:
            c = "".join(x for x in unicodedata.normalize("NFKD", c) if ord(x) < 256)
        out.append(c)
    return "".join(out).strip()


def cut(text: str, room: int, times: int = 1) -> str:
    """The words, shortened to fit `room`."""
    whole = text = plain(text)
    while text and _mask(text if text == whole else f"{text}...", times).width > room:
        text = text[:-1].rstrip()
    return text if text == whole else f"{text}..."


def _mask(text: str, times: int = 1) -> Image.Image:
    """The words as a stencil, in Pillow's own pixel font."""
    text, font = plain(text), ImageFont.load_default_imagefont()
    _, _, right, bottom = font.getbbox(text)
    mask = Image.new("1", (max(1, int(right)), max(1, int(bottom))), 0)
    ImageDraw.Draw(mask).text((0, 0), text, font=font, fill=1)
    return mask.resize((mask.width * times, mask.height * times), Image.Resampling.NEAREST)


def _words(img: Image.Image, x: int, y: int, text: str, fill, times: int = 1, room: int | None = None) -> int:
    """Write it with a shadow, cut short to fit `room`. Returns where it ends."""
    mask = _mask(text if room is None else cut(text, room, times), times)
    img.paste(INK, (x + times, y + times), mask)
    img.paste(fill, (x, y), mask)
    return x + mask.width


def _arrow(draw: ImageDraw.ImageDraw, x: int, y: int, fill) -> None:
    draw.rectangle((x, y + 2, x + 5, y + 4), fill=fill)
    for n in range(4):
        draw.line((x + 5 + n, y + n, x + 5 + n, y + 6 - n), fill=fill)


def _change(img: Image.Image, y: int, text: str, fill, to) -> None:
    """ "STR 17 → 18", with the arrow drawn."""
    old, new = text.split(" → ")
    x = _words(img, LEFT, y, old, fill) + 5
    _arrow(ImageDraw.Draw(img), x, y + 3, to)
    _words(img, x + 13, y, new, to)


def _face(name: str, picture: bytes | None) -> Image.Image:
    """The portrait or, without one, their first letter."""
    if picture:
        try:
            return Image.open(io.BytesIO(picture)).convert("RGB").resize((FACE, FACE), Image.Resampling.NEAREST)
        except (UnidentifiedImageError, OSError):
            pass
    img = Image.new("RGB", (FACE, FACE), CHECKS[0])
    draw = ImageDraw.Draw(img)
    for x in range(0, FACE, 16):
        for y in range(16 if x % 32 == 0 else 0, FACE, 32):
            draw.rectangle((x, y, x + 15, y + 15), fill=CHECKS[1])
    letter = _mask(plain(name)[:1].upper() or "*")
    letter = letter.crop(letter.getbbox()) if letter.getbbox() else letter
    times = max(1, min(80 // letter.width, 80 // letter.height))
    letter = letter.resize((letter.width * times, letter.height * times), Image.Resampling.NEAREST)
    x, y = (FACE - letter.width) // 2, (FACE - letter.height) // 2
    img.paste(INK, (x + 4, y + 4), letter)
    img.paste(PALE, (x, y), letter)
    return img


def _panel(height: int, main) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    """An empty card with its border and corners."""
    img = Image.new("RGB", (W, height), NIGHT)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, W - 1, height - 1), outline=INK, width=2)
    draw.rectangle((2, 2, W - 3, height - 3), outline=EDGE)
    for x in (3, W - 7):
        for y in (3, height - 7):
            draw.rectangle((x, y, x + 3, y + 3), fill=main)
    return img, draw


def _framed(img: Image.Image, name: str, face: bytes | None, main, light) -> None:
    """The portrait in its frame, at the top left."""
    draw = ImageDraw.Draw(img)
    draw.rectangle((7, 7, 140, 140), fill=INK)
    draw.rectangle((8, 8, 139, 139), outline=main)
    draw.rectangle((9, 9, 138, 138), outline=light)
    img.paste(_face(name, face), (10, 10))


def level_card(srd: Srd, before: Character, after: Character, face: bytes | None = None,
               gift: str | None = None) -> bytes:
    """The PNG for `before` reaching `after`'s level. `gift`: the name of the Gift that awakened with it."""
    main, light = (VIOLET, LILAC) if gift else (GOLD, PALE)
    img, draw = _panel(H, main)
    for out, color in GLOW if gift else ():
        draw.rectangle((10 - out, 10 - out, 137 + out, 137 + out), outline=color)
    _framed(img, after.name, face, main, light)
    for x, y in SPARKS if gift else ():
        draw.line((x - 3, y, x + 3, y), fill=LILAC)
        draw.line((x, y - 3, x, y + 3), fill=LILAC)
        draw.point((x, y), fill=WHITE)

    room = RIGHT - LEFT
    _words(img, LEFT, 5, "LEVEL UP!", GOLD, 2)
    _words(img, LEFT, 30, after.name, WHITE, room=room)
    _words(img, LEFT, 42, srd.cls(after.class_index)["name"], DIM)
    draw.line((LEFT, 57, RIGHT, 57), fill=EDGE)
    x = _words(img, LEFT, 61, f"Level {before.level}", DIM) + 6
    _arrow(draw, x, 64, main)
    _words(img, x + 14, 59, str(after.level), light, 2)
    _change(img, 80, f"HP {before.max_hp} → {after.max_hp}", DIM, GREEN)
    cut = LEFT + 1 + round((room - 2) * min(1, before.max_hp / after.max_hp))
    draw.rectangle((LEFT, 92, RIGHT, 98), fill=INK)
    for start, end, fill, shine in ((LEFT + 1, cut, RED, ROSE), (cut + 1, RIGHT - 1, GREEN, LIME)):
        if start <= end:
            draw.rectangle((start, 93, end, 97), fill=fill)
            draw.line((start, 93, end, 93), fill=shine)
    for n, (kind, text) in enumerate(highlights(srd, before, after, gift)):
        y = 103 + 12 * n
        if " → " in text and kind != "gift":
            _change(img, y, text, COLORS[kind], GREEN)
        elif kind == "gift":
            _words(img, LEFT, y, text, COLORS[kind], room=room)
        else:
            draw.rectangle((LEFT, y + 4, LEFT + 2, y + 6), fill=GOLD)
            _words(img, LEFT + MARK, y, text, COLORS[kind], room=room - MARK)
    return _png(img.resize((W * TIMES, H * TIMES), Image.Resampling.NEAREST))


def party_cards(cards: list[bytes]) -> bytes:
    """Everyone's cards in one picture, two to a row."""
    if len(cards) == 1:
        return cards[0]
    w, h = W * TIMES, H * TIMES
    rows = -(-len(cards) // 2)
    img = Image.new("RGB", (2 * w + GAP, rows * (h + GAP) - GAP), BACK)
    for n, png in enumerate(cards):
        img.paste(Image.open(io.BytesIO(png)), (n % 2 * (w + GAP), n // 2 * (h + GAP)))
    return _png(img)


def _png(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()
