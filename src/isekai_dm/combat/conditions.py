"""The 15 conditions (SRD 5.2.1) and how they change rolls, with plain-language reasons."""
from __future__ import annotations

import difflib
from dataclasses import dataclass

from isekai_dm.combat.combatant import Combatant
from isekai_dm.rules.abilities import normalize_ability
from isekai_dm.rules.dice import RollMode, combine_modes
from isekai_dm.srd import SrdLookupError, normalize

CONDITIONS = (
    "blinded", "charmed", "deafened", "exhaustion", "frightened", "grappled", "incapacitated", "invisible",
    "paralyzed", "petrified", "poisoned", "prone", "restrained", "stunned", "unconscious",
)
IMPLIES = {
    "paralyzed": ("incapacitated",),
    "petrified": ("incapacitated",),
    "stunned": ("incapacitated",),
    "unconscious": ("incapacitated", "prone"),
}
_ATTACKER_DISADVANTAGE = ("blinded", "frightened", "poisoned", "prone", "restrained")
_TARGET_ADVANTAGE = ("blinded", "paralyzed", "petrified", "restrained", "stunned", "unconscious")
_AUTO_FAIL_STR_DEX = ("paralyzed", "petrified", "stunned", "unconscious")
_SPEED_ZERO = ("grappled", "paralyzed", "petrified", "restrained", "unconscious")
_AUTO_CRIT = ("paralyzed", "unconscious")


DUG_IN = "dug-in"           # Dig Deep: Exhaustion below level 6 does nothing


@dataclass(frozen=True)
class RollContext:
    mode: RollMode
    reasons: tuple[str, ...]
    auto_fail: bool = False
    auto_crit: bool = False


def normalize_condition(name: str) -> str:
    key = normalize(str(name))
    if key in CONDITIONS:
        return key
    close = difflib.get_close_matches(key, CONDITIONS, n=3, cutoff=0.5)
    hint = f" Did you mean: {', '.join(close)}?" if close else ""
    raise SrdLookupError(f"'{str(name).strip()}' is not a condition.{hint}")


def add_condition(c: Combatant, name: str) -> tuple[bool, str]:
    cond = normalize_condition(name)
    if cond in c.condition_immunities:
        return False, f"{c.name} is immune to {cond.title()}."
    if cond == "exhaustion":
        c.exhaustion += 1
        c.conditions.add("exhaustion")
        if c.exhaustion >= 6 and c.protected:
            c.exhaustion = 5
            return True, f"{c.name} stays at Exhaustion level 5 (tutorial characters can't die)."
        if c.exhaustion >= 6:
            c.dead, c.hp, c.stable = True, 0, False
            return True, f"{c.name} reaches Exhaustion level 6 and dies."
        return True, f"{c.name} is at Exhaustion level {c.exhaustion}."
    if cond == "prone" and cond not in c.conditions and c.fight is not None:
        firm = c.fight._stands_firm(c)
        if firm:
            return False, firm
    c.conditions.add(cond)
    c.direct_conditions.add(cond)
    c.conditions.update(IMPLIES.get(cond, ()))
    return True, f"{c.name} is {cond.title()}."


def remove_condition(c: Combatant, name: str) -> None:
    cond = normalize_condition(name)
    if cond == "exhaustion":
        c.exhaustion = max(0, c.exhaustion - 1)
        if c.exhaustion == 0:
            c.conditions.discard("exhaustion")
        return
    c.conditions.discard(cond)
    c.direct_conditions.discard(cond)
    for implied in IMPLIES.get(cond, ()):
        if implied == "prone":  # "When this condition ends, you remain Prone."
            continue
        still_implied = any(src in c.conditions for src, imps in IMPLIES.items() if implied in imps)
        if not still_implied and implied not in c.direct_conditions:
            c.conditions.discard(implied)


def d20_penalty(c: Combatant) -> int:
    return 0 if DUG_IN in c.effects else -2 * c.exhaustion


_HELD_STILL = {"hypnotized", "gift-rooted", "gift-statue"}     # Hypnotic Pattern, Heavy Shadow, Statue Breath


def effective_speed(c: Combatant, base: int) -> int:
    if any(x in c.conditions for x in _SPEED_ZERO) or c.effects & _HELD_STILL:
        return 0
    slow = 10 if "slowed" in c.effects else 0  # Slow mastery
    tired = 0 if DUG_IN in c.effects else 5 * c.exhaustion
    speed = max(0, base - tired - slow)
    for halving in ("halved", "slow-spell"):  # Stunning Strike, resisted; the Slow spell
        if halving in c.effects:
            speed //= 2
    return speed


