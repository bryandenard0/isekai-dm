"""Spells that keep working after they're cast: Call Lightning and Vampiric Touch strike again, Spirit Guardians moves
with its caster, and Slow, Fear and Hypnotic Pattern hold their targets. Mixed into Encounter."""
from __future__ import annotations

from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.blessings import BLESSED
from isekai_dm.combat.board import cover
from isekai_dm.combat.casting import casting_numbers, spell_save_edges
from isekai_dm.combat.combatant import Combatant, combatant_save
from isekai_dm.combat.conditions import IMPLIES, add_condition, effective_speed, remove_condition
from isekai_dm.combat.holding import ASLEEP, DROWSY, HYPNOTIZED, VINES
from isekai_dm.combat.hp import apply_hit, check_revivify, heal, revivify
from isekai_dm.combat.sight import can_see
from isekai_dm.rules import gear
from isekai_dm.rules.dice import parse, roll
from isekai_dm.rules.items import DIAMOND, Item
from isekai_dm.rules.spellcasting import SpellError
from isekai_dm.srd import Srd, load_srd
from isekai_dm.srd.spell_profiles import SpellProfile, damage_dice, spell_profile

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Encounter

STRIKES_AGAIN = ("call-lightning", "vampiric-touch", "spiritual-weapon")     # "until the spell ends, you can take a Magic action to..."
SPIRITS, SPIRITS_FEET = "spirit-guardians", 15
SLOW = "slow-spell"                                       # effects a spell leaves that aren't conditions
EFFECT_WORDS = {SLOW: "slowed", HYPNOTIZED: "dazed", BLESSED: "blessed", DROWSY: "drowsy", ASLEEP: "asleep",
                VINES: "caught in the vines"}


def diamond_of(c: Combatant) -> Item | None:
    """A diamond in this character's pack, for Revivify."""
    if c.character is None:
        return None
    return next((i for i in gear.items_of(load_srd(), c.character) if i.key == DIAMOND), None)


