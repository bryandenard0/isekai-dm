from dataclasses import replace

from isekai_dm.rules.dice import FixedRng, RollMode
from isekai_dm.rules.resolve import ability_check, saving_throw, weapon_attack


def test_dex_save_success(kaito):
    r = saving_throw(kaito, "dex", dc=12, rng=FixedRng([13]))
    assert (r.kind, r.total, r.success, r.parts) == ("save", 18, True, (("Dexterity", 3), ("Proficiency", 2)))


def test_save_without_proficiency_has_no_proficiency_part(kaito):
    r = saving_throw(kaito, "wis", dc=10, rng=FixedRng([9]))
    assert (r.total, r.success, r.parts) == (10, True, (("Wisdom", 1),))


def test_natural_20_save_is_not_automatic(kaito):
    assert saving_throw(kaito, "str", dc=25, rng=FixedRng([20])).success is False


def test_natural_1_check_is_not_automatic_failure(srd, kaito):
    assert ability_check(srd, kaito, "dex", skill="stealth", dc=5, rng=FixedRng([1])).success is True


def test_stealth_check_uses_skill(srd, kaito):
    r = ability_check(srd, kaito, "dex", skill="stealth", dc=15, rng=FixedRng([9]))
    assert (r.kind, r.skill, r.total, r.success) == ("check", "stealth", 14, False)


def test_save_with_advantage(kaito):
    assert saving_throw(kaito, "dex", dc=15, rng=FixedRng([3, 12]), mode=RollMode.ADVANTAGE).total == 17


def test_kunai_finesse_attack(srd, kaito):
    a = weapon_attack(srd, kaito, "Kunai", target_ac=13, rng=FixedRng([14, 3]))
    assert (a.attack_bonus, a.hit, a.critical, a.damage, a.damage_type) == (5, True, False, 6, "piercing")
    assert a.parts == (("Dexterity", 3), ("Proficiency", 2))


def test_katana_uses_strength(srd, kaito):
    assert weapon_attack(srd, kaito, "Katana", target_ac=10, rng=FixedRng([10, 5])).attack_bonus == 0  # 2024 Rogue: no longsword training


def test_katana_two_handed_uses_d10(srd, kaito):
    a = weapon_attack(srd, kaito, "Katana", target_ac=10, rng=FixedRng([15, 10]), two_handed=True)
    assert (a.damage_roll.expr.sides, a.damage) == (10, 10)


def test_critical_doubles_dice(srd, kaito):
    a = weapon_attack(srd, kaito, "Kunai", target_ac=30, rng=FixedRng([20, 2, 4]))
    assert (a.hit, a.critical, a.damage) == (True, True, 9)


def test_natural_1_always_misses(srd, kaito):
    a = weapon_attack(srd, kaito, "Kunai", target_ac=2, rng=FixedRng([1]))
    assert (a.hit, a.damage, a.damage_roll) == (False, 0, None)


def test_disadvantage_on_attack(srd, kaito):
    a = weapon_attack(srd, kaito, "Kunai", target_ac=13, rng=FixedRng([18, 6]), mode=RollMode.DISADVANTAGE)
    assert a.hit is False


def test_ranged_weapon_uses_dexterity(srd, kaito):
    strong = replace(kaito, ability_scores={**kaito.ability_scores, "str": 18})
    a = weapon_attack(srd, strong, "Yumi", target_ac=10, rng=FixedRng([10, 4]))
    assert a.parts[0] == ("Dexterity", 3)          # Rogues aren't trained with longbows: no proficiency
    assert a.attack_bonus == 3


def test_damage_never_negative(srd, kaito):
    weak = replace(kaito, ability_scores={**kaito.ability_scores, "str": 3})
    a = weapon_attack(srd, weak, "Katana", target_ac=5, rng=FixedRng([15, 1]))
    assert (a.hit, a.damage) == (True, 0)
