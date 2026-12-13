"""Sorcerer options: the Metamagic table (SRD 5.2.1, hand-checked; not in the vendored data)."""
from __future__ import annotations

from dataclasses import dataclass

from isekai_dm.rules.errors import CreationError
from isekai_dm.srd import normalize


@dataclass(frozen=True)
class Metamagic:
    name: str
    cost: int
    combinable: bool = False  # may join another option on the same spell


METAMAGIC: dict[str, Metamagic] = {
    "careful": Metamagic("Careful Spell", 1),
    "distant": Metamagic("Distant Spell", 1),
    "empowered": Metamagic("Empowered Spell", 1, combinable=True),
    "extended": Metamagic("Extended Spell", 1),
    "heightened": Metamagic("Heightened Spell", 2),
    "quickened": Metamagic("Quickened Spell", 2),
    "seeking": Metamagic("Seeking Spell", 1, combinable=True),
    "subtle": Metamagic("Subtle Spell", 1),
    "transmuted": Metamagic("Transmuted Spell", 1),
    "twinned": Metamagic("Twinned Spell", 1),
}
METAMAGIC_AT_2 = 2


def metamagic_key(name: str) -> str:
    """'Quickened Spell', 'quickened' or 'quickened-spell' -> 'quickened'. Raises CreationError."""
    key = normalize(name).removesuffix("-spell")
    if key not in METAMAGIC:
        raise CreationError(f"'{name}' isn't a Metamagic option. Choose from: "
                            f"{', '.join(m.name for m in METAMAGIC.values())}.")
    return key


def pick_metamagic(names, count: int) -> tuple[str, ...]:
    names = list(names)
    if len(names) != count:
        raise CreationError(f"A Sorcerer learns {count} Metamagic options here; you picked {len(names)}.")
    picked: list[str] = []
    for name in names:
        key = metamagic_key(name)
        if key in picked:
            raise CreationError(f"{METAMAGIC[key].name} is picked twice.")
        picked.append(key)
    return tuple(picked)


def swap_metamagic(known: tuple[str, ...], swap: tuple[str, str]) -> tuple[str, ...]:
    """Replace one known option with a new one (allowed whenever a Sorcerer gains a level)."""
    old, new = metamagic_key(swap[0]), metamagic_key(swap[1])
    if old not in known:
        raise CreationError(f"The Sorcerer doesn't know {METAMAGIC[old].name}, so can't replace it.")
    if new in known:
        raise CreationError(f"The Sorcerer already knows {METAMAGIC[new].name}.")
    return tuple(new if k == old else k for k in known)
