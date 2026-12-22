"""Gift text for players: an offer card, and the Status screen's 🌀 lines."""
from __future__ import annotations

from isekai_dm.gifts.model import AnyGift, drawback_text, heat_text, power_text, where_text
from isekai_dm.gifts.parts import RANK_WORDS


def offer_lines(g: AnyGift, number: int | None = None, level: int = 1) -> list[str]:
    """One offer as the goddess shows it: name, rank, flavor, power, drawback, and the quest and heat for A and S."""
    lead = f"🌀 Offer {number} · " if number is not None else "🌀 "
    lines = [f"{lead}{g.name} · Rank {g.rank} ({RANK_WORDS[g.rank]})",
             f"   “{g.flavor}”",
             f"   {where_text(g) or 'Power'}: {power_text(g, level)}",
             f"   Drawback: {drawback_text(g)}"]
    if g.quest:
        lines.append(f"   Quest: {g.quest}")
    heat = heat_text(g)
    if heat:
        lines.append(f"   Story heat: {heat}")
    return lines
