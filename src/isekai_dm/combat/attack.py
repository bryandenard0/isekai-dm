"""Attacks in a fight: conditions decide the roll mode, the rules core rolls, damage is applied."""
from __future__ import annotations

import difflib
import re
from collections.abc import Callable
from dataclasses import dataclass, replace

from isekai_dm.combat import ActionError
from isekai_dm.combat.blessings import bless_reason, bless_roll
from isekai_dm.combat.combatant import Combatant, stat_block
from isekai_dm.combat.conditions import RollContext, attack_context, d20_penalty
from isekai_dm.combat.hp import DamageReport, apply_hit
from isekai_dm.rules import gear
from isekai_dm.rules.dice import DiceExpr, Rng, RollMode, RollResult, combine_modes, parse, roll
from isekai_dm.rules.resolve import rescue_roll, weapon_attack
from isekai_dm.srd import Srd, SrdLookupError, normalize

SAVAGE = "Savage Attacker"
_RIDER = re.compile(r",\s*and (the target [^.]+)\.", re.IGNORECASE)
_DICE_IN_TEXT = re.compile(r"\(\s*\d+d\d+(?:\s*[+\u2212-]\s*\d+)?\s*\)\s+[A-Za-z]+\s+damage", re.IGNORECASE)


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
    notes: tuple[str, ...] = ()
    extra: tuple[tuple[str, int, str], ...] = ()  # (label, damage, type) from features, e.g. Sneak Attack
    weapon_index: str | None = None
    ability_mod: int = 0
    rescue: int = 0  # Bardic Inspiration added after a miss
    mirrored: int = 0  # Mirror Wound: what the extra dice of a Critical Hit would have dealt

    @property
    def rescue_used(self) -> bool:
        return self.rescue > 0


@dataclass(frozen=True)
class AttackMods:
    """What class features change about one attack. Built by combat.class_features.attack_modifiers."""
    extra_parts: tuple[tuple[str, int], ...] = ()
    crit_on: int = 20
    great_weapon: bool = False
    twice: str = SAVAGE  # what rolls them twice
    savage: bool = False  # Savage Attacker is ready: roll the weapon's dice twice
    advantage: tuple[str, ...] = ()
    disadvantage: tuple[str, ...] = ()
    extra_damage: tuple[tuple[str, str, str | None], ...] = ()  # (label, dice, type; None = the weapon's)
    flat_damage: tuple[tuple[str, int], ...] = ()
    add_ability_to_damage: bool = True
    notes: tuple[str, ...] = ()
    sneak_dice: str | None = None  # Sneak Attack dice, if the weapon and the turn allow it
    martial_arts: str | None = None  # Monk Martial Arts die, when Martial Arts applies to this attack
    weapon_die: str | None = None    # a better damage die for this weapon (Iai Blade, Fisticuffs)
    max_damage: bool = False         # every damage die shows its highest number (Haymaker)
    damage_type: str | None = None   # replaces the weapon's damage type (Sacred Weapon's Radiant)
    ally_adjacent: bool = False    # an ally (not Incapacitated) is within 5 feet of the target
    rescue_die: str | None = None  # a held Bardic Inspiration die, added only after a miss


def with_mods(ctx: RollContext, mods: AttackMods) -> RollContext:
    """Fold feature Advantage/Disadvantage into a condition-based roll context."""
    reasons = ctx.reasons + mods.advantage + mods.disadvantage
    adv = any(r.startswith("Advantage") for r in reasons)
    dis = any(r.startswith("Disadvantage") for r in reasons)
    return RollContext(combine_modes(adv, dis), reasons, ctx.auto_fail, ctx.auto_crit)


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


def _clause_end(text: str, start: int, limit: int) -> int:
    ends = [i for i in (text.find(".", start), text.find("\u2014", start)) if i != -1]
    return min([limit, *ends])


def _sentence_at(text: str, pos: int) -> str:
    start = text.rfind(". ", 0, pos)
    end = text.find(".", pos)
    return text[start + 2 if start != -1 else 0: end + 1 if end != -1 else len(text)].strip()


