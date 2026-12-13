"""Familiars: Find Familiar, the Druid's Wild Companion and the Warlock's Pact of the Chain.

A familiar is recorded on the character sheet; it doesn't join fights until the battle board exists."""
from __future__ import annotations

from dataclasses import replace

from isekai_dm.rules.character import Character
from isekai_dm.rules.features import spend, uses_left
from isekai_dm.rules.invocations import has_invocation
from isekai_dm.rules.spellcasting import SpellError, always_prepared, expend_slot, slots_left
from isekai_dm.srd import Srd, SrdLookupError

FAMILIAR_FORMS = ("bat", "cat", "frog", "hawk", "lizard", "owl", "rat", "raven", "spider", "weasel")
CHAIN_FORMS = (*FAMILIAR_FORMS, "imp", "pseudodragon", "quasit", "skeleton", "sprite", "venomous-snake")
PAYMENTS = ("slot", "wild-shape", "pact")
WILD_COMPANION_LEVEL = 2


def _wild_companion(ch: Character) -> bool:
    return ch.class_index == "druid" and ch.level >= WILD_COMPANION_LEVEL


def summon_familiar(srd: Srd, ch: Character, form: str, *, pay: str) -> Character:
    """Cast Find Familiar: with a spell slot, a Wild Shape use (Wild Companion) or free (Pact of the Chain).
    The new familiar replaces any earlier one. Raises SpellError."""
    if pay not in PAYMENTS:
        raise SpellError(f"Pay for Find Familiar with one of: {', '.join(PAYMENTS)}.")
    chain = pay == "pact"
    if chain and not has_invocation(ch, "pact-of-the-chain"):
        raise SpellError(f"{ch.name} doesn't have Pact of the Chain.")
    if pay == "wild-shape" and not _wild_companion(ch):
        raise SpellError(f"{ch.name} doesn't have Wild Companion (Druid level 2), so can't spend Wild Shape on it.")
    if pay == "slot" and not _wild_companion(ch) and "find-familiar" not in (*ch.prepared_spells,
                                                                           *always_prepared(srd, ch)):
        raise SpellError(f"{ch.name} doesn't have Find Familiar prepared.")
    try:
        index = srd.monster(form)["index"]
    except SrdLookupError as e:
        raise SpellError(str(e)) from e
    allowed = CHAIN_FORMS if chain else FAMILIAR_FORMS
    if index not in allowed:
        names = ", ".join(srd.monster(f)["name"] for f in allowed)
        raise SpellError(f"A familiar takes one of these forms: {names}.")
    if pay == "wild-shape":
        if uses_left(srd, ch)["wild-shape"] == 0:
            raise SpellError(f"{ch.name} has no Wild Shape left for Wild Companion.")
        ch = spend(srd, ch, "wild-shape")
    elif pay == "slot":
        level = next((lv for lv, n in sorted(slots_left(srd, ch).items()) if n > 0), None)
        if level is None:
            raise SpellError(f"{ch.name} has no spell slots left.")
        ch = expend_slot(srd, ch, level)
    source = "pact-of-the-chain" if chain else ("wild-companion" if pay == "wild-shape" else "find-familiar")
    return replace(ch, familiar=index, familiar_source=source)
