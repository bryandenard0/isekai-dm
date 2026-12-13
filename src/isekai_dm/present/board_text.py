"""The /board text view: the battle board as a text grid, for screen readers and slow connections."""
from __future__ import annotations

from collections import Counter

from isekai_dm.combat.board import Square

TERRAIN_CELLS = {"wall": "███", "rubble": " ▒ ", "water": " ≈ ", "darkness": " ▓ ", "fog": " ░ "}
TERRAIN_KEY = {"wall": "███ wall", "rubble": "▒ rubble", "water": "≈ water", "darkness": "▓ darkness", "fog": "░ fog"}
EMPTY, DEAD = " · ", " ✝ "
_LETTERS = "ABCDEFGHIJKL"


def token_labels(enc) -> dict[str, str]:
    """Two-character labels: party members by name ("Ka", collisions take the next letter of the name),
    monsters by kind and number ("g1", "g2")."""
    labels: dict[str, str] = {}
    used: set[str] = set()
    kinds: Counter = Counter()
    for c in enc.combatants.values():
        if c.kind == "monster":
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


def render_board_text(enc, names: dict[str, str]) -> str:
    board = enc.board
    labels = token_labels(enc)
    lines = ["   " + "".join(f" {_LETTERS[col]} " for col in range(board.width))]
    for row in range(board.height):
        cells = []
        for col in range(board.width):
            sq = Square(col, row)
            who = board.occupant(sq)
            if who is not None:
                c = enc.combatants[who]
                cells.append(DEAD if c.dead else labels[who].ljust(3))
            else:
                cells.append(TERRAIN_CELLS.get(board.terrain_at(sq), EMPTY))
        lines.append(f"{row + 1:>2} " + "".join(cells))
    lines.append("")
    for c in enc.combatants.values():
        name = names.get(c.id, c.name)
        lines.append(f"{labels[c.id]} {name} (dead)" if c.dead else f"{labels[c.id]} {name} {c.hp}/{c.max_hp} HP")
    present = [k for k in TERRAIN_KEY if k in board.terrain.values()]
    if present:
        lines.append("Key: " + " · ".join(TERRAIN_KEY[k] for k in present))
    actor = enc.combatants[enc.current]
    lines.append(f"Turn: {names.get(actor.id, actor.name)} ({enc.turns[actor.id].movement} ft of movement left)")
    return "\n".join(lines)
