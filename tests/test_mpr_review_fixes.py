"""Fixes from the final review of the Monk/Paladin/Ranger branch."""
from dataclasses import replace

import pytest
from helpers import fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.hp import apply_damage
from isekai_dm.rules.features import uses_left
from isekai_dm.rules.spellcasting import SpellError, slots_left


# 1. Flurry of Blows at a creature that's already down spends nothing
def test_flurry_on_a_dead_target_refused(srd, lin3):
    enc, lin, gobs = fight(srd, lin3, [])
    apply_damage(gobs[0], 50, "slashing")
    with pytest.raises(ActionError, match="down"):
        enc.flurry_of_blows(srd, ["goblin-1"])
    assert enc.turns["Lin"].bonus_action and uses_left(srd, lin.character)["focus"] == 3


# 2. Hunter's Mark needs exactly one creature that's still up
@pytest.mark.parametrize("targets", [[], ["goblin-1", "goblin-2"]])
def test_hunters_mark_needs_one_target(srd, ranger3, targets):
    enc, fen, _ = fight(srd, ranger3, [])
    with pytest.raises(SpellError, match="one creature"):
        enc.cast(srd, "Hunter's Mark", targets=targets, free=True)
    assert enc.turns["Fen"].bonus_action and uses_left(srd, fen.character)["favored-enemy"] == 2


def test_hunters_mark_on_a_dead_target_refused(srd, ranger3):
    enc, fen, gobs = fight(srd, ranger3, [])
    apply_damage(gobs[0], 50, "piercing")
    with pytest.raises(SpellError, match="down"):
        enc.cast(srd, "Hunter's Mark", targets=["goblin-1"])
    assert slots_left(srd, fen.character) == {1: 3}


def test_move_mark_to_a_dead_target_refused(srd, ranger3):
    enc, _, gobs = fight(srd, ranger3, [])
    enc.cast(srd, "Hunter's Mark", targets=["goblin-1"], free=True)
    apply_damage(gobs[0], 50, "piercing")
    apply_damage(gobs[1], 50, "piercing")
    enc.turns["Fen"].bonus_action = True
    with pytest.raises(ActionError, match="down"):
        enc.move_mark(srd, "goblin-2")


# 3. Martial Arts needs the Monk to use only Monk weapons this turn
def test_no_bonus_unarmed_strike_after_a_greatsword(srd, lin3):
    enc, _, _ = fight(srd, replace(lin3, weapons=("Greatsword",)), [2])
    enc.attack(srd, "goblin-1", "Greatsword", within_5ft=True, ranged=False)
    with pytest.raises(ActionError, match="Martial Arts"):
        enc.bonus_unarmed_strike(srd, "goblin-1")
    assert enc.turns["Lin"].bonus_action


# 4. Deflect can't redirect into a dead creature or the Monk herself
def test_redirect_target_checked(srd, lin3):
    enc, lin, gobs = fight(srd, lin3, [])
    enc.end_turn()
    with pytest.raises(ActionError, match="herself|itself|yourself"):
        enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, deflect=True, redirect_to="Lin")
    apply_damage(gobs[1], 50, "slashing")
    with pytest.raises(ActionError, match="down"):
        enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, deflect=True, redirect_to="goblin-2")
    assert enc.turns["goblin-1"].action and uses_left(srd, lin.character)["focus"] == 3


# 9. Divine Smite goes through smite(), not cast()
def test_cast_divine_smite_points_to_smite(srd, paladin3):
    enc, aria, _ = fight(srd, paladin3, [])
    with pytest.raises(SpellError, match="smite"):
        enc.cast(srd, "Divine Smite", targets=["goblin-1"])
    assert slots_left(srd, aria.character) == {1: 3} and enc.turns["Aria"].bonus_action
