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

    def _redirect_refusal(self, srd, monk, foe, *, melee: bool) -> str | None:
        """Deflect Attacks redirects at a creature the Monk can see: within 5 ft after a melee attack, within 60 ft
        and not behind total cover after a ranged one."""
        if self.board is None:
            return None
        head = f"{monk.name} can't redirect the blow: "
        why = self._out_of_range(monk, foe, 5 if melee else 60, "Deflect Attacks")
        if why:
            return head + why
        from isekai_dm.combat.board import cover
        from isekai_dm.combat.sight import can_see

        here, there = self.board.positions[monk.id], self.board.positions[foe.id]
        if not melee and cover(self.board, here, there).level == "total":
            return head + f"{foe.name} has total cover."
        if not can_see(self, srd, monk.id, foe.id):
            return head + f"{monk.name} can't see {foe.name}."
        return None

    def _require_within(self, user, target, feet: int, label: str, *, srd=None, see: bool = False) -> None:
        why = self._out_of_range(user, target, feet, label)
        if why:
            raise ActionError(why)
        if see and self.board is not None and user.id != target.id:
            from isekai_dm.combat.sight import can_see

            if not can_see(self, srd, user.id, target.id):
                raise ActionError(f"{user.name} can't see {target.name}.")
