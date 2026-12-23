"""Casting a spell in a fight: spell attacks, saving throws, healing and automatic damage."""
from __future__ import annotations

from dataclasses import dataclass, replace

from isekai_dm.combat.blessings import bless_reason, bless_roll
from isekai_dm.combat.casting import casting_numbers, spell_save_edges
from isekai_dm.combat.combatant import Combatant, SaveResult, combatant_save
from isekai_dm.combat.conditions import add_condition, attack_context, d20_penalty
from isekai_dm.combat.hex import HEX_DICE, HEX_TYPE
from isekai_dm.combat.hp import DamageReport, apply_hit, heal
from isekai_dm.rules import gear
from isekai_dm.rules.abilities import modifier
from isekai_dm.rules.dice import DiceExpr, Rng, RollResult, parse, roll
from isekai_dm.rules.invocations import has_invocation
from isekai_dm.rules.resolve import rescue_roll
from isekai_dm.srd import Srd
from isekai_dm.srd.spell_profiles import SpellProfile, damage_dice, projectile_count


@dataclass(frozen=True)
class TargetOutcome:
    target_id: str
    hit: bool | None
    critical: bool
    save: SaveResult | None
    damage: DamageReport | None
    healed: int
    conditions: tuple[str, ...]
    notes: tuple[str, ...]
    attack_roll: RollResult | None = None
    attack_bonus: int = 0
    target_ac: int | None = None
    rescue: int = 0  # Bardic Inspiration added to this attack roll after a miss


@dataclass(frozen=True)
class SpellResult:
    caster_id: str
    spell: SpellProfile
    slot_level: int  # 0 for cantrips
    outcomes: tuple[TargetOutcome, ...]
    damage_roll: RollResult | None
    concentration_started: bool
    concentration_ended: str | None  # index of a concentration spell this casting replaced
    notes: tuple[str, ...]
    dc: int | None = None
    again: bool = False  # a spell already up, called on again with no new slot
    free: bool = False   # a class feature paid for it, not a slot
    innate: bool = False  # a monster's own spell: no slots at all


DISCIPLE_OF_LIFE = "life-disciple-of-life"
POTENT_CANTRIP = "evoker-potent-cantrip"
DOES_NOT_SLEEP = "doesn't sleep, and succeeds automatically."
POTENT_NOTE = "Potent Cantrip: half damage."


PUSHABLE = ("Tiny", "Small", "Medium", "Large")


def _size(srd: Srd, c: Combatant) -> str:
    return srd.monster(c.monster_index).get("size", "Medium") if c.monster_index else "Medium"


def _empower(dmg: RollResult, count: int, rng: Rng) -> tuple[RollResult, int]:
    """Empowered Spell: reroll up to `count` of the lowest damage dice that rolled under the die's average."""
    sides = dmg.expr.sides
    rolls = list(dmg.kept)
    low = sorted((v, i) for i, v in enumerate(rolls) if v < (sides + 1) / 2)[:count]
    for _, i in low:
        rolls[i] = roll(DiceExpr(1, sides), rng).total
    total = sum(rolls) + dmg.modifier
    return replace(dmg, rolls=tuple(rolls), kept=tuple(rolls), total=total), len(low)


def _damage_roll(srd: Srd, caster: Combatant, p: SpellProfile, slot: int, rng: Rng, *, critical: bool = False,
                 item_level: int | None = None) -> RollResult:
    n = casting_numbers(srd, caster, p.index, item_level)
    expr = parse(damage_dice(p, slot_level=slot, character_level=n.level))
    if p.add_mod:
        expr = DiceExpr(expr.count, expr.sides, expr.modifier + n.modifier)
    return roll(expr, rng, extra_dice=expr.count if critical else 0)


