"""Numbers computed from a character: AC, saves, skills, passive Perception, initiative."""
from __future__ import annotations

from isekai_dm.rules import gear
from isekai_dm.rules.abilities import modifier, normalize_ability, proficiency_bonus
from isekai_dm.rules.character import Character
from isekai_dm.rules.feats import has_feat
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.srd import Srd

IAI_BLADE = "iai-blade"


def carries_iai_blade(srd: Srd, ch: Character) -> bool:
    return any(resolve_weapon(srd, w).rules_index == IAI_BLADE for w in ch.weapons)


def blade_sheathed(srd: Srd, ch: Character) -> bool:
    """Outside a fight, and at the start of one, an Iaijutsu Practitioner's blade is sheathed. A Shield takes the hand
    that would draw it."""
    return ch.class_index == "iaijutsu-practitioner" and not ch.shield and carries_iai_blade(srd, ch)


def light_or_no_armor(srd: Srd, ch: Character) -> bool:
    if ch.armor is None:
        return True
    return "light-armor" in {c["index"] for c in srd.equipment(ch.armor).get("equipment_categories", [])}


def armor_class(srd: Srd, ch: Character) -> int:
    dex = modifier(ch.ability_scores["dex"])
    if ch.armor is None:
        ac = 10 + dex
        if ch.class_index == "barbarian":  # Unarmored Defense; a Shield still adds
            ac = max(ac, 10 + dex + modifier(ch.ability_scores["con"]))
        elif ch.class_index == "monk" and not ch.shield:  # Unarmored Defense, no Shield
            ac = max(ac, 10 + dex + modifier(ch.ability_scores["wis"]))
        elif ch.class_index == "sorcerer" and ch.subclass == "draconic-sorcery":  # Draconic Resilience scales
            ac = max(ac, 10 + dex + modifier(ch.ability_scores["cha"]))
    else:
        rule = srd.equipment(ch.armor)["armor_class"]
        if rule.get("dex_bonus"):
            cap = rule.get("max_bonus")
            ac = rule["base"] + (min(dex, cap) if cap is not None else dex)
        else:
            ac = rule["base"]
    if ch.class_index == "pugilist" and not ch.shield and light_or_no_armor(srd, ch):       # Iron Chin
        ac = max(ac, 12 + modifier(ch.ability_scores["con"]))
    if ch.shield:
        ac += srd.equipment("shield")["armor_class"]["base"]
    if ch.fighting_style == "defense" and ch.armor is not None:
        ac += 1
    if ch.subclass == "school-of-resilience" and blade_sheathed(srd, ch):    # Guarded Scabbard
        ac += 1
    return ac + gear.armor_bonus(ch)


def save_bonus(ch: Character, ability: str) -> int:
    ability = normalize_ability(ability)
    bonus = modifier(ch.ability_scores[ability])
    if ability in ch.save_proficiencies:
        bonus += proficiency_bonus(ch.level)
    return bonus + sum(v for _, v in gear.save_parts(ch))


def skill_bonus(srd: Srd, ch: Character, skill: str) -> int:
    from isekai_dm.rules.resolve import _check_feature_parts

    record = srd.skill(skill)
    ability = record["ability_score"]["index"]
    bonus = modifier(ch.ability_scores[ability])
    return bonus + sum(v for _, v in _check_feature_parts(ch, ability, record["index"]))


def speed(srd: Srd, ch: Character) -> int:
    """Walking speed, with the Monk's Unarmored Movement (no armor and no Shield)."""
    base = ch.speed
    if ch.class_index == "monk" and ch.armor is None and not ch.shield:
        base += (srd.level(ch.class_index, ch.level).get("class_specific") or {}).get("unarmored_movement_bonus", 0)
    if ch.class_index == "barbarian" and ch.level >= 5 and not _heavy(srd, ch.armor):       # Fast Movement
        base += 10
    return max(0, base - gear.slowed(srd, ch))


def _heavy(srd: Srd, armor: str | None) -> bool:
    return bool(armor) and "heavy-armor" in {c["index"] for c in srd.equipment(armor).get("equipment_categories", [])}


def passive_perception(srd: Srd, ch: Character) -> int:
    """10 + the Perception bonus, and 5 more with Advantage on such checks."""
    return 10 + skill_bonus(srd, ch, "perception") + (5 if gear.check_edge(srd, ch, "perception")[0] else 0)


def initiative_bonus(srd: Srd, ch: Character) -> int:
    """Dexterity, plus the proficiency bonus with the Alert feat, and luck: it's an ability check."""
    alert = proficiency_bonus(ch.level) if has_feat(srd, ch, "alert") else 0
    return modifier(ch.ability_scores["dex"]) + alert + sum(v for _, v in gear.luck(ch))
