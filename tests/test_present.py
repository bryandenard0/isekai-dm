from dataclasses import replace

from isekai_dm.combat.combatant import from_character
from isekai_dm.present.explain import explain_attack, explain_save
from isekai_dm.present.status import render_status, status_lines
from isekai_dm.rules.derived import armor_class
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.resolve import saving_throw, weapon_attack


def test_status_lines(srd, kaito):
    assert status_lines(srd, kaito) == [
        "STR 10 (+0)     INT 13 (+1) ★",
        "DEX 16 (+3) ★   WIS 13 (+1)",
        "CON 15 (+2)     CHA  8 (-1)",
        "",
        "HP 10/10   AC 14   Speed 30 ft",
        "Prof +2    Saves: DEX +5, INT +3",
        "Weapons: Katana (Longsword rules), Kunai (Dagger rules)",
        "Gold: 0 gp",
        "Feats: Alert",
    ]


def test_status_without_weapons_has_no_weapons_line(srd, kaito):
    assert not any(line.startswith("Weapons:") for line in status_lines(srd, replace(kaito, weapons=())))


def test_render_status_fits_a_phone(srd, kaito):
    # No right-hand border to break when Discord wraps, and every line fits a phone's code block.
    from isekai_dm.present.status import WIDTH, _width
    text = render_status(srd, kaito)
    lines = text.splitlines()
    assert lines[0] == "STATUS · Kaito · Lv 1 Rogue"
    assert lines[1] == "═" * WIDTH
    assert lines[2] == "STR 10 (+0)     INT 13 (+1) ★"
    assert "Weapons: Katana (Longsword rules)," in lines and "   Kunai (Dagger rules)" in lines
    assert all(_width(line) <= WIDTH for line in lines) and WIDTH <= 36
    assert not any(line.endswith(("│", "┐", "┘")) for line in lines)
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


# --- the homebrew classes (Plan 11b, Task 8) ------------------------------------------------------------------------
def test_status_shows_moxie_and_the_blade(srd):
    from test_bot_levelups import kit, to_five

    from isekai_dm.present.status import WIDTH, _width
    for level_5 in (False, True):
        for cls, shown in (("Pugilist", "Moxie"), ("Iaijutsu Practitioner", "Iai Blade: sheathed")):
            ch = to_five(kit(cls))[0] if level_5 else kit(cls)
            text = render_status(srd, ch)
            assert (shown in text) == (level_5 or cls != "Pugilist") and all(_width(x) <= WIDTH for x in text.split("\n"))
    out = from_character(srd, ch)                                                        # School of Resilience
    out.sheathed, out.ac = False, out.ac - 1
    drawn = render_status(srd, ch, fighter=out)
    assert "Iai Blade: drawn" in drawn and f"AC {armor_class(srd, ch) - 1}" in drawn
    assert "Iai Blade" not in render_status(srd, kit("Fighter"))
    assert "Iai Blade: no free hand" in render_status(srd, replace(ch, shield=True))


def test_a_long_title_puts_the_class_on_its_own_line(srd):
    from test_bot_levelups import kit
    xero = replace(kit("Iaijutsu Practitioner"), name="Xero")
    assert render_status(srd, xero).splitlines()[:3] == ["STATUS · Xero", "Lv 1 Iaijutsu Practitioner", "═" * 36]
    assert render_status(srd, xero, fallen=True).splitlines()[0] == "STATUS · Xero ✝"
