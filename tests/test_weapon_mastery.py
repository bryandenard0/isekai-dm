from dataclasses import replace

import pytest
from helpers import fight, next_turn_of

from isekai_dm.combat import ActionError
from isekai_dm.combat.conditions import attack_context
from isekai_dm.rules.dice import RollMode

pytestmark = pytest.mark.usefixtures("no_feats")


def test_sap(srd, fighter1):
    enc, mira, gobs = fight(srd, fighter1, [15, 4])             # Katana hits: 4 + 3 = 7
    a = enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    assert any("Sap" in n for n in a.notes)
    ctx = attack_context(gobs[0], mira, within_5ft=True, ranged=False)
    assert ctx.mode is RollMode.DISADVANTAGE and any("Sap" in r for r in ctx.reasons)


def test_sap_used_by_next_attack(srd, fighter1):
    enc, _mira, gobs = fight(srd, fighter1, [15, 4, 10, 12])
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    enc.end_turn()
    enc.start_turn()
    a = enc.attack(srd, "Mira", "Scimitar", within_5ft=True, ranged=False)
    assert a.roll.mode is RollMode.DISADVANTAGE and "sapped" not in gobs[0].effects


def test_sap_ends_at_start_of_attackers_next_turn(srd, fighter1):
    enc, _mira, gobs = fight(srd, fighter1, [15, 4])
    enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    next_turn_of(enc, "Mira")
    assert "sapped" not in gobs[0].effects


def test_no_mastery_without_choice(srd, rogue1):
    enc, _, gobs = fight(srd, rogue1, [18, 4])                  # Katana (sap) but Kaito didn't master longswords
    a = enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False)
    assert a.hit and "sapped" not in gobs[0].effects and not any("Sap" in n for n in a.notes)


def test_vex(srd, rogue1):
    archer = replace(rogue1, weapons=("Shortbow", "Kunai"))
    enc, _, _ = fight(srd, archer, [14, 3, 2, 14, 3, 5, 14, 3])  # hit 1d6=3; then Advantage 2/14, Sneak 1d6=5
    enc.attack(srd, "goblin-1", "Shortbow", within_5ft=False, ranged=True)
    enc.turns["Kaito"].action = True
    enc._once_per_turn.clear()
    a = enc.attack(srd, "goblin-1", "Shortbow", within_5ft=False, ranged=True)
    assert a.roll.mode is RollMode.ADVANTAGE and any("Vex" in r for r in a.context.reasons)
    enc.turns["Kaito"].action = True
    b = enc.attack(srd, "goblin-2", "Shortbow", within_5ft=False, ranged=True)   # Vex was used up
    assert b.roll.mode is RollMode.NORMAL


def test_topple(srd, barbarian3):
    staff = replace(barbarian3, weapons=("Quarterstaff",), weapon_masteries=("quarterstaff", "handaxe"))
    enc, _, gobs = fight(srd, staff, [15, 4, 3])                # hit 4 + 3 = 7; Con save 3 vs DC 13
    a = enc.attack(srd, "goblin-1", "Quarterstaff", within_5ft=True, ranged=False)
    assert "prone" in gobs[0].conditions
    assert "Topple: Goblin Warrior saves 3 vs DC 13 and falls Prone." in a.notes


def test_topple_save_succeeds(srd, barbarian3):
    staff = replace(barbarian3, weapons=("Quarterstaff",), weapon_masteries=("quarterstaff", "handaxe"))
    enc, _, gobs = fight(srd, staff, [15, 4, 14])
    a = enc.attack(srd, "goblin-1", "Quarterstaff", within_5ft=True, ranged=False)
    assert "prone" not in gobs[0].conditions and "Topple: Goblin Warrior saves 14 vs DC 13 and stays up." in a.notes


def test_topple_extends_rage(srd, barbarian3):
    staff = replace(barbarian3, weapons=("Quarterstaff",), weapon_masteries=("quarterstaff", "handaxe"))
    enc, _goro, _ = fight(srd, staff, [15, 4, 3])
    enc.rage(srd)
    enc.rage_kept["Goro"] = False
    enc.attack(srd, "goblin-1", "Quarterstaff", within_5ft=True, ranged=False)
    assert enc.rage_kept["Goro"]


