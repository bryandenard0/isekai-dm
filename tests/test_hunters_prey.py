from dataclasses import replace

import pytest
from helpers import fight

from isekai_dm.combat import ActionError


def test_colossus_slayer_on_hurt_target(srd, ranger3):
    enc, _, gobs = fight(srd, ranger3, [14, 4, 5])
    gobs[0].hp = 9
    a = enc.attack(srd, "goblin-1", "Yumi", within_5ft=False, ranged=True)
    assert ("Colossus Slayer", 5, "piercing") in a.extra


def test_no_colossus_slayer_at_full_hp(srd, ranger3):
    enc, _, _ = fight(srd, ranger3, [14, 4])
    assert enc.attack(srd, "goblin-1", "Yumi", within_5ft=False, ranged=True).extra == ()


def test_colossus_slayer_once_per_turn(srd, ranger3):
    enc, _, gobs = fight(srd, ranger3, [14, 4, 5, 14, 4])
    gobs[0].hp = gobs[1].hp = 9
    enc.attack(srd, "goblin-1", "Yumi", within_5ft=False, ranged=True)
    enc.turns["Fen"].action = True
    b = enc.attack(srd, "goblin-2", "Yumi", within_5ft=False, ranged=True)
    assert b.extra == ()


def test_colossus_slayer_not_used_up_by_a_miss(srd, ranger3):
    enc, _, gobs = fight(srd, ranger3, [2, 14, 4, 5])
    gobs[0].hp = 9
    enc.attack(srd, "goblin-1", "Yumi", within_5ft=False, ranged=True)              # a miss
    enc.turns["Fen"].action = True
    assert ("Colossus Slayer", 5, "piercing") in enc.attack(srd, "goblin-1", "Yumi", within_5ft=False,
                                                            ranged=True).extra


def test_horde_breaker(srd, ranger3):
    hb = replace(ranger3, hunters_prey="horde-breaker")
    enc, _, _ = fight(srd, hb, [14, 4, 14, 3])
    enc.attack(srd, "goblin-1", "Yumi", within_5ft=False, ranged=True)
    b = enc.horde_breaker(srd, "goblin-2", "Yumi")
    assert b.hit and b.damage.taken == 5 and enc.turns["Fen"].bonus_action


def test_horde_breaker_rules(srd, ranger3):
    hb = replace(ranger3, hunters_prey="horde-breaker", weapons=("Yumi", "Shortsword"))
    enc, _, _ = fight(srd, hb, [14, 4, 14, 3], goblins=3)
    with pytest.raises(ActionError, match="attack with a weapon"):
        enc.horde_breaker(srd, "goblin-2", "Yumi")
    enc.attack(srd, "goblin-1", "Yumi", within_5ft=False, ranged=True)
    with pytest.raises(ActionError, match="haven't attacked"):
        enc.horde_breaker(srd, "goblin-1", "Yumi")
    with pytest.raises(ActionError, match="same weapon"):
        enc.horde_breaker(srd, "goblin-2", "Shortsword")
    enc.horde_breaker(srd, "goblin-2", "Yumi")
    with pytest.raises(ActionError, match="once"):
        enc.horde_breaker(srd, "goblin-3", "Yumi")


def test_horde_breaker_needs_the_option(srd, ranger3):
    enc, _, _ = fight(srd, ranger3, [14, 4])
    enc.attack(srd, "goblin-1", "Yumi", within_5ft=False, ranged=True)
    with pytest.raises(ActionError, match="Horde Breaker"):
        enc.horde_breaker(srd, "goblin-2", "Yumi")
