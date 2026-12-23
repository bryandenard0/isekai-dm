"""Monsters cast the spells in their stat blocks, with every number from the stat block (Plan 12, Tasks 1 and 2)."""
import pickle
import random
from dataclasses import replace

import pytest

from isekai_dm.combat import ActionError
from isekai_dm.combat.board import board_from_layout
from isekai_dm.combat.casting import MONSTER_SPELLS, casting_numbers, monster_spells, spell_save_edges
from isekai_dm.combat.combatant import combatant_save as real_save
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.hp import apply_hit
from isekai_dm.present.spell_explain import explain_spell
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.spellcasting import SpellError
from isekai_dm.srd import load_srd
from isekai_dm.srd.spell_profiles import spell_profile

SRD = load_srd()


def foe_fight(monster, party, at="E4", starts=("B4", "B5", "B6", "B7"), friends=(), dice=3, walls=(), nonlethal=False):
    """A fight where `monster` (id "caster") acts now. `friends`: (monster index, square) on its side."""
    heroes = [from_character(SRD, ch) for ch in party]
    caster = from_monster(SRD, monster, combatant_id="caster")
    others = [from_monster(SRD, m, combatant_id=f"ally-{i}") for i, (m, _) in enumerate(friends, 1)]
    everyone = [caster, *others, *heroes]
    spots = {"caster": at, **{f"ally-{i}": sq for i, (_, sq) in enumerate(friends, 1)}}
    board = board_from_layout({"size": [12, 8], "terrain": {"wall": list(walls)}, "positions": spots,
                               "party_start": list(starts[:len(heroes)])}, everyone)
    enc = Encounter(everyone, random.Random(0), board=board, nonlethal=nonlethal)
    enc.order = [c.id for c in everyone]
    enc._index, enc.current = 0, "caster"
    enc.rng = FixedRng([dice] * 500)
    return enc, caster, heroes


def saves(monkeypatch, ok):
    def fixed(c, a, dc, rng, **kw):
        return replace(real_save(c, a, dc, rng, **kw), success=ok, auto_fail=False)
    for m in ("spells", "encounter", "lasting"):
        monkeypatch.setattr(f"isekai_dm.combat.{m}.combatant_save", fixed)


@pytest.mark.parametrize(("monster", "spell", "dc"), [
    ("Priest Acolyte", "healing-word", 12), ("Dust Mephit", "sleep", 10), ("Dryad", "entangle", 14),
    ("Cultist Fanatic", "hold-person", 12), ("Druid", "thunderwave", 13), ("Priest", "spirit-guardians", 13),
    ("Mage", "fireball", 14)])
def test_numbers_from_the_stat_block(monster, spell, dc):
    assert casting_numbers(SRD, from_monster(SRD, monster, combatant_id="m"), spell).dc == dc


def test_the_fanatics_and_the_acolytes_bonuses():
    fanatic = from_monster(SRD, "Cultist Fanatic", combatant_id="m")
    assert casting_numbers(SRD, fanatic, "spiritual-weapon").attack_bonus == 4
    acolyte = from_monster(SRD, "Priest Acolyte", combatant_id="m")
    assert casting_numbers(SRD, acolyte, "healing-word").modifier == 2


def test_numbers_from_the_sheet(cleric3):
    n = casting_numbers(SRD, from_character(SRD, replace(cleric3, level=5)), "bless")
    wis = (cleric3.ability_scores["wis"] - 10) // 2
    assert (n.dc, n.attack_bonus, n.modifier, n.level) == (8 + wis + 3, wis + 3, wis, 5)


def test_what_a_monster_can_cast():
    def known(name):
        return {s.index: (s.level, s.casting, s.uses_key) for s in monster_spells(SRD, from_monster(SRD, name, combatant_id="m"))}
    assert known("Priest") == {"spirit-guardians": (3, "action", "spirit-guardians"),
                               "bless": (1, "bonus_action", "Divine Aid"),
                               "healing-word": (1, "bonus_action", "Divine Aid")}
    assert known("Imp") == {"invisibility": (2, "action", None)}
    assert known("Mage")["fireball"] == (4, "action", "fireball")
    assert known("Goblin Warrior") == known("Giant Owl") == known("Ice Mephit") == {}
    assert all(20 < len(text) < 160 for text in MONSTER_SPELLS.values())


def test_a_monster_casts_an_area(kaito, mira, monkeypatch):
    saves(monkeypatch, False)
    enc, _, heroes = foe_fight("Mage", [kaito, mira], at="H4", dice=1)
    for h in heroes:
        h.hp = h.max_hp = 90
    r = enc.monster_cast(SRD, "fireball", at="B4")
    assert {o.target_id for o in r.outcomes} == {"Kaito", "Mira"}
    assert r.slot_level == 4 and r.dc == 14 and [90 - h.hp for h in heroes] == [9, 9]      # 9d6, all ones
    enc.turns["caster"].action = True
    r = enc.monster_cast(SRD, "cone-of-cold", aim="W")
    assert r.slot_level == 5 and r.damage_roll.total == 8


