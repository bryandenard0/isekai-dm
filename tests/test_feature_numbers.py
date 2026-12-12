from dataclasses import replace

from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.conditions import add_condition, save_context
from isekai_dm.combat.encounter import Encounter
from isekai_dm.rules.derived import armor_class, skill_bonus, speed
from isekai_dm.rules.dice import FixedRng, RollMode
from isekai_dm.rules.features import check_advantage_reasons


def test_unarmored_defense(srd, goro, lin):
    assert armor_class(srd, goro) == 13                                # 10 + Dex 1 + Con 2
    assert armor_class(srd, replace(goro, shield=True)) == 15
    assert armor_class(srd, lin) == 15                                 # 10 + Dex 2 + Wis 3
    assert armor_class(srd, replace(lin, shield=True)) == 14           # a Shield turns off the Monk's version


def test_unarmored_defense_not_in_armor(srd, goro):
    assert armor_class(srd, replace(goro, armor="leather-armor")) == 12   # 11 + Dex 1


def test_defense_style(srd, fighter1, mira):
    assert armor_class(srd, fighter1) == 19                            # chain mail 16 + shield 2 + Defense 1
    assert armor_class(srd, replace(fighter1, armor=None, shield=False)) == 11   # no armor: no Defense bonus


def test_expertise_doubles_proficiency(srd, rogue1, kaito):
    assert (skill_bonus(srd, kaito, "stealth"), skill_bonus(srd, rogue1, "stealth")) == (5, 7)


def test_monk_speed(srd, lin, goro):
    assert (speed(srd, lin), speed(srd, replace(lin, level=2)), speed(srd, replace(lin, level=2, shield=True))) == (
        30, 40, 30)
    assert speed(srd, goro) == 30


def test_combatant_uses_features(srd, lin):
    c = from_character(srd, replace(lin, level=2))
    assert c.speed == 40 and "monk-unarmored-movement" in c.features and c.effects == set()


def test_danger_sense(srd, goro):
    c = from_character(srd, replace(goro, level=2))
    ctx = save_context(c, "dex")
    assert ctx.mode is RollMode.ADVANTAGE and "Danger Sense" in ctx.reasons[0]
    assert save_context(from_character(srd, goro), "dex").mode is RollMode.NORMAL          # level 1: not yet
    add_condition(c, "incapacitated")
    assert save_context(c, "dex").mode is RollMode.NORMAL


def test_remarkable_athlete_checks(srd, fighter3, mira):
    assert check_advantage_reasons(srd, fighter3, "str", "athletics")
    assert check_advantage_reasons(srd, mira, "str", "athletics") == []


def test_remarkable_athlete_initiative(srd, fighter3):
    champ = from_character(srd, fighter3)
    gob = from_monster(srd, "Goblin Warrior", combatant_id="goblin-1")
    enc = Encounter([champ, gob], FixedRng([4, 15, 1]))
    assert enc.initiative["Mira"] == 16                                # keeps 15, Dex +1


def test_ability_check_adds_expertise(srd, rogue1):
    from isekai_dm.rules.resolve import ability_check
    r = ability_check(srd, rogue1, "dex", skill="Stealth", dc=15, rng=FixedRng([8]))
    assert r.total == 15 and ("Expertise", 2) in r.parts
