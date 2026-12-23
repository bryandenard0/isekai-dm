"""Pictures of things, in a row, each framed in the color of its rarity."""
from __future__ import annotations

import io

from PIL import Image, UnidentifiedImageError

from isekai_dm.present.house_art import house, item_key
from isekai_dm.rules.items import Item, rarity
from isekai_dm.srd import Srd

MOST = 5
SIDE, FRAME, GAP = 256, 8, 12
FRAMES = {"Common": (150, 150, 150), "Uncommon": (72, 160, 84), "Rare": (64, 120, 210)}


def item_strip(srd: Srd, items: list[Item]) -> bytes | None:
    """The first five of these that have a picture, or None if none does."""
    framed = []
    for item in items:
        png = house(item_key(item))
        if png is None:
            continue
        try:
            picture = Image.open(io.BytesIO(png)).convert("RGB")
        except (UnidentifiedImageError, OSError):
            continue
        tile = Image.new("RGB", (SIDE + 2 * FRAME,) * 2, FRAMES[rarity(item) or "Common"])
        tile.paste(picture.resize((SIDE, SIDE), Image.Resampling.NEAREST), (FRAME, FRAME))
        framed.append(tile)
        if len(framed) == MOST:
            break
    if not framed:
        return None
    side = framed[0].width
    strip = Image.new("RGBA", (len(framed) * (side + GAP) - GAP, side), (0, 0, 0, 0))
    for n, tile in enumerate(framed):
        strip.paste(tile, (n * (side + GAP), 0))
    out = io.BytesIO()
    strip.save(out, format="PNG")
    return out.getvalue()