def test_a_monster_casts_an_attack_a_save_and_a_heal(kaito, monkeypatch):
    saves(monkeypatch, False)
    enc, _, (hero,) = foe_fight("Cultist Fanatic", [kaito], at="C4")
    enc.rng = FixedRng([18, *[4] * 50])
    r = enc.monster_cast(SRD, "spiritual-weapon", targets=["Kaito"])
    assert r.outcomes[0].hit and r.outcomes[0].attack_bonus == 4 and hero.hp == hero.max_hp - 6      # 1d8 + 2
    assert not enc.turns["caster"].bonus_action and enc.turns["caster"].action
    r = enc.monster_cast(SRD, "hold-person", targets=["Kaito"])
    assert "paralyzed" in hero.conditions and r.dc == 12
    assert enc.concentration["caster"].spell == "hold-person"
    enc, acolyte, _ = foe_fight("Priest Acolyte", [kaito], dice=3)
    acolyte.hp = 2
    enc.monster_cast(SRD, "healing-word", targets=["caster"])
    assert acolyte.hp == 2 + 6 + 2


def test_uses_run_out(kaito, monkeypatch):
    saves(monkeypatch, True)
    enc, _, _ = foe_fight("Cultist Fanatic", [kaito], at="C4")
    enc.monster_cast(SRD, "hold-person", targets=["Kaito"])
    enc.turns["caster"].action = True
    with pytest.raises(SpellError, match="Cultist Fanatic has no Hold Person left"):
        enc.monster_cast(SRD, "hold-person", targets=["Kaito"])
    assert enc.turns["caster"].action
    enc, priest, _ = foe_fight("Priest", [kaito])
    for spell in ("healing-word", "healing-word", "healing-word"):
        priest.hp = 5
        enc.turns["caster"].bonus_action = True
        enc.monster_cast(SRD, spell, targets=["caster"])
    enc.turns["caster"].bonus_action = True
    with pytest.raises(SpellError):
        enc.monster_cast(SRD, "bless", targets=["caster"])


def test_nothing_is_spent_on_a_refusal(kaito):
    enc, _, _ = foe_fight("Cultist Fanatic", [kaito], at="E4", walls=["D3", "D4", "D5"], starts=("C4",))
    with pytest.raises(SpellError, match="total cover"):
        enc.monster_cast(SRD, "hold-person", targets=["Kaito"])
    with pytest.raises(SpellError, match="doesn't cast"):
        enc.monster_cast(SRD, "fireball", at="C4")
    enc, caster, _ = foe_fight("Priest", [kaito], at="A1", starts=("L8",))
    caster.hp = 1
    with pytest.raises(SpellError, match="needs a target"):
        enc.monster_cast(SRD, "healing-word")
    enc.turns["caster"].bonus_action = False
    with pytest.raises(ActionError):
        enc.monster_cast(SRD, "healing-word", targets=["caster"])
    enc.turns["caster"].bonus_action = True
    assert enc.monster_cast(SRD, "healing-word", targets=["caster"]).outcomes[0].healed
    enc.current = "Kaito"
    with pytest.raises(SpellError):
        enc.monster_cast(SRD, "spirit-guardians")


@pytest.mark.parametrize("how", ["hurt", "killed", "knocked out"])
def test_concentration_on_a_monster(kaito, monkeypatch, how):
    saves(monkeypatch, False)
    enc, fanatic, (hero,) = foe_fight("Cultist Fanatic", [kaito], at="C4", nonlethal=how == "knocked out")
    enc.monster_cast(SRD, "hold-person", targets=["Kaito"])
    report = apply_hit(fanatic, [(5 if how == "hurt" else 200, "slashing")], nonlethal=enc.nonlethal)
    notes = enc.after_damage("caster", report)
    assert "caster" not in enc.concentration and "paralyzed" not in hero.conditions
    assert any("Hold Person ends" in n for n in notes)
    assert how != "hurt" or "Cultist Fanatic makes a Constitution save to keep concentrating" in notes[0]


def test_spirit_guardians_from_a_monster(kaito, monkeypatch):
    saves(monkeypatch, False)
    enc, _, (hero,) = foe_fight("Priest", [kaito], at="D4", friends=[("goblin-warrior", "E4")], dice=2)
    enc.monster_cast(SRD, "spirit-guardians")
    assert enc.concentration["caster"].dc == 13
    ally = enc.combatants["ally-1"]
    assert enc._speed_now(ally) == ally.speed and enc._speed_now(hero) == hero.speed // 2
    while enc.current != "Kaito":
        enc.end_turn()
    enc.start_turn()
    before = hero.hp
    enc.end_turn()
    assert before - hero.hp == 6 and ally.hp == ally.max_hp                   # 3d8, all twos


