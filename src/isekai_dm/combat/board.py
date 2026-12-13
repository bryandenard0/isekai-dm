"""The battle board: a square grid of 5-foot squares, its terrain, who stands where, and pathfinding.

Columns are letters A–L (left to right), rows are numbers 1–12 (top to bottom): "E5"."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

TERRAIN = ("wall", "rubble", "water", "darkness", "fog")
DIFFICULT = ("rubble", "water")
MIN_SIZE, MAX_SIZE = 8, 12
FEET = 5
_LETTERS = "ABCDEFGHIJKL"
_NAME = re.compile(r"^([A-La-l])([1-9]|1[0-2])$")


class BoardError(ValueError):
    """A battle board layout or square that doesn't work."""


@dataclass(frozen=True, order=True)
class Square:
    col: int  # 0-based
    row: int  # 0-based

    def __str__(self) -> str:
        return f"{_LETTERS[self.col]}{self.row + 1}"


@dataclass
class Board:
    width: int
    height: int
    terrain: dict[Square, str] = field(default_factory=dict)
    positions: dict[str, Square] = field(default_factory=dict)

    def square(self, text: str) -> Square:
        """'e5' -> Square(4, 4). Raises BoardError for a malformed or off-board name."""
        m = _NAME.match(str(text).strip())
        if not m:
            raise BoardError(f"'{text}' isn't a square name; use a column letter and a row number, like E5.")
        sq = Square(_LETTERS.index(m.group(1).upper()), int(m.group(2)) - 1)
        if not self.in_bounds(sq):
            raise BoardError(f"{text.upper()} is off the board, which runs from A1 to {Square(self.width - 1, self.height - 1)}.")
        return sq

    def in_bounds(self, sq: Square) -> bool:
        return 0 <= sq.col < self.width and 0 <= sq.row < self.height

    def terrain_at(self, sq: Square) -> str | None:
        return self.terrain.get(sq)

    def occupant(self, sq: Square) -> str | None:
        return next((cid for cid, at in self.positions.items() if at == sq), None)

    def distance(self, a: Square, b: Square) -> int:
        """Feet between two squares; a diagonal step counts as 5 feet (2024 rules)."""
        return FEET * max(abs(a.col - b.col), abs(a.row - b.row))

    def distance_between(self, id_a: str, id_b: str) -> int:
        return self.distance(self.positions[id_a], self.positions[id_b])


def board_from_layout(layout: dict, combatants: list) -> Board:
    """Validate the layout the AI describes for a fight and build the board. Raises BoardError naming the problem."""
    size = layout.get("size")
    if (not isinstance(size, (list, tuple)) or len(size) != 2
            or not all(isinstance(n, int) and MIN_SIZE <= n <= MAX_SIZE for n in size)):
        raise BoardError(f"A board is 8 to 12 squares on each side; the layout says {size}.")
    board = Board(size[0], size[1])
    for kind, names in (layout.get("terrain") or {}).items():
        if kind not in TERRAIN:
            raise BoardError(f"'{kind}' isn't a terrain kind; use {', '.join(TERRAIN)}.")
        for name in names:
            sq = board.square(name)
            if sq in board.terrain and board.terrain[sq] != kind:
                raise BoardError(f"{sq} is given two terrain kinds ({board.terrain[sq]} and {kind}).")
            board.terrain[sq] = kind
    ids = [c.id for c in combatants]
    positions = layout.get("positions") or {}
    for cid in positions:
        if cid not in ids:
            raise BoardError(f"The layout places '{cid}', who isn't in this fight.")
    starts = list(layout.get("party_start") or [])
    for c in combatants:
        if c.id in positions:
            name = positions[c.id]
        elif c.side == "party" and starts:
            name = starts.pop(0)
        elif c.side == "party":
            raise BoardError(f"party_start has too few squares; {c.name} has nowhere to start.")
        else:
            raise BoardError(f"The layout doesn't place {c.id}.")
        _place(board, c.id, board.square(name))
    return board


def _place(board: Board, cid: str, sq: Square) -> None:
    if board.terrain_at(sq) == "wall":
        raise BoardError(f"{cid} can't start on {sq}: it's a wall.")
    if board.occupant(sq) is not None:
        raise BoardError(f"{cid} can't start on {sq}: {board.occupant(sq)} is already there.")
    board.positions[cid] = sq