def _select_damage(act: dict, attacker: Combatant, target: Combatant, mode: RollMode) -> tuple[list[dict], list[str]]:
    """Pick which damage entries one hit deals, from the wording of the action's Hit: clause.

    "plus X" adds X; "or X if <condition>" replaces the first entry when the condition holds (Bloodied
    attacker, Advantage, Grappled target); damage in a later sentence (a charge, an attach, a failed save)
    is not part of the hit and is returned as rider text for the DM.
    """
    entries = act.get("damage", [])
    desc = act["desc"]
    hit_at = desc.find("Hit:")
    found = [m for m in _DICE_IN_TEXT.finditer(desc) if m.start() > hit_at]
    if not entries:
        return [], []
    if len(found) != len(entries):
        return [entries[0]], ["Extra damage in this attack's description isn't automated."]
    chosen = [0]
    riders: list[str] = []
    for i in range(1, len(entries)):
        connector = desc[found[i - 1].end():found[i].start()].lower()
        limit = found[i + 1].start() if i + 1 < len(found) else len(desc)
        tail = desc[found[i].end():_clause_end(desc, found[i].end(), limit)].lower()
        if ". " in connector or "instead" in tail:
            riders.append(f"Not automated: {_sentence_at(desc, found[i].start())}")
        elif re.search(r"\bor\b", connector):
            holds = (("bloodied" in tail and attacker.bloodied)
                     or ("advantage" in tail and mode is RollMode.ADVANTAGE)
                     or ("grappled" in tail and "grappled" in target.conditions))
            if holds:
                chosen[0] = i
        elif "plus" in connector:
            if re.search(r"\bif\b", tail):
                if "advantage" in tail and mode is RollMode.ADVANTAGE:
                    chosen.append(i)
                elif "advantage" not in tail:
                    riders.append(f"Not automated: {_sentence_at(desc, found[i].start())}")
            else:
                chosen.append(i)
        else:
            riders.append(f"Not automated: {_sentence_at(desc, found[i].start())}")
    return [entries[i] for i in chosen], riders


def character_attack(srd: Srd, attacker: Combatant, target: Combatant, weapon: str, *, within_5ft: bool,
                     ranged: bool, rng: Rng, nonlethal: bool = False, two_handed: bool = False,
                     mods: AttackMods | None = None, damage_hook: DamageHook | None = None,
                     attack_hook: AttackHook | None = None, cover_bonus: int = 0, d20_hook=None, crit_hook=None,
                     sure: frozenset[int] = frozenset(), pierce: bool = False, **context_kwargs) -> CombatAttack:
    require_can_act(attacker)
    if attacker.character is None:
        raise ActionError(f"{attacker.name} has no character sheet; use a monster action.")
    mods = mods or AttackMods()
    ctx = with_mods(attack_context(attacker, target, within_5ft=within_5ft, ranged=ranged, **context_kwargs), mods)
    extra_damage = mods.extra_damage
    if mods.sneak_dice and (ctx.mode is RollMode.ADVANTAGE
                            or (mods.ally_adjacent and ctx.mode is not RollMode.DISADVANTAGE)):
        extra_damage = (*extra_damage, ("Sneak Attack", mods.sneak_dice, None))
    blessed = bless_roll(attacker, rng)
    ctx = replace(ctx, reasons=ctx.reasons + bless_reason(blessed))
    res = weapon_attack(srd, attacker.character, weapon, target_ac=target.ac + cover_bonus, rng=rng, mode=ctx.mode,
                        two_handed=two_handed, extra_parts=(_exhaustion_parts(attacker) + mods.extra_parts
                                                              + (("Bless", blessed),) * bool(blessed)),
                        auto_crit=ctx.auto_crit, crit_on=mods.crit_on, great_weapon=mods.great_weapon, savage=mods.savage,
                        add_ability_to_damage=mods.add_ability_to_damage, extra_damage=extra_damage,
                        flat_damage=mods.flat_damage, martial_arts=mods.martial_arts,
                        damage_type=mods.damage_type, rescue_die=mods.rescue_die, attack_hook=attack_hook,
                        weapon_die=mods.weapon_die, max_damage=mods.max_damage, d20_hook=d20_hook,
                        crit_hook=crit_hook, sure=sure, no_crit=gear.ADAMANTINE in gear.active(target.character))
    damage = None
    hook_notes: list[str] = []
    if res.savage:
        a, b = res.savage
        hook_notes.append(f"{mods.twice}: rolled {a} and {b}, kept {max(a, b)}.")
    if res.hit:
        parts = [(res.damage, res.damage_type)] + [(n, kind) for _, n, kind in res.extra]
        if damage_hook is not None:
            parts, more = damage_hook(parts)
            hook_notes += more
        damage = apply_hit(target, parts, critical=res.critical, nonlethal=nonlethal, pierce=pierce)
    return CombatAttack(attacker.id, target.id, res.weapon.display_name, res.roll, res.attack_bonus, res.hit,
                        res.critical, damage, ctx, (), mods.notes + tuple(hook_notes), res.extra,
                        res.weapon.rules_index,
                        res.parts[0][1], res.rescue, res.mirrored)


