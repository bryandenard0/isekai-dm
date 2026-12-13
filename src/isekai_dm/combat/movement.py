"""Movement on the battle board: moving along the cheapest path, opportunity attacks, reach and ranges."""
from __future__ import annotations

from dataclasses import dataclass

from isekai_dm.combat import ActionError
from isekai_dm.combat.board import BoardError, Square, shortest_path
from isekai_dm.combat.conditions import effective_speed
from isekai_dm.srd import Srd


@dataclass(frozen=True)
class MoveResult:
    moved: bool
    path: tuple[str, ...]
    cost: int
    left: int
    provoked: tuple[str, ...] = ()
    attacks: tuple = ()          # opportunity attacks rolled (CombatAttack)
    offers: tuple[str, ...] = ()  # characters who may take an opportunity attack
    notes: tuple[str, ...] = ()


class MovementFeatures:
    """Movement, mixed into Encounter (which provides board, combatants, turns, current)."""

    def _need_board(self):
        if self.board is None:
            raise ActionError("This fight has no board.")
        return self.board

    def position(self, combatant_id: str) -> str | None:
        if self.board is None or combatant_id not in self.board.positions:
            return None
        return str(self.board.positions[combatant_id])

    def _enemy_squares(self, mover) -> frozenset[Square]:
        return frozenset(sq for cid, sq in self.board.positions.items()
                         if self.combatants[cid].side != mover.side or self.combatants[cid].dead)

    def _plan_move(self, mover, to: str) -> tuple[int, tuple[Square, ...], Square]:
        """Check a move and find its path. Raises ActionError with the refusal copy; changes nothing."""
        board = self._need_board()
        try:
            goal = board.square(to)
        except BoardError as e:
            raise ActionError(str(e)) from e
        if board.terrain_at(goal) == "wall":
            raise ActionError(f"{goal} is a wall.")
        occupant = board.occupant(goal)
        if occupant is not None and occupant != mover.id:
            raise ActionError(f"{goal} is taken by {self.combatants[occupant].name}.")
        if effective_speed(mover, mover.speed) == 0 or "incapacitated" in mover.conditions:
            raise ActionError(f"{mover.name} can't move right now (speed 0).")
        found = shortest_path(board, board.positions[mover.id], goal, blocked=self._enemy_squares(mover))
        if found is None:
            raise ActionError(f"There's no path to {goal}.")
        cost, path = found
        left = self.turns[mover.id].movement
        if cost > left:
            raise ActionError(f"{goal} is {cost} ft away by the shortest path; {mover.name} has {left} ft of "
                              "movement left.")
        return cost, path, goal

    def move(self, srd: Srd, to: str, *, combatant_id: str | None = None, confirm: bool = False) -> MoveResult:
        """Move along the cheapest path. Raises ActionError (nothing moves) when the move can't be made."""
        mover = self._get(combatant_id or self.current)
        if mover.id != self.current:
            raise ActionError(f"It's not {mover.name}'s turn.")
        cost, path, goal = self._plan_move(mover, to)
        return self._walk(srd, mover, cost, path, goal, confirm=confirm)

    def _walk(self, srd: Srd, mover, cost: int, path: tuple[Square, ...], goal: Square, *,
              confirm: bool) -> MoveResult:
        turn = self.turns[mover.id]
        turn.movement -= cost
        turn.moved = True
        self.board.positions[mover.id] = goal
        notes = [f"🏃 {mover.name} moves to {goal} ({cost} ft, {turn.movement} ft left)."]
        if any(self.board.terrain_at(sq) in ("rubble", "water") for sq in path):
            notes.append("Difficult terrain costs double.")
        return MoveResult(True, tuple(str(s) for s in path), cost, turn.movement, notes=tuple(notes))
