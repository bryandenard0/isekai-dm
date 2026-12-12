from dataclasses import replace

import pytest
from helpers import fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.monk import martial_arts_dice


def test_monk_unarmed_strike(srd, lin3):
    enc, _, _ = fight(srd, lin3, [12, 4])
    a = enc.attack(srd, "goblin-1", "Unarmed Strike", within_5ft=True, ranged=False)
    assert a.attack_bonus == 4 and a.damage.taken == 6                 # Dex +2, PB 2; 1d6=4 + 2


def test_anyone_can_punch(srd, fighter3):
    enc, _, _ = fight(srd, fighter3, [12])
    a = enc.attack(srd, "goblin-1", "Unarmed Strike", within_5ft=True, ranged=False)
    assert a.hit and a.damage.taken == 4 and a.damage.damage_type == "bludgeoning"   # 1 + Str 3


def test_bonus_unarmed_strike(srd, lin3):
    enc, _, _ = fight(srd, lin3, [12, 4, 12, 3])
    enc.attack(srd, "goblin-1", "Unarmed Strike", within_5ft=True, ranged=False)
    b = enc.bonus_unarmed_strike(srd, "goblin-1")
    assert b.damage.taken == 5 and not enc.turns["Lin"].bonus_action


def test_monk_weapon_uses_dex(srd, lin3):
    enc, _, _ = fight(srd, replace(lin3, weapons=("Quarterstaff",)), [12, 4])
    a = enc.attack(srd, "goblin-1", "Quarterstaff", within_5ft=True, ranged=False)
    assert a.attack_bonus == 4 and a.damage.taken == 6


def test_no_martial_arts_in_armor(srd, lin3):
    armored = replace(lin3, armor="leather-armor")
    enc, _, _ = fight(srd, armored, [14])
    a = enc.attack(srd, "goblin-1", "Unarmed Strike", within_5ft=True, ranged=False)
    assert a.attack_bonus == 2 and a.damage.taken == 1                 # Str +0: 1 + 0
    with pytest.raises(ActionError, match="Martial Arts"):
        enc.bonus_unarmed_strike(srd, "goblin-1")


def test_no_martial_arts_with_shield_or_big_weapon(srd, lin3):
    enc, _, _ = fight(srd, replace(lin3, shield=True), [])
    with pytest.raises(ActionError, match="Martial Arts"):
        enc.bonus_unarmed_strike(srd, "goblin-1")
    enc, _, _ = fight(srd, lin3, [])
    assert martial_arts_dice(srd, enc.combatants["Lin"], "greatsword") is None
    assert martial_arts_dice(srd, enc.combatants["Lin"], "shortsword") == "1d6"     # Martial Melee, Light
    assert martial_arts_dice(srd, enc.combatants["Lin"], "unarmed-strike") == "1d6"


def test_bonus_unarmed_strike_not_for_others(srd, fighter3):
    enc, _, _ = fight(srd, fighter3, [])
    with pytest.raises(ActionError, match="Martial Arts"):
        enc.bonus_unarmed_strike(srd, "goblin-1")
