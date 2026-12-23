"""The battle board: a square grid of 5-foot squares, its terrain, who stands where, and pathfinding.

Columns are letters A–L (left to right), rows are numbers 1–12 (top to bottom): "E5"."""
from __future__ import annotations

import heapq
import re
from dataclasses import dataclass, field
from fractions import Fraction
from functools import lru_cache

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
    ambient: str = "bright"  # the light where no darkness square or light source says otherwise
    rough: frozenset[Square] = frozenset()  # squares a Gift has made Difficult Terrain for now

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


AMBIENT = ("bright", "dim", "darkness")


def board_from_layout(layout: dict, combatants: list, *, ambient: str = "bright") -> Board:
    """Validate the layout the AI describes for a fight and build the board. Raises BoardError naming the problem."""
    size = layout.get("size")
    if (not isinstance(size, (list, tuple)) or len(size) != 2
            or not all(isinstance(n, int) and MIN_SIZE <= n <= MAX_SIZE for n in size)):
        raise BoardError(f"A board is 8 to 12 squares on each side; the layout says {size}.")
    if ambient not in AMBIENT:
        raise BoardError(f"'{ambient}' isn't a light level; use {', '.join(AMBIENT)}.")
    board = Board(size[0], size[1], ambient=ambient)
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


# --- Pathfinding ------------------------------------------------------------------------------

def step_cost(board: Board, sq: Square) -> int:
    """Feet to enter a square: 5, or 10 on difficult terrain (rubble, water)."""
    return FEET * 2 if board.terrain_at(sq) in DIFFICULT or sq in board.rough else FEET


def neighbors(board: Board, sq: Square, climb: bool = False) -> list[Square]:
    """Squares one step away (8-way) that can be entered: on the board, not walls, and no cutting a corner
    between two walls. `climb`: walls are no obstacle (Wall Walker)."""
    out = []
    for dc in (-1, 0, 1):
        for dr in (-1, 0, 1):
            if not dc and not dr:
                continue
            nxt = Square(sq.col + dc, sq.row + dr)
            if not board.in_bounds(nxt) or (board.terrain_at(nxt) == "wall" and not climb):
                continue
            if not climb and dc and dr and board.terrain_at(Square(sq.col + dc, sq.row)) == "wall" \
                    and board.terrain_at(Square(sq.col, sq.row + dr)) == "wall":
                continue
            out.append(nxt)
    return out


def _search(board: Board, start: Square, blocked: frozenset[Square], extra: int = 0,
            climb: bool = False):
    """Dijkstra from `start`: {square: (cost, steps, previous)}; ties go to fewer steps, then row-major order.
    `extra`: feet added to every square (dragging a Grappled creature)."""
    best: dict[Square, tuple[int, int, Square | None]] = {start: (0, 0, None)}
    heap = [(0, 0, (start.row, start.col), start)]
    while heap:
        cost, steps, _, sq = heapq.heappop(heap)
        if best[sq][:2] != (cost, steps):
            continue
        for nxt in neighbors(board, sq, climb):
            if nxt in blocked:
                continue
            cand = (cost + step_cost(board, nxt) + extra, steps + 1)
            if nxt not in best or cand < best[nxt][:2]:
                best[nxt] = (*cand, sq)
                heapq.heappush(heap, (*cand, (nxt.row, nxt.col), nxt))
    return best


def shortest_path(board: Board, start: Square, goal: Square, *,
                  blocked: frozenset[Square], extra: int = 0,
                  climb: bool = False) -> tuple[int, tuple[Square, ...]] | None:
    """(cost in feet, path without `start` and ending at `goal`), or None. `blocked`: squares that can't be
    entered (enemies)."""
    return cheapest_path(board, start, [goal], blocked=blocked, extra=extra, climb=climb)


def cheapest_path(board: Board, start: Square, goals: list[Square], *, blocked: frozenset[Square], extra: int = 0,
                  climb: bool = False) -> tuple[int, tuple[Square, ...]] | None:
    """shortest_path to whichever goal costs least (the first of them on a tie), from one search."""
    best = _search(board, start, blocked, extra, climb)
    goals = [g for g in goals if g in best]
    if not goals:
        return None
    goal = min(goals, key=lambda g: best[g][0])
    path = []
    sq: Square | None = goal
    while sq is not None and sq != start:
        path.append(sq)
        sq = best[sq][2]
    return best[goal][0], tuple(reversed(path))


def reachable(board: Board, start: Square, budget: int, *, blocked: frozenset[Square],
              occupied: frozenset[Square], extra: int = 0) -> dict[Square, int]:
    """Squares the mover can end on within `budget` feet, with their cost (not `start`, not `occupied`)."""
    return {sq: cost for sq, (cost, _, _) in _search(board, start, blocked, extra).items()
            if sq != start and cost <= budget and sq not in occupied}


# --- Line of sight and cover -------------------------------------------------------------------
# Squares are unit cells: Square(c, r) covers [c, c+1] x [r, r+1]. Lines run between square corners.
# The arithmetic is exact (Fractions), so a line touching a corner or running along an edge never
# counts as passing through a square by rounding.

COVER = ("none", "half", "three-quarters", "total")
COVER_BONUS = {"none": 0, "half": 2, "three-quarters": 5}

Point = tuple[Fraction, Fraction]


@dataclass(frozen=True)
class Cover:
    level: str
    walls: tuple[Square, ...] = ()
    creatures: tuple[Square, ...] = ()


NO_COVER = Cover("none")


