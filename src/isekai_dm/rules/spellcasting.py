"""Spellcasting state on a character: ability, DC, attack bonus and spell slots (SRD 5.2.1)."""
from __future__ import annotations

from dataclasses import replace

from isekai_dm.rules.abilities import modifier, proficiency_bonus
from isekai_dm.rules.character import Character
from isekai_dm.srd import Srd

PACT_CLASSES = frozenset({"warlock"})


class SpellError(ValueError):
    """A spell can't be chosen or cast. The message is written for the player."""


def casting_ability(srd: Srd, ch: Character) -> str | None:
    """'int', 'wis' or 'cha' for casting classes; None for Barbarian, Fighter, Monk and Rogue."""
    spellcasting = srd.cls(ch.class_index).get("spellcasting")
    return spellcasting["spellcasting_ability"]["index"] if spellcasting else None


def _ability_mod(srd: Srd, ch: Character) -> int:
    ability = casting_ability(srd, ch)
    if ability is None:
        raise SpellError(f"{ch.name} can't cast spells as a {srd.cls(ch.class_index)['name']}.")
    return modifier(ch.ability_scores[ability])


def spell_save_dc(srd: Srd, ch: Character) -> int:
    """8 + spellcasting ability modifier + Proficiency Bonus."""
    return 8 + _ability_mod(srd, ch) + proficiency_bonus(ch.level)


def spell_attack_bonus(srd: Srd, ch: Character) -> int:
    """Spellcasting ability modifier + Proficiency Bonus."""
    return _ability_mod(srd, ch) + proficiency_bonus(ch.level)


def is_pact_caster(ch: Character) -> bool:
    return ch.class_index in PACT_CLASSES


def spellcasting_level(srd: Srd, ch: Character) -> dict:
    """The class level's spellcasting row (cantrips_known, prepared_spells, spell_slots_level_N), or {}."""
    return srd.level(ch.class_index, ch.level).get("spellcasting") or {}


def max_slots(srd: Srd, ch: Character) -> dict[int, int]:
    row = spellcasting_level(srd, ch)
    slots = {n: row.get(f"spell_slots_level_{n}", 0) for n in range(1, 10)}
    return {n: count for n, count in slots.items() if count}


def slots_left(srd: Srd, ch: Character) -> dict[int, int]:
    return {n: max(0, count - ch.slots_expended.get(n, 0)) for n, count in max_slots(srd, ch).items()}


def expend_slot(srd: Srd, ch: Character, level: int) -> Character:
    left = slots_left(srd, ch)
    if level not in left:
        have = ", ".join(str(n) for n in left) or "none"
        raise SpellError(f"{ch.name} has no level {level} spell slots (slot levels: {have}).")
    if left[level] == 0:
        raise SpellError(f"{ch.name} has no level {level} spell slots left.")
    spent = dict(ch.slots_expended)
    spent[level] = spent.get(level, 0) + 1
    return replace(ch, slots_expended=spent)
