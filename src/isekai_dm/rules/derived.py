"""Numbers computed from a character: AC, saves, skills, passive Perception, initiative."""
from __future__ import annotations

from isekai_dm.rules.abilities import modifier, normalize_ability, proficiency_bonus
from isekai_dm.rules.character import Character
from isekai_dm.srd import Srd


def armor_class(srd: Srd, ch: Character) -> int:
    dex = modifier(ch.ability_scores["dex"])
    if ch.armor is None:
        ac = 10 + dex
    else:
        rule = srd.equipment(ch.armor)["armor_class"]
        if rule.get("dex_bonus"):
            cap = rule.get("max_bonus")
            ac = rule["base"] + (min(dex, cap) if cap is not None else dex)
        else:
            ac = rule["base"]
    if ch.shield:
        ac += srd.equipment("shield")["armor_class"]["base"]
    return ac


def save_bonus(ch: Character, ability: str) -> int:
    ability = normalize_ability(ability)
    bonus = modifier(ch.ability_scores[ability])
    if ability in ch.save_proficiencies:
        bonus += proficiency_bonus(ch.level)
    return bonus


def skill_bonus(srd: Srd, ch: Character, skill: str) -> int:
    record = srd.skill(skill)
    bonus = modifier(ch.ability_scores[record["ability_score"]["index"]])
    if record["index"] in ch.skill_proficiencies:
        bonus += proficiency_bonus(ch.level)
    return bonus


def passive_perception(srd: Srd, ch: Character) -> int:
    return 10 + skill_bonus(srd, ch, "perception")


def initiative_bonus(ch: Character) -> int:
    return modifier(ch.ability_scores["dex"])
