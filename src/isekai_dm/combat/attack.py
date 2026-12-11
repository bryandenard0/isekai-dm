"""Attacks in a fight: conditions decide the roll mode, the rules core rolls, damage is applied."""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from isekai_dm.combat import ActionError
from isekai_dm.combat.combatant import Combatant
from isekai_dm.combat.conditions import RollContext, attack_context, d20_penalty
from isekai_dm.combat.hp import DamageReport, apply_damage
from isekai_dm.rules.dice import DiceExpr, Rng, RollMode, RollResult, parse, roll
from isekai_dm.rules.resolve import weapon_attack
from isekai_dm.srd import Srd, SrdLookupError, normalize

_ADVANTAGE_ONLY = "if the attack roll had advantage"
_RIDER = re.compile(r",\s*and (the target [^.]+)\.", re.IGNORECASE)


@dataclass(frozen=True)
class CombatAttack:
    attacker_id: str
    target_id: str
    name: str
    roll: RollResult
    attack_bonus: int
    hit: bool
    critical: bool
    damage: DamageReport | None
    context: RollContext
    riders: tuple[str, ...]


def require_can_act(c: Combatant) -> None:
    if c.dead:
        raise ActionError(f"{c.name} is dead.")
    if c.hp <= 0 or "unconscious" in c.conditions:
        raise ActionError(f"{c.name} is unconscious and can't act.")
    if "incapacitated" in c.conditions:
        raise ActionError(f"{c.name} is Incapacitated and can't take actions.")


def _exhaustion_parts(c: Combatant) -> tuple[tuple[str, int], ...]:
    penalty = d20_penalty(c)
    return (("Exhaustion", penalty),) if penalty else ()


def _merge(reports: list[DamageReport], target: Combatant) -> DamageReport | None:
    if not reports:
        return None
    notes: tuple[str, ...] = ()
    for r in reports:
        notes += r.notes
    return DamageReport(
        target_id=target.id, raw=sum(r.raw for r in reports), taken=sum(r.taken for r in reports),
        absorbed_by_temp=sum(r.absorbed_by_temp for r in reports), hp_after=target.hp,
        dropped_to_zero=any(r.dropped_to_zero for r in reports), died=any(r.died for r in reports),
        knocked_out=any(r.knocked_out for r in reports),
        death_failures_added=sum(r.death_failures_added for r in reports), notes=notes,
        damage_type=" and ".join(dict.fromkeys(r.damage_type for r in reports if r.taken)),
    )


def character_attack(srd: Srd, attacker: Combatant, target: Combatant, weapon: str, *, within_5ft: bool,
                     ranged: bool, rng: Rng, nonlethal: bool = False, **context_kwargs) -> CombatAttack:
    require_can_act(attacker)
    if attacker.character is None:
        raise ActionError(f"{attacker.name} has no character sheet; use a monster action.")
    ctx = attack_context(attacker, target, within_5ft=within_5ft, ranged=ranged, **context_kwargs)
    res = weapon_attack(srd, attacker.character, weapon, target_ac=target.ac, rng=rng, mode=ctx.mode,
                        extra_parts=_exhaustion_parts(attacker), auto_crit=ctx.auto_crit)
    damage = None
    if res.hit:
        damage = apply_damage(target, res.damage, res.damage_type, critical=res.critical, nonlethal=nonlethal)
    return CombatAttack(attacker.id, target.id, res.weapon.display_name, res.roll, res.attack_bonus, res.hit,
                        res.critical, damage, ctx, ())


def _monster_action(srd: Srd, attacker: Combatant, action: str) -> dict:
    record = srd.monster(attacker.monster_index)
    attacks = [a for a in record.get("actions", []) if "attack_bonus" in a]
    key = normalize(action)
    for a in attacks:
        if normalize(a["name"]) == key:
            return a
    names = [a["name"] for a in attacks]
    close = difflib.get_close_matches(action, names, n=2, cutoff=0.5)
    hint = f" Did you mean: {', '.join(close)}?" if close else ""
    raise SrdLookupError(f"{attacker.name} has no attack called '{action}'. Its attacks: {', '.join(names)}.{hint}")


def monster_attack(srd: Srd, attacker: Combatant, target: Combatant, action: str, *, within_5ft: bool,
                   ranged: bool, rng: Rng, nonlethal: bool = False, **context_kwargs) -> CombatAttack:
    require_can_act(attacker)
    act = _monster_action(srd, attacker, action)
    ctx = attack_context(attacker, target, within_5ft=within_5ft, ranged=ranged, **context_kwargs)
    bonus = act["attack_bonus"] + d20_penalty(attacker)
    d20 = roll(DiceExpr(1, 20), rng, ctx.mode)
    hit = d20.natural == 20 or (d20.natural != 1 and d20.total + bonus >= target.ac)
    critical = hit and (d20.natural == 20 or ctx.auto_crit)
    reports: list[DamageReport] = []
    if hit:
        advantage_only = _ADVANTAGE_ONLY in act["desc"].lower()
        for i, entry in enumerate(act.get("damage", [])):
            if i > 0 and advantage_only and ctx.mode is not RollMode.ADVANTAGE:
                continue
            base = parse(str(entry["damage_dice"]))
            dmg = roll(base, rng, extra_dice=base.count if critical else 0)
            reports.append(apply_damage(target, max(0, dmg.total), entry["damage_type"]["index"],
                                        critical=critical, nonlethal=nonlethal, death_failure=not reports))
    riders = tuple(m.group(1).strip() for m in _RIDER.finditer(act["desc"])) if hit else ()
    return CombatAttack(attacker.id, target.id, act["name"], d20, bonus, hit, critical, _merge(reports, target),
                        ctx, riders)
