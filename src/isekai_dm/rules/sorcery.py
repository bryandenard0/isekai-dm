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


# --- Font of Magic ---------------------------------------------------------------------------

CREATE_SLOT = {1: (2, 2), 2: (3, 3), 3: (5, 5), 4: (6, 7), 5: (7, 9)}  # slot level: (point cost, min Sorcerer level)


def _points(srd, ch) -> tuple[int, int]:
    from isekai_dm.rules.features import max_uses, uses_left
    from isekai_dm.rules.spellcasting import SpellError

    if "sorcery-points" not in max_uses(srd, ch):
        raise SpellError(f"{ch.name} doesn't have Font of Magic (Sorcerer level 2).")
    return uses_left(srd, ch)["sorcery-points"], max_uses(srd, ch)["sorcery-points"]


def convert_slot(srd, ch, level: int):
    """Expend a spell slot to gain Sorcery Points equal to its level (no action). Raises SpellError."""
    from dataclasses import replace

    from isekai_dm.rules.spellcasting import SpellError, expend_slot

    left, top = _points(srd, ch)
    if left + level > top:
        raise SpellError(f"{ch.name} can't have more than {top} Sorcery Points; a level {level} slot would give "
                         f"{left + level}.")
    ch = expend_slot(srd, ch, level)
    spent = dict(ch.resources_spent)
    spent["sorcery-points"] = spent.get("sorcery-points", 0) - level
    return replace(ch, resources_spent={k: v for k, v in spent.items() if v})


def create_slot(srd, ch, level: int):
    """Spend Sorcery Points on one spell slot that lasts until a Long Rest. Raises SpellError."""
    from dataclasses import replace

    from isekai_dm.rules.features import spend
    from isekai_dm.rules.spellcasting import SpellError

    left, _ = _points(srd, ch)
    allowed = [lv for lv, (_, min_level) in CREATE_SLOT.items() if ch.level >= min_level]
    if level not in CREATE_SLOT or ch.level < CREATE_SLOT[level][1]:
        need = CREATE_SLOT.get(level, (0, None))[1]
        when = f" (needs Sorcerer level {need})" if need else ""
        raise SpellError(f"A level {ch.level} Sorcerer creates slots of level "
                         f"{' or '.join(map(str, allowed))} only; not level {level}{when}.")
    cost = CREATE_SLOT[level][0]
    if left < cost:
        raise SpellError(f"A level {level} slot costs {cost} Sorcery Points; {ch.name} has {left}.")
    ch = spend(srd, ch, "sorcery-points", cost)
    made = dict(ch.created_slots)
    made[level] = made.get(level, 0) + 1
    return replace(ch, created_slots=made)


# --- Metamagic when casting --------------------------------------------------------------------

TRANSMUTE_TYPES = ("acid", "cold", "fire", "lightning", "poison", "thunder")


def check_metamagic(srd, ch, p, options: dict, targets: list[str]) -> tuple[tuple[str, ...], int]:
    """Validate Metamagic for one casting. Returns (option keys in order, total Sorcery Point cost).
    Raises SpellError; nothing is spent here."""
    from isekai_dm.rules.abilities import modifier
    from isekai_dm.rules.features import uses_left
    from isekai_dm.rules.spellcasting import SpellError

    if not ch.metamagic:
        raise SpellError(f"{ch.name} doesn't know any Metamagic.")
    keys: list[str] = []
    for name in options:
        try:
            key = metamagic_key(name)
        except CreationError as e:
            raise SpellError(str(e)) from e
        if key not in ch.metamagic:
            raise SpellError(f"{ch.name} doesn't know {METAMAGIC[key].name}.")
        keys.append(key)
    if sum(1 for k in keys if not METAMAGIC[k].combinable) > 1:
        raise SpellError("Only one Metamagic option per spell (Empowered and Seeking can join another).")
    value = {metamagic_key(k): v for k, v in options.items()}
    cha = max(1, modifier(ch.ability_scores["cha"]))
    for key in keys:
        name = METAMAGIC[key].name
        if key in ("careful", "heightened") and p.kind != "save":
            raise SpellError(f"{name} needs a spell with a saving throw.")
        if key == "careful":
            protected = list(value[key])
            if len(protected) > cha:
                raise SpellError(f"Careful Spell protects up to {cha} creatures; you named {len(protected)}.")
            outside = [t for t in protected if t not in targets]
            if outside:
                raise SpellError(f"{', '.join(outside)} isn't a target of this spell.")
        if key == "heightened" and value[key] not in targets:
            raise SpellError(f"{value[key]} isn't a target of this spell.")
        if key == "empowered" and not p.dice:
            raise SpellError(f"{name} needs a spell that deals damage.")
        if key == "extended" and not p.concentration:
            raise SpellError(f"{name} works here only on a Concentration spell.")
        if key == "quickened" and p.casting != "action":
            raise SpellError(f"{name} turns a 1-action casting into a Bonus Action; {p.name} isn't one.")
        if key == "seeking" and p.kind != "attack":
            raise SpellError(f"{name} needs a spell with an attack roll.")
        if key == "transmuted" and (p.damage_type not in TRANSMUTE_TYPES or value[key] not in TRANSMUTE_TYPES
                                    or value[key] == p.damage_type):
            raise SpellError(f"{name} changes acid, cold, fire, lightning, poison or thunder damage into another of "
                             "those types.")
        if key == "twinned" and not p.per_slot_targets:
            raise SpellError(f"{name} needs a spell that can target one more creature at a higher level.")
    cost = sum(METAMAGIC[k].cost for k in keys)
    left = uses_left(srd, ch).get("sorcery-points", 0)
    if cost > left:
        raise SpellError(f"That Metamagic needs {cost} Sorcery Points; {ch.name} has {left}.")
    return tuple(keys), cost
