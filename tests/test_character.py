import json

import pytest

from isekai_dm.rules.character import Character, build_character
from isekai_dm.rules.derived import armor_class, initiative_bonus, passive_perception, save_bonus, skill_bonus
from isekai_dm.rules.errors import CreationError

ROGUE_BASE = {"name": "X", "class_name": "Rogue", "species_name": "Human", "background_name": "Criminal",
                  "scores": {"str": 10, "dex": 15, "con": 14, "int": 12, "wis": 13, "cha": 8},
                  "background_increase": {"dex": 1, "con": 1, "int": 1}}


def test_kaito_numbers(srd, kaito):
    assert kaito.ability_scores == {"str": 10, "dex": 16, "con": 15, "int": 13, "wis": 13, "cha": 8}
    assert (kaito.max_hp, kaito.current_hp, kaito.speed) == (10, 10, 30)
    assert armor_class(srd, kaito) == 14
    assert (save_bonus(kaito, "dex"), save_bonus(kaito, "int"), save_bonus(kaito, "str")) == (5, 3, 0)
    assert skill_bonus(srd, kaito, "stealth") == 5          # from Criminal
    assert skill_bonus(srd, kaito, "Perception") == 3
    assert skill_bonus(srd, kaito, "Athletics") == 0        # not proficient
    assert passive_perception(srd, kaito) == 13
    assert initiative_bonus(srd, kaito) == 5       # Alert, from the Criminal background


def test_fighter_heavy_armor_and_shield(srd):
    f = build_character(srd, name="Mira", class_name="Fighter", species_name="Dwarf", background_name="Soldier",
                        scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
                        background_increase={"str": 2, "con": 1}, class_skills=["Perception", "Survival"],
                        armor="chain-mail", shield=True)
    assert armor_class(srd, f) == 18
    assert f.max_hp == 12                                    # d10 max + Con +2


def test_medium_armor_caps_dex(srd, kaito):
    from dataclasses import replace
    assert armor_class(srd, replace(kaito, armor="scale-mail")) == 16   # 14 + Dex capped at +2


def test_unarmored(srd, kaito):
    from dataclasses import replace
    assert armor_class(srd, replace(kaito, armor=None)) == 13


def test_class_skill_already_from_background(srd):
    with pytest.raises(CreationError):   # Stealth already comes from Criminal
        build_character(srd, **ROGUE_BASE, class_skills=["Stealth", "Acrobatics", "Insight", "Perception"])


def test_class_skill_count(srd):
    with pytest.raises(CreationError):   # Rogue chooses 4
        build_character(srd, **ROGUE_BASE, class_skills=["Acrobatics"])


def test_class_skill_not_an_option(srd):
    with pytest.raises(CreationError):   # Arcana is not a Rogue option
        build_character(srd, **ROGUE_BASE, class_skills=["Arcana", "Acrobatics", "Insight", "Perception"])


def test_round_trip(kaito):
    data = json.loads(json.dumps(kaito.to_dict()))
    assert Character.from_dict(data) == kaito


@pytest.mark.parametrize("class_index", ["barbarian", "bard", "cleric", "druid", "fighter", "monk",
                                         "paladin", "ranger", "rogue", "sorcerer", "warlock", "wizard"])
def test_every_class_builds(srd, class_index):
    from isekai_dm.rules.character import _class_skill_choice
    count, options = _class_skill_choice(srd.cls(class_index))
    sage_skills = {"arcana", "history"}
    picks = [o for o in options if o not in sage_skills][:count]
    ch = build_character(srd, name="T", class_name=class_index, species_name="Elf", background_name="Sage",
                         scores={"str": 15, "dex": 14, "con": 13, "int": 12, "wis": 10, "cha": 8},
                         background_increase={"con": 1, "int": 1, "wis": 1}, class_skills=picks)
    assert ch.max_hp == srd.cls(class_index)["hit_die"] + 2   # Con 13 + 1 = 14, modifier +2