def _clip(a: Point, b: Point, sq: Square) -> tuple[Fraction, Fraction] | None:
    """Liang–Barsky: the parameter range [t0, t1] of segment a→b inside sq's closed box, or None."""
    t0, t1 = Fraction(0), Fraction(1)
    dx, dy = b[0] - a[0], b[1] - a[1]
    for p, q in ((-dx, a[0] - sq.col), (dx, sq.col + 1 - a[0]), (-dy, a[1] - sq.row), (dy, sq.row + 1 - a[1])):
        if p == 0:
            if q < 0:
                return None
            continue
        t = Fraction(q) / p
        if p < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return None
    return (t0, t1) if t1 > t0 else None


def _midpoint(a: Point, b: Point, span: tuple[Fraction, Fraction]) -> Point:
    t = (span[0] + span[1]) / 2
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def segment_blocked(a: Point, b: Point, sq: Square) -> bool:
    """True when the segment a→b passes through the open interior of sq (not just an edge or a corner)."""
    span = _clip(a, b, sq)
    if span is None:
        return False
    x, y = _midpoint(a, b, span)
    return sq.col < x < sq.col + 1 and sq.row < y < sq.row + 1


@lru_cache(maxsize=65536)
def _crosses(from_sq: Square, i: int, to_sq: Square, j: int, sq: Square) -> bool:
    """segment_blocked for a line from one square's corner to another's: the same lines come up all fight long."""
    return segment_blocked(_corners(from_sq)[i], _corners(to_sq)[j], sq)


def _edge_neighbor(a: Point, b: Point, sq: Square) -> Square | None:
    """When a→b runs along one of sq's edges, the square on the other side of that edge."""
    span = _clip(a, b, sq)
    if span is None:
        return None
    x, y = _midpoint(a, b, span)
    if x == sq.col and sq.row < y < sq.row + 1:
        return Square(sq.col - 1, sq.row)
    if x == sq.col + 1 and sq.row < y < sq.row + 1:
        return Square(sq.col + 1, sq.row)
    if y == sq.row and sq.col < x < sq.col + 1:
        return Square(sq.col, sq.row - 1)
    if y == sq.row + 1 and sq.col < x < sq.col + 1:
        return Square(sq.col, sq.row + 1)
    return None


def _wall_blocks(board: Board, a: Point, b: Point, sq: Square) -> bool:
    """A wall square blocks a line through its interior, or along a seam it shares with another wall
    or with the board's edge (nothing is seen past the edge of the world)."""
    if segment_blocked(a, b, sq):
        return True
    other = _edge_neighbor(a, b, sq)
    return other is not None and (not board.in_bounds(other) or board.terrain_at(other) == "wall")


def _corners(sq: Square) -> list[Point]:
    return [(Fraction(sq.col + dx), Fraction(sq.row + dy)) for dy in (0, 1) for dx in (0, 1)]


def _between(a: Square, b: Square) -> list[Square]:
    return [Square(c, r) for r in range(min(a.row, b.row), max(a.row, b.row) + 1)
            for c in range(min(a.col, b.col), max(a.col, b.col) + 1) if Square(c, r) not in (a, b)]


def _level(blocked: int) -> str:
    return COVER[0] if blocked == 0 else COVER[1] if blocked <= 2 else COVER[blocked - 1]


def _nearest(target: Square, squares: set[Square]) -> tuple[Square, ...]:
    return tuple(sorted(squares, key=lambda s: (max(abs(s.col - target.col), abs(s.row - target.row)), s)))


def cover(board: Board, from_sq: Square, to_sq: Square, *, creatures: frozenset[Square] = frozenset()) -> Cover:
    """The cover to_sq has against an attacker in from_sq (2024 rules, traced corner to corners).

    The attacker picks its corner giving the least cover; walls count blocked lines (1–2 half, 3
    three-quarters, 4 total); creatures in the way give at most half, and never between adjacent squares."""
    between = _between(from_sq, to_sq)
    wall_squares = [s for s in between if board.terrain_at(s) == "wall"]
    adjacent = board.distance(from_sq, to_sq) <= FEET
    body_squares = [] if adjacent else [s for s in between if s in creatures and s not in wall_squares]
    if not wall_squares and not body_squares:
        return NO_COVER
    best: tuple[int, Cover] | None = None
    for i, corner in enumerate(_corners(from_sq)):
        hit_walls: set[Square] = set()
        hit_bodies: set[Square] = set()
        blocked = 0
        body_line = False
        for j, end in enumerate(_corners(to_sq)):
            walled = [s for s in wall_squares if _wall_blocks(board, corner, end, s)]
            hit_walls.update(walled)
            blocked += bool(walled)
            bodies = [s for s in body_squares if _crosses(from_sq, i, to_sq, j, s)]
            hit_bodies.update(bodies)
            body_line = body_line or bool(bodies)
        level = _level(blocked)
        if level == "none" and body_line:
            level = "half"
        result = Cover(level, _nearest(to_sq, hit_walls), _nearest(to_sq, hit_bodies) if level != "total" else ())
        if best is None or COVER.index(level) < best[0]:
            best = (COVER.index(level), result)
    return best[1]


def has_line_of_sight(board: Board, from_sq: Square, to_sq: Square) -> bool:
    """Line of sight exists unless the walls give total cover."""
    return cover(board, from_sq, to_sq).level != "total"


def segment_squares(a: Square, b: Square) -> list[Square]:
    """The squares the line between the two squares' centers passes through, in order, ends excluded."""
    return list(_segment_squares(a, b))


@lru_cache(maxsize=20736)              # every pair on the largest board: the same lines are asked for all fight long
def _segment_squares(a: Square, b: Square) -> tuple[Square, ...]:
    half = Fraction(1, 2)
    pa, pb = (a.col + half, a.row + half), (b.col + half, b.row + half)
    hits = []
    for sq in _between(a, b):
        span = _clip(pa, pb, sq)
        if span is not None and segment_blocked(pa, pb, sq):
            hits.append((span[0], sq))
    return tuple(sq for _, sq in sorted(hits))
