"""Plain-language lines for fights: why a roll had advantage, what damage did, death saves, initiative."""
from __future__ import annotations

from isekai_dm.combat.conditions import RollContext
from isekai_dm.combat.hp import DamageReport, DeathSaveResult

_DAMAGE_NOTES = ("vulnerable: doubled", "resistant: halved")


def explain_context(ctx: RollContext) -> str:
    return "\n".join(f"📘 {reason}" for reason in ctx.reasons)


def explain_damage(r: DamageReport, target_name: str, kind: str = "character") -> str:
    if r.taken == 0 and any("is immune to" in n for n in r.notes):
        return f"{target_name} is immune to {r.damage_type} damage."
    if r.taken == 0:
        return f"{target_name} takes no damage."
    lines = []
    if r.absorbed_by_temp:
        lines.append(f"{target_name}'s temporary HP absorb {r.absorbed_by_temp}.")
    tags = [n for n in r.notes if n in _DAMAGE_NOTES]
    tag = f" ({', '.join(tags)})" if tags else ""
    sentence = f"{target_name} takes {r.taken} {r.damage_type} damage{tag}."
    if r.died:
        outcome = {"monster": f"{target_name} is defeated.", "hound": f"{target_name} has fallen."}.get(
            kind, f"{target_name} has died.")
    elif r.knocked_out:
        outcome = f"{target_name} is knocked out."
    elif r.dropped_to_zero:
        outcome = f"{target_name} falls unconscious!"
    elif r.hp_after == 0:
        outcome = f"{target_name} is still down."
    else:
        outcome = f"{r.hp_after} HP left."
    lines.append(f"{sentence} {outcome}")
    return "\n".join(lines)


def explain_death_save(r: DeathSaveResult, name: str) -> str:
    head = f"💀 {name}'s death saving throw: {r.roll}."
    if r.regained_hp:
        return f"{head} Natural 20: {name} wakes up with 1 HP!"
    if r.roll == 1:
        text = f"{head} Natural 1: two failures ({r.failures} of 3)."
    elif r.success:
        text = f"{head} Success ({r.successes} of 3)."
    else:
        text = f"{head} Failure ({r.failures} of 3)."
    if r.died:
        text += f" {name} has died."
    elif r.stable:
        text += f" {name} is stable."
    return text


def explain_initiative(enc, names: dict[str, str]) -> str:
    return "\n".join(f"{i}. {names.get(cid, cid)} ({enc.initiative[cid]})" for i, cid in enumerate(enc.order, 1))


def explain_attack_line(a, names: dict[str, str], target_ac: int) -> str:
    """'→ 15 + 5 = 20 vs AC 15. Hit!', then a line per extra damage from features, then the notes."""
    lines = [f"📘 {reason}" for reason in a.context.reasons]
    sign = "+" if a.attack_bonus >= 0 else "-"
    verdict = "Critical hit!" if a.critical else ("Hit!" if a.hit else "Miss.")
    lines.append(f"→ {a.roll.total} {sign} {abs(a.attack_bonus)} = {a.roll.total + a.attack_bonus} "
                 f"vs AC {target_ac}. {verdict}")
    lines += [f"   + {label}: {amount} {kind}" for label, amount, kind in a.extra]
    lines += list(a.notes)
    return "\n".join(lines)
