import itertools

import pytest

from isekai_dm.bot.kits import ARRANGEMENTS, build_from_choices, class_skill_options, suggested_increase
from isekai_dm.bot.levelups import apply_level_up, suggested_choices
from isekai_dm.bot.pregens import PREGENS, build_pregen
from isekai_dm.rules.errors import CreationError
from isekai_dm.srd import load_srd

SRD = load_srd()
BACKGROUNDS = ("Acolyte", "Criminal", "Sage", "Soldier")


def _skills(cls, background):
    count, options, known = class_skill_options(SRD, cls, background)
    return [s for s in options if s not in known][:count]


def kit(cls, background="Acolyte", species="Human"):
    scores = ARRANGEMENTS[cls]
    return build_from_choices(SRD, "Tester", cls=cls, background=background, species=species, scores=scores,
                              increase=suggested_increase(SRD, background, scores), skills=_skills(cls, background))


def to_three(ch):
    out = []
    for _ in range(2):
        ch, picks = apply_level_up(SRD, ch)
        out.append(picks)
    return ch, out


@pytest.mark.parametrize(("cls", "background"), list(itertools.product(ARRANGEMENTS, BACKGROUNDS)))
def test_every_kit_reaches_level_3(cls, background):
    ch, picks = to_three(kit(cls, background))
    assert ch.level == 3
    sub = next(s for s in SRD.subclasses() if s["class"]["index"] == ch.class_index)
    assert ch.subclass == sub["index"] and picks[1].kwargs["subclass"] == sub["name"]


@pytest.mark.parametrize("key", list(PREGENS))
def test_every_pregen_reaches_level_3(key):
    ch, _ = to_three(build_pregen(SRD, key))
    assert ch.level == 3


def test_rogue_and_bard_picks():
    bard, picks = to_three(kit("Bard"))
    assert len(picks[0].kwargs["expertise"]) == 2
    lore = picks[1].kwargs["bonus_skills"]
    assert len(lore) == 3 and all(SRD.skill(s)["index"] in bard.skill_proficiencies for s in lore)


def test_wizard_spellbook_and_savant():
    before = kit("Wizard")
    wiz, picks = to_three(before)
    assert len(picks[0].kwargs["spellbook_add"]) == 2 and len(picks[1].kwargs["savant"]) == 2
    assert len(wiz.spellbook) == len(before.spellbook) + 6
    assert set(before.prepared_spells) <= set(wiz.prepared_spells)


@pytest.mark.parametrize("cls", ["Cleric", "Druid", "Sorcerer", "Warlock", "Paladin", "Ranger", "Bard"])
def test_prepared_spells_keep_the_old_ones(cls):
    before = kit(cls)
    after, _ = to_three(before)
    assert set(before.prepared_spells) <= set(after.prepared_spells)


@pytest.mark.parametrize("cls", list(ARRANGEMENTS))
def test_every_pick_has_a_reason(cls):
    ch = kit(cls)
    for _ in range(2):
        picks = suggested_choices(SRD, ch)
        keys = set(picks.kwargs) - {"subclass", "prepared"}
        assert len(picks.reasons) >= len(keys)
        assert all(r.endswith(".") for r in picks.reasons)
        ch, _ = apply_level_up(SRD, ch)


def test_no_level_above_3():
    ch, _ = to_three(kit("Fighter"))
    with pytest.raises(CreationError, match="Levels above 3 arrive with a later update."):
        suggested_choices(SRD, ch)
