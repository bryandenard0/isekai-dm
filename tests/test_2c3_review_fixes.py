"""Fixes from the Plan 2c-3 whole-branch review."""
import pytest
from helpers import fight

from isekai_dm.combat.conditions import add_condition
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.features import uses_left
from isekai_dm.rules.levelup import level_up

pytestmark = pytest.mark.usefixtures("no_feats")


# 1. Cutting Words that cut a hit to 0 leaves nothing for Deflect Attacks to deflect
def test_deflect_skipped_when_cutting_words_zeroes_damage(srd, lin3, mei3):
    enc, lin, gobs = fight(srd, lin3, [15, 1, 4], allies=[mei3])
    enc.end_turn()
    enc.end_turn()                                                      # goblin-1
    a = enc.attack(srd, "Lin", "Scimitar", within_5ft=True, ranged=False, cutting_words=("Mei", "damage"),
                   deflect=True, redirect_to="goblin-2")
    assert a.damage.taken == 0 and enc.turns["Lin"].reaction
    assert uses_left(srd, lin.character)["focus"] == 3 and gobs[1].hp == gobs[1].max_hp


# 2. Misspelled Savant spells and Scholar skills are creation errors
def test_savant_and_scholar_typos_are_creation_errors(srd, wizard1, wizard3):
    with pytest.raises(CreationError, match="Invstigation"):
        level_up(srd, wizard1, expertise=["Invstigation"], spellbook_add=["Chromatic Orb", "Thunderwave"],
                 prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep", "Thunderwave"])
    w2 = level_up(srd, wizard1, expertise=["Investigation"], spellbook_add=["Chromatic Orb", "Thunderwave"],
                  prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep", "Thunderwave"])
    with pytest.raises(CreationError, match="Scorching Rayy"):
        level_up(srd, w2, subclass="Evoker", spellbook_add=["Misty Step", "Hold Person"],
                 savant=["Scorching Rayy", "Shatter"],
                 prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep", "Thunderwave", "Misty Step"])


# 3. A held Bardic Inspiration die rescues a failed concentration save
def test_inspiration_rescues_concentration(srd, mei1, cleric3):
    enc, _, _ = fight(srd, mei1, [19, 1, 5, 1, 6], allies=[cleric3])
    enc.inspire(srd, "Sora")
    enc.end_turn()                                                      # Sora
    enc.cast(srd, "Bless", targets=["Sora", "Mei"])
    enc.end_turn()                                                      # goblin-1
    a = enc.attack(srd, "Sora", "Scimitar", within_5ft=True, ranged=False)   # 3 damage: DC 10; 5 + 2 + 1 (Bless) fails, +6
    assert "Sora" in enc.concentration and "Sora" not in enc.inspiration
    assert "🎵 Sora adds Bardic Inspiration: +6." in a.notes


# 4. Freeing a turned Undead keeps the Incapacitated that Paralyzed still implies
def test_freed_paralyzed_undead_stays_incapacitated(srd, cleric3, barbarian3):
    enc, _, _ = fight(srd, cleric3, [7, 15, 15, 3, 4, 2, 2], goblins=0, allies=[barbarian3], monsters=[("skeleton", "skel")])
    enc.turn_undead(srd, ["skel"])
    skel = enc.combatants["skel"]
    add_condition(skel, "paralyzed")
    skel.max_hp = skel.hp = 60
    enc.end_turn()
    enc.attack(srd, "skel", "Nodachi", within_5ft=True, ranged=False)
    assert "frightened" not in skel.conditions and {"paralyzed", "incapacitated"} <= skel.conditions
