"""The Rogue's level 5 features in a fight: Cunning Strike and Uncanny Dodge."""
from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import CombatAttack, require_can_act
from isekai_dm.combat.combatant import Combatant, combatant_save
from isekai_dm.combat.conditions import add_condition, effective_speed
from isekai_dm.combat.sight import can_see
from isekai_dm.combat.spells import PUSHABLE, _size
from isekai_dm.rules.abilities import modifier, proficiency_bonus
from isekai_dm.srd import Srd

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Encounter

CUNNING_STRIKES = ("trip", "withdraw")
NO_POISON = ("Cunning Strike's Poison needs a Poisoner's Kit, and there are no kits to carry yet. "
             "Its options: trip, withdraw.")


class RogueFeatures:
    """Rogue actions, mixed into Encounter (through ClassFeatures)."""

    _cunning: dict[str, str]  # this turn: Rogue -> the Cunning Strike waiting for a Sneak Attack

    def _cunning_ready(self: Encounter, srd: Srd, c: Combatant, option: str, target: Combatant) -> None:
        if "rogue-cunning-strike" not in c.features:
            raise ActionError(f"{c.name} doesn't have Cunning Strike (Rogue level 5).")
        if option == "poison":
            raise ActionError(NO_POISON)
        if option not in CUNNING_STRIKES:
            raise ActionError(f"Cunning Strike's options: {', '.join(CUNNING_STRIKES)}.")
        if (c.id, "sneak-attack") in self._once_per_turn:
            raise ActionError(f"{c.name} has already used Sneak Attack this turn.")
        if option == "trip" and _size(srd, target) not in PUSHABLE:
            raise ActionError(f"{target.name} is too big to trip (Large or smaller).")

    def _cunning_strike(self: Encounter, attacker: Combatant, target: Combatant, result: CombatAttack) -> CombatAttack:
        """After an attack with a Cunning Strike waiting: its effect, when Sneak Attack damage was dealt."""
        option = self._cunning.get(attacker.id)
        if option is None:
            return result
        if not any(label == "Sneak Attack" for label, _, _ in result.extra):
            return replace(result, notes=(*result.notes, "Cunning Strike needed a Sneak Attack, so nothing was spent."))
        del self._cunning[attacker.id]
        if option == "withdraw":
            feet = self._grant_free_move(attacker)
            note = f"Withdraw: {attacker.name} can move up to {feet} feet without provoking opportunity attacks."
        else:
            note = self._trip(attacker, target)
        return replace(result, notes=(*result.notes, note))

    def _trip(self: Encounter, attacker: Combatant, target: Combatant) -> str:
        if target.dead or target.hp == 0:
            return f"Trip: {target.name} is already down."
        ch = attacker.character
        dc = 8 + modifier(ch.ability_scores["dex"]) + proficiency_bonus(ch.level)
        save = combatant_save(target, "dex", dc, self.rng, dodging=self.turns[target.id].dodging)
        shown = "automatically fails" if save.auto_fail else f"saves {save.total} vs DC {dc}"
        if save.success:
            return f"Trip: {target.name} {shown} and stays up."
        fell, why = add_condition(target, "prone")
        return f"Trip: {target.name} {shown} and falls Prone." if fell else f"Trip: {why}"

    def _grant_free_move(self: Encounter, c: Combatant) -> int:
        """Up to half its Speed, right away, without provoking: Withdraw and Tactical Shift."""
        feet = 0 if (c.id, "steady-aim") in self._once_per_turn else effective_speed(c, c.speed) // 2
        self.turns[c.id].free_move = feet
        return feet

    def _uncanny_ready(self: Encounter, srd: Srd, target: Combatant, attacker: Combatant):
        """Check before the attack roll that the target can use Uncanny Dodge; return the damage hook."""
        if "rogue-uncanny-dodge" not in target.features:
            raise ActionError(f"{target.name} doesn't have Uncanny Dodge.")
        if not self.turns[target.id].reaction:
            raise ActionError(f"{target.name} has already used their reaction.")
        require_can_act(target)
        if "blinded" in target.conditions or (self.board is not None
                                              and not can_see(self, srd, target.id, attacker.id)):
            raise ActionError(f"{target.name} can't see {attacker.name}, so can't use Uncanny Dodge.")

        def hook(parts: list[tuple[int, str]]) -> tuple[list[tuple[int, str]], list[str]]:
            total = sum(n for n, _ in parts)
            if total <= 0:
                return parts, []
            self.use("reaction", target.id)
            left, halved = total // 2, []
            for i, (n, kind) in enumerate(parts):
                keep = left if i == len(parts) - 1 else min(left, n // 2)
                left -= keep
                halved.append((keep, kind))
            return halved, [f"🌀 {target.name}'s Uncanny Dodge halves the damage."]
        return hook
