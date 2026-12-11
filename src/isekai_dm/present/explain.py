"""Plain-language teaching explanations of rolls."""
from __future__ import annotations

from isekai_dm.rules.abilities import ABILITY_NAMES
from isekai_dm.rules.character import Character
from isekai_dm.rules.dice import RollMode, RollResult
from isekai_dm.rules.resolve import PROFICIENCY, AttackResult, CheckResult


def _mode_note(r: RollResult) -> str:
    if r.mode is RollMode.NORMAL:
        return ""
    label, kept = ("Advantage", "higher") if r.mode is RollMode.ADVANTAGE else ("Disadvantage", "lower")
    return f" ({label}: rolled {r.rolls[0]} and {r.rolls[1]}, kept the {kept}.)"


def _plus(value: int) -> str:
    return f"+ {value}" if value >= 0 else f"- {-value}"


def explain_save(ch: Character, r: CheckResult, class_name: str) -> str:
    short = r.ability.title()
    ability_mod = next(v for label, v in r.parts if label == ABILITY_NAMES[r.ability])
    why = f"{ABILITY_NAMES[r.ability]} {ability_mod:+d}"
    prof = next((v for label, v in r.parts if label == PROFICIENCY), None)
    if prof is not None:
        why += f", plus {prof:+d} proficiency ({class_name})"
    d20 = r.roll.total
    outcome = "Success!" if r.success else "Failure."
    return (f"📘 Your {short} save is {r.bonus:+d}: {why}.\n"
            f"→ {d20} {_plus(r.bonus)} = {r.total} vs DC {r.dc}. {outcome}{_mode_note(r.roll)}")


def explain_attack(a: AttackResult) -> str:
    name = a.weapon.display_name
    note = _mode_note(a.roll)
    if a.roll.natural == 1:
        return f"→ {name}: natural 1. Miss.{note}"
    if a.critical:
        return f"→ {name}: natural 20! Critical hit for {a.damage} {a.damage_type} damage.{note}"
    d20 = a.roll.total
    head = f"→ {name}: {d20} {_plus(a.attack_bonus)} = {d20 + a.attack_bonus} vs AC {a.target_ac}."
    result = f" Hit for {a.damage} {a.damage_type} damage." if a.hit else " Miss."
    return f"{head}{result}{note}"
