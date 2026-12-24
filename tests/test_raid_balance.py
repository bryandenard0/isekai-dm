"""Raids with plain beginner's play (Plan 18): the four ready-made characters, repeated to fill the raid, walk up and
swing, with no spells, healing or Gifts. Whoever falls stays down. Each level can run beside the
others."""
import random
from dataclasses import replace

import pytest
from test_caster_balance import SRD, _hero, party_at
from test_quest_balance import lineup

from isekai_dm.bot.fights import XP_PER_FIGHTER
from isekai_dm.combat.board import Square, board_from_layout
from isekai_dm.combat.boss import boss_moment, make_boss
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.tactics import enemy_turn
from isekai_dm.rules.quests import limits
from isekai_dm.rules.raids import BOSSES, FOLLOWERS, boss_for, boss_numbers, boss_speed, followers

FIGHTS, GUARD_FIGHTS, LONGEST = 40, 20, 30
LEAST = {5: 65, 8: 80}
GUARDS_LEAST = 90


def _raid(level: int, size: int, seed: int) -> list:
    """The four in turn, starting with another each time, all with names of their own."""
    base = party_at(level)
    return [replace(ch, name=f"{ch.name} {i}") for i in range(size) for ch in [base[(i + seed) % 4]]]


def _play(heroes, foes, seed: int, uses: int = 0) -> bool:
    """True when the raid wins. With `uses`, the first foe is the boss."""
    rng = random.Random(seed)
    mine = [from_character(SRD, ch, protected=True) for ch in heroes]
    spots = rng.sample([Square(c, r) for c in range(6, 12) for r in range(12)], len(foes))
    starts = rng.sample([Square(c, r) for c in range(3) for r in range(12)], len(mine))
    layout = {"size": [12, 12], "positions": {f.id: str(s) for f, s in zip(foes, spots, strict=True)},
              "party_start": [str(s) for s in starts]}
    enc = Encounter([*foes, *mine], rng, board=board_from_layout(layout, [*foes, *mine]))
    if uses:
        make_boss(enc, foes[0].id, uses)
    while enc.round <= LONGEST and enc.is_over() is None:
        enc.start_turn()
        me = enc.actor
        if me.in_fight and enc.is_over() is None:
            if me.side == "enemy":
                enemy_turn(enc, SRD)
            else:
                _hero(enc)
        enc.end_turn()
        if me.side != "enemy":
            boss_moment(enc, SRD)
    return enc.is_over() == "party"


def _monsters(names: list[str]) -> list:
    return [from_monster(SRD, m, combatant_id=f"foe-{i}") for i, m in enumerate(names)]


def boss_wins(kind: str, level: int, size: int) -> float:
    """Of 100: how often this many raiders of one level bring the boss down."""
    uses, hp = boss_numbers(size)
    band = [FOLLOWERS[kind]] * followers(SRD, kind, size * XP_PER_FIGHTER[level], size)
    won = 0
    for seed in range(FIGHTS):
        foes = _monsters([boss_for(kind, [level]), *band])
        tough = round(foes[0].max_hp * hp)
        boss = replace(foes[0], max_hp=tough, hp=tough, speed=boss_speed(SRD, boss_for(kind, [level])))
        won += _play(_raid(level, size, seed), [boss, *foes[1:]], seed, uses)
    return 100 * won / FIGHTS


@pytest.mark.parametrize("size", LEAST)
@pytest.mark.parametrize("level", [3, 4, 5])
def test_bosses_are_fair(level, size):
    rates = {kind: boss_wins(kind, level, size) for kind in BOSSES}
    print(level, size, rates)
    assert min(rates.values()) >= LEAST[size], rates


@pytest.mark.parametrize("level", [3, 4, 5])
def test_guards_are_fair(level):
    said = []
    for size in LEAST:
        one = limits({"kind": "raid", "difficulty": "hard", "fights": 0}, size * XP_PER_FIGHTER[level], size)
        won = sum(_play(_raid(level, size, n), _monsters(lineup(one.budget, level, one.enemies, n)), n)
                  for n in range(GUARD_FIGHTS))
        said.append(100 * won / GUARD_FIGHTS)
    print(level, said)
    assert min(said) >= GUARDS_LEAST, said