def test_graze(srd, barbarian3):
    enc, _, gobs = fight(srd, barbarian3, [2])                  # miss with the Nodachi (graze)
    a = enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False)
    assert not a.hit and gobs[0].hp == 7 and any("Graze" in n for n in a.notes)


def test_push_and_slow_are_notes(srd, fighter1):
    archer = replace(fighter1, weapons=("Longbow",))
    enc, _, _ = fight(srd, archer, [18, 3])
    a = enc.attack(srd, "goblin-1", "Longbow", within_5ft=False, ranged=True)
    assert any("Slow" in n for n in a.notes)


def test_cleave_once_per_turn(srd, barbarian3):
    axe = replace(barbarian3, weapons=("Greataxe",), weapon_masteries=("greataxe", "handaxe"))
    enc, _, _gobs = fight(srd, axe, [15, 5, 15, 6, 15, 6], goblins=3)
    enc.attack(srd, "goblin-1", "Greataxe", within_5ft=True, ranged=False)
    c = enc.cleave(srd, "goblin-2", "Greataxe")
    assert c.damage.taken == 6 and enc.turns["Goro"].bonus_action                 # no Str bonus on Cleave
    with pytest.raises(ActionError, match="once per turn"):
        enc.cleave(srd, "goblin-3", "Greataxe")


def test_cleave_needs_a_hit_and_another_target(srd, barbarian3):
    axe = replace(barbarian3, weapons=("Greataxe",), weapon_masteries=("greataxe", "handaxe"))
    enc, _, _ = fight(srd, axe, [2])
    enc.attack(srd, "goblin-1", "Greataxe", within_5ft=True, ranged=False)       # a miss
    with pytest.raises(ActionError, match="hit"):
        enc.cleave(srd, "goblin-2", "Greataxe")
    enc, _, _ = fight(srd, axe, [15, 5])
    enc.attack(srd, "goblin-1", "Greataxe", within_5ft=True, ranged=False)
    with pytest.raises(ActionError, match="different"):
        enc.cleave(srd, "goblin-1", "Greataxe")


def test_offhand_needs_light_and_bonus_action(srd, rogue1):
    duelist = replace(rogue1, weapons=("Kunai", "Shortsword"), weapon_masteries=("shortsword", "shortbow"))
    enc, _, _ = fight(srd, duelist, [14, 3, 14, 4])
    with pytest.raises(ActionError, match="Light"):
        enc.offhand_attack(srd, "goblin-1", "Shortsword")                          # no Light attack yet
    enc.attack(srd, "goblin-1", "Kunai", within_5ft=True, ranged=False)
    o = enc.offhand_attack(srd, "goblin-1", "Shortsword")
    assert o.damage.taken == 4 and not enc.turns["Kaito"].bonus_action           # no +Dex


def test_offhand_must_be_a_different_light_weapon(srd, rogue1):
    duelist = replace(rogue1, weapons=("Kunai", "Katana"))
    enc, _, _ = fight(srd, duelist, [14, 3])
    enc.attack(srd, "goblin-1", "Kunai", within_5ft=True, ranged=False)
    with pytest.raises(ActionError, match="different"):
        enc.offhand_attack(srd, "goblin-1", "Kunai")
    with pytest.raises(ActionError, match="Light"):
        enc.offhand_attack(srd, "goblin-1", "Katana")


def test_nick_offhand_is_free(srd, rogue1):
    duelist = replace(rogue1, weapons=("Shortsword", "Kunai"))                     # masters dagger (nick)
    enc, _, _ = fight(srd, duelist, [14, 4, 14, 3])
    enc.attack(srd, "goblin-1", "Shortsword", within_5ft=True, ranged=False)
    enc.offhand_attack(srd, "goblin-1", "Kunai")
    assert enc.turns["Kaito"].bonus_action


def test_two_weapon_fighting_adds_modifier(srd, rogue1):
    duelist = replace(rogue1, weapons=("Kunai", "Shortsword"), weapon_masteries=("shortsword", "shortbow"),
                      fighting_style="two-weapon-fighting")
    enc, _, _ = fight(srd, duelist, [14, 3, 14, 4])
    enc.attack(srd, "goblin-1", "Kunai", within_5ft=True, ranged=False)
    assert enc.offhand_attack(srd, "goblin-1", "Shortsword").damage.taken == 7    # 4 + Dex 3
