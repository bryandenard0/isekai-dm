"""Bless and Invisibility: spells laid on the caster's own side that last while the caster concentrates. Mixed into
Encounter."""
from __future__ import annotations

from typing import TYPE_CHECKING

from isekai_dm.combat.combatant import Combatant
from isekai_dm.combat.conditions import add_condition
from isekai_dm.rules.dice import DiceExpr, Rng, roll
from isekai_dm.rules.spellcasting import SpellError
from isekai_dm.srd.spell_profiles import SpellProfile

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Encounter

BLESSED = "blessed"
BOONS = ("bless", "invisibility")


def bless_roll(c: Combatant, rng: Rng) -> int:
    """The d4 Bless adds to an attack roll or a saving throw; 0 without it."""
    return roll(DiceExpr(1, 4), rng).total if BLESSED in c.effects else 0


def bless_reason(n: int) -> tuple[str, ...]:
    return (f"Bless: +{n} to the roll.",) if n else ()


def _names(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


class BlessingFeatures:
    def _boon_targets(self: Encounter, caster: Combatant, p: SpellProfile, named: list[str], slot: int,
                      extra: int = 0) -> list[str]:
        """Who Bless or Invisibility goes on. With nobody named: the caster, then for Bless the nearest allies."""
        most = p.max_targets + p.per_slot_targets * max(0, slot - p.level) + extra
        if not named:
            if p.index == "invisibility":
                return [caster.id]
            friends = [c for c in self.combatants.values() if c.side == caster.side and c.id != caster.id and c.conscious]
            if self.board is not None:
                at = self.board.positions
                friends = [c for c in friends if c.id in at
                           and self.board.distance_between(caster.id, c.id) <= (p.range_ft or 0)
                           and self._cover(caster, c).level != "total"]
                friends.sort(key=lambda c: self.board.distance_between(caster.id, c.id))
            return [caster.id, *(c.id for c in friends)][:most]
        if len(named) > most:
            raise SpellError(f"{p.name} can target at most {most} here; you named {len(named)}.")
        for t in map(self._get, named):
            if t.side != caster.side:
                raise SpellError(f"{t.name} is a foe; {p.name} is for your own side.")
            if t.dead:
                raise SpellError(f"{t.name} is dead; {p.name} can't help.")
        return list(named)

    def _bestow(self: Encounter, p: SpellProfile, targets: list[Combatant]) -> tuple[list[tuple[str, str]], list[str]]:
        """Lay the spell on its targets: ([(target, what it holds)], notes)."""
        if p.index not in BOONS or not targets:
            return [], []
        names = _names([t.name for t in targets])
        verb = "are" if len(targets) > 1 else "is"
        if p.index == "bless":
            for t in targets:
                t.effects.add(BLESSED)
            return ([(t.id, BLESSED) for t in targets],
                    [f"🙏 {names} {verb} blessed: +1d4 to attack rolls and saving throws."])
        for t in targets:
            add_condition(t, "invisible")
        return ([(t.id, "invisible") for t in targets],
                [f"👁️ {names} {verb} Invisible until attacking, dealing damage or casting a spell."])

    def _spell_holds(self: Encounter, target_id: str, name: str) -> bool:
        """Someone's concentration, or a potion, still keeps this condition or effect on the target."""
        return (target_id, name) in self.brews or any((target_id, name) in conc.effects
                                                      for conc in self.concentration.values())

    def _shows_itself(self: Encounter, who: str) -> list[str]:
        """An attack roll, damage dealt or a spell cast ends Invisibility on whoever did it."""
        notes: list[str] = []
        if (who, "invisible") in self.brews:
            self.brews.remove((who, "invisible"))
            self._lift(self.combatants[who], "invisible")
            notes = [f"👁️ {self.combatants[who].name} can be seen again: the potion wears off."]
        for caster_id, conc in list(self.concentration.items()):
            if conc.spell != "invisibility" or (who, "invisible") not in conc.effects:
                continue
            conc.effects.remove((who, "invisible"))
            self._lift(self.combatants[who], "invisible")
            notes = [f"👁️ {self.combatants[who].name} can be seen again: Invisibility ends."]
            if not conc.effects:                # nobody is left under it, so there's nothing to concentrate on
                del self.concentration[caster_id]
        return notes
