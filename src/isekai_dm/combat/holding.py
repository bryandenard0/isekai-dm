"""Spells that take a creature out of its turn without felling it: Sleep, Entangle's vines and Command. Mixed into
Encounter."""
from __future__ import annotations

from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.casting import spell_save_edges
from isekai_dm.combat.combatant import Combatant, combatant_save
from isekai_dm.combat.conditions import add_condition
from isekai_dm.rules.spellcasting import SpellError
from isekai_dm.srd import Srd, load_srd
from isekai_dm.srd.spell_profiles import SpellProfile, spell_profile

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Concentration, Encounter

DROWSY, ASLEEP = "drowsy", "asleep"      # Sleep's two steps
VINES = "vines"                          # Restrained by Entangle
GROVELING = "groveling"                  # Command: from the failed save to the end of the turn it costs
HYPNOTIZED = "hypnotized"                # Hypnotic Pattern
WEAPON = "spiritual-weapon"
HOLDERS = ("hold-person", "sleep", "hypnotic-pattern")     # nothing but a hold: over once it holds no one
WEAPON_REACH = 30                        # 5 ft from where it struck, 20 ft of flight, 5 ft to the next target
_CANT = ("paralyzed", "petrified", "stunned", "incapacitated")


def why_idle(c: Combatant) -> str | None:
    """Why a creature still in the fight can't take its turn, as one line; None if it can."""
    if not c.in_fight:
        return None
    if ASLEEP in c.effects:
        return f"💤 {c.name} is asleep. Damage wakes them, or an ally within 5 feet using Help."
    if GROVELING in c.effects:
        return f"🙇 {c.name} must grovel: they fall Prone and lose the turn."
    if HYPNOTIZED in c.effects:
        return f"💫 {c.name} is dazed. Damage frees them, or an ally within 5 feet using Help."
    if DROWSY in c.effects:
        return f"💫 {c.name} is falling asleep and can't act."
    cond = next((x for x in _CANT if x in c.conditions), None)
    return f"💫 {c.name} is {cond.title()} and can't act." if cond else None


