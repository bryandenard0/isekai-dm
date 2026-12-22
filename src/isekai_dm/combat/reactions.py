"""Reactions that fire by themselves in a Discord fight, where nobody can be asked mid-round. Each has a fixed rule for
when it helps, and at most one answers an attack: the target's Gift, then Deflect Attacks, then Cutting Words."""
from __future__ import annotations

from dataclasses import dataclass

from isekai_dm.combat import ActionError
from isekai_dm.gifts.library import gift
from isekai_dm.gifts.parts import TRIGGERS
from isekai_dm.rules.character import Character
from isekai_dm.rules.features import feature_indexes
from isekai_dm.srd import Srd


@dataclass(frozen=True)
class Reaction:
    key: str
    name: str
    line: str
    feature: str | None = None


REACTIONS = (
    Reaction("deflect-attacks", "Deflect Attacks", "When a weapon hits you, turn some of the blow aside.",
             "monk-deflect-attacks"),
    Reaction("cutting-words", "Cutting Words", "When an enemy would hit, mock it into missing (keeps 1 Inspiration).",
             "lore-cutting-words"),
    Reaction("uncanny-metabolism", "Uncanny Metabolism", "If a fight starts with no Focus left, get it all back.",
             "monk-uncanny-metabolism"),
)


def reactions_of(srd: Srd, ch: Character) -> list[Reaction]:
    has = feature_indexes(srd, ch)
    out = [r for r in REACTIONS if r.feature in has]
    if ch.gift_id:
        g = gift(ch.gift_id)
        when = TRIGGERS[g.trigger].when
        if when in ("hurt", "attacked"):
            what = "an attack hits you" if when == "hurt" else "an attack would hit you"
            out.insert(0, Reaction("gift", g.name, f"Your Gift answers when {what}. It has a price."))
    return out


def find_reaction(srd: Srd, ch: Character, text: str) -> Reaction | None:
    from isekai_dm.combat.abilities import fold
    want = fold(text)
    return next((r for r in reactions_of(srd, ch) if want in (fold(r.key), fold(r.name))), None)


__all__ = ["REACTIONS", "ActionError", "Reaction", "find_reaction", "reactions_of"]
