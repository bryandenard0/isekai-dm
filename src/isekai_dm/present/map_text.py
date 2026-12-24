"""A map in words (Plan 16b): for screen readers, and for a bot without Pillow."""
from __future__ import annotations

from isekai_dm.bot.places import DISTANCES
from isekai_dm.present.map_layout import Layout


def map_text(layout: Layout) -> str:
    names, far = {s.key: s.name for s in layout.spots}, {n: d for d, n in DISTANCES.items()}
    lines = [f"🗺️ {layout.title}"]
    for s in layout.spots:
        mark = " (you are here)" if s.here else " (heard of)" if s.heard else ""
        ways = [f"{names[a]} lies {direction}, {far[steps]}" for a, b, direction, steps in layout.paths if b == s.key]
        lines.append(f"- {s.name}{mark}" + (f": {'; '.join(ways)}." if ways else ""))
    if layout.hidden:
        lines.append(f"…and {layout.hidden} more, farther off.")
    return "\n".join(lines)
