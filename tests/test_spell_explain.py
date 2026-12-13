from dataclasses import replace

import pytest

from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.conditions import add_condition
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.hp import apply_damage
from isekai_dm.present.spell_explain import explain_spell, render_slots
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.spellcasting import SpellError, cast_ritual, choose_spells, expend_slot

WIZ_BOOK = ["Magic Missile", "Burning Hands", "Shield", "Sleep", "Detect Magic", "Mage Armor"]
NAMES = {"Rin": "Rin", "Sora": "Sora", "Kaito": "Kaito", "goblin-1": "Goblin 1", "goblin-2": "Goblin 2"}


@pytest.fixture
def wizard(srd, rin):
    return choose_spells(srd, rin, cantrips=["Fire Bolt", "Light", "Mage Hand"],
                         prepared=["Magic Missile", "Burning Hands", "Detect Magic", "Sleep"], spellbook=WIZ_BOOK)


@pytest.fixture
def cleric(srd, sora):
    return choose_spells(srd, replace(sora, level=3), cantrips=["Sacred Flame", "Guidance", "Light"],
                         prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word", "Hold Person",
                                   "Spiritual Weapon"])


def fight(srd, caster_ch, after, goblins=1, party=()):
    caster = from_character(srd, caster_ch)
    friends = [from_character(srd, ch) for ch in party]
    gobs = [from_monster(srd, "Goblin Warrior", combatant_id=f"goblin-{i + 1}") for i in range(goblins)]
    everyone = [caster, *friends, *gobs]
    return Encounter(everyone, FixedRng([20] + [1] * (len(everyone) - 1) + list(after))), caster, gobs


def test_cantrip_attack_lines(srd, wizard):
    enc, _, _ = fight(srd, wizard, [12, 7])
    text = explain_spell(enc.cast(srd, "Fire Bolt", targets=["goblin-1"]), NAMES)
    assert text.splitlines()[0] == "✨ Rin casts Fire Bolt (cantrip)."
    assert "→ Goblin 1: 12 + 5 = 17 vs AC 15. Hit for 7 fire damage." in text


def test_miss_line(srd, wizard):
    enc, _, _ = fight(srd, wizard, [3])
    assert "→ Goblin 1: 3 + 5 = 8 vs AC 15. Miss." in explain_spell(enc.cast(srd, "Fire Bolt", targets=["goblin-1"]), NAMES)


def test_save_lines(srd, wizard):
    enc, _, _ = fight(srd, wizard, [3, 4, 5, 15, 5], goblins=2)
    text = explain_spell(enc.cast(srd, "Burning Hands", targets=["goblin-1", "goblin-2"]), NAMES)
    assert text.splitlines()[0] == "✨ Rin casts Burning Hands (level 1 slot)."
    assert "→ Goblin 1: Dexterity save 17 vs DC 13. Success: half damage, 6 fire." in text
    assert "→ Goblin 2: Dexterity save 7 vs DC 13. Failure: 12 fire damage. Goblin 2 is defeated." in text


def test_auto_fail_line(srd, wizard):
    enc, _, gobs = fight(srd, wizard, [3, 4, 5])
    add_condition(gobs[0], "stunned")
    text = explain_spell(enc.cast(srd, "Burning Hands", targets=["goblin-1"]), NAMES)
    assert "→ Goblin 1 automatically fails (Stunned)." in text


def test_condition_on_failure(srd, cleric):
    enc, _, _ = fight(srd, cleric, [5])
    text = explain_spell(enc.cast(srd, "Hold Person", targets=["goblin-1"]), NAMES)
    assert "✨ Sora casts Hold Person (level 2 slot)." in text
    assert "→ Goblin 1: Wisdom save 4 vs DC 13. Failure: Paralyzed." in text
    assert "🔮 Sora is concentrating on Hold Person." in text