def resolve_spell(srd: Srd, caster: Combatant, p: SpellProfile, targets: list[Combatant], *, slot: int, rng: Rng,
                  within_5ft: bool = False, dodging: dict[str, bool] | None = None,
                  nonlethal: bool = False, with_slot: bool | None = None, rescue_die: str | None = None,
                  dc_bonus: int = 0, advantage_from: tuple[str, ...] = (), disadvantage_from: tuple[str, ...] = (),
                  careful: frozenset[str] = frozenset(),
                  heightened: str | None = None, empowered: int = 0, seeking: bool = False,
                  transmute: str | None = None, cover_bonus: dict[str, int] | None = None,
                  target_advantage: dict[str, tuple[str, ...]] | None = None,
                  target_disadvantage: dict[str, tuple[str, ...]] | None = None,
                  save_bonus: dict[str, tuple[int, str]] | None = None, hexed: str | None = None,
                  rescue_dice: dict[str, str] | None = None,
                  item_level: int | None = None) -> tuple[list[TargetOutcome], RollResult | None, list[str], int | None]:
    """Roll and apply one casting. Returns (outcomes, shared damage roll, notes, save DC)."""
    dodging = dodging or {}
    ch, numbers = caster.character, casting_numbers(srd, caster, p.index, item_level)
    outcomes: list[TargetOutcome] = []
    notes: list[str] = []
    shared: RollResult | None = None
    dc: int | None = None
    damage_type = transmute or p.damage_type or ""

    agonizing = modifier(ch.ability_scores["cha"]) if ch and has_invocation(ch, "agonizing-blast", p.index) else 0
    agonizing_note = (f"Agonizing Blast: +{agonizing} damage.",) if agonizing else ()
    repelling = ch is not None and has_invocation(ch, "repelling-blast", p.index)

    def damage(critical: bool = False) -> RollResult:
        dmg = _damage_roll(srd, caster, p, slot, rng, critical=critical, item_level=item_level)
        if agonizing:
            dmg = replace(dmg, modifier=dmg.modifier + agonizing, total=dmg.total + agonizing)
        if empowered:
            dmg, n = _empower(dmg, empowered, rng)
            if n and not any(x.startswith("Empowered Spell") for x in notes):
                notes.append(f"Empowered Spell: rerolled {n} {'die' if n == 1 else 'dice'}.")
        return dmg

    potent = p.level == 0 and POTENT_CANTRIP in caster.features  # Evoker: half damage on a miss or a save

    if p.kind == "attack":
        base_bonus = numbers.attack_bonus + d20_penalty(caster)
        for i in range(projectile_count(p, slot_level=slot, character_level=numbers.level)):
            target = targets[i % len(targets)]
            ctx = attack_context(caster, target, within_5ft=within_5ft, ranged=p.attack == "ranged",
                                 target_dodging=dodging.get(target.id, False),
                                 advantage_from=advantage_from + (target_advantage or {}).get(target.id, ()),
                                 disadvantage_from=disadvantage_from + (target_disadvantage or {}).get(target.id, ()))
            ac = target.ac + (cover_bonus or {}).get(target.id, 0)
            blessed = bless_roll(caster, rng)
            bonus = base_bonus + blessed
            d20 = roll(DiceExpr(1, 20), rng, ctx.mode)
            hit = d20.natural == 20 or (d20.natural != 1 and d20.total + bonus >= ac)
            if not hit and seeking:  # Seeking Spell: reroll the first missed attack; the new roll stands
                seeking = False
                d20 = roll(DiceExpr(1, 20), rng, ctx.mode)
                hit = d20.natural == 20 or (d20.natural != 1 and d20.total + bonus >= ac)
                notes.append("Seeking Spell: rerolled a missed attack.")
            rescue = 0
            if not hit and d20.natural != 1 and rescue_die:  # Bardic Inspiration, spent once
                rescue = rescue_roll(rescue_die, rng)
                rescue_die = None
                hit = d20.total + bonus + rescue >= ac
            target.effects.discard("staggered")  # Stunning Strike, resisted: only the next attack roll
            critical = (hit and (d20.natural == 20 or ctx.auto_crit)
                        and gear.ADAMANTINE not in gear.active(target.character))
            report = None
            reasons = ctx.reasons + bless_reason(blessed)
            wand = gear.spell_attack_bonus(ch) if ch else 0
            if wand:
                reasons = (*reasons, f"Wand of the War Mage: +{wand} to hit.")
            if hit:
                dmg = damage(critical)
                parts = [(max(0, dmg.total), damage_type)]
                reasons = (*reasons, *agonizing_note)
                if target.id == hexed:
                    curse = parse(HEX_DICE)
                    parts.append((roll(curse, rng, extra_dice=curse.count if critical else 0).total, HEX_TYPE))
                    reasons = (*reasons, f"Hex: +{parts[-1][0]} {HEX_TYPE} damage.")
                report = apply_hit(target, parts, critical=critical, nonlethal=nonlethal)
                if repelling and _size(srd, target) in PUSHABLE:
                    reasons = (*reasons, f"{target.name} is pushed 10 feet away.")
            elif potent and p.dice:
                dmg = _damage_roll(srd, caster, p, slot, rng, item_level=item_level)
                report = apply_hit(target, [(max(0, dmg.total) // 2, damage_type)], nonlethal=nonlethal)
                reasons = (*reasons, POTENT_NOTE)
            outcomes.append(TargetOutcome(target.id, hit, critical, None, report, 0, (), reasons, d20,
                                          bonus + rescue, ac, rescue))
    elif p.kind == "save":
        dc = numbers.dc + dc_bonus
        if p.dice:
            shared = damage()
        for target in targets:
            if target.id in careful:  # Careful Spell: an automatic success, and no half damage
                save = SaveResult(target.id, p.save_ability, dc, None, 0, True, False,
                                  (f"Careful Spell: {target.name} succeeds automatically.",))
                outcomes.append(TargetOutcome(target.id, None, False, save, None, 0, (), save.reasons))
                continue
            helps, sleepless = spell_save_edges(srd, target, p)
            if sleepless:
                save = SaveResult(target.id, p.save_ability, dc, None, 0, True, False,
                                  (f"{target.name} {DOES_NOT_SLEEP}",))
                outcomes.append(TargetOutcome(target.id, None, False, save, None, 0, (), save.reasons))
                continue
            hard = ("Heightened Spell",) if target.id == heightened else ()
            extra, why = (save_bonus or {}).get(target.id, (0, ""))
            save = combatant_save(target, p.save_ability, dc, rng, dodging=dodging.get(target.id, False),
                                  advantage_from=helps, rescue_die=(rescue_dice or {}).get(target.id),
                                  disadvantage_from=hard, bonus=extra, bonus_from=(why,) if why else (),
                                  damage_type=damage_type or None)
            report, added, target_notes = None, [], list(save.reasons)
            amount = 0
            if shared is not None:
                amount = shared.total if not save.success else (shared.total // 2 if p.half_on_success else 0)
                if save.success and potent and not p.half_on_success:
                    amount = shared.total // 2
                    target_notes.append(POTENT_NOTE)
            if amount > 0:
                report = apply_hit(target, [(amount, damage_type)], nonlethal=nonlethal)
                target_notes += agonizing_note
            if not save.success and not target.dead:
                for cond in p.conditions_on_fail:
                    ok, message = add_condition(target, cond)
                    target_notes.append(message)
                    if ok:
                        added.append(cond)
            outcomes.append(TargetOutcome(target.id, None, False, save, report, 0, tuple(added), tuple(target_notes)))
    elif p.kind == "heal":
        shared = _damage_roll(srd, caster, p, slot, rng, item_level=item_level)
        slotted = slot > 0 if with_slot is None else with_slot
        disciple = 2 + slot if slotted and DISCIPLE_OF_LIFE in caster.features else 0
        for target in targets:
            if target.dead:
                outcomes.append(TargetOutcome(target.id, None, False, None, None, 0, (), (f"{target.name} is dead.",)))
                continue
            if target.hp >= target.max_hp:
                outcomes.append(TargetOutcome(target.id, None, False, None, None, 0, (),
                                              (f"{target.name} is already at full HP.",)))
                continue
            bonus = (f"Disciple of Life: +{disciple} HP.",) if disciple else ()
            outcomes.append(TargetOutcome(target.id, None, False, None, None, heal(target, shared.total + disciple),
                                          (), bonus))
    elif p.kind == "auto_damage":
        for i in range(projectile_count(p, slot_level=slot, character_level=numbers.level)):
            target = targets[i % len(targets)]
            if p.index == "magic-missile" and gear.BROOCH in gear.active(target.character):
                outcomes.append(TargetOutcome(target.id, False, False, None, None, 0, (),
                                              (f"{target.name}'s Brooch of Shielding stops the dart.",)))
                continue
            dmg = _damage_roll(srd, caster, p, slot, rng, item_level=item_level)
            report = apply_hit(target, [(max(0, dmg.total), damage_type)], nonlethal=nonlethal)
            outcomes.append(TargetOutcome(target.id, True, False, None, report, 0, (), ()))
    notes.append(p.rules_text)  # the DM narrates whatever the engine doesn't apply
    return outcomes, shared, notes, dc
