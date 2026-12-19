from dataclasses import replace

from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.resolve import ability_check, saving_throw
from isekai_dm.rules.teaching import check_tip, lesson_of, tip_key

ROLL = FixedRng([11] * 10)


def test_save_proficient(srd, kaito):
    r = saving_throw(kaito, "dex", dc=12, rng=ROLL)
    assert check_tip(srd, kaito, r) == (
        "💡 A saving throw is Kaito resisting something. Roll a d20 and add the Dexterity save bonus: the Dexterity "
        "modifier +3, plus the proficiency bonus +2, because Rogues are trained in Dexterity saves. Meet or beat the "
        "DC to succeed. On your sheet: Saving Throws, Dexterity.")
    assert tip_key(r) == "save:dex" and lesson_of(r) == "saving-throw"


def test_save_not_proficient(srd, kaito):
    r = saving_throw(kaito, "str", dc=12, rng=ROLL)
    assert check_tip(srd, kaito, r) == (
        "💡 A saving throw is Kaito resisting something. Roll a d20 and add the Strength save bonus, which is just the "
        "Strength modifier +0: Rogues aren't trained in Strength saves. Meet or beat the DC to succeed. On your sheet: "
        "Saving Throws, Strength.")


def test_skill_proficient(srd, mira):
    r = ability_check(srd, mira, "wis", skill="Perception", dc=12, rng=ROLL)
    assert check_tip(srd, mira, r) == (
        "💡 An ability check tests what Mira can do. Perception uses Wisdom: roll a d20 and add the Wisdom modifier +1, "
        "plus the proficiency bonus +2, because Mira is trained in Perception. Meet or beat the DC to succeed. On your "
        "sheet: Skills, Perception.")
    assert tip_key(r) == "skill:perception" and lesson_of(r) == "ability-check"


def test_skill_expertise(srd, kaito):
    ch = replace(kaito, expertise=frozenset({"stealth"}))
    r = ability_check(srd, ch, "dex", skill="Stealth", dc=12, rng=ROLL)
    assert check_tip(srd, ch, r) == (
        "💡 An ability check tests what Kaito can do. Stealth uses Dexterity: roll a d20 and add the Dexterity modifier "
        "+3, plus the proficiency bonus +4, because Kaito is trained in Stealth, doubled by Expertise. Meet or beat the "
        "DC to succeed. On your sheet: Skills, Stealth.")


def test_skill_not_proficient(srd, rin):
    r = ability_check(srd, rin, "str", skill="Athletics", dc=12, rng=ROLL)
    assert check_tip(srd, rin, r) == (
        "💡 An ability check tests what Rin can do. Athletics uses Strength: roll a d20 and add the Strength modifier "
        "-1. Rin isn't trained in Athletics, so there's no proficiency bonus. Meet or beat the DC to succeed. On your "
        "sheet: Skills, Athletics.")


def test_plain_check(srd, mira):
    r = ability_check(srd, mira, "str", dc=12, rng=ROLL)
    assert check_tip(srd, mira, r) == (
        "💡 An ability check with no skill uses the Strength modifier (+3). Roll a d20, add it, and meet or beat "
        "the DC. On your sheet: Abilities, Strength.")
    assert tip_key(r) == "ability:str"


def test_other_parts_get_a_sentence(srd, rin):
    bard = replace(rin, class_index="bard", level=2)
    r = ability_check(srd, bard, "str", skill="Athletics", dc=12, rng=ROLL)
    tip = check_tip(srd, bard, r)
    assert "-1. Jack of All Trades adds +1. Rin isn't trained" not in tip
    assert tip.endswith("so there's no proficiency bonus. Jack of All Trades adds +1. Meet or beat the DC to "
                        "succeed. On your sheet: Skills, Athletics.")
    gifted = saving_throw(rin, "dex", dc=12, rng=ROLL, extra_parts=(("Ember Veins", 2),))
    assert "Ember Veins adds +2. Meet or beat" in check_tip(srd, rin, gifted)
