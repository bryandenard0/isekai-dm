"""Ability scores, modifiers, proficiency bonus, and the 2024 background increase."""
from __future__ import annotations

from isekai_dm.rules.errors import CreationError

ABILITIES = ("str", "dex", "con", "int", "wis", "cha")
ABILITY_NAMES = {
    "str": "Strength", "dex": "Dexterity", "con": "Constitution",
    "int": "Intelligence", "wis": "Wisdom", "cha": "Charisma",
}
STANDARD_ARRAY = (15, 14, 13, 12, 10, 8)
MAX_SCORE = 20


def modifier(score: int) -> int:
    return (score - 10) // 2


def proficiency_bonus(level: int) -> int:
    return 2 + (level - 1) // 4


def _names(abilities) -> str:
    return ", ".join(ABILITY_NAMES[a] for a in abilities)


def assign_standard_array(assignment: dict[str, int]) -> dict[str, int]:
    if set(assignment) != set(ABILITIES):
        raise CreationError(f"Give a score to each of the six abilities: {_names(ABILITIES)}.")
    if sorted(assignment.values(), reverse=True) != list(STANDARD_ARRAY):
        raise CreationError("Use each number of the standard array exactly once: 15, 14, 13, 12, 10, 8.")
    return {a: assignment[a] for a in ABILITIES}


def apply_background_increase(scores: dict[str, int], background: dict, increase: dict[str, int]) -> dict[str, int]:
    allowed = [a["index"] for a in background["ability_scores"]]
    bg_name = background["name"]
    outside = [a for a in increase if a not in allowed]
    if outside:
        raise CreationError(
            f"{bg_name} can only raise {_names(allowed)}, not {_names(outside)}.")
    pattern = sorted((v for v in increase.values() if v), reverse=True)
    if pattern not in ([2, 1], [1, 1, 1]):
        raise CreationError(
            f"Raise one of {_names(allowed)} by 2 and a different one by 1, or raise all three by 1.")
    out = dict(scores)
    for ability, amount in increase.items():
        out[ability] += amount
        if out[ability] > MAX_SCORE:
            raise CreationError(f"{ABILITY_NAMES[ability]} can't go above {MAX_SCORE}.")
    return out
