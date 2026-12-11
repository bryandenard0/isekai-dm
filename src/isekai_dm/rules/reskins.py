"""Anime weapons that look new but use an official SRD weapon's rules underneath."""
from __future__ import annotations

import difflib
from dataclasses import dataclass

from isekai_dm.srd import Srd, SrdLookupError, normalize

RESKINS: dict[str, str] = {
    "katana": "longsword",
    "wakizashi": "shortsword",
    "nodachi": "greatsword",
    "naginata": "glaive",
    "kunai": "dagger",
    "yumi": "longbow",
}


@dataclass(frozen=True)
class WeaponRef:
    rules_index: str
    display_name: str


def _is_weapon(record: dict) -> bool:
    return any(c["index"] == "weapons" for c in record.get("equipment_categories", []))


def _not_a_weapon(srd: Srd, name: str) -> SrdLookupError:
    weapons = list(RESKINS) + [e["index"] for e in srd.equipment_records() if _is_weapon(e)]
    close = difflib.get_close_matches(normalize(name), weapons, n=3, cutoff=0.5)
    hint = f" Did you mean: {', '.join(close)}?" if close else ""
    return SrdLookupError(f"'{name.strip()}' is not a weapon.{hint}")


def resolve_weapon(srd: Srd, name: str) -> WeaponRef:
    key = normalize(name)
    if key in RESKINS:
        record = srd.equipment(RESKINS[key])
        return WeaponRef(record["index"], f"{key.title()} ({record['name']} rules)")
    try:
        record = srd.equipment(name)
    except SrdLookupError:
        raise _not_a_weapon(srd, name) from None
    if not _is_weapon(record):
        raise _not_a_weapon(srd, name)
    return WeaponRef(record["index"], record["name"])
