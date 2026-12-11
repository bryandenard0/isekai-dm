"""Findings from the whole-branch review."""
from dataclasses import replace

import pytest

from isekai_dm.present.explain import explain_attack, explain_save
from isekai_dm.rules.abilities import apply_background_increase, normalize_ability
from isekai_dm.rules.character import build_character
from isekai_dm.rules.derived import save_bonus
from isekai_dm.rules.dice import DiceError, FixedRng, RollMode, parse
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.rules.resolve import ability_check, saving_throw, weapon_attack
from isekai_dm.srd import SrdLookupError

KAITO_SCORES = {"str": 10, "dex": 15, "con": 14, "int": 12, "wis": 13, "cha": 8}


# Ability names the AI or a player types
@pytest.mark.parametrize("name", ["dex", "DEX", " Dex ", "Dexterity", "dexterity"])
def test_normalize_ability(name):
    assert normalize_ability(name) == "dex"


def test_unknown_ability_suggests():
    with pytest.raises(SrdLookupError) as e:
        normalize_ability("dexterty")
    assert "Dexterity" in str(e.value)


def test_saves_and_checks_accept_any_ability_spelling(srd, kaito):
    assert saving_throw(kaito, "DEX", dc=12, rng=FixedRng([13])).total == 18
    assert saving_throw(kaito, "Dexterity", dc=12, rng=FixedRng([13])).ability == "dex"
    assert save_bonus(kaito, "Intelligence") == 3
    assert ability_check(srd, kaito, "Dexterity", skill="Stealth", dc=10, rng=FixedRng([5])).total == 10


def test_background_increase_accepts_uppercase(srd):
    out = apply_background_increase(KAITO_SCORES, srd.background("criminal"), {"DEX": 1, "Con": 1, "int": 1})
    assert (out["dex"], out["con"], out["int"]) == (16, 15, 13)


def test_background_increase_unknown_ability_is_creation_error(srd):
    with pytest.raises(CreationError):
        apply_background_increase(KAITO_SCORES, srd.background("criminal"), {"LUCK": 2, "dex": 1})


# Re-skin suggestions
def test_misspelled_katana_suggests_katana(srd):
    with pytest.raises(SrdLookupError) as e:
        resolve_weapon(srd, "Katanna")
    assert "katana" in str(e.value).lower()


# Equipment checked at creation
@pytest.mark.parametrize("kwargs", [
    {"weapons": ("Lightsaber",)},
    {"armor": "Longsword"},
    {"armor": "shield"},
])
def test_build_rejects_bad_equipment(srd, kwargs):
    with pytest.raises(CreationError):
        build_character(srd, name="X", class_name="Rogue", species_name="Human", background_name="Criminal",
                        scores=KAITO_SCORES, background_increase={"dex": 1, "con": 1, "int": 1},
                        class_skills=["Acrobatics", "Deception", "Insight", "Perception"], **kwargs)


# Flat-damage weapon (Blowgun deals 1 piercing)
def test_blowgun_flat_damage(srd, kaito):
    a = weapon_attack(srd, kaito, "Blowgun", target_ac=5, rng=FixedRng([15]))
    assert (a.hit, a.damage) == (True, 4)          # 1 + Dex 3


def test_blowgun_critical_has_no_dice_to_double(srd, kaito):
    assert weapon_attack(srd, kaito, "Blowgun", target_ac=5, rng=FixedRng([20])).damage == 4


# Finesse beats ranged: a thrown Dart may use Strength
def test_dart_uses_higher_of_str_and_dex(srd, kaito):
    strong = replace(kaito, ability_scores={**kaito.ability_scores, "str": 18})
    assert weapon_attack(srd, strong, "Dart", target_ac=1, rng=FixedRng([10, 1])).parts[0] == ("Strength", 4)


# Dice the AI may send
@pytest.mark.parametrize("bad", [None, 20, "1d20+" + "9" * 5000])
def test_parse_never_raises_other_errors(bad):
    with pytest.raises(DiceError):
        parse(bad)


# Teaching tips show both dice with advantage or disadvantage
def test_explain_save_shows_both_dice_with_advantage(kaito):
    r = saving_throw(kaito, "dex", dc=12, rng=FixedRng([3, 13]), mode=RollMode.ADVANTAGE)
    assert explain_save(kaito, r, "Rogue").endswith(
        "→ 13 + 5 = 18 vs DC 12. Success! (Advantage: rolled 3 and 13, kept the higher.)")


def test_explain_attack_shows_both_dice_with_disadvantage(srd, kaito):
    a = weapon_attack(srd, kaito, "Kunai", target_ac=13, rng=FixedRng([18, 6]), mode=RollMode.DISADVANTAGE)
    assert explain_attack(a) == (
        "→ Kunai (Dagger rules): 6 + 5 = 11 vs AC 13. Miss. (Disadvantage: rolled 18 and 6, kept the lower.)")
