"""/inventory: gold, what's in use, what's attuned and what's carried."""
from __future__ import annotations

from isekai_dm.rules.character import Character
from isekai_dm.rules.gear import MAX_ATTUNED, items_of
from isekai_dm.rules.items import SCROLL, Item, coins, item_name, rarity, value
from isekai_dm.srd import Srd

EMPTY = ("Your pack is empty. Fights you win give treasure, shops sell gear, and your party can give you things with "
         "/item give.")


def _notes(srd: Srd, ch: Character, item: Item, *, short: bool) -> str:
    m, bits = item.magic, []
    worth = value(srd, item)
    if worth:
        bits.append(coins(worth))
    if item.spent and m is not None:
        bits.append("spent until a Long Rest" if m.key == "pearl-of-power" else f"{item.spent} charges used")
    if item.prize:
        bits.append("a prize: it can't be sold")
    if m is not None and m.attune and not item.attuned:
        bits.append("attunes at the next rest" if ch.focus == item.id else "needs attunement to work")
    if m is not None and m.slot and not item.worn:
        bits.append("not in use: /item wear")
    said = f" ({'; '.join(bits)})" if bits else ""
    line = f": {m.line}" if m is not None and m.line and not short and m.key != SCROLL else ""
    return said + line


def look_text(srd: Srd, ch: Character, item: Item) -> str:
    """One thing up close: its rarity, what it does, and what it's worth."""
    m, rare = item.magic, rarity(item)
    lines = [f"🔎 **{item_name(srd, item)}**" + (f" · {rare}" if rare else "")]
    if m is not None and m.line:
        lines.append(m.line)
    notes = _notes(srd, ch, item, short=True).strip(" ()")
    return "\n".join([*lines, f"Worth {notes}" if value(srd, item) else notes.capitalize()]).rstrip()


def _listed(srd: Srd, ch: Character, items: list[Item]) -> list[str]:
    """One line an item; things that read the same share a line with a count."""
    counts: dict[tuple[str, str], int] = {}
    for i in items:
        line = item_name(srd, i), _notes(srd, ch, i, short=i.worn and i.magic is None)
        counts[line] = counts.get(line, 0) + 1
    return [f"• **{name}{f' ×{n}' if n > 1 else ''}**{notes}" for (name, notes), n in counts.items()]


def inventory_text(srd: Srd, ch: Character) -> str:
    items = items_of(srd, ch)
    lines = [f"🎒 **{ch.name}'s pack**", f"💰 Gold: {coins(ch.copper)}"]
    if not items:
        return "\n".join([*lines, EMPTY])
    worn, carried = [i for i in items if i.worn], [i for i in items if not i.worn]
    bound = [i for i in items if i.attuned]
    if worn:
        lines += ["", "**In use**", *_listed(srd, ch, worn)]
    lines += ["", f"**Attuned ({len(bound)} of {MAX_ATTUNED})**: "
              + (", ".join(item_name(srd, i) for i in bound) or "nothing")]
    leaving = next((i for i in bound if i.id == ch.focus), None)
    if leaving is not None:
        lines.append(f"At the next rest you let go of the {item_name(srd, leaving)}.")
    lines += ["", "**Carried**", *(_listed(srd, ch, carried) or ["• nothing else"])]
    return "\n".join(lines)
