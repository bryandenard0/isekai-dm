"""Warlock Eldritch Invocations up to Warlock level 5 (of level 5's own, only Thirsting Blade) (SRD 5.2.1, hand-checked; not in the vendored data)."""
from __future__ import annotations

from dataclasses import dataclass, replace

from isekai_dm.rules.character import Character
from isekai_dm.rules.errors import CreationError
from isekai_dm.srd import Srd, SrdLookupError, normalize
from isekai_dm.srd.spell_profiles import spell_profile


@dataclass(frozen=True)
class Invocation:
    name: str
    min_level: int = 1
    needs: str | None = None  # None | "damage" (a damaging Warlock cantrip) | "attack" (one with an attack roll)
    repeatable: bool = False


INVOCATIONS: dict[str, Invocation] = {
    "agonizing-blast": Invocation("Agonizing Blast", 2, "damage", True),
    "armor-of-shadows": Invocation("Armor of Shadows"),
    "devils-sight": Invocation("Devil's Sight", 2),
    "eldritch-mind": Invocation("Eldritch Mind"),
    "eldritch-spear": Invocation("Eldritch Spear", 2, "damage", True),
    "fiendish-vigor": Invocation("Fiendish Vigor", 2),
    "mask-of-many-faces": Invocation("Mask of Many Faces", 2),
    "misty-visions": Invocation("Misty Visions", 2),
    "otherworldly-leap": Invocation("Otherworldly Leap", 2),
    "pact-of-the-blade": Invocation("Pact of the Blade"),
    "pact-of-the-chain": Invocation("Pact of the Chain"),
    "pact-of-the-tome": Invocation("Pact of the Tome"),
    "repelling-blast": Invocation("Repelling Blast", 2, "attack", True),
    "thirsting-blade": Invocation("Thirsting Blade", 5),
}
PACT_DAMAGE = ("necrotic", "psychic", "radiant")
TOME_CANTRIPS, TOME_RITUALS = 3, 2


def invocation_key(name: str) -> str | None:
    """'Devil's Sight', 'devils-sight' -> 'devils-sight'; None if it isn't in the table."""
    key = normalize(name.strip())
    if key in INVOCATIONS:
        return key
    return next((k for k, inv in INVOCATIONS.items() if normalize(inv.name) == key), None)


def _split(entry: str) -> tuple[str, str | None]:
    index, _, cantrip = entry.partition(":")
    return index, cantrip or None


def has_invocation(ch: Character, index: str, cantrip: str | None = None) -> bool:
    for entry in ch.invocations:
        got, bound = _split(entry)
        if got == index and (cantrip is None or bound == cantrip):
            return True
    return False


def invocation_names(ch: Character, srd: Srd | None = None) -> list[str]:
    out = []
    for entry in ch.invocations:
        index, cantrip = _split(entry)
        name = INVOCATIONS[index].name
        if cantrip:
            name += f" ({srd.spell(cantrip)['name'] if srd else cantrip.replace('-', ' ').title()})"
        out.append(name)
    return out


def _parse(srd: Srd, ch: Character, text: str) -> str:
    """'Agonizing Blast: Eldritch Blast' -> 'agonizing-blast:eldritch-blast', checking prerequisites."""
    name, _, cantrip_name = text.partition(":")
    index = invocation_key(name)
    if index is None:
        raise CreationError(f"'{name.strip()}' isn't an Eldritch Invocation available yet. Choose from: "
                            f"{', '.join(i.name for i in INVOCATIONS.values())}.")
    inv = INVOCATIONS[index]
    if ch.level < inv.min_level:
        raise CreationError(f"{inv.name} needs Warlock level {inv.min_level}; {ch.name} is level {ch.level}.")
    if inv.needs is None:
        if cantrip_name.strip():
            raise CreationError(f"{inv.name} isn't tied to a cantrip.")
        return index
    if not cantrip_name.strip():
        raise CreationError(f"{inv.name} is tied to one of your Warlock cantrips; write it as "
                            f"'{inv.name}: <cantrip>'.")
    try:
        record = srd.spell(cantrip_name.strip())
    except SrdLookupError as e:
        raise CreationError(str(e)) from e
    if record["index"] not in ch.cantrips:
        raise CreationError(f"{ch.name} doesn't know {record['name']} as a cantrip.")
    if record["level"] != 0 or not any(c["index"] == "warlock" for c in record["classes"]):
        raise CreationError(f"{inv.name} needs a Warlock cantrip; {record['name']} isn't one.")
    p = spell_profile(srd, record["index"])
    if not p.dice:
        raise CreationError(f"{inv.name} needs a cantrip that deals damage; {record['name']} doesn't.")
    if inv.needs == "attack" and p.kind != "attack":
        raise CreationError(f"{inv.name} needs a cantrip with an attack roll; {record['name']} uses a saving throw.")
    return f"{index}:{record['index']}"


