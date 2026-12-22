"""The Iaijutsu Practitioner in a fight: the draw, sheathing, and what the four Iai Schools add.

`Combatant.sheathed` is true only while the Iai Blade is in its scabbard and a hand is free to draw it. Every benefit
of a sheathed blade reads that one flag."""
from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import AttackMods, CombatAttack
from isekai_dm.combat.board import BoardError, Square, neighbors, step_cost
from isekai_dm.combat.combatant import Combatant
from isekai_dm.combat.conditions import effective_speed
from isekai_dm.rules.abilities import modifier
from isekai_dm.rules.derived import IAI_BLADE, carries_iai_blade, skill_bonus
from isekai_dm.rules.features import class_specific
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.srd import Srd

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Encounter

DRAW = "The draw"
FOCUS = "concentrated-blow"          # what the Practitioner concentrates on; not a spell
DASH_FEET = 10
GUARD = "school-of-resilience-guarded-scabbard"


def blade_die(srd: Srd, c: Combatant, weapon_index: str) -> str | None:
    """The Iai Blade's own die, which grows with its Practitioner."""
    if weapon_index != IAI_BLADE or "iaijutsu-iai-blade" not in c.features:
        return None
    return f"1d{class_specific(srd, c.character)['blade_die']}"


def draw_bonus(srd: Srd, c: Combatant) -> int:
    times = class_specific(srd, c.character)["draw_multiplier"]
    return max(0, modifier(c.character.ability_scores["cha"])) * times


