"""Class features in a fight: the attack hook every feature plugs into, and per-class actions on Encounter."""
from __future__ import annotations

from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import AttackMods
from isekai_dm.combat.combatant import Combatant
from isekai_dm.combat.hp import heal
from isekai_dm.rules.dice import DiceExpr, roll
from isekai_dm.rules.features import RESOURCES, spend, uses_left
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.srd import Srd

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Encounter

__all__ = ["AttackMods", "ClassFeatures", "attack_modifiers"]


def _props(record: dict) -> set[str]:
    return {p["index"] for p in record.get("properties", [])}


def _is_melee(record: dict) -> bool:
    return "melee-weapons" in {c["index"] for c in record.get("equipment_categories", [])}


def attack_modifiers(enc: Encounter, srd: Srd, attacker: Combatant, target: Combatant, weapon: str, *,
                     ranged: bool, two_handed: bool) -> AttackMods:
    """Everything an attacker's features change about one weapon attack."""
    f = attacker.features
    ch = attacker.character
    record = srd.equipment(resolve_weapon(srd, weapon).rules_index)
    props = _props(record)
    extra_parts: list[tuple[str, int]] = []
    crit_on = 20
    great_weapon = False
    if "champion-improved-critical" in f:
        crit_on = 19
    if ch is not None and ch.fighting_style == "archery" and not _is_melee(record):
        extra_parts.append(("Archery", 2))
    if (ch is not None and ch.fighting_style == "great-weapon-fighting" and _is_melee(record)
            and ("two-handed" in props or ("versatile" in props and two_handed))):
        great_weapon = True
    return AttackMods(extra_parts=tuple(extra_parts), crit_on=crit_on, great_weapon=great_weapon)


class ClassFeatures:
    """Per-class actions, mixed into Encounter."""

    # helpers ------------------------------------------------------------
    def _feature_user(self: Encounter, feature: str, label: str, combatant_id: str | None = None) -> Combatant:
        c = self._get(combatant_id or self.current)
        if feature not in c.features or c.character is None:
            raise ActionError(f"{c.name} doesn't have {label}.")
        return c

    def _need_uses(self: Encounter, srd: Srd, c: Combatant, key: str, amount: int = 1) -> None:
        left = uses_left(srd, c.character).get(key, 0)
        if left < amount:
            raise ActionError(f"{c.name} has no {RESOURCES[key].name} left." if left == 0 else
                              f"{c.name} has only {left} {RESOURCES[key].name} left.")

    def _once(self: Encounter, c: Combatant, key: str, label: str) -> None:
        if (c.id, key) in self._once_per_turn:
            raise ActionError(f"{label} works only once per turn.")

    # Fighter ------------------------------------------------------------
    def second_wind(self: Encounter, srd: Srd) -> str:
        c = self._feature_user("fighter-second-wind", "Second Wind")
        self._need_uses(srd, c, "second-wind")
        self.use("bonus_action")
        c.character = spend(srd, c.character, "second-wind")
        amount = roll(DiceExpr(1, 10), self.rng).total + c.character.level
        gained = heal(c, amount)
        left = uses_left(srd, c.character)["second-wind"]
        return f"💨 {c.name} uses Second Wind and regains {gained} HP. ({left} use{'' if left == 1 else 's'} left)"

    def action_surge(self: Encounter, srd: Srd) -> str:
        c = self._feature_user("fighter-action-surge", "Action Surge")
        self._once(c, "action-surge", "Action Surge")
        self._need_uses(srd, c, "action-surge")
        c.character = spend(srd, c.character, "action-surge")
        self._once_per_turn.add((c.id, "action-surge"))
        self.turns[c.id].action = True
        return f"⚡ {c.name} surges and takes another action!"
