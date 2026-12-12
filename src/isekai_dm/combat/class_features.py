"""Class features in a fight: the attack hook every feature plugs into, and per-class actions on Encounter."""
from __future__ import annotations

from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import AttackMods
from isekai_dm.combat.combatant import Combatant
from isekai_dm.combat.hp import heal
from isekai_dm.rules.dice import DiceExpr, roll
from isekai_dm.rules.features import RESOURCES, class_specific, spend, uses_left
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.rules.resolve import _attack_ability
from isekai_dm.srd import Srd

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Encounter

__all__ = ["AttackMods", "ClassFeatures", "attack_modifiers"]


def _props(record: dict) -> set[str]:
    return {p["index"] for p in record.get("properties", [])}


def _is_melee(record: dict) -> bool:
    return "melee-weapons" in {c["index"] for c in record.get("equipment_categories", [])}


def attack_modifiers(enc: Encounter, srd: Srd, attacker: Combatant, target: Combatant, weapon: str, *,
                     ranged: bool, two_handed: bool, ally_adjacent: bool = False) -> AttackMods:
    """Everything an attacker's features change about one weapon attack."""
    f = attacker.features
    ch = attacker.character
    record = srd.equipment(resolve_weapon(srd, weapon).rules_index)
    props = _props(record)
    extra_parts: list[tuple[str, int]] = []
    crit_on = 20
    great_weapon = False
    advantage: list[str] = []
    extra_damage: list[tuple[str, str]] = []
    flat_damage: list[tuple[str, int]] = []
    strength = ch is not None and _attack_ability(ch, record) == "str"
    if "champion-improved-critical" in f:
        crit_on = 19
    if "steady-aim" in attacker.effects:
        advantage.append(f"Advantage: {attacker.name}'s Steady Aim.")
    sneak_dice = None
    if ("rogue-sneak-attack" in f and ("finesse" in props or not _is_melee(record))
            and (attacker.id, "sneak-attack") not in enc._once_per_turn):
        sa = class_specific(srd, ch).get("sneak_attack", {})
        sneak_dice = f"{sa.get('dice_count', 1)}d{sa.get('dice_value', 6)}"
    if "reckless" in attacker.effects and strength:
        advantage.append(f"Advantage: {attacker.name} attacks recklessly.")
    if "rage" in attacker.effects and strength:
        bonus = class_specific(srd, ch).get("rage_damage_bonus", 0)
        flat_damage.append(("Rage", bonus))
        if ("berserker-frenzy" in f and "reckless" in attacker.effects
                and (attacker.id, "frenzy") not in enc._once_per_turn):
            extra_damage.append(("Frenzy", f"{bonus}d6"))
    if ch is not None and ch.fighting_style == "archery" and not _is_melee(record):
        extra_parts.append(("Archery", 2))
    if (ch is not None and ch.fighting_style == "great-weapon-fighting" and _is_melee(record)
            and ("two-handed" in props or ("versatile" in props and two_handed))):
        great_weapon = True
    return AttackMods(extra_parts=tuple(extra_parts), crit_on=crit_on, great_weapon=great_weapon,
                      advantage=tuple(advantage), extra_damage=tuple(extra_damage), flat_damage=tuple(flat_damage),
                      sneak_dice=sneak_dice, ally_adjacent=ally_adjacent)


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

    # Barbarian ----------------------------------------------------------
    def _check_reckless(self: Encounter, attacker: Combatant) -> None:
        if "barbarian-reckless-attack" not in attacker.features:
            raise ActionError(f"{attacker.name} doesn't have Reckless Attack.")
        if attacker.id != self.current or self.turns[attacker.id].attacks_made:
            raise ActionError("Reckless Attack is decided on your first attack roll of the turn.")

    def rage(self: Encounter, srd: Srd) -> list[str]:
        c = self._feature_user("barbarian-rage", "Rage")
        if c.id in self.rage_added:
            raise ActionError(f"{c.name} is already raging.")
        armor = c.character.armor
        if armor and "heavy-armor" in {x["index"] for x in srd.equipment(armor).get("equipment_categories", [])}:
            raise ActionError(f"{c.name} can't Rage in Heavy armor.")
        self._need_uses(srd, c, "rage")
        self.use("bonus_action")
        c.character = spend(srd, c.character, "rage")
        added = frozenset({"bludgeoning", "piercing", "slashing"}) - c.resistances
        c.resistances = c.resistances | added
        self.rage_added[c.id] = added
        self.rage_kept[c.id] = True
        c.effects.add("rage")
        left = uses_left(srd, c.character)["rage"]
        notes = [f"🔥 {c.name} enters a Rage! ({left} left)"]
        if c.id in self.concentration:  # a raging Barbarian can't maintain Concentration
            notes += self.end_concentration(c.id, f"{c.name} can't concentrate while raging.")
        return notes

    def extend_rage(self: Encounter, srd: Srd) -> str:
        c = self._get(self.current)
        if c.id not in self.rage_added:
            raise ActionError(f"{c.name} isn't raging.")
        self.use("bonus_action")
        self.rage_kept[c.id] = True
        return f"{c.name} keeps the Rage burning."

    def end_rage(self: Encounter, combatant_id: str, reason: str = "") -> list[str]:
        c = self.combatants[combatant_id]
        added = self.rage_added.pop(combatant_id, None)
        self.rage_kept.pop(combatant_id, None)
        if added is None:
            return []
        c.resistances = c.resistances - added
        c.effects.discard("rage")
        return ([reason] if reason else []) + [f"{c.name}'s Rage ends."]

    # Rogue --------------------------------------------------------------
    def _cunning_action(self: Encounter) -> None:
        c = self._get(self.current)
        if "rogue-cunning-action" not in c.features:
            raise ActionError(f"{c.name} doesn't have Cunning Action, so this takes an Action.")

    def steady_aim(self: Encounter) -> str:
        c = self._feature_user("rogue-steady-aim", "Steady Aim")
        if self.turns[c.id].moved:
            raise ActionError(f"{c.name} has already moved this turn, so can't take Steady Aim.")
        self.use("bonus_action")
        self.turns[c.id].movement = 0
        c.effects.add("steady-aim")
        return f"🎯 {c.name} takes Steady Aim."

    def fast_hands(self: Encounter, srd: Srd, dc: int):
        c = self._feature_user("thief-fast-hands", "Fast Hands")
        self.use("bonus_action")
        return self._skill_check(srd, c, "dex", "sleight-of-hand", dc)
