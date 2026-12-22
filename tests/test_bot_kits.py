import itertools

import pytest

from isekai_dm.bot.kits import ARRANGEMENTS, KITS, build_from_choices, class_skill_options, suggested_increase
from isekai_dm.bot.pregens import PREGENS
from isekai_dm.rules.abilities import STANDARD_ARRAY
from isekai_dm.rules.derived import armor_class
from isekai_dm.rules.features import max_uses
from isekai_dm.srd import load_srd

SRD = load_srd()
CLASSES = [c["name"] for c in SRD._classes.records]
SPECIES = [r["name"] for r in SRD._species.records]
BACKGROUNDS = [r["name"] for r in SRD._backgrounds.records]


def test_arrangements_are_the_standard_array():
    assert len(ARRANGEMENTS) == 14 and set(ARRANGEMENTS) == set(KITS)
    for scores in ARRANGEMENTS.values():
        assert sorted(scores.values(), reverse=True) == list(STANDARD_ARRAY)
    assert ARRANGEMENTS["Rogue"] == {"str": 10, "dex": 15, "con": 14, "int": 12, "wis": 13, "cha": 8}


def test_suggested_increase():
    assert suggested_increase(SRD, "Criminal", ARRANGEMENTS["Rogue"]) == {"dex": 2, "con": 1}
    assert suggested_increase(SRD, "Sage", ARRANGEMENTS["Wizard"]) == {"int": 2, "con": 1}
    tie = {"str": 8, "dex": 14, "con": 14, "int": 10, "wis": 12, "cha": 15}
    assert suggested_increase(SRD, "Soldier", tie) == {"dex": 2, "con": 1}      # ties go in SRD ability order


def _skills(cls, background):
    count, options, known = class_skill_options(SRD, cls, background)
    return [s for s in options if s not in known][:count]


@pytest.mark.parametrize(("cls", "species", "background"), list(itertools.product(ARRANGEMENTS, SPECIES, BACKGROUNDS)))
def test_every_kit_builds(cls, species, background):
    scores = ARRANGEMENTS[cls]
    ch = build_from_choices(SRD, "Tester", cls=cls, background=background, species=species, scores=scores,
                            increase=suggested_increase(SRD, background, scores), skills=_skills(cls, background))
    assert ch.level == 1 and ch.name == "Tester"


@pytest.mark.parametrize("key", ["kaito", "mira", "rin", "sora", "mei", "goro"])
def test_pregen_classes_keep_the_pregens_gear_and_spells(key):
    pregen = PREGENS[key]
    kit = KITS[pregen["class_name"]]
    assert kit.armor == pregen.get("armor") and kit.shield == pregen.get("shield", False)
    assert kit.weapons == pregen.get("weapons", ())


def test_the_new_classes_kits_and_scores():
    for cls, first, weapons, armor in (("Pugilist", ("str", "con"), ("Club", "Handaxe"), None),
                                       ("Iaijutsu Practitioner", ("dex", "cha"), ("Iai Blade",), "leather-armor")):
        scores = ARRANGEMENTS[cls]
        assert (scores[first[0]], scores[first[1]]) == (15, 14)
        assert KITS[cls].weapons == weapons and KITS[cls].armor == armor and not KITS[cls].shield


# The twelve SRD classes as they were before the homebrew ones came: (HP, AC) at level 1 and at 5, and the uses of
# everything they count at 5. Acolyte Humans with the suggested kit and picks.
SRD_CLASSES = {
    "Barbarian": ((14, 13), (50, 13), 3),
    "Bard": ((9, 13), (38, 13), 4),
    "Cleric": ((10, 15), (38, 15), 2),
    "Druid": ((10, 14), (38, 14), 3),
    "Fighter": ((12, 19), (44, 19), 4),
    "Monk": ((9, 15), (38, 16), 6),
    "Paladin": ((11, 18), (44, 19), 29),
    "Ranger": ((11, 13), (44, 14), 3),
    "Rogue": ((10, 13), (38, 14), 0),
    "Sorcerer": ((8, 11), (37, 15), 8),
    "Warlock": ((10, 12), (38, 12), 1),
    "Wizard": ((7, 12), (32, 12), 1),
}


@pytest.mark.parametrize("cls", list(SRD_CLASSES))
def test_the_srd_classes_are_unchanged(cls):
    from test_bot_levelups import kit, to_five
    at_1 = kit(cls)
    at_5, _ = to_five(at_1)
    assert ((at_1.max_hp, armor_class(SRD, at_1)), (at_5.max_hp, armor_class(SRD, at_5)),
            sum(max_uses(SRD, at_5).values())) == SRD_CLASSES[cls]