class HoldingFeatures:
    # --- when the spell lands ----------------------------------------------------------------------------------
    def _snare(self: Encounter, p: SpellProfile, outcomes) -> tuple[list[tuple[str, str]], list[str]]:
        """What Sleep, Entangle and Command leave besides a condition: ([(target, effect)], notes)."""
        held: list[tuple[str, str]] = []
        notes: list[str] = []
        for o in outcomes:
            t = self.combatants[o.target_id]
            if p.index == "sleep" and "incapacitated" in o.conditions:
                t.effects.add(DROWSY)
                held.append((t.id, DROWSY))
                notes.append(f"💤 {t.name} sways on their feet, and saves again when their next turn ends.")
            elif p.index == "entangle" and "restrained" in o.conditions:
                t.effects.add(VINES)
                held.append((t.id, VINES))
            elif p.index == "command" and o.save is not None and not o.save.success and not t.dead:
                t.effects.add(GROVELING)
                notes.append(f"🙇 {t.name} will grovel: on their next turn they fall Prone, and the turn ends.")
        return held, notes

    # --- Sleep ---------------------------------------------------------------------------------------------------
    def _drowsy_saves(self: Encounter, who: str) -> list[str]:
        """The end of a drowsy creature's turn: it shakes the spell off, or falls asleep."""
        c, notes = self.combatants[who], []
        for conc in self.concentration.values():
            if conc.spell != "sleep" or (who, DROWSY) not in conc.effects:
                continue
            srd = load_srd()
            helps, _ = spell_save_edges(srd, c, spell_profile(srd, "sleep"))
            save = combatant_save(c, conc.save_ability, conc.dc, self.rng, rescue_die=self._held_die(who),
                                  advantage_from=helps)
            if save.rescue:
                notes.append(self._rescue_note(c, save.rescue))
            self._free_from(conc, c)
            if save.success:
                notes.append(f"{c.name} shakes off the Sleep: {save.shown} vs DC {conc.dc}.")
            elif c.in_fight and self._fall_asleep(conc, c):
                notes.append(f"💤 {c.name} falls asleep: {save.shown} vs DC {conc.dc}. Damage wakes them, or someone "
                             "within 5 feet using an action.")
        self._drop_empty_holds()
        return notes

    def _fall_asleep(self: Encounter, conc: Concentration, c: Combatant) -> bool:
        ok, _ = add_condition(c, "unconscious")
        if ok:
            c.effects.add(ASLEEP)
            conc.effects += [(c.id, "unconscious"), (c.id, ASLEEP)]
        return ok

    def _free_from(self: Encounter, conc: Concentration, c: Combatant) -> None:
        """Take everything one spell holds on a creature off it."""
        mine = [x for x in conc.effects if x[0] == c.id]
        conc.effects[:] = [x for x in conc.effects if x[0] != c.id]
        for _, name in mine:
            self._lift(c, name)

    def _drop_empty_holds(self: Encounter) -> None:
        """A hold that holds no one is over: its caster stops concentrating."""
        for caster_id, conc in list(self.concentration.items()):
            if conc.spell in HOLDERS and not conc.effects:
                del self.concentration[caster_id]

    def _wakes(self: Encounter, c: Combatant) -> list[str]:
        """Sleep and Hypnotic Pattern let go of a creature that's hurt or shaken."""
        was = {x for x in (ASLEEP, DROWSY, HYPNOTIZED) if x in c.effects}
        if not was:
            return []
        for conc in self.concentration.values():
            if conc.spell in ("sleep", "hypnotic-pattern"):
                self._free_from(conc, c)
        self._drop_empty_holds()
        c.effects -= was
        if not c.in_fight:
            return []
        return [f"☀️ {c.name} wakes." if ASLEEP in was else f"{c.name} snaps out of the Hypnotic Pattern."
                if HYPNOTIZED in was else f"☀️ {c.name} shakes off the Sleep."]

    def shake_awake(self: Encounter, target_id: str) -> str:
        """An action: wake someone within 5 feet from Sleep or Hypnotic Pattern."""
        me, t = self.actor, self._get(target_id)
        if not {ASLEEP, DROWSY, HYPNOTIZED} & t.effects:
            raise ActionError(f"{t.name} isn't asleep.")
        self._require_within(me, t, 5, "Waking someone")
        self.use("action")
        self._wakes(t)
        return f"☀️ {me.name} shakes {t.name} awake."

    # --- Command ---------------------------------------------------------------------------------------------------
    def _grovels(self: Encounter, c: Combatant) -> list[str]:
        """The turn Command costs: Prone, and nothing else."""
        if GROVELING not in c.effects:
            return []
        if not c.in_fight:
            c.effects.discard(GROVELING)
            return []
        add_condition(c, "prone")
        turn = self.turns[c.id]
        turn.action = turn.bonus_action = False
        turn.movement = 0
        return [f"🙇 {c.name} grovels, and the turn is over."]

    # --- Entangle ---------------------------------------------------------------------------------------------------
    def _vines_on(self: Encounter, c: Combatant) -> Concentration | None:
        return next((conc for conc in self.concentration.values() if (c.id, VINES) in conc.effects), None)

    def _tear_free(self: Encounter, srd: Srd, c: Combatant, conc: Concentration):
        """An action: Athletics against the spell's DC. Returns (check, lines)."""
        self.use("action")
        result = self._skill_check(srd, c, "str", "athletics", conc.dc)
        shown = f"Athletics {result.total} vs DC {conc.dc}"
        if not result.success:
            return result, [*result.notes, f"🌿 {c.name} pulls at the vines: {shown}, still caught."]
        self._free_from(conc, c)
        turn = self.turns[c.id]
        if not turn.moved:                                       # its Speed is back, this turn too
            turn.movement = max(turn.movement, self._speed_now(c))
        return result, [*result.notes, f"🌿 {c.name} breaks out of the vines: {shown}."]

    # --- Spiritual Weapon --------------------------------------------------------------------------------------------
    def _weapon_reaches(self: Encounter, caster_id: str, target_id: str) -> bool:
        """The weapon flies up to 20 feet from where it last struck."""
        conc = self.concentration.get(caster_id)
        at = self.board.positions.get(target_id) if self.board is not None else None
        if conc is None or conc.spot is None or at is None:
            return True
        return self.board.distance(conc.spot, at) <= WEAPON_REACH

    def _weapon_ready(self: Encounter, caster: Combatant, p: SpellProfile, targets: list[str]) -> None:
        for t in targets if p.index == WEAPON else ():
            if not self._weapon_reaches(caster.id, t):
                raise SpellError(f"The Spiritual Weapon flies 20 feet a turn, and {self._get(t).name} is too far from "
                                 "where it struck last.")
