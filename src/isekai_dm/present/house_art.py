"""The pictures made once for everyone (Plan 16): what each shows, and where it's kept. `isekai-dm art` paints them into
src/isekai_dm/art; until then `house` finds nothing, and everything looks as it did without them."""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from isekai_dm.ai.painter import LIGHT, STYLE, portrait_prompt
from isekai_dm.bot.pregens import PREGENS
from isekai_dm.bot.profiles import PREGEN_GENDERS, PREGEN_LOOKS
from isekai_dm.bot.senpai import Senpai
from isekai_dm.rules.items import CATALOGUE, Item
from isekai_dm.rules.reskins import RESKINS, base_weapon
from isekai_dm.srd import Srd, normalize

FOLDER = Path(__file__).resolve().parent.parent / "art"
GRID, TILE_GRID = 128, 64
NOT_THINGS = ("unarmed-strike", "improvised-weapon")

# What each looks like, where the name alone doesn't say.
ITEM_LOOKS = {
    "shield-1": "a round steel shield with a faint blue shine along the rim",
    "shield-2": "a tall silver shield with bright golden light along the rim",
    "cloak-of-protection": "a deep blue cloak with a silver clasp, folded",
    "stone-of-good-luck": "a smooth polished green agate, palm-sized",
    "bracers-of-archery": "a pair of tan leather bracers with a stitched feather pattern",
    "brooch-of-shielding": "a round silver brooch with a pale violet gem",
    "periapt-of-wound-closure": "a smooth red stone pendant on a silver chain",
    "pearl-of-power": "a large glowing white pearl",
    "wand-of-the-war-mage-1": "a dark wooden wand with a small steel tip",
    "wand-of-the-war-mage-2": "a black wand with silver bands and a bright steel tip",
    "wand-of-magic-missiles": "a slim pale wand with three tiny violet sparks at the tip",
    "cloak-of-elvenkind": "a grey-green hooded cloak that blends with leaves",
    "boots-of-elvenkind": "soft grey-green leather boots",
    "eyes-of-the-eagle": "a pair of clear crystal lenses in a thin golden frame",
    "ring-of-protection": "a plain silver ring with a tiny shield engraved on it",
    "ring-of-resistance": "a golden ring with a many-colored gem",
    "bracers-of-defense": "a pair of polished steel bracers",
    "potion-of-healing": "a small round bottle of glimmering red liquid",
    "potion-of-healing-greater": "a tall bottle of glimmering red liquid with a copper stopper",
    "potion-of-healing-superior": "an ornate bottle of brightly glowing red liquid with a golden stopper",
    "potion-of-resistance": "a square bottle of swirling liquid in many colors",
    "potion-of-heroism": "a bottle of bubbling blue liquid that steams",
    "potion-of-invisibility": "a bottle that seems empty, with a faint outline of liquid",
    "spell-scroll": "a rolled parchment scroll with a wax seal and glowing edges",
    "diamond": "a large cut diamond",
    "iai-blade": "a slim curved single-edged sword in a lacquered dark red sheath, the hilt ready to draw",
    "wakizashi": "a short, slim, single-edged sword, almost straight, with one slight even curve, a small round guard and a "
                 "cloth-wrapped hilt",
    "nodachi": "a very long, slim, single-edged two-handed sword, almost straight, with one slight even curve, a small round "
               "guard and a long cloth-wrapped hilt",
    "sling": "a shepherd's sling: a small leather pouch between two long braided cords, with a round stone in it, and no "
             "wooden parts",
    "morningstar": "a spiked iron ball fixed firmly on top of a straight wooden handle, with no chain",
    "dart": "a short iron-tipped wooden throwing dart with feathers at the end, like a very small spear",
    "naginata": "a long pole with a curved blade at the end",
    "kunai": "a small leaf-shaped iron throwing knife with a ring at the end",
    "yumi": "a very tall asymmetrical wooden longbow",
}
# Things so alike that one picture does for both.
SAME_PICTURE = {"katana": "iai-blade"}
TILES = {
    "floor": "worn pale flagstones, low contrast",
    "wall": "a solid block of dark rough stone bricks, seen from above",
    "rubble": "broken stones and gravel scattered over flagstones",
    "water": "shallow clear blue water with small ripples",
    "ice": "pale blue cracked ice",
    "vines": "thick green vines and leaves over flagstones",
}
FLOOR_KEYS = tuple(TILES)
# A tile is repeated across the board, where a brighter corner would show as a grid of patches.
TILE_STYLE = STYLE.replace(LIGHT, "flat, perfectly even light with no brighter or darker side, corner or patch")
ARENA = ("A wide round tournament arena of pale stone under a clear sky, seen from high in the stands: bright plain banners, "
         "an empty sand floor. No people.")