def test_healing_line(srd, cleric, kaito):
    enc, _, _ = fight(srd, cleric, [3, 4], party=[kaito])
    apply_damage(enc.combatants["Kaito"], 10, "slashing")
    assert "→ Kaito regains 10 HP." in explain_spell(enc.cast(srd, "Cure Wounds", targets=["Kaito"]), NAMES)


def test_concentration_break_line(srd, cleric):
    enc, sora, _ = fight(srd, cleric, [5])
    enc.cast(srd, "Bless", targets=["Sora"])
    notes = enc.after_damage("Sora", apply_damage(sora, 12, "slashing"))
    assert "🔮 Sora's concentration breaks: Bless ends." in notes


def test_utility_shows_rules_text(srd, cleric):
    enc, _, _ = fight(srd, cleric, [])
    text = explain_spell(enc.cast(srd, "Bless", targets=["Sora"]), NAMES)
    assert "📜" in text and "1d4" in text


def test_slots_left(srd, wizard, cleric):
    assert render_slots(srd, expend_slot(srd, wizard, 1)) == "Slots left: level 1 ●○"
    assert render_slots(srd, cleric) == "Slots left: level 1 ●●●● · level 2 ●●"


def test_slots_left_for_non_caster(srd, kaito):
    assert render_slots(srd, kaito) == ""


def test_ritual_needs_prepared_and_tag(srd, wizard):
    p = cast_ritual(srd, wizard, "Detect Magic")
    assert p.index == "detect-magic" and wizard.slots_expended == {}
    with pytest.raises(SpellError, match="not a ritual"):
        cast_ritual(srd, wizard, "Magic Missile")
    with pytest.raises(SpellError, match="not prepared"):
        cast_ritual(srd, wizard, "Comprehend Languages")


def test_explain_potent_cantrip_and_disciple_of_life(srd, wizard3, cleric3, barbarian3):
    from dataclasses import replace as _replace

    from helpers import fight
    enc, _, _ = fight(srd, wizard3, [2, 8])
    names = {"Rin": "Rin", "goblin-1": "Goblin 1"}
    text = explain_spell(enc.cast(srd, "Fire Bolt", targets=["goblin-1"]), names)
    assert "Miss. Potent Cantrip: 4 fire damage (half)." in text
    rin = _replace(wizard3, cantrips=("fire-bolt", "light", "acid-splash"))
    enc, _, _ = fight(srd, rin, [6, 15])
    text = explain_spell(enc.cast(srd, "Acid Splash", targets=["goblin-1"]), names)
    assert "Success: Potent Cantrip: 3 acid damage (half)." in text
    enc, _, _ = fight(srd, cleric3, [5, 6], allies=[barbarian3])
    enc.combatants["Goro"].hp = 1
    text = explain_spell(enc.cast(srd, "Cure Wounds", targets=["Goro"], within_5ft=True), {"Sora": "Sora", "Goro": "Goro"})
    assert "→ Goro regains 17 HP (Disciple of Life +3)." in text


def test_explain_agonizing_blast_and_careful(srd, akira3, ren3, mei1):
    from dataclasses import replace as _replace

    from helpers import fight
    enc, _, _ = fight(srd, akira3, [15, 6])
    text = explain_spell(enc.cast(srd, "Eldritch Blast", targets=["goblin-1"]), {"Akira": "Akira", "goblin-1": "Goblin 1"})
    assert "Hit for 9 force damage (Agonizing Blast +3)." in text and "📘 Agonizing" not in text
    ren = _replace(ren3, metamagic=("careful",), prepared_spells=ren3.prepared_spells + ("burning-hands",))
    enc, _, _ = fight(srd, ren, [3, 4, 5, 5], allies=[mei1])
    r = enc.cast(srd, "Burning Hands", targets=["goblin-1", "Mei"], metamagic={"careful": ["Mei"]})
    text = explain_spell(r, {"Ren": "Ren", "goblin-1": "Goblin 1", "Mei": "Mei"})
    assert "→ Mei succeeds automatically (Careful Spell)." in text
    assert "🔮 Careful Spell (-1 Sorcery Point, 2 left)." in text
