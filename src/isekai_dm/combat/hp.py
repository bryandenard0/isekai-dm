"""Damage, healing, Temporary Hit Points and death saving throws (SRD 5.2.1)."""
from __future__ import annotations

from dataclasses import dataclass

from isekai_dm.combat import ActionError
from isekai_dm.combat.blessings import bless_roll
from isekai_dm.combat.combatant import Combatant
from isekai_dm.combat.conditions import add_condition, remove_condition
from isekai_dm.gifts.library import holds
from isekai_dm.gifts.model import growth_steps
from isekai_dm.rules import gear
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


def _adjust(c: Combatant, amount: int, damage_type: str, notes: list[str], pierce: bool = False) -> int:
    kind = damage_type.strip().lower()
    if kind in c.immunities:
        notes.append(f"{c.name} is immune to {kind} damage.")
        return 0
    if c.fight is not None and amount and c.fight._struck_out(kind):
        notes.append(f"{kind.title()} is struck from the book: it harms no one.")
        return 0
    if kind in c.resistances and not pierce:
        amount //= 2
        notes.append("resistant: halved")
    elif c.fight is not None and c.fight._takes_half(c):
        amount //= 2
        notes.append("their Gift: halved")
    if c.fight is not None and amount and c.fight._weathered(c, kind):
        amount //= 2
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
                 nonlethal: bool = False) -> DamageReport:
    return apply_hit(c, [(amount, damage_type)], critical=critical, nonlethal=nonlethal)


def apply_hit(c: Combatant, parts: list[tuple[int, str]], *, critical: bool = False,
              nonlethal: bool = False, pierce: bool = False) -> DamageReport:
    """Apply one hit's damage (one or more damage types) as a single damage event."""
    notes: list[str] = []
    raw = sum(max(0, amount) for amount, _ in parts)
    types = " and ".join(dict.fromkeys(t.strip().lower() for amount, t in parts if amount > 0))

    def report(taken=0, absorbed=0, dropped=False, died=False, knocked=False, failures=0, kinds=types):
        return DamageReport(c.id, raw, taken, absorbed, c.hp, dropped, died, knocked, failures, tuple(notes), kinds)

    if c.dead:
        notes.append(f"{c.name} is already dead.")
        return report()
    if raw <= 0:
        notes.append("No damage.")
        return report()

    by_type: dict[str, int] = {}  # one total per damage type, then Resistance/Vulnerability once per type
    for amount, kind in parts:
        key = kind.strip().lower()
        by_type[key] = by_type.get(key, 0) + max(0, amount)
    taken_by_type = [(_adjust(c, amount, kind, notes, pierce), kind) for kind, amount in by_type.items()]
    taken = sum(t for t, _ in taken_by_type)
    kinds = " and ".join(dict.fromkeys(k for t, k in taken_by_type if t > 0)) or types
    absorbed = min(c.temp_hp, taken)
    c.temp_hp -= absorbed
    remaining = taken - absorbed
    if c.fight is not None and c.hp > 0:
        spared = c.fight._debt_of_ash(c, remaining) or c.fight._not_yet_fallen(c, remaining)
        taken, remaining = taken - spared, remaining - spared
    if remaining <= 0:
        return report(taken, absorbed, kinds=kinds)

    if c.hp == 0:  # already down
        if c.protected or c.kind == "monster":
            return report(taken, absorbed, kinds=kinds)
        c.stable = False
        added = 2 if critical and holds(c.character, "possums-mercy") is None else 1
        c.death_failures += added
        if remaining >= c.max_hp or c.death_failures >= 3:
            _die(c)
            return report(taken, absorbed, died=True, failures=added, kinds=kinds)
        return report(taken, absorbed, failures=added, kinds=kinds)

    overflow = remaining - c.hp
    if overflow < 0:
        c.hp -= remaining
        return report(taken, absorbed, kinds=kinds)

    if nonlethal:
        c.hp = 1
        c.knocked_out = True
        add_condition(c, "unconscious")
        return report(taken, absorbed, knocked=True, kinds=kinds)
    if c.kind == "monster" and not c.protected:
        _die(c)
        return report(taken, absorbed, dropped=True, died=True, kinds=kinds)
    if overflow >= c.max_hp and not c.protected:
        _die(c)
        return report(taken, absorbed, dropped=True, died=True, kinds=kinds)
    _fall(c)
    if c.protected:
        c.stable = True
    return report(taken, absorbed, dropped=True, kinds=kinds)


def collapse(c: Combatant, *, nonlethal: bool = False) -> DamageReport:
    """Someone who should have fallen already falls now (Not Yet)."""
    if nonlethal:
        c.hp, c.knocked_out = 1, True
        add_condition(c, "unconscious")
    else:
        _fall(c)
        c.stable = c.protected
    return DamageReport(c.id, 0, 0, 0, c.hp, not nonlethal, False, nonlethal, 0, ())


def heal(c: Combatant, amount: int) -> int:
    if c.dead or amount <= 0:
        return 0
    gained = min(amount, c.max_hp - c.hp)
    if gained <= 0:
        return 0
    was_down = c.hp == 0 or c.knocked_out
    c.hp += gained
    if was_down:
        c.knocked_out = False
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
    if roll <= 9 and gear.PERIAPT in gear.active(c.character):
        roll = 10
    grace = rng.randint(1, 4) if "street-grace" in c.effects else 0       # Street Blessing helps every save
    grace += bless_roll(c, rng)
    c.last_d20 = roll
    if holds(c.character, "possums-mercy"):
        grace += growth_steps(c.character.level)
    regained = False
    if roll == 20:
        c.hp = 1
        _wake(c)
        regained = True
    elif roll == 1:
        c.death_failures += 2
    elif roll + grace >= 10:
        c.death_successes += 1
    else:
        c.death_failures += 1
    successes, failures = c.death_successes, c.death_failures
    if c.death_failures >= 3:
        _die(c)
    elif c.death_successes >= 3:
        c.stable = True
        c.death_successes = c.death_failures = 0
    return DeathSaveResult(roll, roll != 1 and roll + grace >= 10, successes, failures, c.stable, c.dead, regained)


REVIVIFY_ROUNDS = 10   # one minute


def check_revivify(c: Combatant, now_round: int, *, diamond: bool) -> None:
    """Raise ActionError if Revivify can't bring this creature back."""
    if c.left:
        raise ActionError(f"{c.name} has run off.")
    if not c.dead:
        raise ActionError(f"{c.name} isn't dead.")
    if c.died_round is None or now_round - c.died_round > REVIVIFY_ROUNDS:
        raise ActionError("Too late: Revivify works within a minute of death.")
    if not diamond:
        raise ActionError("Revivify needs a diamond worth 300 gp, and it's used up.")


def revivify(c: Combatant, now_round: int, *, diamond: bool) -> None:
    """Revivify (SRD 5.2.1): a creature that died within the last minute returns with 1 Hit Point. The diamond
    (300+ GP) is consumed; the caller spends it."""
    check_revivify(c, now_round, diamond=diamond)
    c.dead, c.died_round, c.hp = False, None, 1
    _wake(c)


def stabilize(c: Combatant) -> None:
    if not c.dead and c.hp == 0:
        c.stable = True
        c.death_successes = c.death_failures = 0
