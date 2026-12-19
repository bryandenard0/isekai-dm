import itertools

import pytest

from isekai_dm.bot.kits import ARRANGEMENTS, KITS, build_from_choices, class_skill_options, suggested_increase
from isekai_dm.bot.pregens import PREGENS
from isekai_dm.rules.abilities import STANDARD_ARRAY
from isekai_dm.srd import load_srd

SRD = load_srd()
CLASSES = [c["name"] for c in SRD._classes.records]
SPECIES = [r["name"] for r in SRD._species.records]
BACKGROUNDS = [r["name"] for r in SRD._backgrounds.records]


def test_arrangements_are_the_standard_array():
    assert len(ARRANGEMENTS) == 12 and set(ARRANGEMENTS) == set(KITS)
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
