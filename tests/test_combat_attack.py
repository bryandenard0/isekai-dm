import pytest

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import character_attack, monster_attack
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.conditions import add_condition
from isekai_dm.rules.dice import FixedRng, RollMode
from isekai_dm.srd import SrdLookupError


def combatants(srd, kaito):
    return from_character(srd, kaito), from_monster(srd, "goblin-warrior", combatant_id="goblin-1")


def test_kunai_hits_goblin_and_deals_damage(srd, kaito):
    k, g = combatants(srd, kaito)
    a = character_attack(srd, k, g, "Kunai", within_5ft=True, ranged=False, rng=FixedRng([12, 3]))
    assert (a.hit, a.damage.taken, g.hp, a.attacker_id, a.target_id) == (True, 6, 4, "Kaito", "goblin-1")


def test_miss_deals_no_damage(srd, kaito):
    k, g = combatants(srd, kaito)
    a = character_attack(srd, k, g, "Kunai", within_5ft=True, ranged=False, rng=FixedRng([5]))
    assert (a.hit, a.damage, g.hp) == (False, None, 10)


def test_exhaustion_penalty_in_parts(srd, kaito):
    k, g = combatants(srd, kaito)
    add_condition(k, "exhaustion")
    a = character_attack(srd, k, g, "Kunai", within_5ft=True, ranged=False, rng=FixedRng([12, 3]))
    assert a.attack_bonus == 3


def test_attack_on_unconscious_within_5ft_is_critical(srd, kaito):
    k, g = combatants(srd, kaito)
    add_condition(g, "unconscious")
    a = character_attack(srd, k, g, "Kunai", within_5ft=True, ranged=False, rng=FixedRng([4, 12, 2, 3]))
    assert a.critical and a.context.mode is RollMode.ADVANTAGE and a.damage.taken == 8


def test_nonlethal_character_attack(srd, kaito):
    k, g = combatants(srd, kaito)
    g.hp = 3
    a = character_attack(srd, k, g, "Kunai", within_5ft=True, ranged=False, rng=FixedRng([12, 3]), nonlethal=True)
    assert (a.damage.knocked_out, g.hp, g.dead) == (True, 1, False)


def test_goblin_scimitar(srd, kaito):
    k, g = combatants(srd, kaito)
    a = monster_attack(srd, g, k, "Scimitar", within_5ft=True, ranged=False, rng=FixedRng([11, 4]))
    assert (a.hit, a.damage.taken, k.hp) == (True, 6, 4)          # 1d6+2, no Advantage: no extra 1d4


def test_goblin_bonus_die_with_advantage(srd, kaito):
    k, g = combatants(srd, kaito)
    add_condition(k, "prone")
    a = monster_attack(srd, g, k, "Scimitar", within_5ft=True, ranged=False, rng=FixedRng([3, 11, 4, 2]))
    assert a.damage.taken == 8


def test_monster_critical_doubles_every_damage_die(srd, kaito):
    k, g = combatants(srd, kaito)
    k.hp = k.max_hp = 40
    add_condition(k, "prone")
    a = monster_attack(srd, g, k, "scimitar", within_5ft=True, ranged=False, rng=FixedRng([20, 2, 1, 1, 1, 1]))
    assert a.critical and a.damage.taken == (1 + 1 + 2) + (1 + 1)   # 2d6+2 and 2d4


def test_unknown_monster_action(srd, kaito):
    k, g = combatants(srd, kaito)
    with pytest.raises(SrdLookupError) as e:
        monster_attack(srd, g, k, "Bite", within_5ft=True, ranged=False, rng=FixedRng([10]))
    assert "Scimitar" in str(e.value)


def test_rider_is_reported_not_applied(srd, kaito):
    k, _ = combatants(srd, kaito)
    k.hp = k.max_hp = 99
    ettercap = from_monster(srd, "ettercap", combatant_id="ettercap-1")
    a = monster_attack(srd, ettercap, k, "Bite", within_5ft=True, ranged=False, rng=FixedRng([15, 1, 1]))
    assert a.hit and a.damage.taken == 4                              # 1+2 piercing, 1 poison
    assert a.riders == ("the target has the Poisoned condition until the start of the ettercap’s next turn",)
    assert "poisoned" not in k.conditions


def test_incapacitated_cannot_attack(srd, kaito):
    k, g = combatants(srd, kaito)
    add_condition(k, "stunned")
    with pytest.raises(ActionError):
        character_attack(srd, k, g, "Kunai", within_5ft=True, ranged=False, rng=FixedRng([10, 1]))


def test_two_damage_types_count_one_death_failure_set(srd, kaito):
    from isekai_dm.combat.hp import apply_damage
    k, _ = combatants(srd, kaito)
    apply_damage(k, 10, "slashing")                                   # Kaito at 0 HP, unconscious
    ettercap = from_monster(srd, "ettercap", combatant_id="ettercap-1")
    a = monster_attack(srd, ettercap, k, "Bite", within_5ft=True, ranged=False, rng=FixedRng([3, 12, 1, 1, 1, 1]))
    assert a.critical and a.damage.death_failures_added == 2 and not k.dead
