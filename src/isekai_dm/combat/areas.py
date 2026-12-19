"""Spell areas on the battle board: which squares a Cone, Cube, Sphere, Cylinder, Line or Emanation covers.

Our reading of the 2024 areas on a grid of 5-foot squares, where a diagonal step counts 5 feet (so a Sphere
is a square block, measured the same way as ranges and darkvision):
- Sphere / Cylinder of radius r: every square within r of the named square (its center is the origin).
- Cube of side s: from a point, the named square is its northwest square; from the caster, an aimed block
  against the caster's square (an even side shifts the extra column east, or the extra row south).
- Cone of length L from the caster: orthogonal row k covers sideways offsets |dx| <= k/2; diagonal square
  (i, j) out from the caster's corner is in when |i - j| <= (i + j - 1) / 2.
- Line of length L, 5 feet wide: the squares straight out from the caster.
- Emanation of radius r: every square within r of the creature, not its own square.
Squares off the board are dropped. Pure geometry: no encounter state."""
from __future__ import annotations

from isekai_dm.combat.board import FEET, Board, BoardError, Square

DIRECTIONS = {"N": (0, -1), "NE": (1, -1), "E": (1, 0), "SE": (1, 1),
              "S": (0, 1), "SW": (-1, 1), "W": (-1, 0), "NW": (-1, -1)}
DIRECTION_WORDS = {"N": "north", "NE": "northeast", "E": "east", "SE": "southeast",
                   "S": "south", "SW": "southwest", "W": "west", "NW": "northwest"}
SHAPES = ("cone", "cube", "sphere", "cylinder", "line", "emanation")
SELF_SHAPES = ("cone", "line")  # always from the caster; a Cube may be either


def parse_aim(text: str) -> str:
    """'ne' -> 'NE'. Raises BoardError naming the eight directions."""
    aim = str(text).strip().upper()
    if aim not in DIRECTIONS:
        raise BoardError(f"'{text}' isn't a direction; aim with one of {', '.join(DIRECTIONS)}.")
    return aim


def _cone(origin: Square, n: int, aim: str) -> set[Square]:
    dx, dy = DIRECTIONS[aim]
    out: set[Square] = set()
    if dx and dy:  # diagonal: out from the caster's corner
        for i in range(1, n + 1):
            for j in range(1, n + 1):
                if 2 * abs(i - j) <= i + j - 1:
                    out.add(Square(origin.col + dx * i, origin.row + dy * j))
        return out
    for k in range(1, n + 1):
        for side in range(-(k // 2), k // 2 + 1):
            if dx:
                out.add(Square(origin.col + dx * k, origin.row + side))
            else:
                out.add(Square(origin.col + side, origin.row + dy * k))
    return out


def _cube_from_caster(origin: Square, n: int, aim: str) -> set[Square]:
    dx, dy = DIRECTIONS[aim]
    low = -((n - 1) // 2)  # the near-centered span; an even side puts the extra square east or south
    across = range(low, low + n)
    if dx and dy:
        cols = [origin.col + dx * i for i in range(1, n + 1)]
        rows = [origin.row + dy * j for j in range(1, n + 1)]
    elif dx:
        cols = [origin.col + dx * i for i in range(1, n + 1)]
        rows = [origin.row + a for a in across]
    else:
        cols = [origin.col + a for a in across]
        rows = [origin.row + dy * j for j in range(1, n + 1)]
    return {Square(c, r) for c in cols for r in rows}


def _within(origin: Square, n: int) -> set[Square]:
    return {Square(origin.col + dc, origin.row + dr) for dc in range(-n, n + 1) for dr in range(-n, n + 1)}


def area_squares(board: Board, shape: str, size: int, *, origin: Square, aim: str | None = None) -> frozenset[Square]:
    """The squares an area covers. `origin`: the caster's square for aimed shapes, else the named square."""
    if shape not in SHAPES:
        raise BoardError(f"'{shape}' isn't an area shape; use {', '.join(SHAPES)}.")
    n = size // FEET
    if shape in SELF_SHAPES and aim is None:
        raise BoardError(f"A {shape.title()} goes out from the caster: give it an aim ({', '.join(DIRECTIONS)}).")
    if aim is not None:
        aim = parse_aim(aim)
    if shape == "cone":
        found = _cone(origin, n, aim)
    elif shape == "line":
        dx, dy = DIRECTIONS[aim]
        found = {Square(origin.col + dx * k, origin.row + dy * k) for k in range(1, n + 1)}
    elif shape == "cube" and aim is not None:
        found = _cube_from_caster(origin, n, aim)
    elif shape == "cube":
        found = {Square(origin.col + c, origin.row + r) for c in range(n) for r in range(n)}
    elif shape == "emanation":
        found = _within(origin, n) - {origin}
    else:  # sphere, cylinder
        found = _within(origin, n)
    return frozenset(s for s in found if board.in_bounds(s))


def describe_area(shape: str, size: int, *, origin: Square, aim: str | None = None, caster: str = "") -> str:
    """'a 15-foot Cone east from Rin', 'a 10-foot-radius Sphere around E5', 'a 20-foot Cube from E5'."""
    name = shape.title()
    if shape in ("sphere", "cylinder"):
        return f"a {size}-foot-radius {name} around {origin}"
    if shape == "emanation":
        return f"a {size}-foot {name} from {caster}"
    if aim is not None:
        return f"a {size}-foot {name} {DIRECTION_WORDS[parse_aim(aim)]} from {caster}"
    return f"a {size}-foot {name} from {origin}"
