"""One newcomer and their Senpai in the fights the engine allows them: every class, played as simply as can be (Solo
tutorial). A cantrip or a weapon each turn, with no other spells and no Gifts."""
import itertools
import random

import pytest
from test_bot_levelups import kit
from test_caster_balance import SRD, Square, _hero, board_from_layout

from isekai_dm.bot.fights import XP_PER_FIGHTER, cr_cap
from isekai_dm.bot.levelups import apply_level_up
from isekai_dm.bot.senpai import load_cast
from isekai_dm.combat import ActionError
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.senpai import SENPAI, from_senpai, senpai_turn, stir
from isekai_dm.combat.tactics import enemy_turn
from isekai_dm.rules.quests import PAIR_XP

FOES = [SRD.monster(n) for n in (
    "goblin-minion", "kobold-warrior", "giant-rat", "bandit", "guard", "goblin-warrior", "skeleton", "zombie", "wolf",
    "priest-acolyte", "hobgoblin-warrior", "scout", "tough")]
BOLTS = ("eldritch-blast", "fire-bolt", "sacred-flame", "produce-flame", "vicious-mockery")
BLOCKS = sorted({s.monster for s in load_cast("lore/senpai.md", SRD)})
FIGHTS, LONGEST = 28, 25
CLASSES = [c["name"] for c in SRD.classes()]


def _turn(enc):
    me = enc.actor
    foes = [c for c in enc.combatants.values() if c.side == "enemy" and c.conscious]
    bolt = next((b for b in BOLTS if b in me.character.cantrips), None)
    if bolt and foes and me.conscious:
        foe = min(foes, key=lambda c: (enc.board.distance_between(me.id, c.id), c.hp))
        try:
            enc.cast(SRD, SRD.spell(bolt)["name"], targets=[foe.id])
            return
        except ActionError:                          # out of sight, or they can't act
            pass
    _hero(enc)


def _won(ch, foes, seed) -> bool:
    rng = random.Random(seed)
    foes = [from_monster(SRD, m["name"], combatant_id=f"foe-{i}") for i, m in enumerate(foes)]
    me = from_character(SRD, ch, protected=True)
    mine = [me, from_senpai(SRD, BLOCKS[seed % len(BLOCKS)], "Senpai")]
    spots = rng.sample([Square(c, r) for c in range(6, 11) for r in range(8)], len(foes))
    starts = rng.sample([Square(c, r) for c in range(3) for r in range(8)], 2)
    board = board_from_layout({"size": [12, 8], "positions": {f.id: str(s) for f, s in zip(foes, spots, strict=True)},
                               "party_start": [str(s) for s in starts]}, [*foes, *mine])
    enc = Encounter([*foes, *mine], rng, board=board)
    while enc.round <= LONGEST and enc.is_over() is None:
        enc.start_turn()
        if enc.actor.in_fight and enc.is_over() is None:
            if enc.actor.side == "enemy":
                enemy_turn(enc, SRD)
            elif enc.actor.id == SENPAI:
                senpai_turn(enc, SRD)
            else:
                _turn(enc)
        if enc.is_over() is None:
            stir(enc)
        enc.end_turn()
    return enc.is_over() == "party"


def _foes(level, count, rng):
    most = PAIR_XP if count == 2 else XP_PER_FIGHTER[level]
    fits = [m for m in FOES if m["challenge_rating"] <= cr_cap(level) and m["xp"] <= most]
    groups = [g for g in itertools.combinations_with_replacement(fits, count) if sum(m["xp"] for m in g) <= most]
    best = max(sum(m["xp"] for m in g) for g in groups)
    return rng.choice([g for g in groups if sum(m["xp"] for m in g) >= best / 2])


@pytest.mark.parametrize("cls", CLASSES)
def test_a_newcomer_alone_has_a_fair_fight(cls):
    ch, said = kit(cls), {}
    for level in (1, 2, 3):
        for count in (1, 2) if level > 1 else (1,):
            won = sum(_won(ch, _foes(level, count, random.Random(n)), n) for n in range(FIGHTS))
            said[f"level {level}, {count}"] = round(100 * won / FIGHTS)
        if level < 3:
            ch, _ = apply_level_up(SRD, ch)
    print(cls, said)
    assert all(rate >= (60 if key.endswith(", 2") else 70) for key, rate in said.items()), said
