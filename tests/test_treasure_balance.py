"""What treasure does to the game (Plan 13, Task 9): how much magic items help in a fight, and how much a party has
found by the end of level 5.

The fights are Plan 12's: four ready-made characters against a full XP budget, playing a beginner's plain turns. Each
fight deals fresh items from the treasure tables, and every fight is played with and without them, seed for seed."""
import random
from dataclasses import replace
from functools import cache
from statistics import median

import pytest
from test_caster_balance import FIGHTS, PLAIN, SRD, _fight, party_at

from isekai_dm.bot.fights import XP_PER_FIGHTER
from isekai_dm.bot.prizes import LASTING, prize_for
from isekai_dm.rules import gear
from isekai_dm.rules.items import GP, Item, ItemError, kind_of
from isekai_dm.rules.treasure import random_item, roll_treasure, share

MOST_HELP = 20                                      # points of win rate
FOES = {3: ((200, 2), (100, 5)), 5: ((450, 6),)}    # (each one's XP, how many): the full budget, with room to improve
PARTIES, FIGHTS_EACH = 1000, 10


def equip(ch, item):
    """The item in use, as a player would: attuned, worn, and a new weapon drawn first in place of the old one."""
    ch = gear.add(SRD, ch, item)
    new = gear.items_of(SRD, ch)[-1]
    kind = kind_of(SRD, new)
    if kind == "weapon":                            # the plain fighter swings the first weapon on the sheet
        items = gear.items_of(SRD, ch)
        old = next((i for i in items if i.worn and new.base in (i.base, i.key)), None)
        rest = [i for i in items if i.id not in (new.id, old.id if old else None)]
        ch = gear.with_items(SRD, ch, [replace(new, worn=True), *rest])
    elif kind is not None:
        try:
            ch = gear.wear(SRD, ch, new.id)
        except ItemError:                           # a second Shield for a two-handed sword stays in the pack
            return ch
    if new.magic.attune:
        ch = gear.swap(SRD, ch, replace(gear.find(SRD, ch, new.id), attuned=True))
    return ch


def geared(level: int, kinds: tuple[str, ...], seed: int) -> tuple:
    rng, out = random.Random(seed), []
    for ch in party_at(level):
        for kind in kinds:
            ch = equip(ch, random_item(SRD, kind, [ch], rng, LASTING))
        out.append(ch)
    return tuple(out)


def foes(level: int, seed: int) -> list[str]:
    return [PLAIN[xp][(seed + i) % 3] for xp, count in FOES[level] for i in range(count)]


@cache
def wins(level: int, kinds: tuple[str, ...] = ()) -> float:
    """Of 100: how often the party wins, each of them with an item of each of these rarities."""
    return 100 * sum(_fight(geared(level, kinds, seed), foes(level, seed), seed) for seed in range(FIGHTS)) / FIGHTS


@pytest.mark.parametrize("level, kinds", [(3, ("Uncommon",)), (5, ("Uncommon", "Rare"))])
def test_gear_is_a_help_not_a_walkover(level, kinds):
    spent, budget = sum(xp * count for xp, count in FOES[level]), 4 * XP_PER_FIGHTER[level]
    assert budget - min(xp for xp, _ in FOES[level]) < spent <= budget, "not a full budget"
    plain, better = wins(level), wins(level, kinds)
    print(f"level {level}: {better:.0f}% won with {' and '.join(kinds)} items, {plain:.0f}% without")
    assert 15 < plain < 100 - MOST_HELP / 2, "too easy or too hard to show a difference"
    assert better >= plain - 5, "magic items made it worse"
    assert better <= plain + MOST_HELP, f"{better:.0f}% with items, {plain:.0f}% without"


def test_the_weapon_is_drawn():
    """The measurement is only worth something if the magic weapon is the one that is swung."""
    kaito = party_at(3)[0]
    base = next(i.key for i in gear.items_of(SRD, kaito) if kind_of(SRD, i) == "weapon")
    ch = equip(kaito, Item("", "weapon-1", base=base))
    assert ch.weapons[0].endswith("+1") and gear.wielded(SRD, ch, ch.weapons[0]).key == "weapon-1"


def career(seed: int) -> list[tuple[int, int]]:
    """(gold found, lasting items held) for each of four characters: 10 full-budget fights at level 4 and 10 at level 5,
    after winning the tournament."""
    rng = random.Random(seed)
    party = [replace(ch, copper=0) for ch in party_at(4)]
    had = [len(gear.items_of(SRD, ch)) for ch in party]
    party = [gear.add(SRD, ch, prize_for(SRD, ch, rng)) for ch in party]
    for level in (4, 5):
        count = len(party) * XP_PER_FIGHTER[level] // 450
        monsters = [SRD.monster(("ogre", "berserker", "bandit-captain")[i % 3]) for i in range(count)]
        for _ in range(FIGHTS_EACH):
            now, _ = share(SRD, roll_treasure(SRD, monsters, party, rng), party, rng)
            party = list(now.values())
    return [(ch.copper // GP, sum(1 for i in gear.items_of(SRD, ch)[n:] if i.key in LASTING))
            for ch, n in zip(party, had, strict=True)]


def test_the_economy():
    found = [who for seed in range(PARTIES) for who in career(seed)]
    gold, items = median(g for g, _ in found), median(n for _, n in found)
    print(f"the median character finds {gold:.0f} gp and holds {items:.0f} lasting items")
    assert 1500 <= gold <= 3000
    assert 2 <= items <= 5
