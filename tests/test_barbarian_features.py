from dataclasses import replace

import pytest
from helpers import fight, next_turn_of

from isekai_dm.combat import ActionError
from isekai_dm.combat.conditions import add_condition, attack_context, save_context
from isekai_dm.combat.encounter import Concentration
from isekai_dm.combat.hp import apply_damage
from isekai_dm.rules.dice import RollMode
from isekai_dm.rules.spellcasting import SpellError

pytestmark = pytest.mark.usefixtures("no_feats")


def test_rage_spends_and_resists(srd, barbarian3):
    enc, goro, _ = fight(srd, barbarian3, [])
    assert enc.rage(srd)[0] == "🔥 Goro enters a Rage! (2 left)"
    assert {"bludgeoning", "piercing", "slashing"} <= goro.resistances and "rage" in goro.effects
    assert not enc.turns["Goro"].bonus_action


def test_rage_damage_on_strength_hits(srd, barbarian3):
    enc, _, _ = fight(srd, barbarian3, [15, 3, 4])
    enc.rage(srd)
    a = enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False)
    assert a.damage.taken == 12 and ("Rage", 2, "slashing") in a.extra       # 2d6 = 7, Str +3, Rage +2


def test_raging_strength_save_advantage(srd, barbarian3):
    enc, goro, _ = fight(srd, barbarian3, [])
    enc.rage(srd)
    ctx = save_context(goro, "str")
    assert ctx.mode is RollMode.ADVANTAGE and "raging" in ctx.reasons[0]


def test_resistance_halves_damage(srd, barbarian3):
    enc, goro, _ = fight(srd, barbarian3, [])
    enc.rage(srd)
    assert apply_damage(goro, 10, "slashing").taken == 5


def test_no_spells_and_concentration_ends(srd, barbarian3):
    enc, _goro, _ = fight(srd, barbarian3, [])
    enc.concentration["Goro"] = Concentration("Goro", "bless", "Bless")
    notes = enc.rage(srd)
    assert "Goro" not in enc.concentration and any("Bless ends" in n for n in notes)
    with pytest.raises(SpellError, match="raging"):
        enc.cast(srd, "Fire Bolt", targets=["goblin-1"])


def test_rage_lapses_without_attack(srd, barbarian3):
    enc, goro, _ = fight(srd, barbarian3, [])
    enc.rage(srd)
    next_turn_of(enc, "Goro")                           # still raging on the next turn...
    assert "rage" in goro.effects
    enc.end_turn()                                      # ...but no attack: it ends
    assert "rage" not in goro.effects and "slashing" not in goro.resistances
    assert any("Rage ends" in n for n in enc.end_turn_notes)


def test_rage_kept_by_attacking(srd, barbarian3):
    enc, goro, _ = fight(srd, barbarian3, [2])
    enc.rage(srd)
    next_turn_of(enc, "Goro")
    enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False)
    enc.end_turn()
    assert "rage" in goro.effects


def test_rage_kept_by_bonus_action(srd, barbarian3):
    enc, goro, _ = fight(srd, barbarian3, [])
    enc.rage(srd)
    next_turn_of(enc, "Goro")
    enc.extend_rage(srd)
    enc.end_turn()
    assert "rage" in goro.effects


def test_natural_resistance_survives_rage_end(srd, barbarian3):
    enc, goro, _ = fight(srd, barbarian3, [])
    goro.resistances = frozenset({"slashing"})
    enc.rage(srd)
    enc.end_rage("Goro", "test")
    assert goro.resistances == frozenset({"slashing"})


def test_incapacitated_ends_rage(srd, barbarian3):
    enc, goro, _ = fight(srd, barbarian3, [])
    enc.rage(srd)
    add_condition(goro, "stunned")
    enc.end_turn()
    notes = enc.start_turn()
    assert "rage" not in goro.effects and "Goro's Rage ends." in notes


def test_dropping_to_zero_ends_rage(srd, barbarian3):
    enc, goro, _ = fight(srd, barbarian3, [])
    enc.rage(srd)
    notes = enc.after_damage("Goro", apply_damage(goro, 200, "fire"))
    assert "rage" not in goro.effects and "Goro's Rage ends." in notes


def test_rage_refused_in_heavy_armor_and_for_fighter(srd, barbarian3, fighter3):
    enc, _, _ = fight(srd, replace(barbarian3, armor="chain-mail"), [])
    with pytest.raises(ActionError, match="Heavy armor"):
        enc.rage(srd)
    assert enc.turns["Goro"].bonus_action
    enc, _, _ = fight(srd, fighter3, [])
    with pytest.raises(ActionError, match="Rage"):
        enc.rage(srd)


def test_rage_twice_refused(srd, barbarian3):
    enc, _goro, _ = fight(srd, barbarian3, [])
    enc.rage(srd)
    enc.turns["Goro"].bonus_action = True
    with pytest.raises(ActionError, match="already"):
        enc.rage(srd)


def test_reckless_gives_advantage_both_ways(srd, barbarian3):
    enc, goro, _ = fight(srd, barbarian3, [3, 15, 4, 4])
    a = enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False, reckless=True)
    assert a.roll.mode is RollMode.ADVANTAGE and "reckless" in goro.effects
    ctx = attack_context(enc.combatants["goblin-1"], goro, within_5ft=True, ranged=False)
    assert ctx.mode is RollMode.ADVANTAGE and "recklessly" in ctx.reasons[0]


def test_reckless_ends_at_start_of_next_turn(srd, barbarian3):
    enc, goro, _ = fight(srd, barbarian3, [3, 2])
    enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False, reckless=True)
    next_turn_of(enc, "Goro")
    assert "reckless" not in goro.effects


def test_reckless_only_on_first_attack(srd, barbarian3):
    enc, _, _ = fight(srd, barbarian3, [2])
    enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False)
    enc.turns["Goro"].action = True
    with pytest.raises(ActionError, match="first attack"):
        enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False, reckless=True)
    assert enc.turns["Goro"].action


def test_reckless_needs_level_2(srd, barbarian1):
    enc, _, _ = fight(srd, barbarian1, [])
    with pytest.raises(ActionError, match="Reckless"):
        enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False, reckless=True)


def test_frenzy(srd, barbarian3):
    enc, _, _ = fight(srd, barbarian3, [3, 15, 3, 4, 5, 6])    # adv keeps 15; 2d6=7, Frenzy 2d6=11
    enc.rage(srd)
    a = enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False, reckless=True)
    assert ("Frenzy", 11, "slashing") in a.extra and a.damage.taken == 7 + 3 + 11 + 2


def test_frenzy_once_per_turn(srd, barbarian3):
    enc, _, _ = fight(srd, barbarian3, [3, 15, 3, 4, 5, 6, 3, 15, 3, 4])
    enc.rage(srd)
    enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False, reckless=True)
    enc.turns["Goro"].action = True
    a = enc.attack(srd, "goblin-2", "Nodachi", within_5ft=True, ranged=False)
    assert not any(label == "Frenzy" for label, _, _ in a.extra)


def test_no_frenzy_without_rage(srd, barbarian3):
    enc, _, _ = fight(srd, barbarian3, [3, 15, 3, 4])
    a = enc.attack(srd, "goblin-1", "Nodachi", within_5ft=True, ranged=False, reckless=True)
    assert a.extra == ()
