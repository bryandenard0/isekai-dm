"""Anime weapons that look new but use an official SRD weapon's rules underneath."""
from __future__ import annotations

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


def resolve_weapon(srd: Srd, name: str) -> WeaponRef:
    key = normalize(name)
    if key in RESKINS:
        record = srd.equipment(RESKINS[key])
        return WeaponRef(record["index"], f"{key.title()} ({record['name']} rules)")
    record = srd.equipment(name)
    if not _is_weapon(record):
        raise SrdLookupError(f"'{name.strip()}' is not a weapon.")
    return WeaponRef(record["index"], record["name"])
