"""Where each place goes on a map (Plan 16b): directions turned into positions on a grid. No drawing.

Directions come from a story, so they can disagree. Every place still gets one cell of its own."""
from __future__ import annotations

import math
from dataclasses import dataclass

from isekai_dm.bot.places import DIRECTIONS, holders, opposite

MOST = 25


@dataclass(frozen=True)
class Spot:
    key: str
    name: str
    kind: str
    x: int
    y: int
    heard: bool         # the party has only heard of it
    here: bool


@dataclass(frozen=True)
class Layout:
    title: str
    spots: list[Spot]
    paths: list[tuple[str, str, str, int]]      # (a, b, direction, steps): a lies that way from b
    hidden: int         # how many places didn't fit


def _holder(places: dict[str, dict], known: dict[str, str], key: str) -> str | None:
    """What a place is inside, as far as the party knows."""
    return next((h for h in holders(places, key)[1:] if h in known), None)


def _free(taken: set[tuple[int, int]], x: int, y: int) -> tuple[int, int]:
    """This cell, or the nearest free one, clockwise from north."""
    if (x, y) not in taken:
        return x, y
    reach = math.isqrt(len(taken)) + 2
    ring = [(dx, dy) for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1) if (dx, dy) != (0, 0)]
    ring.sort(key=lambda c: (c[0] ** 2 + c[1] ** 2, math.atan2(c[0], -c[1]) % math.tau))
    return next((x + dx, y + dy) for dx, dy in ring if (x + dx, y + dy) not in taken)


def layout(places: dict[str, dict], known: dict[str, str], here: str | None, within: str | None = None,
           most: int = MOST) -> Layout:
    """The known places inside `within` (None: the wide world), starting from where the party is."""
    known = {k: v for k, v in known.items() if k in places}
    shown = [k for k in places if k in known and _holder(places, known, k) == within]      # the oldest first
    title = places[within]["name"] if within else "The world you know"
    if not shown:
        return Layout(title, [], [], 0)
    at_here = next((k for k in holders(places, here) if k in shown), None) if here else None

    ways: dict[str, list[tuple[str, str, int]]] = {k: [] for k in shown}      # (to, direction, steps)
    paths = []
    for k in shown:
        for link in places[k]["links"]:
            if link["to"] in ways and link["to"] != k:
                ways[link["to"]].append((k, link["direction"], link["steps"]))
                ways[k].append((link["to"], opposite(link["direction"]), link["steps"]))
                paths.append((k, link["to"], link["direction"], link["steps"]))

    cells: dict[str, tuple[int, int]] = {}
    for start in ([at_here] if at_here else []) + shown:
        if start in cells or len(cells) == most:
            continue
        group, queue = {start: (0, 0)}, [start]
        while queue:
            a = queue.pop(0)
            for b, direction, steps in ways[a]:
                if b not in group and len(cells) + len(group) < most:
                    dx, dy = DIRECTIONS[direction]
                    group[b] = _free(set(group.values()), group[a][0] + dx * steps, group[a][1] + dy * steps)
                    queue.append(b)
        shift = max(x for x, _ in cells.values()) + 2 - min(x for x, _ in group.values()) if cells else 0
        cells |= {k: (x + shift, y) for k, (x, y) in group.items()}
    return Layout(title,
                  [Spot(k, places[k]["name"], places[k]["kind"], x, y, known[k] == "heard", k == at_here)
                   for k, (x, y) in cells.items()],
                  [p for p in paths if p[0] in cells and p[1] in cells], len(shown) - len(cells))
