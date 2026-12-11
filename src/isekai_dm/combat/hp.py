"""Damage, healing, Temporary Hit Points and death saving throws (SRD 5.2.1)."""
from __future__ import annotations

from dataclasses import dataclass

from isekai_dm.combat.combatant import Combatant
from isekai_dm.combat.conditions import add_condition, remove_condition
from isekai_dm.rules.dice import Rng


@dataclass(frozen=True)
class DamageReport:
    target_id: str
    raw: int
    taken: int
    absorbed_by_temp: int
    hp_after: int
    dropped_to_zero: bool
    died: bool
    knocked_out: bool
    death_failures_added: int
    notes: tuple[str, ...]
    damage_type: str = ""


@dataclass(frozen=True)
class DeathSaveResult:
    roll: int
    success: bool
    successes: int
    failures: int
    stable: bool
    died: bool
    regained_hp: bool


def _adjust(c: Combatant, amount: int, damage_type: str, notes: list[str]) -> int:
    kind = damage_type.strip().lower()
    if kind in c.immunities:
        notes.append(f"{c.name} is immune to {kind} damage.")
        return 0
    if kind in c.resistances:
        amount //= 2
        notes.append("resistant: halved")
    if kind in c.vulnerabilities:
        amount *= 2
        notes.append("vulnerable: doubled")
    return amount


def _fall(c: Combatant) -> None:
    c.hp = 0
    add_condition(c, "unconscious")


def _wake(c: Combatant) -> None:
    remove_condition(c, "unconscious")  # Prone remains
    c.death_successes = c.death_failures = 0
    c.stable = False


def _die(c: Combatant) -> None:
    c.dead = True
    c.hp = 0
    c.stable = False


def apply_damage(c: Combatant, amount: int, damage_type: str, *, critical: bool = False,
                 nonlethal: bool = False, death_failure: bool = True) -> DamageReport:
    """`death_failure=False` is for the second and later damage types of one attack: a single hit adds
    death-save failures once."""
    notes: list[str] = []

    def report(taken=0, absorbed=0, dropped=False, died=False, knocked=False, failures=0) -> DamageReport:
        return DamageReport(c.id, amount, taken, absorbed, c.hp, dropped, died, knocked, failures, tuple(notes),
                            damage_type.strip().lower())

    if c.dead:
        notes.append(f"{c.name} is already dead.")
        return report()
    if amount <= 0:
        notes.append("No damage.")
        return report()

    taken = _adjust(c, amount, damage_type, notes)
    absorbed = min(c.temp_hp, taken)
    c.temp_hp -= absorbed
    remaining = taken - absorbed
    if remaining <= 0:
        return report(taken, absorbed)

    if c.hp == 0:  # already down
        if c.protected or c.kind == "monster":
            return report(taken, absorbed)
        c.stable = False
        added = (2 if critical else 1) if death_failure else 0
        c.death_failures += added
        if remaining >= c.max_hp or c.death_failures >= 3:
            _die(c)
            return report(taken, absorbed, died=True, failures=added)
        return report(taken, absorbed, failures=added)

    overflow = remaining - c.hp
    if overflow < 0:
        c.hp -= remaining
        return report(taken, absorbed)

    if nonlethal:
        c.hp = 1
        add_condition(c, "unconscious")
        return report(taken, absorbed, knocked=True)
    if c.kind == "monster":
        _die(c)
        return report(taken, absorbed, dropped=True, died=True)
    if overflow >= c.max_hp and not c.protected:
        _die(c)
        return report(taken, absorbed, dropped=True, died=True)
    _fall(c)
    if c.protected:
        c.stable = True
    return report(taken, absorbed, dropped=True)


def heal(c: Combatant, amount: int) -> int:
    if c.dead or amount <= 0:
        return 0
    gained = min(amount, c.max_hp - c.hp)
    if gained <= 0:
        return 0
    was_down = c.hp == 0
    c.hp += gained
    if was_down:
        _wake(c)
    return gained


def grant_temp_hp(c: Combatant, amount: int) -> int:
    if not c.dead and amount > c.temp_hp:
        c.temp_hp = amount
    return c.temp_hp


def death_save(c: Combatant, rng: Rng) -> DeathSaveResult:
    if c.dead or c.hp > 0 or c.stable or c.protected or c.kind != "character":
        raise ValueError(f"{c.name} doesn't need to make a death saving throw.")
    roll = rng.randint(1, 20)
    regained = False
    if roll == 20:
        c.hp = 1
        _wake(c)
        regained = True
    elif roll == 1:
        c.death_failures += 2
    elif roll >= 10:
        c.death_successes += 1
    else:
        c.death_failures += 1
    successes, failures = c.death_successes, c.death_failures
    if c.death_failures >= 3:
        _die(c)
    elif c.death_successes >= 3:
        c.stable = True
        c.death_successes = c.death_failures = 0
    return DeathSaveResult(roll, roll >= 10, successes, failures, c.stable, c.dead, regained)


def stabilize(c: Combatant) -> None:
    if not c.dead and c.hp == 0:
        c.stable = True
        c.death_successes = c.death_failures = 0
