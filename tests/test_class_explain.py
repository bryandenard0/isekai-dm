import pytest
from helpers import fight

from isekai_dm.present.combat_explain import explain_attack_line

pytestmark = pytest.mark.usefixtures("no_feats")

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


def test_level_up_summaries_for_new_choices(srd, hana, hana2, hana3, ren, ren2, akira):
    from helpers import AKIRA_3

    from isekai_dm.rules.levelup import level_up, level_up_summary
    assert "Wild Shape forms: Wolf, Rat, Riding Horse, Spider." in level_up_summary(srd, hana, hana2)
    assert "Land: Arid." in level_up_summary(srd, hana2, hana3)
    assert "Metamagic: Quickened Spell, Transmuted Spell." in level_up_summary(srd, ren, ren2)
    two = level_up(srd, akira, invocations=["Agonizing Blast: Eldritch Blast", "Fiendish Vigor"], prepared=AKIRA_3)
    assert "Invocations: Agonizing Blast (Eldritch Blast), Fiendish Vigor." in level_up_summary(srd, akira, two)


def test_status_shows_resources(srd, hana3, ren3, kaito):
    from isekai_dm.present.status import status_lines
    assert "Resources: Wild Shape 2/2" in status_lines(srd, hana3)
    assert "Resources: Innate Sorcery 2/2 · Sorcery Points 3/3" in status_lines(srd, ren3)
    assert not any(line.startswith("Resources") for line in status_lines(srd, kaito))
