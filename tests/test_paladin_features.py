from dataclasses import replace

import pytest
from helpers import fight, next_turn_of

from isekai_dm.combat import ActionError
from isekai_dm.combat.conditions import add_condition
from isekai_dm.rules.features import uses_left
from isekai_dm.rules.spellcasting import SpellError, slots_left


# --- Lay on Hands ---------------------------------------------------------------------------------
def test_lay_on_hands(srd, paladin3, kaito):
    enc, _, _ = fight(srd, paladin3, [], allies=[kaito])
    enc.combatants["Kaito"].hp = 2
    assert enc.lay_on_hands(srd, "Kaito", 8) == "🙏 Aria lays on hands: Kaito regains 8 HP. (7 left in the pool)"
    assert enc.combatants["Kaito"].hp == 10 and not enc.turns["Aria"].bonus_action


def test_lay_on_hands_spends_only_what_heals(srd, paladin3, kaito):
    enc, aria, _ = fight(srd, paladin3, [], allies=[kaito])
    enc.combatants["Kaito"].hp = 7
    enc.lay_on_hands(srd, "Kaito", 10)                                # Kaito misses 3 HP
    assert uses_left(srd, aria.character)["lay-on-hands"] == 12


def test_lay_on_hands_limits(srd, paladin3, kaito):
    enc, aria, _ = fight(srd, paladin3, [], allies=[kaito])
    enc.combatants["Kaito"].hp = 1
    with pytest.raises(ActionError, match="15"):
        enc.lay_on_hands(srd, "Kaito", 16)
    with pytest.raises(ActionError, match="at least 1"):
        enc.lay_on_hands(srd, "Kaito", 0)
    enc.combatants["Kaito"].dead = True
    with pytest.raises(ActionError, match="dead"):
        enc.lay_on_hands(srd, "Kaito", 5)
    assert enc.turns["Aria"].bonus_action and uses_left(srd, aria.character)["lay-on-hands"] == 15


def test_lay_on_hands_cures_poison(srd, paladin3, kaito):
    enc, _aria, _ = fight(srd, paladin3, [], allies=[kaito])
    k = enc.combatants["Kaito"]
    add_condition(k, "poisoned")
    note = enc.lay_on_hands(srd, "Kaito", 0, cure_poison=True)
    assert note == "🙏 Aria lays on hands: Kaito is no longer Poisoned. (10 left in the pool)"
    assert "poisoned" not in k.conditions and k.hp == k.max_hp


def test_lay_on_hands_heal_and_cure(srd, paladin3, kaito):
    enc, _, _ = fight(srd, paladin3, [], allies=[kaito])
    k = enc.combatants["Kaito"]
    k.hp = 5
    add_condition(k, "poisoned")
    assert enc.lay_on_hands(srd, "Kaito", 5, cure_poison=True) == \
        "🙏 Aria lays on hands: Kaito regains 5 HP and is no longer Poisoned. (5 left in the pool)"


def test_lay_on_hands_not_for_others(srd, fighter3):
    enc, _, _ = fight(srd, fighter3, [])
    with pytest.raises(ActionError, match="Lay on Hands"):
        enc.lay_on_hands(srd, "Mira", 1)


# --- Divine Smite ---------------------------------------------------------------------------------
def test_smite_after_melee_hit(srd, paladin3):
    enc, aria, gobs = fight(srd, paladin3, [15, 5, 3, 4])            # Katana 5+2 = 7; Smite 2d8 = 7
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    assert enc.smite(srd) == "✨ Aria smites Goblin Warrior for 7 radiant damage."
    assert gobs[0].dead and slots_left(srd, aria.character) == {1: 2} and not enc.turns["Aria"].bonus_action


def test_smite_on_undead(srd, paladin3):
    enc, _, _foes = fight(srd, paladin3, [10, 1, 2, 3, 4], goblins=0, monsters=[("zombie", "zombie-1")])
    enc.attack(srd, "zombie-1", "Katana", within_5ft=True, ranged=False)          # 10+4 vs AC 8; 1+2 = 3
    assert enc.smite(srd) == "✨ Aria smites Zombie for 9 radiant damage."        # 3d8 = 2+3+4


