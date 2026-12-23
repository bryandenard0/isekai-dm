"""The /board text view: the battle board as a text grid, for screen readers and slow connections."""
from __future__ import annotations

from collections import Counter

from isekai_dm.combat.board import Square

TERRAIN_CELLS = {"wall": "███", "rubble": " ▒ ", "water": " ≈ ", "darkness": " ▓ ", "fog": " ░ ", "stones": " ▒ ",
                 "ice": " ◇ ", "vines": " ♣ "}
TERRAIN_KEY = {"wall": "███ wall", "rubble": "▒ rubble", "water": "≈ water", "darkness": "▓ darkness", "fog": "░ fog",
               "stones": "▒ loose stones", "ice": "◇ ice", "vines": "♣ vines"}
EMPTY, DEAD, HIDDEN, AREA = " · ", " ✝ ", " ? ", " * "
ZONE_TERRAIN = {"fog": "fog", "magical-darkness": "darkness", "stones": "stones", "ice": "ice",
                "vines": "vines"}  # how a spell's zone draws
_LETTERS = "ABCDEFGHIJKL"


def token_labels(enc) -> dict[str, str]:
    """Two-character labels: party members by name ("Ka", collisions take the next letter of the name),
    monsters by kind and number ("g1", "g2")."""
    labels: dict[str, str] = {}
    used: set[str] = set()
    kinds: Counter = Counter()
    for c in enc.combatants.values():
        if c.kind == "monster" and c.owner is None and c.side != "party":
            prefix = c.name[0].lower()
            kinds[prefix] += 1
            label = f"{prefix}{kinds[prefix]}"
        else:
            options = [c.name[0].upper() + ch.lower() for ch in c.name[1:] if ch.isalpha()]
            label = next((o for o in options if o not in used),
                         next(f"{c.name[0].upper()}{n}" for n in range(1, 10) if f"{c.name[0].upper()}{n}" not in used))
        used.add(label)
        labels[c.id] = label
    return labels


def _hidden_spots(enc, viewer: str | None) -> dict[str, Square | None]:
    """Hidden creatures (other than the viewer) -> the square the viewer's side knows for them, or None. The public
    board, and the hider's allies, see a square only where every other side still in the fight agrees on it."""
    spots: dict[str, Square | None] = {}
    known = getattr(enc, "known", {})
    for cid in getattr(enc, "hide_totals", {}):
        if cid == viewer or cid not in enc.board.positions:
            continue
        side = enc.combatants[cid].side
        mine = enc.combatants[viewer].side if viewer in enc.combatants else side
        others = [s for s in known if s != side]
        up = [s for s in others if any(c.side == s and c.in_fight for c in enc.combatants.values())]
        seen = {known[s].get(cid) for s in ([mine] if mine != side else up or others)}
        spots[cid] = seen.pop() if len(seen) == 1 else None
    return spots


def state_words(c) -> str:
    """' (asleep)', ' (Paralyzed)', ' (Restrained by vines)': what a spell or grip keeps a creature from doing."""
    if "asleep" in c.effects:
        return " (asleep)"
    held = next((x for x in ("paralyzed", "stunned", "petrified", "incapacitated", "restrained") if x in c.conditions), None)
    if held is None or c.down:
        return ""
    return f" ({held.title()}{' by vines' if held == 'restrained' and 'vines' in c.effects else ''})"


def render_board_text(enc, names: dict[str, str], viewer: str | None = None, area=None) -> str:
    """The public board, or with `viewer` the view only that player gets: their own true square while hidden.
    A hidden creature shows as '?' where the other side last saw or heard it, and not at all if it was never
    seen or heard; its HP never shows. `area`: a spell's squares, drawn as '*' where nothing else stands.
    Fog Cloud and Darkness draw as fog and darkness."""
    board = enc.board
    area = frozenset(area or ())
    zoned = {sq: ZONE_TERRAIN[z.kind] for z in getattr(enc, "zones", ()) for sq in z.squares}
    drew_area = False
    labels = token_labels(enc)
    spots = _hidden_spots(enc, viewer)
    marks = {sq: cid for cid, sq in spots.items() if sq is not None}
    lines = ["   " + "".join(f" {_LETTERS[col]} " for col in range(board.width))]
    drew_mark = False
    for row in range(board.height):
        cells = []
        for col in range(board.width):
            sq = Square(col, row)
            who = board.occupant(sq)
            if who is not None and who in spots:
                who = None  # a hidden creature isn't drawn where it really is
            if who is not None:
                c = enc.combatants[who]
                cells.append(DEAD if c.dead else labels[who].ljust(3))
            elif sq in marks:
                cells.append(HIDDEN)
                drew_mark = True
            elif board.terrain_at(sq) == "wall":
                cells.append(TERRAIN_CELLS["wall"])
            elif sq in area:
                cells.append(AREA)
                drew_area = True
            else:
                cells.append(TERRAIN_CELLS.get(zoned.get(sq) or board.terrain_at(sq), EMPTY))
        lines.append(f"{row + 1:>2} " + "".join(cells))
    lines.append("")
    for c in enc.combatants.values():
        if c.left:
            continue
        name = names.get(c.id, c.name)
        if c.id in spots:
            if spots[c.id] is not None:
                lines.append(f"? {name} (hidden)")
        elif c.dead:
            lines.append(f"{labels[c.id]} {name} (dead)")
        else:
            hidden = " (hidden)" if c.id == viewer and c.id in getattr(enc, "hide_totals", {}) else ""
            lines.append(f"{labels[c.id]} {name} {c.hp}/{c.max_hp} HP{hidden}{state_words(c)}")
    for light in getattr(enc, "lights", ()):
        icon = "✨" if light.magical else "🔥"
        if light.carrier is not None:
            lines.append(f"{icon} {light.kind}: {names.get(light.carrier, enc.combatants[light.carrier].name)}")
        elif light.square is not None:
            lines.append(f"{icon} {light.kind} at {light.square}")
    for z in getattr(enc, "zones", ()):
        caster = names.get(z.caster_id, enc.combatants[z.caster_id].name if z.caster_id in enc.combatants else "")
        lines.append(f"{TERRAIN_CELLS[ZONE_TERRAIN[z.kind]].strip()} {z.name} ({caster})")
    kinds = set(board.terrain.values()) | set(zoned.values())
    key = [TERRAIN_KEY[k] for k in TERRAIN_KEY if k in kinds]
    if drew_area:
        key.append("* spell area")
    if drew_mark:
        key.append("? last seen or heard")
    if key:
        lines.append("Key: " + " · ".join(key))
    actor = enc.combatants[enc.current]
    lines.append(f"Turn: {names.get(actor.id, actor.name)} ({enc.turns[actor.id].movement} ft of movement left)")
    return "\n".join(lines)
