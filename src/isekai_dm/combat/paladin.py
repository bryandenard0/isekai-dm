"""Paladin features in a fight: Lay on Hands, Divine Smite, Divine Sense and Sacred Weapon."""
from __future__ import annotations

from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import require_can_act
from isekai_dm.combat.conditions import remove_condition
from isekai_dm.combat.hp import apply_hit, heal
from isekai_dm.rules.dice import DiceExpr, roll
from isekai_dm.rules.features import spend, uses_left
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.rules.spellcasting import SpellError, always_prepared, expend_slot, slots_left
from isekai_dm.srd import Srd

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Encounter

SMITE_BONUS_TYPES = frozenset({"fiend", "undead"})
SENSED_TYPES = ("celestial", "fiend", "undead")
LAY_ON_HANDS_CURE_COST = 5


def creature_type(srd: Srd, c) -> str | None:
    return srd.monster(c.monster_index)["type"] if c.monster_index else None


def healing_pool(c) -> tuple[str, str]:
    """The pool this character heals from by touch: a Paladin's, or a Street Saint's."""
    for feature, key, label in (("paladin-lay-on-hands", "lay-on-hands", "Lay on Hands"),
                                ("street-saint-healing-hands", "healing-hands", "Healing Hands")):
        if feature in c.features and c.character is not None:
            return key, label
    raise ActionError(f"{c.name} doesn't have Lay on Hands.")


class PaladinFeatures:
    """Paladin actions, mixed into Encounter (through ClassFeatures)."""

    def lay_on_hands(self: Encounter, srd: Srd, target_id: str, amount: int, cure_poison: bool = False) -> str:
        c = self._get(self.current)
        key, label = healing_pool(c)
        target = self._get(target_id)
        pool = uses_left(srd, c.character).get(key, 0)
        if amount < 0 or (amount == 0 and not cure_poison):
            raise ActionError(f"{label} restores at least 1 HP (or cures Poisoned).")
        if target.dead:
            raise ActionError(f"{target.name} is dead; {label} can't help.")
        self._require_within(c, target, 5, label)
        if cure_poison and "poisoned" not in target.conditions:
            raise ActionError(f"{target.name} isn't Poisoned.")
        cost_asked = amount + (LAY_ON_HANDS_CURE_COST if cure_poison else 0)
        if cost_asked > pool:
            raise ActionError(f"{c.name} has only {pool} HP left in the {label} pool.")
        healing = min(amount, target.max_hp - target.hp)
        if healing == 0 and not cure_poison:
            raise ActionError(f"{target.name} is already at full HP.")
        require_can_act(c)
        self.use("bonus_action")
        c.character = spend(srd, c.character, key, healing + (LAY_ON_HANDS_CURE_COST if cure_poison else 0))
        parts = []
        if healing:
            parts.append(f"regains {heal(target, healing)} HP")
        if cure_poison:
            remove_condition(target, "poisoned")
            parts.append("is no longer Poisoned")
        left = uses_left(srd, c.character)[key]
        return f"🙏 {c.name} lays on hands: {target.name} {' and '.join(parts)}. ({left} left in the pool)"

    def smite(self: Encounter, srd: Srd, slot_level: int | None = None, free: bool = False) -> str:
        """Divine Smite, right after a melee hit this turn: 2d8 Radiant (+1d8 per slot above 1, +1d8 vs Fiends and
        Undead), doubled on a Critical Hit. `free` uses Paladin's Smite instead of a slot."""
        c = self._get(self.current)
        ch = c.character
        if ch is None or ("divine-smite" not in ch.prepared_spells and "divine-smite" not in always_prepared(srd, ch)):
            raise ActionError(f"{c.name} doesn't have Divine Smite prepared.")
        hit = self._melee_hits.get(c.id)
        if hit is None:
            raise ActionError(f"Divine Smite needs a melee hit by {c.name} this turn.")
        target = self._get(hit[0])
        if target.dead or target.hp == 0:
            raise ActionError(f"{target.name} is already down.")
        if free:
            if uses_left(srd, ch).get("paladins-smite", 0) < 1:
                raise ActionError("No Paladin's Smite left until a Long Rest; use a spell slot instead.")
            slot = 1
        else:
            slot = slot_level or 1
            left = slots_left(srd, ch)
            if slot not in left or left[slot] == 0:
                raise SpellError(f"{c.name} has no level {slot} spell slots left.")
            if c.id in self._slot_spent:
                raise SpellError("You can expend only one spell slot per turn.")
        require_can_act(c)
        self.use("bonus_action")
        if free:
            c.character = spend(srd, ch, "paladins-smite")
        else:
            c.character = expend_slot(srd, ch, slot)
            self._slot_spent.add(c.id)
        count = 2 + (slot - 1) + (1 if creature_type(srd, target) in SMITE_BONUS_TYPES else 0)
        dice = roll(DiceExpr(count, 8), self.rng, extra_dice=count if hit[1] else 0)
        report = apply_hit(target, [(dice.total, "radiant")], nonlethal=self.nonlethal)
        lines = [f"✨ {c.name} smites {target.name} for {report.taken} radiant damage."]
        return "\n".join(lines + self.after_damage(target.id, report))

    def divine_sense(self: Encounter, srd: Srd) -> str:
        c = self._feature_user("paladin-channel-divinity", "Channel Divinity")
        self._need_uses(srd, c, "channel-divinity")
        require_can_act(c)
        self.use("bonus_action")
        c.character = spend(srd, c.character, "channel-divinity")
        found = [f"{o.name} ({creature_type(srd, o).title()})" for o in self.combatants.values()
                 if o.id != c.id and not o.dead and creature_type(srd, o) in SENSED_TYPES]
        if not found:
            return f"👁️ {c.name} senses no Celestials, Fiends or Undead nearby."
        return f"👁️ {c.name} senses: {', '.join(found)}."

    def _sacred_weapon_ready(self: Encounter, srd: Srd, c, weapon: str, *, ranged: bool, reaction: bool) -> None:
        if "devotion-sacred-weapon" not in c.features or c.character is None:
            raise ActionError(f"{c.name} doesn't have Sacred Weapon.")
        record = srd.equipment(resolve_weapon(srd, weapon).rules_index)
        melee = any(x["index"] == "melee-weapons" for x in record.get("equipment_categories", []))
        if not melee or ranged or reaction or record["index"] == "unarmed-strike":
            raise ActionError("Sacred Weapon imbues a Melee weapon you're attacking with using the Attack action.")
        self._need_uses(srd, c, "channel-divinity")

    def _start_sacred_weapon(self: Encounter, srd: Srd, c, weapon: str) -> str:
        c.character = spend(srd, c.character, "channel-divinity")
        self.sacred_weapons[c.id] = resolve_weapon(srd, weapon).rules_index
        return f"✨ {c.name}'s {weapon} glows with sacred light."