def _context(adv: list[str], dis: list[str], **flags) -> RollContext:
    return RollContext(combine_modes(bool(adv), bool(dis)), tuple(adv + dis), **flags)


def attack_context(attacker: Combatant, target: Combatant, *, within_5ft: bool, ranged: bool,
                   attacker_grappled_by: str | None = None, help_from: str | None = None,
                   target_dodging: bool = False, advantage_from: tuple[str, ...] = (),
                   disadvantage_from: tuple[str, ...] = ()) -> RollContext:
    a, t = attacker.name, target.name
    adv: list[str] = [f"Advantage: {why}." for why in advantage_from]
    dis: list[str] = [f"Disadvantage: {why}." for why in disadvantage_from]
    for cond in _ATTACKER_DISADVANTAGE:
        if cond in attacker.conditions:
            dis.append(f"Disadvantage: {a} is {cond.title()}.")
    if "grappled" in attacker.conditions and attacker_grappled_by and attacker_grappled_by != target.id:
        dis.append(f"Disadvantage: {a} is Grappled and isn't attacking the grappler.")
    if "invisible" in attacker.conditions:
        adv.append(f"Advantage: {a} is Invisible.")
    if "sapped" in attacker.effects:
        dis.append(f"Disadvantage: {a} was hit by a Sap weapon.")
    for cond in _TARGET_ADVANTAGE:
        if cond in target.conditions:
            adv.append(f"Advantage: {t} is {cond.title()}.")
    if "invisible" in target.conditions:
        dis.append(f"Disadvantage: {t} is Invisible.")
    if "reckless" in target.effects:
        adv.append(f"Advantage: {t} is attacking recklessly.")
    if "staggered" in target.effects:
        adv.append(f"Advantage: {t} is still reeling from a Stunning Strike.")
    if "prone" in target.conditions:
        if within_5ft:
            adv.append(f"Advantage: {t} is Prone and {a} is within 5 feet.")
        else:
            dis.append(f"Disadvantage: {t} is Prone and {a} is more than 5 feet away.")
    if target_dodging and "incapacitated" not in target.conditions and effective_speed(target, target.speed) > 0:
        dis.append(f"Disadvantage: {t} is Dodging.")
    if ranged and within_5ft and "incapacitated" not in target.conditions:
        dis.append(f"Disadvantage: {a} is making a ranged attack within 5 feet of {t}.")
    if help_from:
        adv.append(f"Advantage: {help_from} is helping.")
    auto_crit = within_5ft and any(x in target.conditions for x in _AUTO_CRIT)
    return _context(adv, dis, auto_crit=auto_crit)


def save_context(c: Combatant, ability: str, *, dodging: bool = False, advantage_from: tuple[str, ...] = (),
                 disadvantage_from: tuple[str, ...] = ()) -> RollContext:
    ability = normalize_ability(ability)
    adv: list[str] = [f"Advantage: {why}." for why in advantage_from]
    dis: list[str] = [f"Disadvantage: {why}." for why in disadvantage_from]
    if ability in c.weak_saves:
        dis.append(f"Disadvantage: {c.name}'s Gift drawback.")
    if ability in ("str", "dex"):
        for cond in _AUTO_FAIL_STR_DEX:
            if cond in c.conditions:
                return RollContext(RollMode.NORMAL, (
                    f"{c.name} automatically fails Strength and Dexterity saving throws while {cond.title()}.",),
                    auto_fail=True)
    if ability == "dex" and "restrained" in c.conditions:
        dis.append(f"Disadvantage: {c.name} is Restrained.")
    if ability == "str" and "rage" in c.effects:
        adv.append(f"Advantage: {c.name} is raging.")
    if ability == "dex" and "barbarian-danger-sense" in c.features and "incapacitated" not in c.conditions:
        adv.append(f"Advantage: {c.name}'s Danger Sense.")
    if ability in ("dex", "con") and c.sheathed and "iaijutsu-breathing-technique" in c.features:
        adv.append(f"Advantage: {c.name}'s Breathing Technique, blade sheathed.")
    if ability == "dex" and dodging and "incapacitated" not in c.conditions and effective_speed(c, c.speed) > 0:
        adv.append(f"Advantage: {c.name} is Dodging.")
    return _context(adv, dis)


def check_context(c: Combatant, ability: str | None = None) -> RollContext:
    dis = [f"Disadvantage: {c.name} is {cond.title()}." for cond in ("frightened", "poisoned") if cond in c.conditions]
    adv = [f"Advantage: {c.name} is raging."] if ability == "str" and "rage" in c.effects else []
    return _context(adv, dis)