def test_the_lines(kaito):
    enc, _, _ = foe_fight("Priest", [kaito])
    text = explain_spell(enc.monster_cast(SRD, "spirit-guardians"), {"caster": "Priest 1"})
    assert text.startswith("✨ Priest 1 casts Spirit Guardians.\n")
    assert f"📜 {MONSTER_SPELLS['spirit-guardians']}" in text
    assert "slot" not in text and "Emanation for the duration" not in text


def test_an_old_fight_loads(kaito):
    enc, caster, _ = foe_fight("Priest", [kaito])
    enc.rng = random.Random(1)
    caster.__dict__.pop("spell_uses", None)
    old = pickle.loads(pickle.dumps(enc))
    old.monster_cast(SRD, "spirit-guardians")
    assert old.combatants["caster"].spell_uses["spirit-guardians"] == 0


# --- Task 2: what helps on a save against a spell ------------------------------------------------------------------
def hero(ch, species):
    return from_character(SRD, replace(ch, species_index=species, name="Tara"))


@pytest.mark.parametrize(("species", "spell", "reason"), [
    ("elf", "hypnotic-pattern", "Fey Ancestry"), ("halfling", "fear", "Brave"),
    ("gnome", "hold-person", "Gnomish Cunning"), ("gnome", "fireball", None), ("halfling", "hold-person", None),
    ("elf", "hold-person", None), ("dwarf", "hold-person", None), ("human", "fear", None)])
def test_species_traits(kaito, species, spell, reason):
    adv, auto = spell_save_edges(SRD, hero(kaito, species), spell_profile(SRD, spell))
    assert adv == ((f"Tara's {reason}",) if reason else ()) and not auto


def test_a_dwarf_shrugs_off_poison(kaito):
    p = replace(spell_profile(SRD, "hold-person"), conditions_on_fail=("poisoned",))
    assert spell_save_edges(SRD, hero(kaito, "dwarf"), p)[0] == ("Tara's Dwarven Resilience",)


def test_elves_do_not_sleep(kaito):
    assert spell_save_edges(SRD, hero(kaito, "elf"), spell_profile(SRD, "sleep"))[1]
    assert not spell_save_edges(SRD, hero(kaito, "human"), spell_profile(SRD, "sleep"))[1]
    skeleton = from_monster(SRD, "Skeleton", combatant_id="s")
    assert spell_save_edges(SRD, skeleton, spell_profile(SRD, "sleep"))[1]        # immune to Exhaustion
    enc, _, (elf,) = foe_fight("Dust Mephit", [replace(kaito, species_index="elf")])
    r = enc.monster_cast(SRD, "sleep", targets=["Kaito"], at="B4")
    assert not elf.conditions and r.outcomes[0].save.success
    assert "→ Kaito doesn't sleep, and succeeds automatically." in explain_spell(r, {})


@pytest.mark.parametrize("monster", ["Dryad", "Imp", "Quasit"])
def test_magic_resistance(monster):
    m = from_monster(SRD, monster, combatant_id="m")
    assert spell_save_edges(SRD, m, spell_profile(SRD, "fireball"))[0] == (f"{m.name}'s Magic Resistance",)


def test_edges_reach_the_roll(wizard3, kaito):
    enc, _, _ = foe_fight("Dryad", [replace(wizard3, prepared_spells=("shatter",))])
    enc.current = "Rin"
    r = enc.cast(SRD, "shatter", at="E4")
    assert "Advantage: Dryad's Magic Resistance." in r.outcomes[0].save.reasons
    enc, _, _ = foe_fight("Cultist Fanatic", [replace(kaito, species_index="gnome")], at="C4", dice=1)
    enc.monster_cast(SRD, "hold-person", targets=["Kaito"])
    enc.current = "Kaito"
    enc._index = enc.order.index("Kaito")
    enc.rng = FixedRng([1, 20, *[3] * 50])                  # with Advantage the 20 counts: the end-of-turn save
    enc.end_turn()
    assert "paralyzed" not in enc.combatants["Kaito"].conditions


def test_bardic_inspiration_on_a_spell_save(kaito):
    enc, _, (me,) = foe_fight("Cultist Fanatic", [kaito], at="C4")
    enc.inspiration["Kaito"] = ("Mei", "1d6")
    need = 12 - me.save_bonuses["wis"]
    enc.rng = FixedRng([need - 3, 4, *[3] * 50])
    r = enc.monster_cast(SRD, "hold-person", targets=["Kaito"])
    assert r.outcomes[0].save.success and r.outcomes[0].save.rescue == 4
    assert "Kaito" not in enc.inspiration and any("Bardic Inspiration" in n for n in r.notes)
