"""Sorcerer features in a fight: Innate Sorcery and Font of Magic."""
from __future__ import annotations

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import require_can_act
from isekai_dm.rules import sorcery
from isekai_dm.rules.features import spend, uses_left
from isekai_dm.rules.spellcasting import SpellError
from isekai_dm.srd import Srd

INNATE_ROUNDS = 10  # 1 minute


class SorcererFeatures:
    """Sorcerer actions, mixed into Encounter (which provides combatants, turns, round, use)."""

    innate: dict[str, int]  # caster -> the round at whose turn start Innate Sorcery fades

    def innate_sorcery(self, srd: Srd) -> str:
        """Bonus Action: +1 spell save DC and Advantage on spell attack rolls for 1 minute."""
        c = self.actor
        ch = c.character
        if ch is None or "innate-sorcery" not in uses_left(srd, ch):
            raise ActionError(f"{c.name} doesn't have Innate Sorcery (Sorcerer).")
        if uses_left(srd, ch)["innate-sorcery"] == 0:
            raise ActionError(f"{c.name} has no Innate Sorcery left; it returns on a Long Rest.")
        if c.id in self.innate:
            raise ActionError(f"{c.name}'s Innate Sorcery is already active.")
        require_can_act(c)
        self.use("bonus_action")
        c.character = ch = spend(srd, ch, "innate-sorcery")
        self.innate[c.id] = self.round + INNATE_ROUNDS
        return (f"✨ {c.name}'s Innate Sorcery: +1 spell save DC and Advantage on spell attacks for 1 minute. "
                f"({uses_left(srd, ch)['innate-sorcery']} left)")

    def _innate_fades(self, combatant_id: str) -> list[str]:
        end = self.innate.get(combatant_id)
        if end is not None and self.round >= end:
            del self.innate[combatant_id]
            return [f"✨ {self.combatants[combatant_id].name}'s Innate Sorcery fades."]
        return []

    def convert_slot(self, srd: Srd, level: int) -> str:
        """Font of Magic, no action: expend a slot for Sorcery Points."""
        c = self.actor
        try:
            c.character = sorcery.convert_slot(srd, c.character, level)
        except SpellError as e:
            raise ActionError(str(e)) from e
        left = uses_left(srd, c.character)["sorcery-points"]
        return f"🔮 {c.name} turns a level {level} slot into {level} Sorcery Point{'s' if level > 1 else ''}. " \
               f"({left} left)"

    def create_slot(self, srd: Srd, level: int) -> str:
        """Font of Magic, Bonus Action: Sorcery Points into a spell slot."""
        c = self.actor
        if not self.turns[c.id].bonus_action:
            raise ActionError("You've already used your Bonus Action this turn.")
        try:
            new = sorcery.create_slot(srd, c.character, level)
        except SpellError as e:
            raise ActionError(str(e)) from e
        self.use("bonus_action")
        c.character = new
        cost = sorcery.CREATE_SLOT[level][0]
        left = uses_left(srd, new)["sorcery-points"]
        return f"🔮 {c.name} spends {cost} Sorcery Points on a level {level} spell slot. ({left} left)"