@dataclass(frozen=True)
class Picture:
    key: str
    prompt: str
    grid: int = GRID


@lru_cache(maxsize=256)
def house(key: str) -> bytes | None:
    """The picture as it's kept, at its pixel grid's size, or None when it hasn't been painted."""
    path = FOLDER / f"{key}.png"
    return path.read_bytes() if path.is_file() else None


def senpai_key(s: Senpai) -> str:
    return "senpai/" + re.sub(r"[^\w]+", "-", s.name.casefold()).strip("-")


def item_key(item: Item) -> str:
    """An item's picture: a magic weapon or armor looks like what it's made from."""
    m = item.magic
    key = normalize(base_weapon(item.base) if m and m.base and item.base else item.key)
    return f"item/{SAME_PICTURE.get(key, key)}"


def _senpai_look(s: Senpai) -> str:
    return s.look or f"A {s.style.lower()}. {s.personality}"


def _item_prompt(what: str) -> str:
    return f"{STYLE}\n\nOne item alone, centered and whole, on a plain dark background: {what}."


def _gear(srd: Srd) -> dict[str, str]:
    """Every weapon and armor, by key, in words."""
    out = {}
    for r in srd.equipment_records():
        kinds = {c["index"] for c in r.get("equipment_categories", [])}
        if kinds & {"weapons", "armor"} and r["index"] not in NOT_THINGS:
            first, _, second = r["name"].partition(", ")
            name = f"{second} {first}".strip().lower()
            out[r["index"]] = (f"{name} armor".replace("armor armor", "armor") + ", on a wooden stand"
                               if "armor" in kinds and r["index"] != "shield" else f"a {name}")
    out |= {k: ITEM_LOOKS.get(k, k) for k in (*out, *RESKINS) if k in ITEM_LOOKS or k in RESKINS}
    return {k: words for k, words in out.items() if k not in SAME_PICTURE}


def pictures(srd: Srd, cast: tuple[Senpai, ...]) -> tuple[Picture, ...]:
    out = [Picture(senpai_key(s), portrait_prompt(_senpai_look(s), "human or humanlike", s.style.lower())) for s in cast]
    out += [Picture(f"pregen/{k}", portrait_prompt(look, PREGENS[k]["species_name"], PREGENS[k]["class_name"],
                                                   PREGEN_GENDERS[k]))
            for k, look in PREGEN_LOOKS.items()]
    out += [Picture(f"item/{k}", _item_prompt(ITEM_LOOKS.get(k) or m.name)) for k, m in CATALOGUE.items() if not m.base]
    out += [Picture(f"item/{k}", _item_prompt(words)) for k, words in _gear(srd).items()]
    out += [Picture(f"tile/{k}", f"{TILE_STYLE}\n\nA seamless square floor texture for a game board, seen straight from above, "
                                 f"filling the whole picture edge to edge: {words}. No objects and no people.", TILE_GRID)
            for k, words in TILES.items()]
    return (*out, Picture("arena", f"{STYLE}\n\n{ARENA}"))
