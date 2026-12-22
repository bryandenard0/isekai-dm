"""Fixes from the final review of the class-features branch."""
from dataclasses import replace

import pytest
from helpers import fight, next_turn_of

from isekai_dm.combat import ActionError
from isekai_dm.combat.combatant import from_monster
from isekai_dm.combat.conditions import add_condition
from isekai_dm.combat.hp import apply_hit
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.features import choose_class_options, uses_left
from isekai_dm.rules.levelup import level_up, level_up_summary

pytestmark = pytest.mark.usefixtures("no_feats")


# 1. The Light property gives one extra attack, whether it uses the Bonus Action or (with Nick) the Attack action
def test_only_one_offhand_attack_per_turn(srd, rogue3):
    trio = replace(rogue3, weapons=("Kunai", "Shortsword", "Scimitar"))
    enc, _, _ = fight(srd, trio, [14, 3, 14, 4], goblins=1)
    enc.attack(srd, "goblin-1", "Kunai", within_5ft=True, ranged=False)
    enc.offhand_attack(srd, "goblin-1", "Shortsword")                       # Nick: free
    with pytest.raises(ActionError, match="one extra attack"):
        enc.offhand_attack(srd, "goblin-1", "Scimitar")
    assert enc.turns["Kaito"].bonus_action


# 2. Frenzy only on the Barbarian's own turn
def test_no_frenzy_on_reaction_attack(srd, barbarian3):
    enc, _, _ = fight(srd, barbarian3, [3, 15, 3, 4, 5, 6, 15, 15, 3, 4])   # reaction: still reckless (Advantage)
    enc.rage(srd)
    enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False, reckless=True)
    enc.end_turn()
    r = enc.attack(srd, "goblin-2", "Nodachi", within_5ft=True, ranged=False, attacker_id="Goro", reaction=True)
    assert not any(label == "Frenzy" for label, _, _ in r.extra)


# 3. Action Surge only after the Action is used, and only by someone who can act
def test_action_surge_before_using_action_refused(srd, fighter3):
    enc, mira, _ = fight(srd, fighter3, [])
    with pytest.raises(ActionError, match="Action first"):
        enc.action_surge(srd)
    assert uses_left(srd, mira.character)["action-surge"] == 1


def test_action_surge_while_stunned_refused(srd, fighter3):
    enc, mira, _ = fight(srd, fighter3, [2])
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    add_condition(mira, "stunned")
    with pytest.raises(ActionError):
        enc.action_surge(srd)
    assert uses_left(srd, mira.character)["action-surge"] == 1


# 4. Only acting on your own turn keeps a Rage going
def test_reaction_attack_doesnt_extend_rage(srd, barbarian3):
    enc, goro, _ = fight(srd, barbarian3, [2])
    enc.rage(srd)
    enc.end_turn()                                                          # goblin-1's turn
    enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False, attacker_id="Goro", reaction=True)
    next_turn_of(enc, "Goro")
    enc.end_turn()                                                          # Goro did nothing on his turn
    assert "rage" not in goro.effects


# 5. Damage of one type is added up before Resistance halves it
def test_resistance_halves_the_total_of_each_type(srd):
    gob = from_monster(srd, "Goblin Warrior", combatant_id="g")
    gob.max_hp = gob.hp = 50
    gob.resistances = frozenset({"piercing"})
    assert apply_hit(gob, [(5, "piercing"), (7, "piercing")]).taken == 6


# 6. Level-1 choices are made once
def test_class_options_only_once_at_level_1(srd, rogue1, rogue3):
    with pytest.raises(CreationError, match="already"):
        choose_class_options(srd, rogue1, expertise=["Acrobatics", "Deception"], weapon_masteries=["Kunai", "shortbow"])
    with pytest.raises(CreationError, match="level 1"):
        choose_class_options(srd, replace(rogue3, expertise=frozenset(), weapon_masteries=()),
                             expertise=["Acrobatics", "Deception"], weapon_masteries=["Kunai", "shortbow"])


# 9. The summary separates class features from subclass features
def test_summary_names_class_and_subclass_features_apart(srd, rogue1):
    r2 = level_up(srd, rogue1)
    r3 = level_up(srd, r2, subclass="Thief")
    lines = level_up_summary(srd, r2, r3)
    assert "New: Steady Aim." in lines and "New subclass: Thief — Fast Hands, Second-Story Work." in lines
