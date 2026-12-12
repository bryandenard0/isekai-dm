"""Ranger features in a fight: Favored Enemy's free Hunter's Mark, moving the mark, Hunter's Lore, Hunter's Prey."""
from __future__ import annotations

from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import require_can_act
from isekai_dm.combat.combatant import Combatant
from isekai_dm.rules.features import uses_left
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


class RangerFeatures:
    """Ranger actions, mixed into Encounter (through ClassFeatures)."""

    def _free_cast_ready(self: Encounter, srd: Srd, caster: Combatant, p: SpellProfile) -> None:
        if p.index != "hunters-mark" or "ranger-favored-enemy" not in caster.features:
            raise SpellError("Only a Ranger's Favored Enemy casts a spell free: Hunter's Mark.")
        if uses_left(srd, caster.character).get("favored-enemy", 0) < 1:
            raise SpellError("No Favored Enemy uses left; cast it with a spell slot instead.")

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
        require_can_act(c)
        self.use("bonus_action")
        notes = [f"🎯 {c.name} moves Hunter's Mark to {target.name}."] + self._place_mark(srd, c, target)
        return "\n".join(notes)
