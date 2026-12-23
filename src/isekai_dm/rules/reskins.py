"""Anime weapons that look new but use an official SRD weapon's rules underneath."""
from __future__ import annotations

import difflib
import re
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


_MAGIC = re.compile(r"\s*(vicious[\s_-]+)?(.+?)([\s_-]*\+[12])?\s*", re.IGNORECASE)


def base_weapon(name: str) -> str:
    """"Longsword +1" -> "Longsword", "Vicious Mace" -> "Mace"."""
    m = _MAGIC.fullmatch(name)
    return m.group(2) if m else name


def resolve_weapon(srd: Srd, name: str) -> WeaponRef:
    """The rules a weapon uses and what to call it. The name of a magic weapon keeps its magic in what it's called;
    what the magic does comes from the pack (gear.wielded)."""
    m = _MAGIC.fullmatch(name)
    if m and (m.group(1) or m.group(3)):
        ref = resolve_weapon(srd, m.group(2))
        title, paren, rules = ref.display_name.partition(" (")
        tail = f" {m.group(3).strip(' -_')}" if m.group(3) else ""
        return WeaponRef(ref.rules_index, f"{'Vicious ' if m.group(1) else ''}{title}{tail}{paren}{rules}")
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
