import itertools
from dataclasses import replace

import pytest

from isekai_dm.bot.kits import ARRANGEMENTS, build_from_choices, class_skill_options, suggested_increase
from isekai_dm.bot.levelups import (
    MILESTONE_CAP,
    PLAYED_LEVEL_3,
    apply_level_up,
    level_cap,
    milestone,
    milestone_refusal,
    suggested_choices,
)
from isekai_dm.bot.parties import create_party, invite, join
from isekai_dm.bot.pregens import PREGENS, build_pregen
from isekai_dm.bot.profiles import change_profile, load_profile
from isekai_dm.bot.store import SqliteStore
from isekai_dm.gifts.library import find
from isekai_dm.gifts.model import power_text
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


def to_five(ch):
    out = []
    while ch.level < 5:
        ch, picks = apply_level_up(SRD, ch)
        out.append(picks)
    return ch, out


def test_no_level_above_5():
    ch, _ = to_five(kit("Fighter"))
    with pytest.raises(CreationError, match="Levels above 5 arrive with a later update."):
        suggested_choices(SRD, ch)


# --- levels 4 and 5 (Plan 11, Task 7) --------------------------------------------------------------------------
@pytest.mark.parametrize(("cls", "background"), list(itertools.product(ARRANGEMENTS, BACKGROUNDS)))
def test_every_kit_reaches_level_5(cls, background):
    start = kit(cls, background)
    ch, picks = to_five(start)
    assert ch.level == 5 and sum(ch.ability_scores.values()) == sum(start.ability_scores.values()) + 2
    assert max(ch.ability_scores.values()) <= 20 and all(p.reasons for p in picks[2:3])
    level_3 = {SRD.spell(s)["name"] for s in ch.prepared_spells if SRD.spell(s)["level"] == 3}
    assert level_3 <= set(PLAYED_LEVEL_3)


@pytest.mark.parametrize("key", list(PREGENS))
def test_every_pregen_reaches_level_5(key):
    assert to_five(build_pregen(SRD, key))[0].level == 5


def test_the_suggested_ability_scores():
    def pick(**scores):
        ch, _ = to_three(kit("Fighter"))
        return suggested_choices(SRD, replace(ch, ability_scores={**ch.ability_scores, **scores})).kwargs["increase"]
    assert pick(str=17, con=15) == {"str": 1, "con": 1}
    assert pick(str=17, con=14) == {"str": 2} and pick(str=16, con=15) == {"str": 2}
    assert pick(str=20, con=14) == {"con": 2} and pick(str=19, con=14) == {"str": 1, "con": 1}


def test_suggested_picks_at_4_and_5():
    level_3 = {"Wizard": "Fireball", "Sorcerer": "Fireball", "Bard": "Mass Healing Word", "Cleric": "Spirit Guardians",
               "Druid": "Call Lightning", "Warlock": "Vampiric Touch"}
    for cls, spell in level_3.items():
        ch, picks = to_five(kit(cls))
        assert SRD.spell(spell)["index"] in ch.prepared_spells and len(picks[2].kwargs["cantrips"]) == 1
    druid, _ = to_five(kit("Druid"))
    assert druid.wild_forms[-2:] == ("black-bear", "warhorse") and len(druid.wild_forms) == 6
    warlock, _ = to_five(kit("Warlock"))
    assert "thirsting-blade" in warlock.invocations and len(warlock.invocations) == 5
    assert [len(to_five(kit(c))[0].weapon_masteries) for c in ("Barbarian", "Fighter")] == [3, 4]


# --- milestones past 3, and awakenings ---------------------------------------------------------------------------
def world(*members):
    """Members are (player, character, graduated)."""
    store = SqliteStore()
    for player, ch, graduated in members:
        store.save_character("g", player, ch)
        change_profile(store, "g", ch.name, lambda p, g=graduated: p.update(graduated=g))
        if player == "u1":
            create_party(store, "g", "u1", "Lanterns")
        else:
            invite(store, "g", "u1", player)
            join(store, "g", player, "Lanterns")
    store.save_session("g", "Lanterns", {"started": 0.0})
    return store


def again(store):
    store.save_session("g", "Lanterns", {"started": 0.0})


def hero(name, level=3, cls="Fighter", gift="Ember Veins"):
    ch = kit(cls)
    while ch.level < level:
        ch, _ = apply_level_up(SRD, ch)
    return replace(ch, name=name, gift_id=find(gift).id if gift else None)


def test_a_graduate_goes_past_3_and_a_newcomer_does_not():
    store = world(("u1", hero("Kaito"), True), ("u2", hero("Mira"), False))
    done = milestone(SRD, store, "g", "Lanterns")
    assert [(u.name, u.level) for u in done] == [("Kaito", 4)] and store.character_of("g", "u2").level == 3
    again(store)
    assert [(u.name, u.level) for u in milestone(SRD, store, "g", "Lanterns")] == [("Kaito", 5)]
    again(store)
    assert milestone_refusal(store, "g", "Lanterns") == MILESTONE_CAP
    assert (level_cap({"graduated": True}), level_cap({})) == (5, 3)


def test_awakenings_are_told_once_each():
    store = world(("u1", hero("Kaito"), True))         # reached 3 before awakenings were told
    [four] = milestone(SRD, store, "g", "Lanterns")
    g = find("Ember Veins")
    assert four.awakened == g.name and f"🌀 Your Gift awakens: {g.name}" in four.update
    assert power_text(g, 1) in four.update and power_text(g, 4) in four.update
    assert "Its price is unchanged." in four.update
    again(store)
    [five] = milestone(SRD, store, "g", "Lanterns")
    assert five.awakened == g.name and power_text(g, 5) in five.update and power_text(g, 1) not in five.update
    assert load_profile(store, "g", "Kaito")["awakened"] == [3, 5]


def test_an_awakening_at_3_is_not_repeated_at_4():
    store = world(("u1", hero("Kaito", 2), True), ("u2", hero("Mira", 2, gift=None), True))
    kaito, mira = milestone(SRD, store, "g", "Lanterns")
    assert kaito.awakened and mira.awakened is None and "🌀" not in mira.update
    again(store)
    assert milestone(SRD, store, "g", "Lanterns")[0].awakened is None


def test_the_suggested_mastery_is_named_as_the_player_knows_it():
    ch = replace(hero("Mira"), weapon_masteries=("greatsword", "longbow", "flail"))
    assert ch.weapons == ("Katana",) and suggested_choices(SRD, ch).kwargs["weapon_mastery"] == "Katana"


def test_a_paladins_level_5_spell_is_a_useful_one(paladin3):
    ch, _ = apply_level_up(SRD, paladin3)
    before = set(ch.prepared_spells)
    ch, _ = apply_level_up(SRD, ch)
    new = set(ch.prepared_spells) - before
    assert new and "gentle-repose" not in new and "aid" not in new
