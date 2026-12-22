"""Bard features in a fight: Bardic Inspiration and the College of Lore's Cutting Words."""
from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import require_can_act
from isekai_dm.rules.dice import parse, roll
from isekai_dm.rules.features import class_specific, spend, uses_left
from isekai_dm.rules.spellcasting import SpellError, expend_slot, slots_left
from isekai_dm.srd import Srd

if TYPE_CHECKING:
    from isekai_dm.combat.combatant import Combatant
    from isekai_dm.rules.character import Character

CUTTING_WORDS = "lore-cutting-words"


def bardic_die(srd: Srd, bard: Combatant) -> str:
    return f"1d{class_specific(srd, bard.character)['bardic_inspiration_die']}"


def spend_a_slot(srd: Srd, c: Combatant, level: int | None) -> tuple[int, Character]:
    """(slot level, the character without it): the level asked for, or the lowest slot left. No action, and it isn't
    casting a spell, so it doesn't count against one slot a turn."""
    require_can_act(c)
    if level is None:
        level = next((n for n, left in slots_left(srd, c.character).items() if left), None)
    if level is None:
        raise ActionError(f"{c.name} has no spell slots left.")
    try:
        return level, expend_slot(srd, c.character, level)
    except SpellError as e:
        raise ActionError(str(e)) from e


class BardFeatures:
    """Bard actions, mixed into Encounter (which provides combatants, turns, rng, use and _get)."""

    inspiration: dict[str, tuple[str, str]]  # holder -> (bard id, die)

    def inspire(self, srd: Srd, target_id: str) -> str:
        """Bonus Action: give another creature a Bardic Inspiration die."""
        bard = self.actor
        target = self._get(target_id)
        ch = bard.character
        if ch is None or "bardic-inspiration" not in uses_left(srd, ch):
            raise ActionError(f"{bard.name} doesn't have Bardic Inspiration.")
        if target.id == bard.id:
            raise ActionError("Bardic Inspiration goes to another creature; you can't inspire yourself.")
        if target.side != bard.side:
            raise ActionError(f"{target.name} isn't one of {bard.name}'s allies.")
        if target.dead:
            raise ActionError(f"{target.name} is dead.")
        if target.id in self.inspiration:
            raise ActionError(f"{target.name} already holds a Bardic Inspiration die.")
        self._require_within(bard, target, 60, "Bardic Inspiration")
        if uses_left(srd, ch)["bardic-inspiration"] == 0:
            rest = "a Short or Long Rest" if "bard-font-of-inspiration" in bard.features else "a Long Rest"
            raise ActionError(f"{bard.name} has no Bardic Inspiration left; it returns on {rest}.")
        self.use("bonus_action")
        bard.character = ch = spend(srd, ch, "bardic-inspiration")
        die = bardic_die(srd, bard)
        self.inspiration[target.id] = (bard.id, die)
        left = uses_left(srd, ch)["bardic-inspiration"]
        return f"🎵 {bard.name} inspires {target.name}: a {die[1:]} of Bardic Inspiration. ({left} left)"

    def regain_inspiration(self, srd: Srd, level: int | None = None) -> str:
        """Font of Inspiration, no action: expend a spell slot to regain one use of Bardic Inspiration."""
        bard = self.actor
        ch = bard.character
        if ch is None or "bard-font-of-inspiration" not in bard.features:
            raise ActionError(f"{bard.name} doesn't have Font of Inspiration (Bard level 5).")
        if not ch.resources_spent.get("bardic-inspiration"):
            raise ActionError(f"{bard.name} still has every use of Bardic Inspiration.")
        level, ch = spend_a_slot(srd, bard, level)
        spent = {**ch.resources_spent, "bardic-inspiration": ch.resources_spent["bardic-inspiration"] - 1}
        bard.character = replace(ch, resources_spent={k: v for k, v in spent.items() if v})
        return f"🎵 {bard.name} trades a level {level} slot for one use of Bardic Inspiration."

    def _held_die(self, holder_id: str) -> str | None:
        held = self.inspiration.get(holder_id)
        return held[1] if held else None

    def _rescue_note(self, holder: Combatant, n: int) -> str:
        del self.inspiration[holder.id]
        return f"🎵 {holder.name} adds Bardic Inspiration: +{n}."

    def _cutting_words_ready(self, srd: Srd, bard_id: str, mode: str) -> Combatant:
        if mode not in ("attack", "damage"):
            raise ActionError("Cutting Words targets the 'attack' roll or the 'damage'.")
        bard = self._get(bard_id)
        if bard.character is None or CUTTING_WORDS not in bard.features:
            raise ActionError(f"{bard.name} doesn't have Cutting Words (College of Lore, Bard level 3).")
        require_can_act(bard)
        if not self.turns[bard.id].reaction:
            raise ActionError(f"{bard.name} has already used their reaction.")
        if uses_left(srd, bard.character).get("bardic-inspiration", 0) == 0:
            raise ActionError(f"{bard.name} has no Bardic Inspiration left for Cutting Words.")
        return bard

    def _cutting_words(self, srd: Srd, bard: Combatant, mode: str, notes: list[str]):
        """Hooks that spend the Reaction and a use only when they fire. Returns (attack_hook, damage_hook)."""

        def fire() -> int:
            self.turns[bard.id].reaction = False
            bard.character = spend(srd, bard.character, "bardic-inspiration")
            return roll(parse(bardic_die(srd, bard)), self.rng).total

        def attack_hook(total: int) -> int:
            n = fire()
            notes.append(f"✂️ {bard.name}'s Cutting Words: -{n} to the attack roll.")
            return total - n

        def damage_hook(parts):
            n = fire()
            notes.append(f"✂️ {bard.name}'s Cutting Words: -{n} damage.")
            out, left = [], n
            for amount, kind in parts:
                cut = min(amount, left)
                out.append((amount - cut, kind))
                left -= cut
            return out, []

        return (attack_hook, None) if mode == "attack" else (None, damage_hook)