def _monster_action(srd: Srd, attacker: Combatant, action: str, beast: str | None = None) -> dict:
    record = srd.monster(beast) if beast else stat_block(srd, attacker)
    attacks = [a for a in record.get("actions", []) if "attack_bonus" in a]
    key = normalize(action)
    for a in attacks:
        if normalize(a["name"]) == key:
            return a
    names = [a["name"] for a in attacks]
    close = difflib.get_close_matches(action, names, n=2, cutoff=0.5)
    hint = f" Did you mean: {', '.join(close)}?" if close else ""
    raise SrdLookupError(f"{attacker.name} has no attack called '{action}'. Its attacks: {', '.join(names)}.{hint}")


DamageHook = Callable[[list[tuple[int, str]]], tuple[list[tuple[int, str]], list[str]]]
AttackHook = Callable[[int], int]  # called with the total of an attack that would hit; returns the new total


def monster_attack(srd: Srd, attacker: Combatant, target: Combatant, action: str, *, within_5ft: bool,
                   ranged: bool, rng: Rng, nonlethal: bool = False, damage_hook: DamageHook | None = None,
                   attack_hook: AttackHook | None = None, beast: str | None = None, cover_bonus: int = 0,
                   d20_hook=None, crit_hook=None, sure: frozenset[int] = frozenset(), pierce: bool = False,
                   extra_damage: tuple = (), flat_damage: tuple[tuple[str, int], ...] = (),
                   rescue_die: str | None = None, **context_kwargs) -> CombatAttack:
    """An attack from a stat block: the monster's own, or `beast`'s (a Druid in Wild Shape)."""
    require_can_act(attacker)
    act = _monster_action(srd, attacker, action, beast)
    ctx = attack_context(attacker, target, within_5ft=within_5ft, ranged=ranged, **context_kwargs)
    blessed = bless_roll(attacker, rng)
    ctx = replace(ctx, reasons=ctx.reasons + bless_reason(blessed))
    bonus = act["attack_bonus"] + d20_penalty(attacker) + blessed
    d20 = roll(DiceExpr(1, 20), rng, ctx.mode)
    ac = target.ac + cover_bonus

    def lands(r: RollResult) -> bool:
        return r.natural == 20 or r.natural in sure or (r.natural != 1 and r.total + bonus >= ac)
    if d20_hook is not None:
        d20 = d20_hook(d20, lands, lambda: roll(DiceExpr(1, 20), rng, ctx.mode))
    rescue = 0
    if rescue_die and not lands(d20) and d20.natural != 1:     # Bardic Inspiration
        rescue = rescue_roll(rescue_die, rng)
        bonus += rescue
    hit = lands(d20)
    if hit and d20.natural != 20 and attack_hook is not None:  # a natural 20 can't be talked down
        bonus = attack_hook(d20.total + bonus) - d20.total
        hit = d20.natural == 20 or d20.total + bonus >= ac
    critical = hit and (d20.natural == 20 or ctx.auto_crit) and gear.ADAMANTINE not in gear.active(target.character)
    undone = critical and crit_hook is not None and crit_hook()
    critical = critical and not undone
    mirrored = 0
    extra: list[tuple[str, int, str]] = []
    damage = None
    extra_riders: list[str] = []
    hook_notes: list[str] = []
    if hit:
        chosen, extra_riders = _select_damage(act, attacker, target, ctx.mode)
        parts = []
        for entry in chosen:
            base = parse(str(entry["damage_dice"]))
            dmg = roll(base, rng, extra_dice=base.count if critical else 0)
            parts.append((max(0, dmg.total), entry["damage_type"]["index"]))
            mirrored += roll(DiceExpr(base.count, base.sides), rng).total if undone else 0
        own = parts[0][1] if parts else ""
        for label, dice, kind in extra_damage:
            e = parse(dice)
            extra.append((label, roll(e, rng, extra_dice=e.count if critical else 0).total, kind or own))
        extra += [(label, n, own) for label, n in flat_damage]
        parts += [(n, kind) for _, n, kind in extra]
        if damage_hook is not None:
            parts, hook_notes = damage_hook(parts)
        damage = apply_hit(target, parts, critical=critical, nonlethal=nonlethal, pierce=pierce)
    riders = tuple(m.group(1).strip() for m in _RIDER.finditer(act["desc"])) + tuple(extra_riders) if hit else ()
    return CombatAttack(attacker.id, target.id, act["name"], d20, bonus, hit, critical, damage, ctx, riders,
                        tuple(hook_notes), tuple(extra), rescue=rescue, mirrored=mirrored)