def test_smite_doubles_on_a_crit(srd, paladin3):
    enc, _, gobs = fight(srd, paladin3, [20, 1, 1, 1, 1, 1, 2])
    gobs[0].max_hp = gobs[0].hp = 50
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)          # crit: 1+1+2 = 4
    assert enc.smite(srd) == "✨ Aria smites Goblin Warrior for 5 radiant damage."  # 4d8 = 1+1+1+2


def test_smite_upcast(srd, paladin3):
    enc, _aria, gobs = fight(srd, paladin3, [15, 1, 1, 1, 1])
    gobs[0].max_hp = gobs[0].hp = 50
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    with pytest.raises(SpellError):
        enc.smite(srd, slot_level=2)                                              # no level 2 slots at Paladin 3
    assert enc.smite(srd, slot_level=1) == "✨ Aria smites Goblin Warrior for 2 radiant damage."


def test_free_smite(srd, paladin3):
    enc, aria, gobs = fight(srd, paladin3, [15, 1, 3, 4, 15, 1])
    gobs[0].max_hp = gobs[0].hp = 50
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    enc.smite(srd, free=True)
    assert slots_left(srd, aria.character) == {1: 3} and uses_left(srd, aria.character)["paladins-smite"] == 0
    next_turn_of(enc, "Aria")
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    with pytest.raises(ActionError, match="Paladin's Smite"):
        enc.smite(srd, free=True)


def test_smite_needs_a_melee_hit_this_turn(srd, paladin3):
    javelins = replace(paladin3, weapons=("Katana", "Javelin"))
    enc, aria, _ = fight(srd, javelins, [2, 15, 1, 15, 3])
    with pytest.raises(ActionError, match="melee hit"):
        enc.smite(srd)                                                             # no attack yet
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)          # a miss
    with pytest.raises(ActionError, match="melee hit"):
        enc.smite(srd)
    enc.turns["Aria"].action = True
    enc.attack(srd, "goblin-1", "Javelin", within_5ft=False, ranged=True)         # a thrown hit isn't melee
    with pytest.raises(ActionError, match="melee hit"):
        enc.smite(srd)
    enc.turns["Aria"].action = True
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)          # a hit...
    next_turn_of(enc, "Aria")
    with pytest.raises(ActionError, match="melee hit"):                           # ...on an earlier turn
        enc.smite(srd)
    assert enc.turns["Aria"].bonus_action and slots_left(srd, aria.character) == {1: 3}


def test_smite_respects_one_slot_per_turn(srd, paladin3):
    enc, _aria, gobs = fight(srd, paladin3, [15, 1, 1, 1])
    gobs[0].max_hp = gobs[0].hp = 50
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    enc._slot_spent.add("Aria")                                                    # a slot was spent this turn
    with pytest.raises(SpellError, match="one spell slot per turn"):
        enc.smite(srd)
    assert enc.turns["Aria"].bonus_action
    enc.smite(srd, free=True)                                                      # the free cast uses no slot


def test_smite_on_a_downed_target_refused(srd, paladin3):
    enc, _, _gobs = fight(srd, paladin3, [15, 8])
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)          # 8+2 = 10: dead
    with pytest.raises(ActionError, match="down"):
        enc.smite(srd)


# --- Divine Sense ---------------------------------------------------------------------------------
def test_divine_sense(srd, paladin3):
    enc, aria, _ = fight(srd, paladin3, [], monsters=[("zombie", "zombie-1")])
    assert enc.divine_sense(srd) == "👁️ Aria senses: Zombie (Undead)."
    assert uses_left(srd, aria.character)["channel-divinity"] == 1 and not enc.turns["Aria"].bonus_action
    enc, _, _ = fight(srd, paladin3, [])
    assert enc.divine_sense(srd) == "👁️ Aria senses no Celestials, Fiends or Undead nearby."


def test_divine_sense_needs_channel_divinity(srd, paladin3, paladin1):
    enc, _, _ = fight(srd, replace(paladin3, resources_spent={"channel-divinity": 2}), [])
    with pytest.raises(ActionError, match="Channel Divinity"):
        enc.divine_sense(srd)
    enc, _, _ = fight(srd, paladin1, [])
    with pytest.raises(ActionError, match="Channel Divinity"):
        enc.divine_sense(srd)