def _add(ch: Character, picked: list[str], entry: str) -> None:
    index, _ = _split(entry)
    if entry in ch.invocations or entry in picked or (
            not INVOCATIONS[index].repeatable and (has_invocation(ch, index) or any(
                _split(p)[0] == index for p in picked))):
        raise CreationError(f"{ch.name} already has {INVOCATIONS[index].name}; it can't be picked twice.")
    picked.append(entry)


def pick_invocations(srd: Srd, ch: Character, names, count: int, *, swap: tuple[str, str] | None = None,
                     pact_weapon: str | None = None, pact_damage: str | None = None,
                     tome_cantrips=(), tome_rituals=()) -> Character:
    """Add `count` new invocations (and an optional swap) to a Warlock at its new level. Raises CreationError."""
    names = list(names)
    if len(names) != count:
        raise CreationError(f"A level {ch.level} Warlock learns {count} Eldritch Invocation"
                            f"{'s' if count != 1 else ''} here; you picked {len(names)}.")
    current = list(ch.invocations)
    if swap is not None:
        old = _parse_owned(ch, swap[0])
        current.remove(old)
        ch = replace(ch, invocations=tuple(current))
        if old == "pact-of-the-blade":  # the pact weapon goes with the pact
            ch = replace(ch, pact_weapon=None, pact_damage=None)
        if old == "pact-of-the-chain" and ch.familiar_source == "pact-of-the-chain":
            ch = replace(ch, familiar=None, familiar_source=None)
        names = [*names, swap[1]]
    picked: list[str] = []
    for name in names:
        _add(ch, picked, _parse(srd, ch, name))
    new = replace(ch, invocations=tuple(current + picked))
    if has_invocation(new, "thirsting-blade") and not has_invocation(new, "pact-of-the-blade"):
        raise CreationError("Thirsting Blade needs Pact of the Blade.")
    return _pact_options(srd, new, picked, pact_weapon, pact_damage, list(tome_cantrips), list(tome_rituals))


def _parse_owned(ch: Character, text: str) -> str:
    name, _, cantrip = text.partition(":")
    index = invocation_key(name)
    for entry in ch.invocations:
        got, bound = _split(entry)
        if got == index and (not cantrip.strip() or bound == normalize(cantrip.strip())):
            return entry
    raise CreationError(f"{ch.name} doesn't have {name.strip()}, so can't replace it.")


def _pact_options(srd: Srd, ch: Character, picked: list[str], pact_weapon, pact_damage, cantrips, rituals):
    if "pact-of-the-blade" in picked:
        if pact_weapon is None:
            raise CreationError("Pact of the Blade bonds a pact weapon; pass `pact_weapon` (one you carry).")
        carried = {normalize(w): w for w in ch.weapons}
        if normalize(pact_weapon) not in carried:
            raise CreationError(f"{ch.name} doesn't carry {pact_weapon}; the pact weapon must be one of: "
                                f"{', '.join(ch.weapons) or 'none'}.")
        if pact_damage is not None and normalize(pact_damage) not in PACT_DAMAGE:
            raise CreationError("A pact weapon can deal Necrotic, Psychic or Radiant damage instead.")
        ch = replace(ch, pact_weapon=carried[normalize(pact_weapon)],
                     pact_damage=normalize(pact_damage) if pact_damage else None)
    elif pact_weapon is not None or pact_damage is not None:
        raise CreationError("Only a Warlock taking Pact of the Blade bonds a pact weapon.")
    if "pact-of-the-tome" in picked:
        if len(cantrips) != TOME_CANTRIPS or len(rituals) != TOME_RITUALS:
            raise CreationError(f"The Book of Shadows holds {TOME_CANTRIPS} cantrips and {TOME_RITUALS} level 1 "
                                f"Ritual spells; you listed {len(cantrips)} and {len(rituals)}.")
        book: list[str] = []
        for name in [*cantrips, *rituals]:
            try:
                record = srd.spell(name)
            except SrdLookupError as e:
                raise CreationError(str(e)) from e
            if record["index"] in book:
                raise CreationError(f"{record['name']} is listed twice.")
            book.append(record["index"])
            if name in cantrips and record["level"] != 0:
                raise CreationError(f"{record['name']} isn't a cantrip.")
            if name in rituals and (record["level"] != 1 or not record.get("ritual")):
                raise CreationError(f"{record['name']} isn't a level 1 Ritual spell.")
        ch = replace(ch, tome_spells=tuple(book))
    elif cantrips or rituals:
        raise CreationError("Only a Warlock taking Pact of the Tome fills a Book of Shadows.")
    return ch
