"""What the tricks share: finding a legal target or square, saves, damage and moving someone without a walk."""
from __future__ import annotations

from isekai_dm.combat import ActionError
from isekai_dm.combat.board import BoardError, Square
from isekai_dm.combat.combatant import combatant_save
from isekai_dm.combat.hp import apply_hit
from isekai_dm.gifts.tricks import gift_dc
from isekai_dm.rules.abilities import ABILITY_NAMES
from isekai_dm.rules.dice import parse, roll
from isekai_dm.srd import load_srd

NO_BOARD = "{} needs a battle board."


def near(enc, a, b, feet: int) -> bool:
    if enc.board is None:
        return True
    at = enc.board.positions
    return a.id in at and b.id in at and enc.board.distance_between(a.id, b.id) <= feet


def who(enc, me, g, s: dict, side: str, feet: int | None = None, *, awake: bool = False, dead_ok: bool = False):
    """The creature named, checked: `side` is "ally", "foe" or "any". Raises ActionError."""
    if not s.get("target"):
        raise ActionError("Who? Add a target.")
    t = enc._get(s["target"])
    if t.id == me.id:
        raise ActionError(f"{g.name} works on someone else.")
    if side == "ally" and t.side != me.side:
        raise ActionError(f"{g.name} works on an ally, and {t.name} isn't one.")
    if side == "foe" and t.side == me.side:
        raise ActionError(f"{g.name} works on a foe, and {t.name} is an ally.")
    if t.dead:
        raise ActionError(f"{t.name} is dead.")
    if (awake or t.side != me.side) and not t.conscious:
        raise ActionError(f"{t.name} is down.")
    if enc._hidden_from(me, t):
        raise ActionError(f"You can't see {t.name}; it's hidden.")
    if enc.board is not None and t.id not in enc.board.positions:
        raise ActionError(f"{t.name} isn't on the board.")
    if feet is not None and not near(enc, me, t, feet):
        raise ActionError(f"{t.name} is {enc.board.distance_between(me.id, t.id)} ft away; {g.name} reaches {feet} ft.")
    return t


def willing(enc, t) -> None:
    """Allies are taken as willing until they say otherwise with /ability name:Allies' Gifts option:off. A hound's owner
    speaks for it."""
    if "allies-gifts" in (enc.auto_reactions or {}).get(t.owner or t.id, ()):
        raise ActionError(f"{t.name} has switched Allies' Gifts off.")


def square(enc, me, g, text, feet: int | None) -> Square:
    """A named square on the board, within `feet` of the user, and no wall."""
    if enc.board is None:
        raise ActionError(NO_BOARD.format(g.name))
    try:
        sq = enc.board.square(str(text or ""))
    except BoardError as e:
        raise ActionError(str(e)) from e
    if enc.board.terrain_at(sq) == "wall":
        raise ActionError(f"{sq} is a wall.")
    d = enc.board.distance(enc.board.positions[me.id], sq)
    if feet is not None and d > feet:
        raise ActionError(f"{sq} is {d} ft away; {g.name} reaches {feet} ft.")
    return sq


def block(enc, corner: Square, side: int) -> frozenset[Square]:
    """A square area of `side` feet, whose northwest square is `corner` (as a Cube is placed). Walls are left out."""
    n = side // 5
    return frozenset(sq for sq in (Square(corner.col + c, corner.row + r) for c in range(n) for r in range(n))
                     if enc.board.in_bounds(sq) and enc.board.terrain_at(sq) != "wall")


def standing_in(enc, squares) -> list:
    return [c for c in enc.combatants.values() if not c.dead and enc.board.positions.get(c.id) in squares]


def free_squares(enc, around: Square, feet: int) -> list[Square]:
    """The empty squares within `feet` of a square, in board order."""
    b = enc.board
    return [sq for sq in (Square(c, r) for r in range(b.height) for c in range(b.width))
            if sq != around and b.distance(sq, around) <= feet and b.terrain_at(sq) != "wall" and b.occupant(sq) is None]


def put(enc, c, sq: Square) -> list[str]:
    """Set someone down on another square: no walk, so nothing is provoked."""
    among = enc._among_spirits()
    enc.board.positions[c.id] = sq
    return [*enc._reveal_hidden(load_srd()), *enc._spirit_entries(among), *enc._grapple_lapses()]


def spot(enc, c) -> str:
    """Where someone set down is, as the thread may read it: a hidden creature's square stays secret."""
    return "out of sight" if c.id in enc.hide_totals else f"at {enc.board.positions[c.id]}"


def movable(enc, t) -> None:
    if enc._lasting("living-wall", t.id):
        raise ActionError(f"{t.name} can't be moved while they are a Living Wall.")


def saves(enc, me, t, ability: str, damage_type: str | None = None) -> tuple[bool, str]:
    """(whether they saved, how it reads): "Goblin's Strength save: 9 against DC 13"."""
    dc = gift_dc(me.character)
    r = combatant_save(t, ability, dc, enc.rng, dodging=enc.turns[t.id].dodging, rescue_die=enc._held_die(t.id),
                       damage_type=damage_type)
    if r.rescue:
        enc.gift_notes.append(enc._rescue_note(t, r.rescue))
    shown = "an automatic failure" if r.auto_fail else f"{r.total} against DC {dc}"
    return r.success, f"{t.name}'s {ABILITY_NAMES[ability]} save: {shown}"


def dice(enc, text: str) -> int:
    return roll(parse(text), enc.rng).total


def hurt(enc, t, amount: int, kind: str) -> tuple[int, list[str]]:
    """Damage from a Gift itself, not from an attack: (what they took, what follows)."""
    report = apply_hit(t, [(amount, kind)], nonlethal=enc.nonlethal)
    return report.taken, enc.after_damage(t.id, report)


def blast(enc, me, g, squares, amount: int, kind: str, *, spare: str | None = None) -> list[str]:
    """Everyone in the squares saves with Dexterity for half. `spare`: one creature it can't touch."""
    lines = []
    for t in standing_in(enc, squares):
        if t.id == spare:
            continue
        saved, how = saves(enc, me, t, "dex", kind)
        taken, after = hurt(enc, t, amount // 2 if saved else amount, kind)
        lines += [f"{how}. {t.name} takes {taken} {kind} damage.", *after]
    return lines or ["No one is there."]
