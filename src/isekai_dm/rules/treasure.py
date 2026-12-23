"""How much treasure a fight gives, and who takes it. House rules: SRD 5.2.1 has the items and what they're worth, but
no tables for finding them."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from isekai_dm.rules import gear
from isekai_dm.rules.character import Character
from isekai_dm.rules.dice import Rng, parse, roll
from isekai_dm.rules.items import (
    CATALOGUE,
    GP,
    RESISTANCE_TYPES,
    SCROLL,
    SCROLL_SPELLS,
    Item,
    categories,
    coins,
    item_name,
    kind_of,
    rarity,
    usable_by,
)
from isekai_dm.srd import Srd

COIN_DICE, COIN_DIVISOR = "2d4", 25                 # the enemies' XP × 2d4 ÷ 25, in gold
# (highest challenge rating beaten, the highest d100 result for nothing, Common, Uncommon); anything above is Rare
ITEM_TABLE = ((0.25, 60, 95, 100), (1, 45, 80, 98), (float("inf"), 30, 60, 92))
SOFT = ("hide-armor",)                              # armor that is never adamantine, beside Light armor


@dataclass(frozen=True)
class Treasure:
    copper: int = 0
    items: tuple[Item, ...] = ()


def roll_treasure(srd: Srd, monsters: list[dict], fighters: Sequence[Character], rng: Rng, *,
                  common_only: bool = False) -> Treasure:
    """What these monsters leave behind. `common_only`: an Uncommon or Rare result is a Common item instead."""
    xp = sum(m["xp"] for m in monsters)
    copper = max(GP, xp * roll(parse(COIN_DICE), rng).total * GP // COIN_DIVISOR)
    top = max((float(m["challenge_rating"]) for m in monsters), default=0)
    _, nothing, common, uncommon = next(row for row in ITEM_TABLE if top <= row[0])
    found = []
    for _ in range((len(fighters) + 1) // 2):
        d = rng.randint(1, 100)
        if d <= nothing:
            continue
        kind = "Common" if d <= common or common_only else "Uncommon" if d <= uncommon else "Rare"
        found.append(random_item(srd, kind, fighters, rng))
    return Treasure(copper, tuple(found))


def _pick(options: Sequence, rng: Rng):
    return options[rng.randint(1, len(options)) - 1]


def random_item(srd: Srd, kind: str, fighters: Sequence[Character], rng: Rng, among: Sequence[str] = ()) -> Item:
    """An item of this rarity that at least one fighter can use: every such entry of the catalogue (or of `among`) is as
    likely."""
    keys = list(among or CATALOGUE)
    while True:                                     # an entry no one could use is put back for another draw
        key = _pick(keys, rng)
        made = _versions(srd, key, kind, fighters)
        if made:
            return _pick(made, rng)
        keys.remove(key)


def _versions(srd: Srd, key: str, kind: str, fighters: Sequence[Character]) -> list[Item]:
    """Every form this entry could take at this rarity, for these fighters: each spell, damage type or weapon."""
    if key != SCROLL and CATALOGUE[key].rarity != kind:
        return []
    made = forms(srd, key, {slot: _in_use(srd, slot, fighters) for slot in ("weapon", "armor")})
    return [i for i in made if rarity(i) == kind and any(usable_by(srd, ch, i) for ch in fighters)]


def forms(srd: Srd, key: str, bases: dict[str, list[str]]) -> list[Item]:
    """Every form an entry of the catalogue can take, with these weapons and armor to make it from."""
    m = CATALOGUE[key]
    if key == SCROLL:
        return [Item("", key, spell=s) for s in SCROLL_SPELLS]
    if key in ("potion-of-resistance", "ring-of-resistance"):
        return [Item("", key, damage=t) for t in RESISTANCE_TYPES]
    if m.base:
        return [Item("", key, base=b) for b in bases[m.base] if key != gear.ADAMANTINE or _hard(srd, b)]
    return [Item("", key)]


def _in_use(srd: Srd, slot: str, fighters: Sequence[Character]) -> list[str]:
    """The weapons (or armor) the fighters carry, each type once."""
    return list(dict.fromkeys(i.base or i.key for ch in fighters for i in gear.items_of(srd, ch)
                              if kind_of(srd, i) == slot))


def _hard(srd: Srd, armor: str) -> bool:
    return bool(categories(srd.equipment(armor)) & {"medium-armor", "heavy-armor"}) and armor not in SOFT


# --- who takes it --------------------------------------------------------------------------------------
def share(srd: Srd, treasure: Treasure, fighters: Sequence[Character],
          rng: Rng) -> tuple[dict[str, Character], list[str]]:
    """Split the coins and roll for each item: (every fighter by name, afterwards; the lines for the thread)."""
    now, lines = {ch.name: ch for ch in fighters}, []
    if not now:
        return now, lines
    if treasure.copper:
        each, odd = divmod(treasure.copper, len(now))
        for n, (name, ch) in enumerate(now.items()):
            now[name] = replace(ch, copper=ch.copper + each + (odd if n == 0 else 0))
        split = f": {coins(each)} each" if len(now) > 1 and each else ""
        lines.append(f"🪙 {coins(treasure.copper)}{split}.")
    for item in treasure.items:
        winner, line = _roll_off(srd, item, list(now.values()), rng)
        now[winner] = gear.add(srd, now[winner], item)
        lines.append(line)
    return now, lines


def _roll_off(srd: Srd, item: Item, fighters: list[Character], rng: Rng) -> tuple[str, str]:
    """Everyone who can use it rolls a d20 (everyone at all, if no one can). The highest takes it; ties roll again."""
    name, able = item_name(srd, item), [ch.name for ch in fighters if usable_by(srd, ch, item)]
    rollers = able or [ch.name for ch in fighters]
    if len(rollers) == 1:
        why = ", the only one who can use it" if len(fighters) > 1 else ""
        return rollers[0], f"🎁 {name}: **{rollers[0]} takes it**{why}."
    said = []
    while len(rollers) > 1:
        rolls = {who: rng.randint(1, 20) for who in rollers}
        said.append(", ".join(f"{who} {n}" for who, n in rolls.items()))
        rollers = [who for who, n in rolls.items() if n == max(rolls.values())]
    return rollers[0], f"🎲 {name}: {'; tied, again: '.join(said)}. **{rollers[0]} takes it.**"
