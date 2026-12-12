"""Fixes from the final review of the spellcasting branch."""
from dataclasses import replace

import pytest

from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.present.spell_explain import explain_spell
from isekai_dm.rules.character import build_character
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.spellcasting import SpellError, choose_spells
from isekai_dm.srd.spell_profiles import spell_profile

NAMES = {"Rin": "Rin", "Sora": "Sora", "Yami": "Yami", "Bard": "Bard",
         "goblin-1": "Goblin 1", "goblin-2": "Goblin 2", "goblin-3": "Goblin 3"}


def _enc(srd, ch, after, goblins=2):
    caster = from_character(srd, ch)
    gobs = [from_monster(srd, "Goblin Warrior", combatant_id=f"goblin-{i + 1}") for i in range(goblins)]
    return Encounter([caster, *gobs], FixedRng([20] + [1] * goblins + list(after))), caster, gobs


@pytest.fixture
def warlock5(srd):
    ch = build_character(
        srd, name="Yami", class_name="Warlock", species_name="Human", background_name="Sage",
        scores={"str": 8, "dex": 14, "con": 13, "int": 12, "wis": 10, "cha": 15},
        background_increase={"con": 2, "int": 1}, class_skills=["Deception", "Intimidation"],
    )
    ch = choose_spells(srd, ch, cantrips=["Eldritch Blast", "Minor Illusion"], prepared=["Hex", "Hellish Rebuke"])
    return replace(ch, level=5)


@pytest.fixture
def cleric(srd, sora):
    return choose_spells(srd, sora, cantrips=["Sacred Flame", "Guidance", "Spare the Dying"],
                         prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word"])


@pytest.fixture
def bard(srd):
    ch = build_character(
        srd, name="Bard", class_name="Bard", species_name="Human", background_name="Sage",
        scores={"str": 8, "dex": 14, "con": 13, "int": 10, "wis": 12, "cha": 15},
        background_increase={"con": 2, "int": 1}, class_skills=["Insight", "Persuasion", "Performance"],
    )
    return choose_spells(srd, ch, cantrips=["Vicious Mockery", "Light"],
                         prepared=["Hideous Laughter", "Color Spray", "Healing Word", "Command"])


# 1. Eldritch Blast beams can split between targets; no more targets than projectiles
def test_eldritch_blast_beams_split(srd, warlock5):
    enc, _, _gobs = _enc(srd, warlock5, [15, 3, 15, 4])
    r = enc.cast(srd, "Eldritch Blast", targets=["goblin-1", "goblin-2"])
    assert [o.target_id for o in r.outcomes] == ["goblin-1", "goblin-2"]


def test_more_targets_than_projectiles_refused(srd, warlock5):
    enc, _, _ = _enc(srd, warlock5, [], goblins=3)
    with pytest.raises(SpellError, match="2"):
        enc.cast(srd, "Eldritch Blast", targets=["goblin-1", "goblin-2", "goblin-3"])
    assert enc.turns["Yami"].action


# 2. Ally buffs that mention "Advantage on ... saving throws" are not save spells
@pytest.mark.parametrize("spell", ["Haste", "Beacon of Hope", "Gaseous Form"])
def test_buffs_are_not_save_spells(srd, spell):
    assert spell_profile(srd, spell).kind == "utility"


# 3. Effects the engine doesn't apply reach the DM, and the text never claims "No effect" falsely
def test_unautomated_save_spell_shows_its_text(srd, bard):
    enc, _, _ = _enc(srd, bard, [3])                     # Wisdom save 3-1 = 2 fails
    r = enc.cast(srd, "Hideous Laughter", targets=["goblin-1"])
    text = explain_spell(r, NAMES)
    assert "No effect" not in text and "📜" in text and "Prone" in text


def test_rules_text_always_in_notes(srd, cleric):
    enc, _, _ = _enc(srd, cleric, [15, 2, 2, 2, 2])
    r = enc.cast(srd, "Guiding Bolt", targets=["goblin-1"])
    assert any("Advantage" in n for n in r.notes)


# 4. One-creature spells take one target; duplicates are refused
def test_single_target_save_spell_refuses_lists(srd, cleric):
    enc, _, _gobs = _enc(srd, cleric, [], goblins=3)
    with pytest.raises(SpellError, match="one"):
        enc.cast(srd, "Sacred Flame", targets=["goblin-1", "goblin-2"])
    with pytest.raises(SpellError, match="one"):
        enc.cast(srd, "Cure Wounds", targets=["goblin-1", "goblin-2"])
    assert enc.turns["Sora"].action


def test_duplicate_targets_refused(srd, rin):
    wizard = choose_spells(srd, rin, cantrips=["Fire Bolt", "Light", "Mage Hand"],
                           prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep"],
                           spellbook=["Magic Missile", "Burning Hands", "Shield", "Sleep", "Detect Magic", "Mage Armor"])
    enc, _, _ = _enc(srd, wizard, [])
    with pytest.raises(SpellError, match="twice"):
        enc.cast(srd, "Burning Hands", targets=["goblin-1", "goblin-1"])


def test_target_limits_parsed(srd):
    assert spell_profile(srd, "Burning Hands").max_targets is None       # an area
    assert spell_profile(srd, "Mass Healing Word").max_targets == 6
    assert spell_profile(srd, "Hold Person").max_targets == 1
    assert spell_profile(srd, "Hold Person").per_slot_targets == 1
    assert spell_profile(srd, "Command").per_slot_targets == 1
    assert spell_profile(srd, "Web").max_targets is None             # "a creature enters the webs": an area
    assert spell_profile(srd, "Sacred Flame").max_targets == 1


def test_upcast_hold_person_takes_more_targets(srd, sora):
    cleric3 = choose_spells(srd, replace(sora, level=5), cantrips=["Sacred Flame", "Guidance", "Light", "Thaumaturgy"],
                            prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word", "Hold Person",
                                      "Spiritual Weapon", "Command", "Shield of Faith", "Revivify"])
    enc, _, gobs = _enc(srd, cleric3, [3, 3])
    enc.cast(srd, "Hold Person", targets=["goblin-1", "goblin-2"], slot_level=3)
    assert all("paralyzed" in g.conditions for g in gobs)


# 5. Conditions that last "until the end of your next turn" end then
def test_color_spray_blindness_ends_after_casters_next_turn(srd, bard):
    enc, _, gobs = _enc(srd, bard, [3, 3, 3, 3, 3, 3], goblins=1)   # 6d10=18 HP of creatures; saves fail
    enc.cast(srd, "Color Spray", targets=["goblin-1"])
    assert "blinded" in gobs[0].conditions
    enc.end_turn()                     # Bard's casting turn ends: still blinded
    enc.start_turn()
    assert "blinded" in gobs[0].conditions
    enc.end_turn()
    enc.start_turn()                   # Bard's next turn
    enc.end_turn()                     # ...ends: blindness ends
    assert "blinded" not in gobs[0].conditions


# Focus 5: healing a creature at full HP says so
def test_heal_at_full_hp_has_note(srd, cleric):
    enc, _, _ = _enc(srd, cleric, [3, 4])
    r = enc.cast(srd, "Cure Wounds", targets=["goblin-1"])
    assert r.outcomes[0].healed == 0 and any("full" in n for n in r.outcomes[0].notes)
    assert "full HP" in explain_spell(r, NAMES)
