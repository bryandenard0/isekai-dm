"""The Status Update a player gets on a level-up: what changed, why, and where it shows on the sheet."""
from __future__ import annotations

import re
from dataclasses import replace

from isekai_dm.rules.abilities import ABILITY_NAMES, modifier, proficiency_bonus
from isekai_dm.rules.character import Character
from isekai_dm.rules.derived import armor_class
from isekai_dm.rules.features import feature_indexes
from isekai_dm.rules.resolve import attack_ability
from isekai_dm.rules.spellcasting import casting_ability
from isekai_dm.srd import Srd, SrdLookupError

NOT_YET = {"Memorize Spell"}         # real features the bot has no command for


def _first_sentence(text: str) -> str:
    text = " ".join((text or "").split()).replace("In- spiration", "Inspiration")
    m = re.match(r"(.+?[.!?])(\s|$)", text)
    return (m.group(1) if m else text)[:220]


def _features(srd: Srd, indexes) -> list[tuple[str, str]]:
    out = []
    for index in sorted(indexes, key=lambda i: (srd.feature(i).get("level", 0), i)):
        try:
            record = srd.feature(index)
        except SrdLookupError:
            continue
        if record["name"].lower().endswith(("subclass", "ability score improvement")):    # "choose one" placeholders
            continue
        later = " (Not in Discord yet.)" if record["name"] in NOT_YET else ""
        out.append((record["name"], _first_sentence(record.get("description", "")) + later))
    return out


def _raised(srd: Srd, before: Character, after: Character) -> list[str]:
    """What each higher ability score changes, in numbers."""
    lines = []
    for ability, old in before.ability_scores.items():
        score = after.ability_scores[ability]
        if score == old:
            continue
        up = modifier(score) - modifier(old)
        what = []
        weapons = [w for w in after.weapons
                   if attack_ability(srd, before, w) == ability == attack_ability(srd, after, w)]
        if weapons:
            what.append(f"+{up} to hit and damage with your {' and '.join(weapons)}")
        if casting_ability(srd, after) == ability:
            what.append(f"+{up} to your spells' attacks and save DC")
        if ability == "con":
            what.append(f"+{up * after.level} hit points, one for each level")
        alone = replace(before, ability_scores={**before.ability_scores, ability: score})
        armor = armor_class(srd, alone) - armor_class(srd, before)
        if armor > 0:
            what.append(f"+{armor} Armor Class")
        effect = ", ".join(what or [f"+{up} to its checks and saves"]) if up else "one more point raises its bonus"
        lines.append(f"💪 {ABILITY_NAMES[ability]} {old} → {score}: {effect}.")
    return lines


def status_update(srd: Srd, before: Character, after: Character, reasons=(), *, awakening: str | None = None) -> str:
    """The private Status Update for `before` reaching `after`'s level, with the picks' `reasons` and what the Gift
    gained."""
    cls = srd.cls(after.class_index)
    con = modifier(before.ability_scores["con"])
    base = max(1, cls["hit_die"] // 2 + 1 + con)
    toughness = (modifier(after.ability_scores["con"]) - modifier(before.ability_scores["con"])) * after.level
    gained = after.max_hp - before.max_hp - toughness       # a better Constitution has its own line
    hp = (f"❤️ +{gained} hit points ({after.max_hp} now): hit die {cls['hit_die']} ÷ 2 + 1, plus your "
          f"Constitution modifier {con:+d}")
    if gained != base:
        hp += f", plus {gained - base} from your subclass"
    lines = [f"⬆️ Level {after.level} {cls['name']}", f"{hp}."]
    new = feature_indexes(srd, after, "class") - feature_indexes(srd, before, "class")
    for name, desc in _features(srd, new):
        lines.append(f"✨ {name}: {desc}")
    lines += _raised(srd, before, after)
    lines += [f"🎯 {r}" for r in reasons]
    if after.subclass and after.subclass != before.subclass:
        sub = srd.subclass(after.subclass)
        lines.append(f"🌟 Your subclass: {sub['name']}. In the free rules each class has one, and it shapes what "
                     "your character becomes.")
        for name, desc in _features(srd, feature_indexes(srd, after, "subclass")):
            lines.append(f"   • {name}: {desc}")
    if proficiency_bonus(after.level) != proficiency_bonus(before.level):
        lines.append(f"📈 Proficiency bonus +{proficiency_bonus(after.level)}.")
    if awakening:
        lines.append(awakening)
    lines += ["See it on your sheet: /status", "Change a pick any time before your next level: /character pick"]
    return "\n".join(lines)
