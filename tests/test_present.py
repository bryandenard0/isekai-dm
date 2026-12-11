from dataclasses import replace

from isekai_dm.present.explain import explain_attack, explain_save
from isekai_dm.present.status import render_status, status_lines
from isekai_dm.rules.dice import FixedRng, RollMode
from isekai_dm.rules.resolve import saving_throw, weapon_attack


def test_status_lines(srd, kaito):
    assert status_lines(srd, kaito) == [
        "STR 10 (+0)    DEX 16 (+3) ★  CON 15 (+2)",
        "INT 13 (+1) ★  WIS 13 (+1)    CHA  8 (-1)",
        "HP 10/10   AC 14   Prof +2   Speed 30 ft",
        "Saves: DEX +5 ★  INT +3 ★",
        "Weapons: Katana (Longsword rules), Kunai (Dagger rules)",
    ]


def test_status_without_weapons_has_no_weapons_line(srd, kaito):
    assert not any(line.startswith("Weapons:") for line in status_lines(srd, replace(kaito, weapons=())))


def test_render_status_box(srd, kaito):
    text = render_status(srd, kaito)
    lines = text.splitlines()
    assert lines[0].startswith("┌─ STATUS ─ Kaito · Lv 1 Rogue ") and lines[0].endswith("┐")
    assert lines[1] == "│ STR 10 (+0)    DEX 16 (+3) ★  CON 15 (+2)               │"
    assert lines[-1].startswith("└") and lines[-1].endswith("┘")
    assert len({len(line) for line in lines}) == 1
    assert len(text) < 2000


def test_explain_save(kaito):
    r = saving_throw(kaito, "dex", dc=12, rng=FixedRng([13]))
    assert explain_save(kaito, r, "Rogue") == (
        "📘 Your Dex save is +5: Dexterity +3, plus +2 proficiency (Rogue).\n"
        "→ 13 + 5 = 18 vs DC 12. Success!")


def test_explain_save_without_proficiency_and_failure(kaito):
    r = saving_throw(kaito, "cha", dc=10, rng=FixedRng([9]))
    assert explain_save(kaito, r, "Rogue") == (
        "📘 Your Cha save is -1: Charisma -1.\n"
        "→ 9 - 1 = 8 vs DC 10. Failure.")


def test_explain_save_with_advantage_shows_kept_die(kaito):
    r = saving_throw(kaito, "dex", dc=12, rng=FixedRng([3, 13]), mode=RollMode.ADVANTAGE)
    assert explain_save(kaito, r, "Rogue").endswith("→ 13 + 5 = 18 vs DC 12. Success!")


def test_explain_attack_critical(srd, kaito):
    a = weapon_attack(srd, kaito, "Kunai", target_ac=30, rng=FixedRng([20, 2, 4]))
    assert explain_attack(a) == "→ Kunai (Dagger rules): natural 20! Critical hit for 9 piercing damage."


def test_explain_attack_hit(srd, kaito):
    a = weapon_attack(srd, kaito, "Kunai", target_ac=13, rng=FixedRng([14, 3]))
    assert explain_attack(a) == "→ Kunai (Dagger rules): 14 + 5 = 19 vs AC 13. Hit for 6 piercing damage."


def test_explain_attack_miss(srd, kaito):
    a = weapon_attack(srd, kaito, "Kunai", target_ac=13, rng=FixedRng([6]))
    assert explain_attack(a) == "→ Kunai (Dagger rules): 6 + 5 = 11 vs AC 13. Miss."


def test_explain_attack_natural_1(srd, kaito):
    a = weapon_attack(srd, kaito, "Kunai", target_ac=2, rng=FixedRng([1]))
    assert explain_attack(a) == "→ Kunai (Dagger rules): natural 1. Miss."
