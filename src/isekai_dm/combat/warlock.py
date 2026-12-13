"""Warlock features in a fight: invocations used as actions, and the Fiend's Dark One's Blessing."""
from __future__ import annotations

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import require_can_act
from isekai_dm.combat.combatant import Combatant
from isekai_dm.rules.abilities import modifier
from isekai_dm.rules.invocations import has_invocation, invocation_key
from isekai_dm.srd import Srd

FIENDISH_VIGOR_HP = 12  # False Life with its dice maximized: 2d4 + 4
SHADOW_ARMOR_BASE = 13  # Mage Armor: 13 + Dex modifier
INVOKED = ("armor-of-shadows", "fiendish-vigor")
DARK_ONES_BLESSING = "fiend-patron-dark-ones-blessing"


class WarlockFeatures:
    """Warlock actions, mixed into Encounter (which provides combatants, turns, use)."""

    def invoke(self, srd: Srd, name: str) -> str:
        """Action: cast an invocation's at-will self spell (Armor of Shadows or Fiendish Vigor)."""
        c = self.actor
        ch = c.character
        key = invocation_key(name)
        if key not in INVOKED:
            raise ActionError(f"{name} can't be invoked as an action here; Invoke works for Armor of Shadows and "
                              "Fiendish Vigor.")
        if ch is None or not has_invocation(ch, key):
            raise ActionError(f"{c.name} doesn't have {'Armor of Shadows' if key == INVOKED[0] else 'Fiendish Vigor'}.")
        if key == "armor-of-shadows" and ch.armor is not None:
            raise ActionError(f"Mage Armor works only without armor; {c.name} is wearing some.")
        require_can_act(c)
        self.use("action")
        if key == "armor-of-shadows":
            c.ac = max(c.ac, SHADOW_ARMOR_BASE + modifier(c.ability_scores["dex"]) + (2 if ch.shield else 0))
            return f"🌑 {c.name}'s Armor of Shadows: AC {c.ac}."
        c.temp_hp = max(c.temp_hp, FIENDISH_VIGOR_HP)
        return f"💜 {c.name}'s Fiendish Vigor: {FIENDISH_VIGOR_HP} temporary HP."

    def _dark_ones_blessing(self, attacker: Combatant, target: Combatant, hp_before: int) -> list[str]:
        """The Fiend Warlock gains temporary HP on reducing an enemy to 0 HP."""
        if (DARK_ONES_BLESSING not in attacker.features or attacker.character is None or hp_before <= 0
                or target.hp > 0 or target.side == attacker.side):
            return []
        gain = max(1, modifier(attacker.ability_scores["cha"]) + attacker.character.level)
        attacker.temp_hp = max(attacker.temp_hp, gain)
        return [f"😈 Dark One's Blessing: {attacker.name} gains {gain} temporary HP."]
