"""How far class features reach on the battle board. Mixed into Encounter; off a board nothing is checked."""
from __future__ import annotations

from isekai_dm.combat import ActionError


def possessive(name: str) -> str:
    """"Divine Spark's", "Cutting Words'"."""
    return f"{name}'" if name.endswith("s") else f"{name}'s"


class ReachFeatures:
    """`_require_within`: a feature's range (and, for some, sight) checked before anything is spent."""

    def _out_of_range(self, user, target, feet: int, label: str) -> str | None:
        """The refusal copy when `target` is farther than `feet` from `user` on the board, else None."""
        board = self.board
        if board is None or user.id == target.id or user.id not in board.positions \
                or target.id not in board.positions:
            return None
        d = board.distance_between(user.id, target.id)
        if d <= feet:
            return None
        why = f"{target.name} is {d} ft away, out of {possessive(label)} range ({feet} ft)."
        tip = self.teach("range")
        return f"{why} {tip}" if tip else why

    def _require_within(self, user, target, feet: int, label: str, *, srd=None, see: bool = False) -> None:
        why = self._out_of_range(user, target, feet, label)
        if why:
            raise ActionError(why)
        if see and self.board is not None and user.id != target.id:
            from isekai_dm.combat.sight import can_see

            if not can_see(self, srd, user.id, target.id):
                raise ActionError(f"{user.name} can't see {target.name}.")
