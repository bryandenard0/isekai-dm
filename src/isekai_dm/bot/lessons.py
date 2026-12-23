"""The lesson tracker: what each character should learn by playing, which lessons can be taught in Discord today
(checks and saves, the rolls the DM can ask for), and the one-line nudge the DM gets toward a missing lesson."""
from __future__ import annotations

from dataclasses import dataclass

from isekai_dm.combat.abilities import abilities_for, ability_uses
from isekai_dm.combat.reactions import reactions_of
from isekai_dm.rules.character import Character
from isekai_dm.rules.spellcasting import casting_ability
from isekai_dm.srd import Srd

CORE = (("ability-check", "Ability checks"), ("saving-throw", "Saving throws"), ("attack", "Attack rolls and AC"),
        ("initiative", "Initiative"), ("damage", "Damage and hit points"), ("resting", "Short and long rests"))
DEATH_SAVES = "death-saves"   # Plan 10: taught the first time a graduate drops to 0 HP
DEATH_SAVE_TIP = (
    "💀 {name} is dying. You've graduated, so 0 HP is no longer safe. At the start of each of your turns you make a "
    "death saving throw: a d20, no bonuses. 10 or higher is a success, lower is a failure. Three successes and you "
    "are stable; three failures and {name} dies. A 20 brings you back with 1 HP, and a 1 counts as two failures. "
    "Being hit while down is a failure (a critical hit, two). Your allies can save you: the Help action with a "
    "Medicine check, Spare the Dying, or any healing.")
TEACHABLE = frozenset({"ability-check", "saving-throw", "attack", "initiative", "damage"})
FIGHT_NUDGE = ("{name} hasn't been in a fight yet. When the story allows, let trouble find the party (a weak monster "
               "or a few bandits, nothing deadly) and start it with start_fight: fights teach initiative, attack rolls "
               "and damage.")
NUDGES = {
    "ability-check": "{name} hasn't made an ability check yet. When the story allows, work in a moment that calls "
                     "for one, such as a lock, a climb or a lie to see through, and ask for it with request_check.",
    "saving-throw": "{name} hasn't made a saving throw yet. When the story allows, work in a moment that calls for "
                    "one, such as a trap, a fall or a poison, and ask for it with request_check.",
    "attack": FIGHT_NUDGE, "initiative": FIGHT_NUDGE, "damage": FIGHT_NUDGE,
}


def fight_lessons(fought: bool, attacked: bool, hurt: bool, saved: bool) -> list[str]:
    """What a fight taught: everyone learns initiative; attacking or being attacked teaches attack rolls; dealing or
    taking damage teaches damage; rolling a save teaches saving throws."""
    return [k for k, on in (("initiative", fought), ("attack", attacked), ("damage", hurt), ("saving-throw", saved)) if on]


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
    active = {x.feature for x in [*abilities_for(srd, ch), *reactions_of(srd, ch)]}      # practised in fights
    lessons += [Lesson(f"feature:{i}", name, i in active) for i, name in _features(srd, ch)]
    if casting_ability(srd, ch):
        lessons.append(Lesson("spellcasting", "Spellcasting", False))
    return lessons


def features_used(srd: Srd, ch: Character, used: list[str]) -> list[Lesson]:
    """The class-feature lessons behind the abilities and reactions a character used in a fight."""
    mine = {x.key: x.feature for x in [*abilities_for(srd, ch), *reactions_of(srd, ch)]}
    keys = {f"feature:{mine[k]}" for k in used if mine.get(k)}
    return [x for x in lessons_for(srd, ch) if x.key in keys]


NO_HINT = frozenset({"leave-wild-shape", "move-hunters-mark", "convert-spell-slot"})     # they only follow another


def ability_hint(srd: Srd, ch: Character, learned: list[str], tried: list[str]) -> tuple[str, str] | None:
    """(ability key, private line) for one ability whose lesson is missing, that has uses left and isn't in `tried`."""
    for a in abilities_for(srd, ch):
        if a.feature is None or f"feature:{a.feature}" in learned or a.key in tried or a.key in NO_HINT:
            continue
        if ability_uses(srd, ch, a) == 0:
            continue
        return a.key, (f"💡 You could also try {a.name} ({a.cost}): {a.line} Say so in your plan, or use "
                       f"/ability {a.name}.")
    return None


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
