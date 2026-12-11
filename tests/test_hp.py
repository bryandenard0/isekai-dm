from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.hp import apply_damage, death_save, grant_temp_hp, heal, stabilize
from isekai_dm.rules.dice import FixedRng


def skeleton(srd):
    return from_monster(srd, "skeleton", combatant_id="s1")


def test_vulnerability_doubles(srd):                          # skeleton: vulnerable to bludgeoning
    s = skeleton(srd)
    r = apply_damage(s, 4, "bludgeoning")
    assert (r.taken, r.hp_after) == (8, 5)


def test_immunity(srd):
    s = skeleton(srd)
    assert apply_damage(s, 9, "poison").taken == 0 and s.hp == 13


def test_resistance_halves_rounding_down(srd, kaito):
    k = from_character(srd, kaito)
    k.resistances = frozenset({"fire"})
    assert apply_damage(k, 7, "Fire").taken == 3


def test_temp_hp_absorbs_first_and_does_not_stack(srd, kaito):
    k = from_character(srd, kaito)
    grant_temp_hp(k, 5)
    assert grant_temp_hp(k, 3) == 5
    r = apply_damage(k, 7, "slashing")
    assert (r.absorbed_by_temp, k.temp_hp, k.hp) == (5, 0, 8)


def test_monster_dies_at_zero(srd):
    s = skeleton(srd)
    r = apply_damage(s, 20, "slashing")
    assert r.died and s.dead and s.hp == 0


def test_character_falls_unconscious(srd, kaito):
    k = from_character(srd, kaito)
    r = apply_damage(k, 10, "slashing")
    assert (r.dropped_to_zero, r.died, "unconscious" in k.conditions, "prone" in k.conditions) == (True, False, True, True)
    assert "incapacitated" in k.conditions


def test_massive_damage_kills(srd, kaito):                    # 10 HP: 20 leaves 10 = max
    k = from_character(srd, kaito)
    assert apply_damage(k, 20, "slashing").died and k.dead


def test_tutorial_character_never_dies(srd, kaito):
    k = from_character(srd, kaito, protected=True)
    r = apply_damage(k, 50, "fire")
    assert (r.died, k.stable, k.hp, "unconscious" in k.conditions) == (False, True, 0, True)
    r2 = apply_damage(k, 5, "fire", critical=True)
    assert (r2.died, r2.death_failures_added, k.stable) == (False, 0, True)


def test_nonlethal_leaves_one_hp(srd, kaito):
    k = from_character(srd, kaito)
    r = apply_damage(k, 10, "bludgeoning", nonlethal=True)
    assert (r.knocked_out, k.hp, r.died, "unconscious" in k.conditions) == (True, 1, False, True)


def test_nonlethal_never_kills_with_massive_damage(srd, kaito):
    k = from_character(srd, kaito)
    r = apply_damage(k, 40, "bludgeoning", nonlethal=True)
    assert (r.died, k.hp, r.knocked_out) == (False, 1, True)


def test_death_saves(srd, kaito):
    k = from_character(srd, kaito)
    apply_damage(k, 10, "slashing")
    assert death_save(k, FixedRng([12])).successes == 1
    assert death_save(k, FixedRng([1])).failures == 2           # natural 1 = two failures
    r = death_save(k, FixedRng([9]))
    assert r.died and k.dead


def test_three_successes_make_stable(srd, kaito):
    k = from_character(srd, kaito)
    apply_damage(k, 10, "slashing")
    for _ in range(3):
        r = death_save(k, FixedRng([15]))
    assert r.stable and k.stable and (k.death_successes, k.death_failures) == (0, 0)


def test_natural_20_wakes_with_1_hp(srd, kaito):
    k = from_character(srd, kaito)
    apply_damage(k, 10, "slashing")
    r = death_save(k, FixedRng([20]))
    assert (r.regained_hp, k.hp, "unconscious" in k.conditions, k.death_failures) == (True, 1, False, 0)
    assert "prone" in k.conditions


def test_damage_at_zero_adds_failures(srd, kaito):
    k = from_character(srd, kaito)
    apply_damage(k, 10, "slashing")
    assert apply_damage(k, 2, "slashing", critical=True).death_failures_added == 2


def test_damage_ends_stable(srd, kaito):
    k = from_character(srd, kaito)
    apply_damage(k, 10, "slashing")
    stabilize(k)
    r = apply_damage(k, 1, "slashing")
    assert (k.stable, r.death_failures_added) == (False, 1)


def test_odd_amounts(srd, kaito):
    k = from_character(srd, kaito)
    assert apply_damage(k, -5, "fire").taken == 0 and k.hp == 10
    apply_damage(k, 4, "fire")
    assert heal(k, 99) == 4 and k.hp == 10
    assert heal(k, -3) == 0


def test_dead_stays_dead(srd):
    s = skeleton(srd)
    apply_damage(s, 99, "slashing")
    assert heal(s, 5) == 0 and s.hp == 0 and apply_damage(s, 3, "fire").taken == 0


def test_healing_from_zero_wakes_and_resets(srd, kaito):
    k = from_character(srd, kaito)
    apply_damage(k, 10, "slashing")
    death_save(k, FixedRng([3]))
    assert heal(k, 4) == 4
    assert ("unconscious" in k.conditions, k.death_failures, k.hp) == (False, 0, 4)


def test_temp_hp_does_not_wake(srd, kaito):
    k = from_character(srd, kaito)
    apply_damage(k, 10, "slashing")
    grant_temp_hp(k, 5)
    assert (k.temp_hp, k.hp, "unconscious" in k.conditions) == (5, 0, True)


def test_waking_keeps_a_directly_applied_incapacitated(srd, kaito):
    from isekai_dm.combat.conditions import add_condition
    k = from_character(srd, kaito)
    add_condition(k, "incapacitated")
    apply_damage(k, 10, "slashing")
    heal(k, 3)
    assert "incapacitated" in k.conditions and "unconscious" not in k.conditions
