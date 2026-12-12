import pytest
from helpers import fight

from isekai_dm.combat import ActionError
from isekai_dm.combat.conditions import add_condition


def test_sneak_attack_with_advantage(srd, rogue3):
    enc, _, gobs = fight(srd, rogue3, [2, 14, 3, 4, 2])        # Steady Aim: keeps 14; 1d4=3; Sneak 2d6=6
    assert enc.steady_aim() == "🎯 Kaito takes Steady Aim."
    a = enc.attack(srd, "goblin-1", "Kunai", within_5ft=True, ranged=False)
    assert ("Sneak Attack", 6, "piercing") in a.extra and a.damage.taken == 12 and gobs[0].dead


def test_steady_aim_used_up_by_the_attack(srd, rogue3):
    enc, kaito, _ = fight(srd, rogue3, [2, 14, 3, 4, 2])
    enc.steady_aim()
    enc.attack(srd, "goblin-1", "Kunai", within_5ft=True, ranged=False)
    assert "steady-aim" not in kaito.effects and enc.turns["Kaito"].movement == 0


def test_sneak_attack_with_ally_adjacent(srd, rogue3):
    enc, _, _ = fight(srd, rogue3, [14, 3, 4, 2])
    a = enc.attack(srd, "goblin-1", "Kunai", within_5ft=True, ranged=False, ally_adjacent=True)
    assert ("Sneak Attack", 6, "piercing") in a.extra


def test_no_sneak_attack_without_advantage_or_ally(srd, rogue3):
    enc, _, _ = fight(srd, rogue3, [14, 3])
    assert enc.attack(srd, "goblin-1", "Kunai", within_5ft=True, ranged=False).extra == ()


def test_no_sneak_attack_with_disadvantage(srd, rogue3):
    enc, kaito, _ = fight(srd, rogue3, [18, 14, 3])            # Poisoned: keeps 14, still hits
    add_condition(kaito, "poisoned")
    a = enc.attack(srd, "goblin-1", "Kunai", within_5ft=True, ranged=False, ally_adjacent=True)
    assert a.hit and a.extra == ()


def test_no_sneak_attack_with_katana(srd, rogue3):
    enc, _, _ = fight(srd, rogue3, [18, 4])                    # longsword: not Finesse
    a = enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False, ally_adjacent=True)
    assert a.hit and a.extra == ()


def test_sneak_attack_once_per_turn_including_reactions(srd, rogue3):
    enc, _kaito, _gobs = fight(srd, rogue3, [14, 3, 4, 2, 14, 3, 14, 3, 4, 2])
    enc.attack(srd, "goblin-1", "Kunai", within_5ft=True, ranged=False, ally_adjacent=True)
    enc.turns["Kaito"].action = True
    a = enc.attack(srd, "goblin-2", "Kunai", within_5ft=True, ranged=False, ally_adjacent=True)
    assert a.extra == ()                                       # once per turn
    enc.end_turn()                                             # goblin-1 is dead: goblin-2's turn
    assert enc.current == "goblin-2"
    r = enc.attack(srd, "goblin-2", "Kunai", within_5ft=True, ranged=False, ally_adjacent=True,
                   attacker_id="Kaito", reaction=True)
    assert ("Sneak Attack", 6, "piercing") in r.extra and not enc.turns["Kaito"].reaction
    with pytest.raises(ActionError, match="reaction"):
        enc.attack(srd, "goblin-2", "Kunai", within_5ft=True, ranged=False, attacker_id="Kaito", reaction=True)


def test_off_turn_attack_needs_reaction(srd, rogue3):
    enc, _, _ = fight(srd, rogue3, [])
    enc.end_turn()
    with pytest.raises(ActionError):
        enc.attack(srd, "goblin-1", "Kunai", within_5ft=True, ranged=False, attacker_id="Kaito")


def test_cunning_action(srd, rogue3):
    enc, _, _ = fight(srd, rogue3, [])
    enc.disengage(bonus=True)
    assert enc.turns["Kaito"].action and not enc.turns["Kaito"].bonus_action and enc.turns["Kaito"].disengaged


def test_cunning_action_dash_and_hide(srd, rogue3):
    enc, _, _ = fight(srd, rogue3, [12])
    before = enc.turns["Kaito"].movement
    enc.dash(bonus=True)
    assert enc.turns["Kaito"].movement == before + 30 and enc.turns["Kaito"].action
    enc, kaito, _ = fight(srd, rogue3, [12])
    r = enc.hide(srd, concealed=True, bonus=True)
    assert r.success and "invisible" in kaito.conditions and enc.turns["Kaito"].action   # 12 + 3 + 2 + 2


def test_cunning_action_needs_level_2(srd, rogue1):
    enc, _, _ = fight(srd, rogue1, [])
    with pytest.raises(ActionError, match="Cunning Action"):
        enc.dash(bonus=True)
    assert enc.turns["Kaito"].bonus_action


def test_steady_aim_after_moving_refused(srd, rogue3):
    enc, _, _ = fight(srd, rogue3, [])
    enc.turns["Kaito"].moved = True
    with pytest.raises(ActionError, match="moved"):
        enc.steady_aim()
    assert enc.turns["Kaito"].bonus_action


def test_steady_aim_needs_level_3(srd, rogue1):
    enc, _, _ = fight(srd, rogue1, [])
    with pytest.raises(ActionError, match="Steady Aim"):
        enc.steady_aim()


def test_steady_aim_ends_with_the_turn(srd, rogue3):
    enc, kaito, _ = fight(srd, rogue3, [])
    enc.steady_aim()
    enc.end_turn()
    assert "steady-aim" not in kaito.effects


def test_fast_hands(srd, rogue3):
    enc, _, _ = fight(srd, rogue3, [10])
    r = enc.fast_hands(srd, dc=15)
    assert r.skill == "sleight-of-hand" and r.success and not enc.turns["Kaito"].bonus_action   # 10 + 3 + 2
