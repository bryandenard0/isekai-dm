"""Levels 4 and 5 in the rules (Plan 11, Task 2)."""
from dataclasses import replace

import pytest
from helpers import AKIRA_4, HANA_6, HANA_FORMS, REN_6

from isekai_dm.combat.combatant import from_character
from isekai_dm.combat.monk import martial_arts_die
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.features import mastery_count, max_uses, wild_shape_forms
from isekai_dm.rules.levelup import level_up
from isekai_dm.rules.spellcasting import always_prepared, max_slots
from isekai_dm.srd import load_srd

SRD = load_srd()
CON = {"con": 2}
SIX_FORMS = [*HANA_FORMS, "Black Bear", "Warhorse"]


def test_the_two_old_bugs(srd, lin3, barbarian3, fighter3, rogue3):
    assert martial_arts_die(srd, from_character(srd, lin3)) == "1d6"
    assert martial_arts_die(srd, from_character(srd, replace(lin3, level=5))) == "1d8"
    assert [mastery_count(srd, c) for c in (barbarian3, fighter3)] == [2, 3]
    assert [mastery_count(srd, replace(c, level=4)) for c in (barbarian3, fighter3, rogue3)] == [3, 4, 2]


def test_a_new_mastery_at_level_4(srd, barbarian3, fighter3, rogue3):
    new = level_up(srd, barbarian3, increase=CON, weapon_mastery="Battleaxe")
    assert new.weapon_masteries == (*barbarian3.weapon_masteries, "battleaxe") and new.level == 4
    assert len(level_up(srd, fighter3, increase=CON, weapon_mastery="Halberd").weapon_masteries) == 4
    with pytest.raises(CreationError, match="one more weapon mastery"):
        level_up(srd, fighter3, increase=CON)
    with pytest.raises(CreationError, match="picked twice"):
        level_up(srd, barbarian3, increase=CON, weapon_mastery="Handaxe")
    with pytest.raises(CreationError, match="doesn't"):
        level_up(srd, rogue3, increase=CON, weapon_mastery="Dagger")


def test_resources_at_5(srd, fighter3, ranger3, ren3, lin3):
    def uses(ch, key):
        return max_uses(srd, replace(ch, level=5))[key]
    assert (uses(fighter3, "second-wind"), uses(ranger3, "favored-enemy"), uses(ren3, "sorcery-points"),
            uses(lin3, "focus")) == (3, 3, 5, 5)


def test_slots_at_5(srd, wizard3, akira3, paladin3):
    assert max_slots(srd, replace(wizard3, level=5)) == {1: 4, 2: 3, 3: 2}
    assert max_slots(srd, replace(akira3, level=5)) == {3: 2}
    assert max_slots(srd, replace(paladin3, level=5)) == {1: 4, 2: 2}


def test_a_new_cantrip_at_4(srd, ren3, fighter3):
    prepared = [*REN_6, "Misty Step"]
    new = level_up(srd, ren3, increase=CON, cantrips=["Ray of Frost"], prepared=prepared)
    assert new.cantrips == (*ren3.cantrips, "ray-of-frost")
    with pytest.raises(CreationError, match="learns a new cantrip"):
        level_up(srd, ren3, increase=CON, prepared=prepared)
    with pytest.raises(CreationError, match="already knows Fire Bolt"):
        level_up(srd, ren3, increase=CON, cantrips=["Fire Bolt"], prepared=prepared)
    with pytest.raises(CreationError, match="isn't a Sorcerer spell"):
        level_up(srd, ren3, increase=CON, cantrips=["Sacred Flame"], prepared=prepared)
    with pytest.raises(CreationError, match="isn't a Sorcerer spell|not a cantrip"):
        level_up(srd, ren3, increase=CON, cantrips=["Shield"], prepared=prepared)
    with pytest.raises(CreationError, match="doesn't prepare spells"):
        level_up(srd, fighter3, increase=CON, weapon_mastery="Halberd", cantrips=["Light"])


