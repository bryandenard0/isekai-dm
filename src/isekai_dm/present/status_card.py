"""The status screen as a picture, in the level-up card's style. Deterministic: the same character gives the same
bytes. What doesn't fit in a picture is in status.status_words."""
from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

from PIL import Image, ImageDraw

from isekai_dm.gifts.model import UniqueGift, unique_uses
from isekai_dm.present.level_card import (
    CHECKS,
    DIM,
    EDGE,
    GOLD,
    GREEN,
    INK,
    LEFT,
    LILAC,
    LIME,
    PALE,
    RED,
    RIGHT,
    ROSE,
    TIMES,
    VIOLET,
    WHITE,
    W,
    _framed,
    _panel,
    _png,
    _words,
)
from isekai_dm.present.level_card import _mask as mask
from isekai_dm.present.status import _blade
from isekai_dm.rules.abilities import ABILITIES, modifier, proficiency_bonus
from isekai_dm.rules.character import Character
from isekai_dm.rules.derived import armor_class, speed
from isekai_dm.rules.feats import feat_names
from isekai_dm.rules.features import RESOURCES, max_uses, uses_left
from isekai_dm.rules.gear import items_of
from isekai_dm.rules.gift_uses import character_gift, gift_max_uses, gift_recharge, gift_uses_left
from isekai_dm.rules.hound import hound_max_hp
from isekai_dm.rules.items import coins, item_name
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.srd import Srd

if TYPE_CHECKING:
    from isekai_dm.combat.combatant import Combatant

SIDE, END = 10, W - 11            # where the lower part's words begin and end
BAR = 54                          # the HP bar's top
LOWER, LINE = 148, 12             # where the lines under the portrait begin, and how far apart they are
INDENT = 8                        # for the rest of a folded line
PIPS = 10                         # the most uses shown as squares
PLUM = (52, 36, 86)


class Row(NamedTuple):
    label: str
    text: str = ""
    uses: tuple[int, int] | None = None      # left, most


def rows(srd: Srd, ch: Character, fighter: Combatant | None = None) -> list[Row]:
    """The lines under the portrait, in the text sheet's words."""
    out = []
    if ch.weapons:
        out.append(Row("Weapons", ", ".join(resolve_weapon(srd, w).display_name for w in ch.weapons)))
    top = max_uses(srd, ch)
    if top:
        left = uses_left(srd, ch)
        out += [Row(RESOURCES[k].name, uses=(left[k], n)) for k, n in top.items()]
    if feats := feat_names(srd, ch):
        out.append(Row("Feats", ", ".join(feats)))
    if bound := [item_name(srd, i) for i in items_of(srd, ch) if i.attuned]:
        out.append(Row("Attuned", ", ".join(bound)))
    if ch.class_index == "iaijutsu-practitioner":
        out.append(Row("Iai Blade", _blade(srd, ch, fighter)))
    if ch.hound:
        dog = ch.hound
        how = "fallen" if dog["fallen"] else f"HP {dog['hp']}/{hound_max_hp(ch)}"
        out.append(Row("Hound", f"{dog['name']}, {how}"))
    return [*out, Row("Gold", coins(ch.copper))]


def fold(text: str, first: int, rest: int) -> list[str]:
    """The words on as many lines as they need: the first as wide as `first`, the others as `rest`."""
    lines = [""]
    for word in text.split():
        longer = f"{lines[-1]} {word}".strip()
        if lines[-1] and mask(longer).width > (first if len(lines) == 1 else rest):
            lines.append(word)
        else:
            lines[-1] = longer
    return lines


def _gift_uses(ch: Character, gift) -> str:
    if isinstance(gift, UniqueGift) and gift.per == "fight":
        return f"{unique_uses(gift, ch.level)} a fight"
    top = gift_max_uses(ch)
    return f"{gift_uses_left(ch)}/{top} per {gift_recharge(ch)}" if top is not None else "Always on"