class IaijutsuFeatures:
    """Mixed into Encounter."""

    # --- the draw -----------------------------------------------------------------------------------------
    def _drawing(self: Encounter, srd: Srd, c: Combatant, weapon: str) -> bool:
        return (c.sheathed and c.id not in self.wild_forms
                and resolve_weapon(srd, weapon).rules_index == IAI_BLADE)

    def _draw(self: Encounter, c: Combatant, target_id: str | None, hit: bool) -> None:
        """The blade leaves its scabbard, and with it whatever a sheathed blade gave."""
        c.sheathed = False
        if GUARD in c.features:
            c.ac -= 1
        self._lose_focus(c)
        if c.id == self.current:
            self._drew[c.id] = (target_id, hit)

    def _draw_mods(self: Encounter, srd: Srd, c: Combatant, mods: AttackMods) -> AttackMods:
        """What a draw adds to its attack."""
        bonus = draw_bonus(srd, c)
        mods = replace(mods, flat_damage=(*mods.flat_damage, (DRAW, bonus)) if bonus else mods.flat_damage)
        if c.focused_blow:
            mods = replace(mods, advantage=(*mods.advantage, f"Advantage: {c.name}'s Concentrated Blow."))
        return mods

    def _draw_note(self: Encounter, c: Combatant, result: CombatAttack) -> str:
        bonus = next((n for label, n, _ in result.extra if label == DRAW), 0)
        return f"🗡️ {c.name} draws: +{bonus} from the draw." if bonus else f"🗡️ {c.name} draws the blade."

    def _sheathe(self: Encounter, c: Combatant) -> None:
        if not c.sheathed:
            c.sheathed = True
            if GUARD in c.features:
                c.ac += 1

    def _scabbard(self: Encounter, srd: Srd) -> Combatant:
        c = self._feature_user("iaijutsu-draw", "an Iai Blade to draw")
        if c.character.shield:
            raise ActionError(f"{c.name} needs a free hand for the scabbard, and a Shield is in the way.")
        if not carries_iai_blade(srd, c.character):
            raise ActionError(f"{c.name} isn't carrying an Iai Blade.")
        return c

    def sheathe(self: Encounter, srd: Srd) -> str:
        """A Bonus Action: the blade goes back, ready for the next draw."""
        c = self._scabbard(srd)
        if c.sheathed:
            raise ActionError(f"{c.name}'s blade is already sheathed.")
        self.use("bonus_action")
        self._sheathe(c)
        return f"🗡️ {c.name} sheathes the blade, ready to draw again."

    # --- Patience -------------------------------------------------------------------------------------------
    def concentrated_blow(self: Encounter, srd: Srd) -> str:
        """The whole turn, from its start: sheathe and concentrate. The next draw has Advantage and double damage."""
        from isekai_dm.combat.encounter import Concentration

        c = self._feature_user("school-of-patience-concentrated-blow", "Concentrated Blow")
        self._scabbard(srd)
        turn = self.turns[c.id]
        if c.focused_blow:
            raise ActionError(f"{c.name} is already focused: draw to let it go.")
        if turn.moved or turn.attacks_made or not (turn.action and turn.bonus_action):
            raise ActionError("Concentrated Blow takes the whole turn, from its start.")
        self.use("action")
        self.use("bonus_action")
        turn.movement = turn.free_move = 0
        notes = self.end_concentration(c.id)
        self._sheathe(c)
        c.focused_blow = True
        self.focus[c.id] = False
        self.concentration[c.id] = Concentration(c.id, FOCUS, "Concentrated Blow")
        said = f"🧘 {c.name} sheathes the blade and focuses. The next draw has Advantage and deals double damage."
        return "\n".join([*notes, said])

    def _lose_focus(self: Encounter, c: Combatant) -> None:
        c.focused_blow = False
        self.focus.pop(c.id, None)
        held = self.concentration.get(c.id)
        if held is not None and held.spell == FOCUS:
            del self.concentration[c.id]

    def _focus_fades(self: Encounter, who: str) -> list[str]:
        """At the end of a turn: the focus lasts through the Practitioner's next turn, no longer."""
        if who not in self.focus:
            return []
        if not self.focus[who]:
            self.focus[who] = True
            return []
        c = self.combatants[who]
        self._lose_focus(c)
        return [f"{c.name}'s focus fades: the draw never came."]

    # --- Persistence ------------------------------------------------------------------------------------------
    def passing_cut(self: Encounter, srd: Srd, to: str) -> list:
        """Right after a draw: up to 10 feet in a straight line, through foes, with no Opportunity Attacks. Each foe
        passed is attacked, except the one the draw was for; once one attack has hit, later ones deal half."""
        c = self._feature_user("school-of-persistence-passing-cut", "Passing Cut")
        board = self._need_board()
        if c.id not in self._drew:
            raise ActionError("Passing Cut follows a draw: attack with a sheathed blade first.")
        path = self._straight_dash(c, to)
        drawn_on, landed = self._drew.pop(c.id)
        among = self._among_spirits()
        cuts: list[CombatAttack] = []
        for sq in path:
            foe = self.combatants.get(board.occupant(sq) or "")
            if (foe is not None and foe.side != c.side and foe.id != drawn_on and not foe.down
                    and foe.id not in self.hide_totals):
                a = self._cut_in_passing(srd, c, foe, half=landed)
                landed = landed or a.hit
                cuts.append(a)
            if not c.conscious:                       # something struck back
                return cuts
            board.positions[c.id] = sq
        self.turns[c.id].moved = True
        after = self._spirit_entries(among) + self._grapple_lapses()
        if self.hide_totals:
            after += self._reveal_hidden(srd)
        return [f"💨 {c.name} dashes in a line to {path[-1]}.", *cuts, *after]

    def _straight_dash(self: Encounter, c: Combatant, to: str) -> list[Square]:
        """The squares of the dash, in order. Raises ActionError while nothing has been spent."""
        board = self.board
        here = board.positions[c.id]
        try:
            goal = board.square(to)
        except BoardError as e:
            raise ActionError(str(e)) from e
        if effective_speed(c, c.speed) == 0:
            raise ActionError(f"{c.name} can't move right now (speed 0).")
        dc, dr = goal.col - here.col, goal.row - here.row
        steps = max(abs(dc), abs(dr))
        if not steps or (dc and dr and abs(dc) != abs(dr)):
            raise ActionError(f"Passing Cut goes in a straight line, and {goal} isn't on one from {here}.")
        path = [Square(here.col + dc // steps * i, here.row + dr // steps * i) for i in range(1, steps + 1)]
        before = here
        for sq in path:
            if sq not in neighbors(board, before):
                raise ActionError(f"There's a wall in the way of a dash to {goal}.")
            before = sq
        if sum(step_cost(board, sq) for sq in path) > DASH_FEET:
            raise ActionError(f"{goal} is too far: Passing Cut dashes up to {DASH_FEET} feet.")
        if board.occupant(goal) is not None:
            raise ActionError(f"{goal} is taken by {self.combatants[board.occupant(goal)].name}; the dash must end on "
                              "an empty square.")
        return path

    def past(self: Encounter, foe_id: str) -> str:
        """The square just beyond a foe in reach, in a straight line from the current combatant."""
        board = self._need_board()
        here, there = board.positions[self.current], board.positions[foe_id]
        if board.distance(here, there) != 5:
            raise ActionError(f"{self.combatants[foe_id].name} isn't beside {self.actor.name}; name the square to dash to.")
        return str(Square(2 * there.col - here.col, 2 * there.row - here.row))

    def _cut_in_passing(self: Encounter, srd: Srd, c: Combatant, foe: Combatant, *, half: bool) -> CombatAttack:
        blade = next(w for w in c.character.weapons if resolve_weapon(srd, w).rules_index == IAI_BLADE)
        kwargs = self._board_kwargs(srd, c, foe, blade) or {}
        kwargs = {"within_5ft": True, "ranged": False, **kwargs}

        def halved(parts):
            return [(n // 2, kind) for n, kind in parts], ["A later cut of the same dash: half damage."]
        return self._resolve_attack(srd, c, foe, blade, attack_action=False, damage_hook=halved if half else None,
                                    flat_damage=(("The dash", max(0, skill_bonus(srd, c.character, "sleight-of-hand"))),),
                                    **kwargs)


def doubled(parts):
    """Concentrated Blow: the whole strike, twice."""
    return [(n * 2, kind) for n, kind in parts], ["🧘 Concentrated Blow: double damage."]
