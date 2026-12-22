"""The hound of a Pugilist with the Dog and Hound subclass. It fights as a creature of its own, but has no place in the
turn order: it acts on its owner's turn, follows them and Dodges until it gets an order."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import require_can_act
from isekai_dm.combat.board import Board, Square, reachable
from isekai_dm.combat.combatant import Combatant, from_monster
from isekai_dm.rules.abilities import ABILITIES, modifier, proficiency_bonus
from isekai_dm.rules.character import Character
from isekai_dm.rules.hound import CON, hound_ac, hound_max_hp
from isekai_dm.srd import Srd

if TYPE_CHECKING:
    from isekai_dm.combat.attack import CombatAttack
    from isekai_dm.combat.encounter import Encounter

HOUND = "pugilists-hound"
BITE = "Bite"
FAR = 10_000                          # feet: any path at all


def from_hound(srd: Srd, ch: Character, *, protected: bool) -> Combatant:
    """The hound as it enters a fight. Its Constitution bonus, AC, bite and HP come from its owner."""
    con, pb = modifier(ch.ability_scores["con"]), proficiency_bonus(ch.level)
    c = from_monster(srd, HOUND, combatant_id=f"{ch.name}'s hound", side="party")
    bonuses = {a: (CON if a == "con" else modifier(c.ability_scores[a])) + pb for a in ABILITIES}
    record = srd.monster(HOUND)["actions"][0]
    bite = {**record, "attack_bonus": con + pb, "damage": [{**record["damage"][0], "damage_dice": f"2d4{2 + con:+d}"}]}
    return replace(c, name=ch.hound["name"], owner=ch.name, protected=protected, ac=hound_ac(ch),
                   max_hp=hound_max_hp(ch), hp=ch.hound["hp"], save_bonuses=bonuses, check_bonuses=dict(bonuses),
                   attacks=(bite,), grip_dc=8 + con + pb)


def has_hound(ch: Character) -> bool:
    return ch.hound is not None and not ch.hound["fallen"]


def place_hound(board: Board, combatants: list[Combatant], owner: Combatant, hound: Combatant) -> bool:
    """Set the hound down on the free square nearest its owner by path. False when the board is full."""
    start, taken = board.positions[owner.id], frozenset(board.positions.values())
    foes = frozenset(board.positions[c.id] for c in combatants if c.side != owner.side)
    near = reachable(board, start, FAR, blocked=foes, occupied=taken)
    if not near:
        near = {sq: board.distance(start, sq) for c in range(board.width) for r in range(board.height)
                if (sq := Square(c, r)) not in taken and board.terrain_at(sq) != "wall"}
    if not near:
        return False
    board.positions[hound.id] = min(near, key=lambda sq: (near[sq], board.distance(start, sq), sq.col, sq.row))
    return True


class HoundFeatures:
    """Mixed into Encounter."""

    # --- whose it is --------------------------------------------------------------------------------------
    def _hounds(self: Encounter, owner_id: str) -> list[Combatant]:
        return [c for c in self.combatants.values() if c.owner == owner_id]

    def hound_of(self: Encounter, owner_id: str) -> Combatant | None:
        """The living hound of this creature, up or not."""
        return next((c for c in self._hounds(owner_id) if not c.dead), None)

    def turn_order(self: Encounter) -> list[str]:
        """Everyone in the fight in the order they act, each hound after its owner."""
        out: list[str] = []
        for cid in self.order:
            if cid not in out:
                out += [cid, *(c.id for c in self._hounds(cid))]
        return out

    @contextmanager
    def acting(self: Encounter, cid: str):
        """The hound acts on its owner's turn: for as long as this lasts, it is the current creature."""
        before, self.current = self.current, cid
        try:
            yield self.combatants[cid]
        finally:
            self.current = before

    def _hounds_leave(self: Encounter) -> None:
        """A hound whose owner has died runs off, alive."""
        for c in self.combatants.values():
            if c.owner is None or c.dead or not self.combatants[c.owner].dead:
                continue
            c.dead = c.left = True
            self._end_hiding(c.id)
            if self.board is not None:
                self.board.positions.pop(c.id, None)
            self.gift_notes += [f"🐕 With {self.combatants[c.owner].name} gone, {c.name} runs from the fight.",
                                *self._grapple_lapses()]

    # --- its part of the turn --------------------------------------------------------------------------------
    def hound_turn(self: Encounter, srd: Srd) -> list[str]:
        """The rest of the hound's turn, after its owner's: without an order it Dodges and follows. With no one to give
        orders, it fights on by itself."""
        from isekai_dm.combat.tactics import _act
        from isekai_dm.gifts.tricks.hooks import FROZEN
        owner = self.actor
        dog = self.hound_of(owner.id)
        if dog is None or not dog.conscious or owner.dead or FROZEN in owner.effects:
            return []
        with self.acting(dog.id):
            try:
                require_can_act(dog)
            except ActionError as e:
                return [f"💫 {e}"]
            lines, turn = self.stand_up(), self.turns[dog.id]
            alone = not owner.conscious or "incapacitated" in owner.conditions
            if turn.action and (alone or self.fear_source(dog) is not None):
                return lines + _act(self, srd, dog)
            if turn.attacks_made:                          # it has bitten, and stays on its foe
                return lines
            if turn.action:
                self.dodge()
                lines.append(f"🐕 {dog.name} keeps low and Dodges.")
            return lines + self._heel(srd, owner, dog)

    def _heel(self: Encounter, srd: Srd, owner: Combatant, dog: Combatant) -> list[str]:
        """To the side of the foe its owner fights, or of its owner."""
        from isekai_dm.combat.tactics import _approach, _squares_near
        if self.board is None:
            return []
        foe = self.combatants.get(self.quarry.get(owner.id, ""))
        up = foe is not None and foe.conscious and not self._hidden_from(dog, foe) and foe.id in self.board.positions
        goal = foe if up else owner
        if self.board.distance_between(dog.id, goal.id) <= 5:
            return []
        return _approach(self, srd, dog, _squares_near(self.board, self.board.positions[goal.id], 5))

    # --- its bite ----------------------------------------------------------------------------------------------
    def _bite_lands(self: Encounter, srd: Srd, dog: Combatant, t: Combatant, result: CombatAttack,
                    then: str) -> CombatAttack:
        """A bite that hits someone Large or smaller: a Strength save, or the effect chosen."""
        if not result.hit or t.down or not self._bite_can(srd, dog, t, then):
            return result
        return replace(result, notes=(*result.notes, *self._apply_grip(srd, dog, t, then, abilities=("str",))))

    def _bite_can(self: Encounter, srd: Srd, dog: Combatant, t: Combatant, then: str) -> bool:
        from isekai_dm.combat.grapple import SIZES, size_rank
        if size_rank(self, srd, t) > SIZES.index("Large"):
            return False
        if then == "prone":
            return "prone" not in t.conditions and "prone" not in t.condition_immunities
        return then != "grapple" or (dog.grappling is None and "grappled" not in t.condition_immunities)
