"""The monsters of a practice fight, against one player of each class with no Senpai, played as simply as can be."""
import random

import pytest
from test_bot_levelups import kit
from test_solo_balance import CLASSES, _turn

from isekai_dm.bot.duels import practice_copy
from isekai_dm.bot.fights import cr_cap
from isekai_dm.bot.levelups import apply_level_up
from isekai_dm.bot.practice import FOES, SPOTS
from isekai_dm.bot.tournament import ARENA
from isekai_dm.combat.board import board_from_layout
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.tactics import enemy_turn
from isekai_dm.srd import load_srd

SRD = load_srd()


@pytest.mark.parametrize("level", FOES)
def test_the_foes_suit_the_level(level):
    """Most fights are won by the simplest play (a cantrip or weapon each turn), over all the classes; none is sure."""
    wins, n = {name: 0 for name in FOES[level]}, 0
    for cls in CLASSES:
        ch = kit(cls)
        for _ in range(level - 1):
            ch, _said = apply_level_up(SRD, ch)
        for seed in range(20):
            n += 1
            for name in FOES[level]:
                wins[name] += _won(practice_copy(SRD, ch), name, seed)
    rates = {name: round(100 * w / n) for name, w in wins.items()}
    assert all(SRD.monster(name)["challenge_rating"] <= cr_cap(level) for name in rates)
    assert all(45 <= r <= 97 for r in rates.values()) and 55 <= sum(rates.values()) / len(rates) <= 92, rates


def _won(ch, name, seed):
    me, it = from_character(SRD, ch, protected=True), from_monster(SRD, name, combatant_id="foe")
    board = board_from_layout({"size": ARENA["size"], "positions": {me.id: SPOTS[0], it.id: SPOTS[1]},
                               "terrain": {t["kind"]: t["squares"] for t in ARENA["terrain"]}}, [me, it])
    enc = Encounter([me, it], random.Random(seed), board=board, nonlethal=True)
    while enc.round <= 20 and enc.is_over() is None:
        enc.start_turn()
        if enc.actor.in_fight and enc.is_over() is None:
            enemy_turn(enc, SRD) if enc.actor.side == "enemy" else _turn(enc)
        enc.end_turn()
    return enc.is_over() == "party"
