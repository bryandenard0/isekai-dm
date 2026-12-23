"""The Hand of Dread's arm: raised with an attack, once per rest, for 3 rounds. Punches keep the better of two damage
rolls, the first miss each turn is rolled again, and a melee hit can be answered with a punch. Mixed into Encounter."""
from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import CombatAttack
from isekai_dm.combat.combatant import Combatant
from isekai_dm.rules.features import spend, uses_left
from isekai_dm.srd import Srd

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Encounter

DREAD = "Dread Hand"
DREAD_FEATURE = "hand-of-dread-dread-hand"
DREAD_ROUNDS = 3                        # ours: a minute (10) out-damaged every front-line class
REVENGE = "revenging-strike"


class DreadFeatures:
    def _dread_ready(self: Encounter, srd: Srd, c: Combatant, *, reaction: bool = False) -> None:
        self._feature_user(DREAD_FEATURE, DREAD, c.id)
        if reaction:
            raise ActionError(f"The {DREAD} rises with an attack on your own turn.")
        if c.id in self.dread_hands:
            raise ActionError(f"{c.name}'s {DREAD} is already raised.")
        self._need_uses(srd, c, "dread-hand")

    def raise_dread_hand(self: Encounter, srd: Srd) -> str:
        """Part of an attack: `Encounter.attack(dread_hand=True)` calls it once the attack is paid for."""
        c = self.actor
        self._dread_ready(srd, c)
        c.character = spend(srd, c.character, "dread-hand")
        self.dread_hands[c.id] = self.round + DREAD_ROUNDS
        return f"🖤 {c.name}'s arm twists into something monstrous: the {DREAD}, for 3 rounds."

    def _dread_fades(self: Encounter, c: Combatant) -> list[str]:
        if self.round < self.dread_hands.get(c.id, self.round + 1):
            return []
        del self.dread_hands[c.id]
        return [f"🖤 {c.name}'s arm is an ordinary arm again."]

    def _dread_again(self: Encounter, c: Combatant, d20, lands, again, notes: list[str]):
        """The first Unarmed Strike to miss each turn is rolled again, and the new roll stands."""
        if c.id not in self.dread_hands or (c.id, "dread-again") in self._once_per_turn or lands(d20):
            return d20
        self._once_per_turn.add((c.id, "dread-again"))
        new = again()
        notes.append(f"🖤 {DREAD}: {c.name} rolls again: {d20.natural} becomes {new.natural}.")
        return new

    # --- Revenging Strike ---------------------------------------------------------------------------------------
    def _revenge_ready(self: Encounter, me: Combatant, foe: Combatant) -> None:
        if me.id not in self.dread_hands:
            raise ActionError(f"{me.name}'s {DREAD} isn't raised.")
        if not self.may_react(me.id):
            raise ActionError(f"{me.name} has already used their reaction.")

    def _revenge_first(self: Encounter, srd: Srd, me: Combatant) -> bool:
        """The punch back is coming for this hit, so Bloodied But Unbowed waits, unless there is no Moxie left."""
        return self.avenger == me.id and uses_left(srd, me.character).get("moxie", 0) > 0

    def _revenge(self: Encounter, srd: Srd, me: Combatant, foe: Combatant, result: CombatAttack) -> CombatAttack:
        """After a melee hit that leaves `me` standing: an Unarmed Strike as a Reaction."""
        if (not result.hit or me.down or "incapacitated" in me.conditions or not self.may_react(me.id)
                or self._punch_back_at(srd, me, foe) is None):
            return result
        self.use("reaction", me.id)
        return replace(result, notes=(*result.notes, *self._strike_back(srd, me, foe)))