def test_wild_shape_forms_at_4(srd, hana3):
    kw = {"increase": CON, "cantrips": ["Poison Spray"], "prepared": [*HANA_6, "Goodberry"]}
    assert level_up(srd, hana3, wild_forms=SIX_FORMS, **kw).wild_forms[-2:] == ("black-bear", "warhorse")
    for bad in ("Brown Bear", "Giant Wasp"):
        with pytest.raises(CreationError, match="Challenge Rating 1/2"):
            level_up(srd, hana3, wild_forms=[*SIX_FORMS[:5], bad], **kw)
    with pytest.raises(CreationError, match="6 Wild Shape forms"):
        level_up(srd, hana3, wild_forms=HANA_FORMS, **kw)
    assert "black-bear" not in wild_shape_forms(srd, 3) and "black-bear" in wild_shape_forms(srd, 4)


def _akira4(srd, akira3):
    return level_up(srd, akira3, increase=CON, cantrips=["Mage Hand"], prepared=[*AKIRA_4, "Hold Person"])


def test_warlock_invocations_at_5(srd, akira3):
    four = _akira4(srd, akira3)
    prepared = [*AKIRA_4, "Hold Person", "Vampiric Touch"]
    five = level_up(srd, four, invocations=["Thirsting Blade", "Devil's Sight"], prepared=prepared)
    assert len(five.invocations) == 5 and "thirsting-blade" in five.invocations
    with pytest.raises(CreationError, match="learns 2 Eldritch Invocations"):
        level_up(srd, four, prepared=prepared)
    bladeless = replace(four, invocations=("eldritch-mind",), pact_weapon=None)
    with pytest.raises(CreationError, match="Thirsting Blade needs Pact of the Blade"):
        level_up(srd, bladeless, invocations=["Thirsting Blade", "Devil's Sight"], prepared=prepared)
    with pytest.raises(CreationError, match="Thirsting Blade needs Pact of the Blade"):
        level_up(srd, four, invocations=["Thirsting Blade", "Devil's Sight"], prepared=prepared,
                 replace_invocation=("Pact of the Blade", "Eldritch Mind"))


def test_always_prepared_at_5(srd, cleric3, paladin3, ren3, akira3, hana3):
    def new(ch):
        return set(always_prepared(srd, replace(ch, level=5))) - set(always_prepared(srd, replace(ch, level=4)))
    assert new(cleric3) == {"mass-healing-word", "revivify"}
    assert new(paladin3) == {"aid", "zone-of-truth", "find-steed"}
    assert new(ren3) == {"fear", "fly"}
    assert new(akira3) == {"fireball", "stinking-cloud"}
    lands = {"arid": "fireball", "polar": "sleet-storm", "temperate": "lightning-bolt", "tropical": "stinking-cloud"}
    for land, spell in lands.items():
        assert new(replace(hana3, land=land)) == {spell}


def test_an_evoker_adds_an_evocation_spell_at_5(srd, wizard3):
    prepared = [srd.spell(s)["name"] for s in wizard3.prepared_spells]
    four = level_up(srd, wizard3, increase=CON, cantrips=["Ray of Frost"], spellbook_add=["Web", "Invisibility"],
                    prepared=[*prepared, "Misty Step"])
    kw = {"spellbook_add": ["Fireball", "Fly"], "prepared": [*prepared, "Misty Step", "Fireball", "Lightning Bolt"]}
    five = level_up(srd, four, savant=["Lightning Bolt"], **kw)
    assert {"fireball", "fly", "lightning-bolt"} <= set(five.spellbook)
    with pytest.raises(CreationError, match="Evocation Savant adds 1 Evocation spell"):
        level_up(srd, four, **kw)


def test_level_6_waits(srd, fighter3):
    with pytest.raises(CreationError, match="Levels above 5 arrive with a later update"):
        level_up(srd, replace(fighter3, level=5))
