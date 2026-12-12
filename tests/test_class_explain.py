from helpers import fight

from isekai_dm.present.combat_explain import explain_attack_line

NAMES = {"Kaito": "Kaito", "goblin-1": "Goblin 1"}


def test_hit_line_with_extra_damage(srd, rogue3):
    enc, _, _ = fight(srd, rogue3, [15, 3, 4, 2])
    a = enc.attack(srd, "goblin-1", "Kunai", within_5ft=True, ranged=False, ally_adjacent=True)
    lines = explain_attack_line(a, NAMES, 15).splitlines()
    assert lines[0] == "→ 15 + 5 = 20 vs AC 15. Hit!"
    assert "   + Sneak Attack: 6 piercing" in lines


def test_miss_and_critical(srd, rogue3, fighter3):
    enc, _, _ = fight(srd, rogue3, [3])
    assert explain_attack_line(enc.attack(srd, "goblin-1", "Kunai", within_5ft=True, ranged=False), NAMES, 15) == \
        "→ 3 + 5 = 8 vs AC 15. Miss."
    enc, _, _ = fight(srd, fighter3, [19, 4, 4])
    line = explain_attack_line(enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False), NAMES, 15)
    assert line.splitlines()[0] == "→ 19 + 5 = 24 vs AC 15. Critical hit!"


def test_notes_and_reasons_are_shown(srd, fighter1):
    enc, _, _ = fight(srd, fighter1, [15, 4])
    text = explain_attack_line(enc.attack(srd, "goblin-1", "Katana", within_5ft=True, ranged=False), NAMES, 15)
    assert "Sap: Goblin Warrior has Disadvantage on its next attack." in text
