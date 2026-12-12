"""Monk features in a fight: Martial Arts, Focus, Uncanny Metabolism, Deflect Attacks, Open Hand Technique."""
from __future__ import annotations

from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import CombatAttack, require_can_act
from isekai_dm.combat.combatant import Combatant
from isekai_dm.rules.features import class_specific
from isekai_dm.srd import Srd

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Encounter


def _categories(record: dict) -> set[str]:
    return {c["index"] for c in record.get("equipment_categories", [])}


def is_monk_weapon(record: dict) -> bool:
    """Unarmed Strike, Simple Melee weapons, and Martial Melee weapons with the Light property."""
    if record["index"] == "unarmed-strike":
        return True
    cats = _categories(record)
    light = any(p["index"] == "light" for p in record.get("properties", []))
    return "simple-melee-weapons" in cats or ("martial-melee-weapons" in cats and light)


def martial_arts_applies(c: Combatant) -> bool:
    ch = c.character
    return "monk-martial-arts" in c.features and ch is not None and ch.armor is None and not ch.shield


def martial_arts_die(srd: Srd, c: Combatant) -> str:
    ma = class_specific(srd, c.character).get("martial_arts", {})
    return f"{ma.get('dice_count', 1)}d{ma.get('dice_value', 6)}"


def martial_arts_dice(srd: Srd, c: Combatant, weapon_index: str) -> str | None:
    """The Martial Arts die for this attack, or None when Martial Arts doesn't apply."""
    if not martial_arts_applies(c) or not is_monk_weapon(srd.equipment(weapon_index)):
        return None
    return martial_arts_die(srd, c)


class MonkFeatures:
    """Monk actions, mixed into Encounter (through ClassFeatures)."""

    def _martial_artist(self: Encounter) -> Combatant:
        c = self._get(self.current)
        if not martial_arts_applies(c):
            raise ActionError(f"{c.name} can't use Martial Arts now (it needs a Monk with no armor or Shield).")
        return c

    def bonus_unarmed_strike(self: Encounter, srd: Srd, target_id: str) -> CombatAttack:
        """Martial Arts: an Unarmed Strike as a Bonus Action."""
        c = self._martial_artist()
        target = self._get(target_id)
        require_can_act(c)
        self.use("bonus_action")
        return self._resolve_attack(srd, c, target, "Unarmed Strike", within_5ft=True, ranged=False,
                                    attack_action=False)
