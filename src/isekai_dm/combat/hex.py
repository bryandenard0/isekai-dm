"""Hex, for anyone who casts it: extra Necrotic damage on every attack roll that hits the cursed creature, and trouble
with Strength checks. Mixed into Encounter."""
from __future__ import annotations

from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import require_can_act
from isekai_dm.combat.combatant import Combatant
from isekai_dm.rules.spellcasting import SpellError
from isekai_dm.srd import Srd

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Encounter

HEX, HEX_DICE, HEX_TYPE = "hex", "1d6", "necrotic"
HEXED_CHECK = "str"                 # the ability a hexed creature struggles with: a grapple's, the one a fight uses


def hex_dice(enc: Encounter, attacker: Combatant, target: Combatant) -> str | None:
    return HEX_DICE if enc.hexes.get(attacker.id) == target.id else None


class HexFeatures:
    def _hex_ready(self: Encounter, targets: list[str]) -> None:
        if len(targets) != 1:
            raise SpellError("Hex curses one creature; name exactly one.")
        t = self._get(targets[0])
        if t.down:
            raise SpellError(f"{t.name} is already down; curse another creature.")

    def _hexed_falls(self: Encounter, target_id: str) -> None:
        """The curse moves only on a later turn."""
        for caster, cursed in self.hexes.items():
            if cursed == target_id:
                self._once_per_turn.add((caster, "hex-fell"))

    def move_hex(self: Encounter, srd: Srd, target_id: str) -> str:
        """A Bonus Action, on a turn after the cursed creature fell."""
        c = self.actor
        if c.id not in self.hexes:
            raise ActionError(f"{c.name} isn't concentrating on Hex.")
        old = self.combatants[self.hexes[c.id]]
        if not old.down:
            raise ActionError(f"Hex moves only after {old.name} falls, and it's still standing.")
        if (c.id, "hex-fell") in self._once_per_turn:
            raise ActionError(f"{old.name} has only just fallen; Hex can move from {c.name}'s next turn.")
        t = self._get(target_id)
        if t.down:
            raise ActionError(f"{t.name} is already down; curse a creature still standing.")
        if self.board is not None:
            if t.id in self.hide_totals and t.side != c.side:
                raise ActionError(f"You can't see {t.name}; it's hidden.")
            if self.board.distance_between(c.id, t.id) > 90:
                raise ActionError(f"{t.name} is out of Hex's range (90 ft).")
        require_can_act(c)
        self.use("bonus_action")
        self.hexes[c.id] = t.id
        return f"🟣 {c.name} moves Hex to {t.name}."
