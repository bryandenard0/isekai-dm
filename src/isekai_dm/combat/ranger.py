"""Ranger features in a fight: Favored Enemy's free Hunter's Mark, moving the mark, Hunter's Lore, Hunter's Prey."""
from __future__ import annotations

from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import CombatAttack, require_can_act
from isekai_dm.combat.combatant import Combatant
from isekai_dm.rules.features import RESOURCES, uses_left
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.rules.spellcasting import SpellError
from isekai_dm.srd import Srd

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Encounter
    from isekai_dm.srd.spell_profiles import SpellProfile


def lore_note(target: Combatant) -> str:
    """Hunter's Lore: the marked creature's damage Vulnerabilities, Resistances and Immunities."""
    parts = [f"{label} {', '.join(sorted(kinds))}" for label, kinds in (
        ("Vulnerable to", target.vulnerabilities), ("Resistant to", target.resistances),
        ("Immune to", target.immunities)) if kinds]
    if not parts:
        return f"🔎 {target.name} has no Immunities, Resistances or Vulnerabilities."
    return f"🔎 {target.name}: {'; '.join(parts)}."


# spell -> (the feature that casts it without a slot, the resource it uses)
FREE_CASTS = {"hunters-mark": ("ranger-favored-enemy", "favored-enemy"),
              "find-steed": ("paladin-faithful-steed", "faithful-steed")}


class RangerFeatures:
    """Ranger actions, mixed into Encounter (through ClassFeatures)."""

    def _free_cast_ready(self: Encounter, srd: Srd, caster: Combatant, p: SpellProfile) -> None:
        feature, key = FREE_CASTS.get(p.index, ("", ""))
        if feature not in caster.features:
            raise SpellError("Only Favored Enemy (Hunter's Mark) and Faithful Steed (Find Steed) cast a spell free.")
        if uses_left(srd, caster.character).get(key, 0) < 1:
            raise SpellError(f"No {RESOURCES[key].name} uses left; cast it with a spell slot instead.")

    def _place_mark(self: Encounter, srd: Srd, caster: Combatant, target: Combatant) -> list[str]:
        self.marks[caster.id] = target.id
        return [lore_note(target)] if "hunter-hunters-lore" in caster.features else []

    def move_mark(self: Encounter, srd: Srd, target_id: str) -> str:
        """Move Hunter's Mark (Bonus Action) once the marked creature has dropped to 0 Hit Points."""
        c = self._get(self.current)
        conc = self.concentration.get(c.id)
        if conc is None or conc.spell != "hunters-mark" or c.id not in self.marks:
            raise ActionError(f"{c.name} isn't concentrating on Hunter's Mark.")
        marked = self.combatants[self.marks[c.id]]
        if marked.hp > 0 and not marked.dead:
            raise ActionError(f"The mark moves only after {marked.name} drops to 0 Hit Points.")
        target = self._get(target_id)
        if target.dead or target.hp == 0:
            raise ActionError(f"{target.name} is already down; move the mark to a creature still standing.")
        require_can_act(c)
        self.use("bonus_action")
        notes = [f"🎯 {c.name} moves Hunter's Mark to {target.name}."] + self._place_mark(srd, c, target)
        return "\n".join(notes)

    def horde_breaker(self: Encounter, srd: Srd, target_id: str, weapon: str) -> CombatAttack:
        """Horde Breaker: once on your turn, attack a different creature with the same weapon (no action)."""
        c = self._get(self.current)
        ch = c.character
        if ch is None or ch.hunters_prey != "horde-breaker" or "hunter-hunters-prey" not in c.features:
            raise ActionError(f"{c.name} doesn't have Horde Breaker.")
        self._once(c, "horde-breaker", "Horde Breaker")
        index = resolve_weapon(srd, weapon).rules_index
        earlier = self._turn_attacks.get(c.id, [])
        if not earlier:
            raise ActionError("Horde Breaker needs an attack with a weapon this turn first.")
        if index not in {w for _, w, _ in earlier}:
            raise ActionError("Horde Breaker attacks with the same weapon as your earlier attack.")
        if target_id in {t for t, _, _ in earlier}:
            raise ActionError("Horde Breaker targets a creature you haven't attacked this turn.")
        target = self._get(target_id)
        require_can_act(c)
        record = srd.equipment(index)
        ranged = not any(x["index"] == "melee-weapons" for x in record.get("equipment_categories", []))
        geo = {"within_5ft": not ranged, "ranged": ranged, **self._board_kwargs(srd, c, target, weapon, ranged)}
        self._once_per_turn.add((c.id, "horde-breaker"))
        result = self._resolve_attack(srd, c, target, weapon, attack_action=False, **geo)
        self._turn_attacks.setdefault(c.id, []).append((target.id, result.weapon_index, result.hit))
        return result
