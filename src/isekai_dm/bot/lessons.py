"""The lesson tracker: what each character should learn by playing, which lessons can be taught in Discord today
(checks and saves, the rolls the DM can ask for), and the one-line nudge the DM gets toward a missing lesson."""
from __future__ import annotations

from dataclasses import dataclass

from isekai_dm.rules.character import Character
from isekai_dm.rules.spellcasting import casting_ability
from isekai_dm.srd import Srd

CORE = (("ability-check", "Ability checks"), ("saving-throw", "Saving throws"), ("attack", "Attack rolls and AC"),
        ("initiative", "Initiative"), ("damage", "Damage and hit points"), ("resting", "Short and long rests"))
TEACHABLE = frozenset({"ability-check", "saving-throw"})
NUDGES = {
    "ability-check": "{name} hasn't made an ability check yet. When the story allows, work in a moment that calls "
                     "for one, such as a lock, a climb or a lie to see through, and ask for it with request_check.",
    "saving-throw": "{name} hasn't made a saving throw yet. When the story allows, work in a moment that calls for "
                    "one, such as a trap, a fall or a poison, and ask for it with request_check.",
}


@dataclass(frozen=True)
class Lesson:
    key: str
    label: str
    teachable: bool


def _features(srd: Srd, ch: Character) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    rows = [r for r in srd.levels() if r.get("class", {}).get("index") == ch.class_index and r["level"] <= ch.level]
    for row in sorted(rows, key=lambda r: r["level"]):
        sub = (row.get("subclass") or {}).get("index")
        if sub is not None and sub != ch.subclass:
            continue
        for f in row.get("features", []):
            if not f["index"].endswith("-spellcasting") and (f["index"], f["name"]) not in out:
                out.append((f["index"], f["name"]))
    return out


def lessons_for(srd: Srd, ch: Character) -> list[Lesson]:
    lessons = [Lesson(k, label, k in TEACHABLE) for k, label in CORE]
    lessons += [Lesson(f"feature:{i}", name, False) for i, name in _features(srd, ch)]
    if casting_ability(srd, ch):
        lessons.append(Lesson("spellcasting", "Spellcasting", False))
    return lessons


def missing(profile: dict, lessons: list[Lesson]) -> list[Lesson]:
    learned = set(profile.get("learned", []))
    return [x for x in lessons if x.key not in learned]


def lesson_nudge(present: list[tuple[str, dict]]) -> str | None:
    """One line toward a teachable lesson: for the present character missing the most, then by name."""
    best = None
    for name, profile in sorted(present, key=lambda p: p[0].casefold()):
        gaps = [k for k, _ in CORE if k in TEACHABLE and k not in profile.get("learned", [])]
        if gaps and (best is None or len(gaps) > len(best[1])):
            best = (name, gaps)
    return NUDGES[best[1][0]].format(name=best[0]) if best else None