def _centered(img: Image.Image, x: int, y: int, text: str, fill) -> None:
    _words(img, x - mask(text).width // 2, y, text, fill)


def _numbers(img: Image.Image, ch: Character, ac: int, feet: int) -> None:
    """The HP bar, the three boxes and the six abilities, at the portrait's right."""
    draw = ImageDraw.Draw(img)
    extra = f" +{ch.temp_hp} temp" if ch.temp_hp else ""
    _words(img, LEFT, 42, f"HP {ch.current_hp}/{ch.max_hp}{extra}", WHITE, room=RIGHT - LEFT)
    draw.rectangle((LEFT, BAR, RIGHT, BAR + 6), fill=INK)
    part = min(1, ch.current_hp / ch.max_hp)
    if part > 0:
        fill, shine = (GREEN, LIME) if part > 0.5 else (GOLD, PALE) if part > 0.25 else (RED, ROSE)
        end = LEFT + max(1, round((RIGHT - LEFT - 1) * part))
        draw.rectangle((LEFT + 1, BAR + 1, end, BAR + 5), fill=fill)
        draw.line((LEFT + 1, BAR + 1, end, BAR + 1), fill=shine)
    for n, (label, value) in enumerate((("AC", ac), ("SPEED", feet), ("PROF", f"{proficiency_bonus(ch.level):+d}"))):
        x = LEFT + 40 * n
        draw.rectangle((x, 65, x + 38, 91), fill=CHECKS[0], outline=EDGE)
        _centered(img, x + 20, 66, label, DIM)
        _centered(img, x + 20, 78, str(value), WHITE)
    for n, ability in enumerate(ABILITIES):
        x, y, score = LEFT + 62 * (n // 3), 96 + 14 * (n % 3), ch.ability_scores[ability]
        _words(img, x, y, ability.upper(), GOLD if ability in ch.save_proficiencies else DIM)
        _words(img, x + 21, y, f"{score:>2}", WHITE)
        _words(img, x + 36, y, f"{modifier(score):+d}", PALE)


def status_card(srd: Srd, ch: Character, face: bytes | None = None, *, fallen: bool = False,
                fighter: Combatant | None = None) -> bytes:
    """The PNG. `fighter`: the character in the fight they are in, whose Armor Class and Speed count."""
    lines, gift = [], character_gift(ch)
    for row in rows(srd, ch, fighter):
        after = SIDE + mask(row.label).width + 7
        lines.append((row, after, fold(row.text, END - after, END - SIDE - INDENT)))
    under = LOWER + LINE * sum(len(folded) for _, _, folded in lines)
    img, draw = _panel(under + (38 if gift else 8), GOLD)
    _framed(img, ch.name, face, GOLD, PALE)

    room = RIGHT - LEFT
    times = 2 if mask(ch.name, 2).width <= room else 1
    _words(img, LEFT, 5 if times == 2 else 12, ch.name, WHITE, times, room)
    _words(img, LEFT, 28, f"Lv {ch.level} {srd.cls(ch.class_index)['name']}", GOLD, room=room)
    ac, feet = (fighter.ac, fighter.speed) if fighter else (armor_class(srd, ch), speed(srd, ch))
    _numbers(img, ch, ac, feet)

    draw.line((SIDE, 144, END, 144), fill=EDGE)
    y = LOWER
    for row, after, folded in lines:
        _words(img, SIDE, y, row.label, DIM)
        if row.uses and row.uses[1] <= PIPS:
            for n in range(row.uses[1]):
                x, full = after + 9 * n, n < row.uses[0]
                draw.rectangle((x, y + 3, x + 6, y + 8), fill=GOLD if full else INK, outline=INK if full else EDGE)
        elif row.uses:
            _words(img, after, y, f"{row.uses[0]}/{row.uses[1]}", WHITE)
        for n, text in enumerate(folded):
            _words(img, SIDE + INDENT if n else after, y, text, WHITE, room=END - (SIDE + INDENT if n else after))
            y += LINE
    if gift:
        draw.rectangle((SIDE - 2, y + 2, END + 2, y + 29), fill=PLUM, outline=VIOLET)
        rank = f"Rank {gift.rank}"
        at = END - 2 - mask(rank).width
        _words(img, at, y + 3, rank, PALE)
        _words(img, SIDE + 2, y + 3, gift.name, LILAC, room=at - SIDE - 8)
        _words(img, SIDE + 2, y + 15, _gift_uses(ch, gift), WHITE, room=END - SIDE - 4)
    if fallen:
        draw.rectangle((122, 14, 125, 34), fill=WHITE, outline=INK)
        draw.rectangle((116, 19, 131, 22), fill=WHITE, outline=INK)
        draw.rectangle((123, 15, 124, 33), fill=WHITE)
        img = img.convert("L").convert("RGB")
    return _png(img.resize((img.width * TIMES, img.height * TIMES), Image.Resampling.NEAREST))
