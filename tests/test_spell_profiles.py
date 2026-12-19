from collections import Counter

import pytest

from isekai_dm.srd import SrdLookupError
from isekai_dm.srd.spell_profiles import OVERRIDES, damage_dice, projectile_count, spell_profile


def test_fire_bolt(srd):
    p = spell_profile(srd, "fire bolt")
    assert (p.kind, p.attack, p.dice, p.damage_type, p.cantrip_die, p.casting) == (
        "attack", "ranged", "1d10", "fire", "1d10", "action")
    assert damage_dice(p, slot_level=0, character_level=5) == "2d10"
    assert damage_dice(p, slot_level=0, character_level=17) == "4d10"


def test_sacred_flame_save(srd):
    p = spell_profile(srd, "Sacred Flame")
    assert (p.kind, p.save_ability, p.dice, p.damage_type, p.half_on_success) == ("save", "dex", "1d8", "radiant", False)


def test_burning_hands_upcast(srd):
    p = spell_profile(srd, "burning-hands")
    assert (p.save_ability, p.half_on_success, p.per_slot) == ("dex", True, "1d6")
    assert damage_dice(p, slot_level=1, character_level=5) == "3d6"
    assert damage_dice(p, slot_level=3, character_level=5) == "5d6"


def test_shatter_upcast_from_description_text(srd):
    assert spell_profile(srd, "Shatter").per_slot == "1d8"


def test_cure_wounds(srd):
    p = spell_profile(srd, "Cure Wounds")
    assert (p.kind, p.dice, p.add_mod, p.per_slot) == ("heal", "2d8", True, "2d8")
    assert damage_dice(p, slot_level=2, character_level=3) == "4d8"


def test_healing_word_is_bonus_action(srd):
    assert spell_profile(srd, "healing word").casting == "bonus_action"


def test_casting_times(srd):
    assert spell_profile(srd, "Shield").casting == "reaction"
    assert spell_profile(srd, "Detect Magic").ritual is True
    assert spell_profile(srd, "Find Familiar").casting == "long"


def test_hold_person(srd):
    p = spell_profile(srd, "Hold Person")
    assert (p.kind, p.save_ability, p.conditions_on_fail, p.concentration, p.repeat_save) == (
        "save", "wis", ("paralyzed",), True, True)


def test_sleep_incapacitates_without_turn_repeats(srd):
    p = spell_profile(srd, "Sleep")
    assert (p.kind, p.conditions_on_fail, p.repeat_save) == ("save", ("incapacitated",), False)


def test_bless_is_utility_with_concentration(srd):
    p = spell_profile(srd, "Bless")
    assert (p.kind, p.concentration) == ("utility", True) and "1d4" in p.rules_text


def test_magic_missile_override(srd):
    p = spell_profile(srd, "Magic Missile")
    assert (p.kind, p.dice, p.damage_type, p.projectiles) == ("auto_damage", "1d4+1", "force", 3)
    assert projectile_count(p, slot_level=2, character_level=3) == 4
    assert damage_dice(p, slot_level=2, character_level=3) == "1d4+1"


def test_scorching_ray_three_rays(srd):
    p = spell_profile(srd, "Scorching Ray")
    assert (p.kind, p.dice, p.per_slot) == ("attack", "2d6", None)
    assert projectile_count(p, slot_level=3, character_level=5) == 4


def test_eldritch_blast_beams(srd):
    p = spell_profile(srd, "Eldritch Blast")
    assert (projectile_count(p, slot_level=0, character_level=1),
            projectile_count(p, slot_level=0, character_level=5)) == (1, 2)
    assert damage_dice(p, slot_level=0, character_level=5) == "1d10"


def test_overrides_documented():
    assert {"magic-missile", "eldritch-blast", "scorching-ray"} <= set(OVERRIDES)


def test_unknown_spell_suggests(srd):
    with pytest.raises(SrdLookupError) as e:
        spell_profile(srd, "firebolt")
    assert "fire-bolt" in str(e.value)


def test_every_low_level_spell_has_a_profile(srd, capsys):
    counts = Counter(spell_profile(srd, s["index"]).kind for s in srd.spells() if s["level"] <= 3)
    with capsys.disabled():
        print(f"\nSpell coverage, levels 0-3: {dict(counts)}")
    assert sum(counts.values()) == 183


def test_numeric_spells_are_not_utility(srd):
    bad = []
    for s in srd.spells():
        if s["level"] <= 3 and (s.get("damage") or s.get("attack_type")):
            p = spell_profile(srd, s["index"])
            if (p.kind == "utility" or not p.dice) and OVERRIDES.get(s["index"], {}).get("dice", "") is not None:
                bad.append(s["index"])
    assert bad == []


def test_damage_dice_works_at_every_slot_level(srd):
    for s in srd.spells():
        if s["level"] <= 3:
            p = spell_profile(srd, s["index"])
            for slot in range(max(p.level, 1) if p.level else 0, 4):
                damage_dice(p, slot_level=slot, character_level=17)


def test_smites_are_riders(srd):
    p = spell_profile(srd, "Searing Smite")
    assert (p.kind, p.casting) == ("rider", "bonus_action")
    assert spell_profile(srd, "Spirit Guardians").kind == "rider"


@pytest.mark.parametrize("spell, area", [
    ("burning-hands", ("cone", 15)), ("thunderwave", ("cube", 15)), ("shatter", ("sphere", 10)),
    ("acid-splash", ("sphere", 5)), ("sleep", ("sphere", 5)), ("color-spray", ("cone", 15)),
    ("fog-cloud", ("sphere", 20)), ("darkness", ("sphere", 15)), ("moonbeam", ("cylinder", 5)),
    ("faerie-fire", ("cube", 20)), ("fire-bolt", None), ("guiding-bolt", None),
])
def test_area_shapes_from_text(srd, spell, area):
    assert spell_profile(srd, spell).area == area


def test_of_choice(srd):
    assert spell_profile(srd, "sleep").of_choice
    assert not spell_profile(srd, "shatter").of_choice
    assert not spell_profile(srd, "burning-hands").of_choice
