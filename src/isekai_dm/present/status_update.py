"""The Status Update a player gets on a level-up: what changed, why, and where it shows on the sheet."""
from __future__ import annotations

import re

from isekai_dm.rules.abilities import modifier, proficiency_bonus
from isekai_dm.rules.character import Character
from isekai_dm.rules.features import feature_indexes
from isekai_dm.srd import Srd, SrdLookupError


def _first_sentence(text: str) -> str:
    text = " ".join((text or "").split())
    m = re.match(r"(.+?[.!?])(\s|$)", text)
    return (m.group(1) if m else text)[:220]


def _features(srd: Srd, indexes) -> list[tuple[str, str]]:
    out = []
    for index in sorted(indexes, key=lambda i: (srd.feature(i).get("level", 0), i)):
        try:
            record = srd.feature(index)
        except SrdLookupError:
            continue
        if record["name"].lower().endswith("subclass"):    # the "choose a subclass" placeholder
            continue
        out.append((record["name"], _first_sentence(record.get("description", ""))))
    return out


def status_update(srd: Srd, before: Character, after: Character, reasons=()) -> str:
    """The private Status Update for `before` reaching `after`'s level, with the picks' `reasons`."""
    cls = srd.cls(after.class_index)
    con = modifier(before.ability_scores["con"])
    base = max(1, cls["hit_die"] // 2 + 1 + con)
    gained = after.max_hp - before.max_hp
    hp = (f"❤️ +{gained} hit points ({after.max_hp} now): hit die {cls['hit_die']} ÷ 2 + 1, plus your "
          f"Constitution modifier {con:+d}")
    if gained != base:
        hp += f", plus {gained - base} from your subclass"
    lines = [f"⬆️ Level {after.level} {cls['name']}", f"{hp}."]
    new = feature_indexes(srd, after, "class") - feature_indexes(srd, before, "class")
    for name, desc in _features(srd, new):
        lines.append(f"✨ {name}: {desc}")
    lines += [f"🎯 {r}" for r in reasons]
    if after.subclass and after.subclass != before.subclass:
        sub = srd.subclass(after.subclass)
        lines.append(f"🌟 Your subclass: {sub['name']}. In the free rules each class has one, and it shapes what "
                     "your character becomes.")
        for name, desc in _features(srd, feature_indexes(srd, after, "subclass")):
            lines.append(f"   • {name}: {desc}")
    if proficiency_bonus(after.level) != proficiency_bonus(before.level):
        lines.append(f"📈 Proficiency bonus +{proficiency_bonus(after.level)}.")
    lines.append("See it on your sheet: /status")
    return "\n".join(lines)
