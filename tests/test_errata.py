"""The vendored data still carries some 2014 values; these pin the 2024 (SRD 5.2.1) Core Traits."""
import pytest

from isekai_dm.rules.character import _class_skill_choice
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.resolve import weapon_attack

# From each class's "Core <Class> Traits" table in SRD 5.2.1.
CORE_SKILLS = {
    "barbarian": (2, "animal-handling athletics intimidation nature perception survival"),
    "cleric": (2, "history insight medicine persuasion religion"),
    "druid": (2, "animal-handling arcana insight medicine nature perception religion survival"),
    "fighter": (2, "acrobatics animal-handling athletics history insight intimidation persuasion perception survival"),
    "monk": (2, "acrobatics athletics history insight religion stealth"),
    "paladin": (2, "athletics insight intimidation medicine persuasion religion"),
    "ranger": (3, "animal-handling athletics insight investigation nature perception stealth survival"),
    "rogue": (4, ("acrobatics athletics deception insight intimidation investigation perception persuasion "
                 "sleight-of-hand stealth")),
    "sorcerer": (2, "arcana deception insight intimidation persuasion religion"),
    "warlock": (2, "arcana deception history intimidation investigation nature religion"),
    "wizard": (2, "arcana history insight investigation medicine nature religion"),
}


@pytest.mark.parametrize("class_index", sorted(CORE_SKILLS))
def test_class_skill_lists_match_2024(srd, class_index):
    count, options = _class_skill_choice(srd.cls(class_index))
    expected_count, expected = CORE_SKILLS[class_index]
    assert (count, set(options)) == (expected_count, set(expected.split()))


def test_bard_chooses_any_three_skills(srd):
    count, options = _class_skill_choice(srd.cls("bard"))
    assert count == 3 and len(options) == 18


def test_rogue_is_not_trained_with_longswords(srd, kaito):
    # 2024 Rogue: Simple weapons and Martial weapons that have the Finesse or Light property.
    assert weapon_attack(srd, kaito, "Katana", target_ac=10, rng=FixedRng([10, 5])).attack_bonus == 0


@pytest.mark.parametrize("weapon", ["rapier", "scimitar", "shortsword", "whip", "hand-crossbow", "dagger"])
def test_rogue_finesse_or_light_weapons(srd, kaito, weapon):
    assert ("Proficiency", 2) in weapon_attack(srd, kaito, weapon, target_ac=1, rng=FixedRng([10, 1])).parts


def test_monk_martial_light_weapons_only(srd):
    from isekai_dm.rules.character import build_character
    monk = build_character(srd, name="M", class_name="Monk", species_name="Human", background_name="Acolyte",
                           scores={"str": 10, "dex": 15, "con": 13, "int": 8, "wis": 14, "cha": 12},
                           background_increase={"int": 1, "wis": 1, "cha": 1}, class_skills=["Acrobatics", "Stealth"])
    assert ("Proficiency", 2) in weapon_attack(srd, monk, "Shortsword", target_ac=1, rng=FixedRng([10, 1])).parts
    assert ("Proficiency", 2) not in weapon_attack(srd, monk, "Rapier", target_ac=1, rng=FixedRng([10, 1])).parts


def test_hide_armor_is_medium(srd):
    assert "medium-armor" in {c["index"] for c in srd.equipment("hide-armor")["equipment_categories"]}


def test_prices_match_the_srd_tables(srd):
    """Fifteen prices the vendored data gets wrong, from the Weapons, Adventuring Gear and Tools tables."""
    prices = {"longbow": (50, "gp"), "hand-crossbow": (75, "gp"), "javelin": (5, "sp"), "spear": (1, "gp"),
              "dart": (5, "cp"), "alchemists-fire": (50, "gp"), "basket": (4, "sp"), "bedroll": (1, "gp"),
              "blanket": (5, "sp"), "caltrops": (1, "gp"), "chest": (5, "gp"), "clothes-travelers": (2, "gp"),
              "component-pouch": (25, "gp"), "parchment": (1, "sp"), "poisoners-kit": (50, "gp")}
    for index, (n, unit) in prices.items():
        cost = srd.equipment(index)["cost"]
        assert (cost["quantity"], cost["unit"]) == (n, unit), index
    assert srd.equipment("longsword")["cost"]["quantity"] == 15           # the rest were right
