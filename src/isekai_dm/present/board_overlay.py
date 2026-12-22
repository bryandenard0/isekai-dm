"""What a player's own board overlays, as data from the engine's own path, reach and sight code: the squares they can
reach, the squares enemies threaten, their planned move, and whether they can hide where they stand."""
from __future__ import annotations

from dataclasses import dataclass

from isekai_dm.combat.board import Square, reachable, shortest_path
from isekai_dm.combat.conditions import effective_speed
from isekai_dm.combat.movement import reach_of
from isekai_dm.combat.sight import can_see
from isekai_dm.srd import Srd


@dataclass(frozen=True)
class Overlay:
    reach: frozenset[Square]                 # squares the viewer can end a move in this round
    threat: frozenset[Square]                # squares within reach of an enemy the viewer can see
    path: tuple[Square, ...] = ()            # the planned move, without the start square
    cost: int = 0
    hide_line: str = ""


def overlay_for(enc, srd: Srd, viewer: str, plan: list[dict] | None = None) -> Overlay:
    board = enc.board
    me = enc.combatants[viewer]
    start = board.positions[viewer]
    blocked = enc._enemy_squares(me)
    occupied = frozenset(sq for cid, sq in board.positions.items() if cid != viewer)
    speed = effective_speed(me, me.speed) if me.conscious else 0
    reach = frozenset(reachable(board, start, speed, blocked=blocked, occupied=occupied,
                                extra=enc._drag_cost(me)))
    threat: set[Square] = set()
    for cid, c in enc.combatants.items():
        if (c.side == me.side or not c.conscious or cid not in board.positions
                or not can_see(enc, srd, viewer, cid)):
            continue
        feet, at = reach_of(srd, c), board.positions[cid]
        for col in range(board.width):
            for row in range(board.height):
                sq = Square(col, row)
                if sq != at and board.terrain_at(sq) != "wall" and board.distance(sq, at) <= feet:
                    threat.add(sq)
    path, cost = (), 0
    move = next((s for s in plan or [] if s.get("kind") == "move"), None)
    if move is not None:
        found = shortest_path(board, start, board.square(move["square"]), blocked=blocked,
                              extra=enc._drag_cost(me))
        if found is not None:
            cost, path = found
    hide_line = enc.can_hide(srd, viewer)[1] if me.conscious else ""
    return Overlay(reach, frozenset(threat), tuple(path), cost, hide_line)