class LastingSpellFeatures:
    """What concentration spells do on later turns."""

    # --- before casting ----------------------------------------------------------------------------------------
    def _castable_now(self: Encounter, p: SpellProfile, targets: list[str], caster: Combatant,
                      from_item: bool = False) -> None:
        """Refuse what can't work, before anything is spent."""
        if p.index == "counterspell":
            raise SpellError("Counterspell works by itself, when a foe casts a level 2 or higher spell. Nothing was spent.")
        if p.index == "revivify":
            if len(targets) != 1:
                raise SpellError("Revivify touches one creature; name exactly one.")
            try:
                check_revivify(self._get(targets[0]), self.round, diamond=from_item or diamond_of(caster) is not None)
            except ActionError as e:
                raise SpellError(str(e)) from e

    def _strikes_again(self: Encounter, caster: Combatant, p: SpellProfile, slot_level: int | None,
                       metamagic: dict | None) -> bool:
        """The caster already concentrates on this spell and calls on it again: an action, and no new slot."""
        conc = self.concentration.get(caster.id)
        if p.index not in STRIKES_AGAIN or conc is None or conc.spell != p.index or slot_level is not None:
            return False
        if metamagic:
            raise SpellError(f"Metamagic changes a casting; {p.name} is already cast.")
        return True

    def _revive(self: Encounter, p: SpellProfile, caster: Combatant, targets: list[Combatant],
                from_item: bool) -> list[str]:
        if p.index != "revivify":
            return []
        lost, diamond = [], None if from_item else diamond_of(caster)
        if diamond is not None:
            caster.character = gear.remove(load_srd(), caster.character, diamond.id)[0]
            lost = ["💎 The Diamond is used up."]
        revivify(targets[0], self.round, diamond=True)
        return [f"💫 {targets[0].name} is alive again, with 1 HP.", *lost]

    # --- when it lands -----------------------------------------------------------------------------------------
    def _hold(self: Encounter, p: SpellProfile, outcomes) -> tuple[list[tuple[str, str]], list[str]]:
        """What Slow and Hypnotic Pattern do beyond a condition: ([(target, effect)], notes)."""
        held: list[tuple[str, str]] = []
        notes: list[str] = []
        for o in outcomes:
            t = self.combatants[o.target_id]
            if p.index == "hypnotic-pattern" and "charmed" in o.conditions:
                add_condition(t, "incapacitated")
                t.effects.add(HYPNOTIZED)
                held += [(t.id, "incapacitated"), (t.id, HYPNOTIZED)]
                notes.append(f"{t.name} stands dazed, Incapacitated with a Speed of 0, until it takes damage.")
            elif p.index == "slow" and o.save is not None and not o.save.success and not t.dead and SLOW not in t.effects:
                t.effects.add(SLOW)
                t.ac -= 2
                t.save_bonuses["dex"] -= 2
                self.turns[t.id].reaction = False
                held.append((t.id, SLOW))
                notes.append(f"{t.name} is slowed: half Speed, -2 AC and Dexterity saves, no Reactions, one attack.")
        return held, notes

    def _lift(self: Encounter, t: Combatant, name: str) -> None:
        """Take one condition or effect of a spell off its target, unless another spell still holds it."""
        if self._spell_holds(t.id, name) or (name == "invisible" and t.id in self.hide_totals):
            return
        if name in EFFECT_WORDS:
            if name == SLOW and SLOW in t.effects:
                t.ac += 2
                t.save_bonuses["dex"] += 2
            t.effects.discard(name)
        elif name == "unconscious":
            if not t.down:              # felled in the meantime: that has nothing to do with the spell
                remove_condition(t, name)
        elif name == "incapacitated":
            if not any(src in t.conditions for src, implied in IMPLIES.items() if name in implied):
                remove_condition(t, name)
        elif name in t.conditions:
            remove_condition(t, name)

    def _drain(self: Encounter, caster: Combatant, p: SpellProfile, outcomes) -> list[str]:
        """Vampiric Touch: the caster regains half the damage dealt."""
        if p.index != "vampiric-touch":
            return []
        dealt = sum(o.damage.taken for o in outcomes if o.damage is not None)
        gained = heal(caster, dealt // 2) if dealt // 2 and not caster.dead else 0
        return [f"🩸 {caster.name} drinks in {gained} HP."] if gained else []

    # --- on later turns ----------------------------------------------------------------------------------------
    def _may_save_again(self: Encounter, conc, c: Combatant) -> bool:
        """Fear lets go only where its victim can't see the caster; other spells allow a save every turn."""
        if conc.spell != "fear":
            return True
        return self.board is not None and not can_see(self, load_srd(), c.id, conc.caster_id)

    def fear_source(self: Encounter, c: Combatant) -> str | None:
        """Whose Fear spell this creature is running from."""
        return next((conc.caster_id for conc in self.concentration.values()
                     if conc.spell == "fear" and (c.id, "frightened") in conc.effects), None)

    # --- Spirit Guardians ----------------------------------------------------------------------------------------
    def _among_spirits(self: Encounter) -> set[tuple[str, str]]:
        """(caster, foe) for every foe standing in a Spirit Guardians Emanation."""
        found: set[tuple[str, str]] = set()
        if self.board is None:
            return found
        at = self.board.positions
        for conc in self.concentration.values():
            caster = self.combatants[conc.caster_id]
            if conc.spell != SPIRITS or caster.id not in at:
                continue
            for c in self.combatants.values():
                if (c.side != caster.side and not c.dead and c.id in at
                        and self.board.distance_between(caster.id, c.id) <= SPIRITS_FEET
                        and cover(self.board, at[caster.id], at[c.id]).level != "total"):
                    found.add((caster.id, c.id))
        return found

    def _speed_now(self: Encounter, c: Combatant) -> int:
        """Speed here and now: a foe among the spirits moves at half Speed."""
        feet = effective_speed(c, c.speed)
        return feet // 2 if any(foe == c.id for _, foe in self._among_spirits()) else feet

    def _spirit_entries(self: Encounter, before: set[tuple[str, str]]) -> list[str]:
        """Someone moved: each foe newly among the spirits saves, and one on its own turn slows down."""
        now = self._among_spirits() - before
        notes: list[str] = []
        order = self.turn_order() if now else []
        for caster_id, foe_id in sorted(now, key=lambda x: order.index(x[1])):
            foe = self.combatants[foe_id]
            if foe_id == self.current and (foe_id, "among-spirits") not in self._once_per_turn:
                self._once_per_turn.add((foe_id, "among-spirits"))
                turn, feet = self.turns[foe_id], effective_speed(foe, foe.speed)
                turn.movement = max(0, turn.movement - (feet - feet // 2))
            notes += self._spirits_strike(caster_id, foe)
        return notes

    def _spirits_linger(self: Encounter, who: str) -> list[str]:
        """A foe ends its turn among the spirits."""
        return [n for caster_id, foe in sorted(self._among_spirits()) if foe == who
                for n in self._spirits_strike(caster_id, self.combatants[who])]

    def _spirits_strike(self: Encounter, caster_id: str, foe: Combatant) -> list[str]:
        key = (foe.id, f"spirits of {caster_id}")
        conc = self.concentration.get(caster_id)
        if conc is None or key in self._once_per_turn or foe.dead:
            return []
        self._once_per_turn.add(key)
        srd: Srd = load_srd()
        p = spell_profile(srd, SPIRITS)
        caster = self.combatants[caster_id]
        dice = damage_dice(p, slot_level=conc.slot, character_level=casting_numbers(srd, caster, SPIRITS).level)
        save = combatant_save(foe, "wis", conc.dc, self.rng, dodging=self.turns[foe.id].dodging,
                              rescue_die=self._held_die(foe.id), advantage_from=spell_save_edges(srd, foe, p)[0], damage_type="radiant")
        total = roll(parse(dice), self.rng).total
        report = apply_hit(foe, [(total // 2 if save.success else total, "radiant")], nonlethal=self.nonlethal)
        shown = "automatic failure" if save.auto_fail else save.shown
        verb = "saves" if save.success else "fails"
        fate = f" {foe.name} is defeated." if report.died else ""
        notes = [(f"👻 Spirit Guardians: {foe.name} {verb} {shown} vs DC {conc.dc} and takes {report.taken} radiant "
                 f"damage.{fate}")]
        if caster.character is None and foe.character is not None:
            notes += [x for x in (self.teach("save"),) if x]
        if save.rescue:
            notes.append(self._rescue_note(foe, save.rescue))
        if report.taken:
            notes += self._shows_itself(caster_id)
        return notes + self.after_damage(foe.id, report)
