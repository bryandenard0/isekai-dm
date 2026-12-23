"""Grappling and shoving (SRD 5.2.1, the Unarmed Strike's other two options), for characters and monsters alike.

A grapple is `Combatant.grappling` on the one holding and the Grappled condition on the one held. It ends when they
escape, are moved apart, or the grappler is Incapacitated or lets go."""
from __future__ import annotations

from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import require_can_act
from isekai_dm.combat.board import Square
from isekai_dm.combat.combatant import Combatant, combatant_save
from isekai_dm.combat.conditions import add_condition, remove_condition, save_context
from isekai_dm.combat.monk import martial_arts_applies
from isekai_dm.rules.abilities import ABILITY_NAMES, modifier, proficiency_bonus
from isekai_dm.rules.derived import skill_bonus
from isekai_dm.rules.dice import RollMode
from isekai_dm.rules.feats import has_feat
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.srd import Srd, load_srd

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Encounter

SIZES = ("Tiny", "Small", "Medium", "Large", "Huge", "Gargantuan")
SHOVES = ("push", "prone")
REACH = 5
FISTS = "Unarmed Strike"
DRAG = 5                                      # extra feet for every square moved with someone in tow


def size_rank(enc: Encounter, srd: Srd, c: Combatant) -> int:
    form = enc.wild_forms.get(c.id)
    if form is not None or c.monster_index:
        size = srd.monster(form.beast if form else c.monster_index).get("size", "Medium")
    else:
        size = srd.species(c.character.species_index).get("size", "Medium")
    rank = SIZES.index(size) if size in SIZES else SIZES.index("Medium")
    return max(rank, SIZES.index("Large")) if enc._lasting("giants-minute", c.id) else rank


def _escape_skill(srd: Srd, c: Combatant) -> tuple[str, str]:
    """Athletics or Acrobatics, whichever this creature is better at."""
    options = (("str", "athletics"), ("dex", "acrobatics"))
    if c.character is not None:
        return max(options, key=lambda o: skill_bonus(srd, c.character, o[1]))
    listed = {p["proficiency"]["index"]: p["value"] for p in srd.monster(c.monster_index).get("proficiencies", [])}
    return max(options, key=lambda o: listed.get(f"skill-{o[1]}", modifier(c.ability_scores[o[0]])))


def two_handed(srd: Srd, weapon: str) -> bool:
    record = srd.equipment(resolve_weapon(srd, weapon).rules_index)
    return any(p["index"] == "two-handed" for p in record.get("properties", []))


def one_handed(srd: Srd, c: Combatant) -> str:
    """What someone holding a creature attacks with: their first weapon that leaves a hand free, else a fist."""
    return next((w for w in c.character.weapons if not two_handed(srd, w)), FISTS)


class GrappleFeatures:
    """Mixed into Encounter."""

    # --- who holds whom -----------------------------------------------------------------------------------
    def grapplers_of(self: Encounter, target_id: str) -> list[Combatant]:
        return [c for c in self.combatants.values() if c.grappling == target_id]

    def grapple_dc(self: Encounter, srd: Srd, c: Combatant) -> int:
        """8 + Strength modifier + proficiency bonus (a Monk's Martial Arts may use Dexterity)."""
        if c.grip_dc is not None:
            return c.grip_dc
        best = c.ability_scores["str"]
        if martial_arts_applies(c):
            best = max(best, c.ability_scores["dex"])
        pb = (proficiency_bonus(c.character.level) if c.character is not None
              else srd.monster(c.monster_index).get("proficiency_bonus", 2))
        return 8 + modifier(best) + pb

    # --- checks ---------------------------------------------------------------------------------------------
    def _grip_ready(self: Encounter, srd: Srd, c: Combatant, t: Combatant, what: str) -> None:
        """Whether `c` could grapple `t`, or shove it ("push" or "prone"). Raises before anything is spent."""
        if what != "grapple" and what not in SHOVES:
            raise ActionError("A shove either pushes (push) or knocks down (prone).")
        verb = "grapple" if what == "grapple" else "shove"
        if c.id == t.id:
            raise ActionError(f"You can't {verb} yourself.")
        if t.down:
            raise ActionError(f"{t.name} is already down.")
        if size_rank(self, srd, t) > size_rank(self, srd, c) + 1:
            raise ActionError(f"{t.name} is too big for {c.name} to {verb}.")
        if what == "prone" and "prone" in t.condition_immunities:
            raise ActionError(f"{t.name} can't be knocked Prone.")
        if what != "grapple":
            return
        if "grappled" in t.condition_immunities:
            raise ActionError(f"{t.name} can't be Grappled.")
        if c.grappling == t.id:
            raise ActionError(f"{c.name} is already holding {t.name}.")
        if c.grappling is not None:
            raise ActionError(f"{c.name} is holding {self.combatants[c.grappling].name}; let go first.")
        ch = c.character
        if c.id in self.wild_forms or (ch is not None and ch.shield and ch.weapons):
            raise ActionError(f"{c.name} needs a free hand to grapple.")

    def _hands_free_for(self: Encounter, srd: Srd, c: Combatant, weapon: str) -> None:
        """A two-handed weapon can't be used by someone holding a creature."""
        if c.grappling is None or c.character is None or c.id in self.wild_forms:
            return
        if two_handed(srd, weapon):
            raise ActionError(f"The {weapon} needs two hands, and {c.name} is holding "
                              f"{self.combatants[c.grappling].name}. Let go first.")

    # --- grapple and shove ---------------------------------------------------------------------------------
    def grapple(self: Encounter, srd: Srd, target_id: str) -> list[str]:
        """Grapple in place of one attack."""
        return self._grip(srd, target_id, "grapple")

    def shove(self: Encounter, srd: Srd, target_id: str, how: str = "push") -> list[str]:
        """Shove in place of one attack: `how` is "push" (5 feet away) or "prone"."""
        return self._grip(srd, target_id, how)

    def _grip(self: Encounter, srd: Srd, target_id: str, what: str) -> list[str]:
        c, t = self.actor, self._get(target_id)
        require_can_act(c)
        self._grip_ready(srd, c, t, what)
        if c.id not in self.wild_forms and c.character is not None:
            self._board_kwargs(srd, c, t, FISTS)             # reach, cover and sight
        else:
            self._require_within(c, t, REACH, "Grapple" if what == "grapple" else "Shove")
        self._pay_attack(srd, c, FISTS, False)
        if c.id in self.hide_totals:
            self._end_hiding(c.id)
        self._turn_attacks.setdefault(c.id, []).append((t.id, "unarmed-strike", False))
        return self._apply_grip(srd, c, t, what)

    def _apply_grip(self: Encounter, srd: Srd, c: Combatant, t: Combatant, what: str,
                    abilities: tuple[str, ...] = ("str", "dex")) -> list[str]:
        """The target's save, and what a failure means. Everything is already checked and paid for."""
        dc = self.grapple_dc(srd, c)
        dodging = self.turns[t.id].dodging

        def worth(ability: str) -> float:
            ctx = save_context(t, ability, dodging=dodging)
            swing = {RollMode.ADVANTAGE: 3.5, RollMode.DISADVANTAGE: -3.5}.get(ctx.mode, 0)
            return t.save_bonuses[ability] + swing
        ability = max(abilities, key=worth)
        save = combatant_save(t, ability, dc, self.rng, dodging=dodging, rescue_die=self._held_die(t.id))
        notes = [self._rescue_note(t, save.rescue)] if save.rescue else []
        if c.id in self.rage_added and c.id == self.current and t.side != c.side:
            self.rage_kept[c.id] = True                     # forcing an enemy to save extends the Rage
        aim = {"grapple": f"tries to grapple {t.name}", "push": f"tries to shove {t.name} back",
               "prone": f"tries to knock {t.name} down"}[what]
        rolled = ("it automatically fails the save" if save.auto_fail
                  else f"{ABILITY_NAMES[ability]} save {save.shown} vs DC {dc}")
        head = f"🤼 {c.name} {aim}: {rolled}."
        if save.success:
            return [f"{head} {t.name} holds firm.", *notes]
        if what == "grapple":
            add_condition(t, "grappled")
            c.grappling = t.id
            return [f"{head} {t.name} is Grappled: its Speed is 0.", *notes]
        if what == "prone":
            fell, why = add_condition(t, "prone")
            return [f"{head} {t.name} falls Prone." if fell else f"{head} {why}", *notes]
        if self.board is None:
            return [f"{head} {self._unmoved(t) or f'{t.name} is pushed 5 feet away.'}", *notes]
        return [f"{head} {self.push(t.id, c.id, 5)}", *notes]

    # --- a grab with a punch (Grappler; Heavy Hitter) --------------------------------------------------------
    def _then_ready(self: Encounter, srd: Srd, c: Combatant, t: Combatant, weapon: str, then: tuple[str, ...], *,
                    reaction: bool) -> None:
        """Whether a hit with this attack may also grapple or shove. Raises before anything is spent."""
        if resolve_weapon(srd, weapon).rules_index != "unarmed-strike":
            raise ActionError("That works with an Unarmed Strike.")
        if c.character is None or c.id in self.wild_forms or not self._may_add(srd, c, then, reaction=reaction):
            raise ActionError(f"{c.name} can't grab or shove with a punch like that.")
        for what in then:
            self._grip_ready(srd, c, t, what)

    def _may_add(self: Encounter, srd: Srd, c: Combatant, then: tuple[str, ...], *, reaction: bool) -> bool:
        if "pugilist-heavy-hitter" in c.features:
            both = then[0] == "grapple" and then[1:] and then[1] != "grapple"
            if len(then) == 1 or (len(then) == 2 and both and "squared-circle-bone-bender" in c.features):
                return True
        if then != ("grapple",) or not has_feat(srd, c.character, "grappler") or reaction:
            return False
        self._once(c, "punch-and-grab", "Punch and Grab")
        return True

    def _land_then(self: Encounter, srd: Srd, c: Combatant, t: Combatant, then: tuple[str, ...]) -> list[str]:
        """The punch landed: now the grapple or shove. A push comes last, or it would break the grapple."""
        if t.down:
            return []
        self._once_per_turn.add((c.id, "punch-and-grab"))
        return [line for what in then for line in self._apply_grip(srd, c, t, what)]

    # --- getting free ----------------------------------------------------------------------------------------
    def escape_grapple(self: Encounter, srd: Srd):
        """An action: Athletics or Acrobatics against the grappler's DC. Returns (check, lines)."""
        c = self.actor
        holders = self.grapplers_of(c.id)
        vines = self._vines_on(c)
        if not holders and vines is not None:
            return self._tear_free(srd, c, vines)
        if not holders:
            raise ActionError(f"{c.name} isn't Grappled by anyone.")
        self.use("action")
        holder = max(holders, key=lambda h: self.grapple_dc(srd, h))
        ability, skill = _escape_skill(srd, c)
        dc = self.grapple_dc(srd, holder)
        tight = self._bends_bones(srd, holder)
        result = self._skill_check(srd, c, ability, skill, dc, disadvantage=tight is not None)
        lead = [tight] if tight else []
        shown = f"{srd.skill(skill)['name']} {result.total} vs DC {dc}"
        if not result.success:
            return result, [*lead, *result.notes, f"💪 {c.name} strains against {holder.name}'s grip: {shown}. Still held."]
        self._release(holder)
        return result, [*lead, *result.notes, f"💪 {c.name} breaks free of {holder.name}'s grip: {shown}."]

    def let_go(self: Encounter) -> str:
        c = self.actor
        if c.grappling is None:
            raise ActionError(f"{c.name} isn't holding anyone.")
        name = self.combatants[c.grappling].name
        self._release(c)
        return f"👐 {c.name} lets go of {name}."

    def _release(self: Encounter, holder: Combatant) -> None:
        t = self.combatants.get(holder.grappling)
        holder.grappling = None
        if t is None or self.grapplers_of(t.id):
            return
        remove_condition(t, "grappled")
        turn = self.turns.get(t.id)
        if t.id == self.current and turn is not None and not turn.moved:   # its Speed is back, this turn too
            turn.movement = max(turn.movement, self._speed_now(t))

    def _grapple_lapses(self: Encounter) -> list[str]:
        """End every grapple whose grappler can't hold on, or whose two creatures are apart."""
        notes = []
        for c in self.combatants.values():
            if c.grappling is None:
                continue
            t = self.combatants[c.grappling]
            apart = (self.board is not None and {c.id, t.id} <= self.board.positions.keys()
                     and self.board.distance_between(c.id, t.id) > REACH)
            lost = c.down or "incapacitated" in c.conditions
            if not (apart or lost or t.down):
                continue
            self._release(c)
            if not t.down:
                notes.append(f"{t.name} is free of {c.name}'s grip.")
        return notes

    # --- moving with someone in tow ----------------------------------------------------------------------------
    def _drag_cost(self: Encounter, mover: Combatant) -> int:
        """Extra feet for each square: 5 with a creature in tow, unless it is Tiny or two sizes smaller (or, with the
        Grappler feat, no bigger than the mover)."""
        if mover.grappling is None:
            return 0
        srd = load_srd()
        theirs, mine = size_rank(self, srd, self.combatants[mover.grappling]), size_rank(self, srd, mover)
        if theirs == 0 or mine - theirs >= 2:
            return 0
        wrestler = mover.character is not None and has_feat(srd, mover.character, "grappler")
        return 0 if wrestler and theirs <= mine else DRAG

    def _trail(self: Encounter, mover: Combatant, left: Square) -> None:
        """The creature in tow takes the square the mover just left, if nobody else is there."""
        if mover.grappling is not None and self.board.occupant(left) in (None, mover.grappling):
            self.board.positions[mover.grappling] = left

    def _settle_drag(self: Encounter, mover: Combatant) -> list[str]:
        """After the move, the creature in tow ends on a free square beside the mover; with none, it slips free."""
        if mover.grappling is None:
            return []
        board, held = self.board, mover.grappling
        here, there = board.positions[mover.id], board.positions[held]
        if board.distance(here, there) > REACH:
            near = [Square(here.col + dc, here.row + dr) for dc in (-1, 0, 1) for dr in (-1, 0, 1) if dc or dr]
            free = [sq for sq in near if board.in_bounds(sq) and board.terrain_at(sq) != "wall"
                    and board.occupant(sq) is None]
            if free:
                board.positions[held] = min(free, key=lambda sq: (board.distance(sq, there), sq.row, sq.col))
        return self._grapple_lapses()
