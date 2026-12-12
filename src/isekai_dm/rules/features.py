"""What a character's class gives them: features by level, class choices and limited-use resources."""
from __future__ import annotations

from dataclasses import replace

from isekai_dm.rules.character import Character
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.rules.resolve import _is_proficient
from isekai_dm.srd import Srd, SrdLookupError, normalize

FIGHTING_STYLES = ("archery", "defense", "great-weapon-fighting", "two-weapon-fighting")
MASTERIES_NOT_IN_DATA = {"paladin": 2, "ranger": 2, "rogue": 2}  # SRD Weapon Mastery counts the Levels data lacks

# Choices each class makes at each level (anything not listed: none).
LEVEL_CHOICES: dict[tuple[str, int], dict[str, int]] = {
    ("barbarian", 1): {"masteries": 1},
    ("barbarian", 3): {"subclass": 1, "skill": 1},
    ("fighter", 1): {"fighting_style": 1, "masteries": 1},
    ("fighter", 3): {"subclass": 1},
    ("monk", 3): {"subclass": 1},
    ("rogue", 1): {"expertise": 2, "masteries": 1},
    ("rogue", 3): {"subclass": 1},
    ("paladin", 1): {"masteries": 1},
    ("paladin", 2): {"fighting_style": 1},
    ("paladin", 3): {"subclass": 1},
    ("ranger", 1): {"masteries": 1},
    ("ranger", 2): {"fighting_style": 1, "expertise": 1},
    ("ranger", 3): {"subclass": 1, "hunters_prey": 1},
}


def choices_at(class_index: str, level: int) -> dict[str, int]:
    return LEVEL_CHOICES.get((class_index, level), {})


def class_specific(srd: Srd, ch: Character) -> dict:
    return srd.level(ch.class_index, ch.level).get("class_specific") or {}


def feature_indexes(srd: Srd, ch: Character) -> frozenset[str]:
    """Class features at levels up to the character's, plus their subclass's."""
    out: set[str] = set()
    for row in srd.levels():
        if row.get("class", {}).get("index") != ch.class_index or row["level"] > ch.level:
            continue
        sub = (row.get("subclass") or {}).get("index")
        if sub is None or sub == ch.subclass:
            out.update(f["index"] for f in row.get("features", []))
    return frozenset(out)


def has_feature(srd: Srd, ch: Character, index: str) -> bool:
    return index in feature_indexes(srd, ch)


def mastery_count(srd: Srd, ch: Character) -> int:
    if ch.class_index in MASTERIES_NOT_IN_DATA:
        return MASTERIES_NOT_IN_DATA[ch.class_index]
    return srd.level(ch.class_index, 1).get("class_specific", {}).get("weapon_mastery", 0)


def mastery_of(srd: Srd, weapon: str) -> str | None:
    record = srd.equipment(resolve_weapon(srd, weapon).rules_index)
    return (record.get("mastery") or {}).get("index")


def _class_name(srd: Srd, ch: Character) -> str:
    return srd.cls(ch.class_index)["name"]


def _expertise(srd: Srd, ch: Character, names, count: int) -> frozenset[str]:
    if len(names) != count:
        raise CreationError(f"A {_class_name(srd, ch)} picks Expertise in {count} skills here; you picked {len(names)}.")
    picked = []
    for name in names:
        try:
            skill = srd.skill(name)
        except SrdLookupError as e:
            raise CreationError(str(e)) from e
        if skill["index"] not in ch.skill_proficiencies:
            raise CreationError(f"Expertise needs proficiency; {ch.name} isn't proficient in {skill['name']}.")
        if skill["index"] in ch.expertise or skill["index"] in picked:
            raise CreationError(f"{skill['name']} is picked twice for Expertise.")
        picked.append(skill["index"])
    return ch.expertise | frozenset(picked)


def _fighting_style(srd: Srd, ch: Character, name: str) -> str:
    key = normalize(name)
    if key not in FIGHTING_STYLES:
        raise CreationError(f"'{name}' isn't a fighting style. Choose one of: "
                            f"{', '.join(srd.feat(s)['name'] for s in FIGHTING_STYLES)}.")
    return key


def _masteries(srd: Srd, ch: Character, names) -> tuple[str, ...]:
    count = mastery_count(srd, ch)
    if len(names) != count:
        raise CreationError(f"A {_class_name(srd, ch)} picks {count} weapon masteries; you picked {len(names)}.")
    picked: list[str] = []
    for name in names:
        try:
            record = srd.equipment(resolve_weapon(srd, name).rules_index)
        except SrdLookupError as e:
            raise CreationError(str(e)) from e
        if not record.get("mastery"):
            raise CreationError(f"{record['name']} has no mastery property.")
        if not _is_proficient(ch, record):
            raise CreationError(f"{ch.name} isn't proficient with {record['name']}, so can't master it.")
        if record["index"] in picked:
            raise CreationError(f"{record['name']} is picked twice.")
        picked.append(record["index"])
    return tuple(picked)


def apply_choices(srd: Srd, ch: Character, level: int, *, expertise=(), weapon_masteries=(),
                  fighting_style: str | None = None) -> Character:
    """Apply the expertise / mastery / fighting-style choices a class makes at `level`."""
    grants = choices_at(ch.class_index, level)
    cls_name = _class_name(srd, ch)
    if fighting_style is not None and "fighting_style" not in grants:
        raise CreationError(f"A level {level} {cls_name} doesn't get a fighting style.")
    if "fighting_style" in grants and fighting_style is None:
        raise CreationError(f"A level {level} {cls_name} picks a fighting style: "
                            f"{', '.join(srd.feat(s)['name'] for s in FIGHTING_STYLES)}.")
    if expertise and "expertise" not in grants:
        raise CreationError(f"A level {level} {cls_name} doesn't get Expertise.")
    if weapon_masteries and "masteries" not in grants:
        raise CreationError(f"A level {level} {cls_name} doesn't pick weapon masteries.")
    new = ch
    if "fighting_style" in grants:
        new = replace(new, fighting_style=_fighting_style(srd, ch, fighting_style))
    if "expertise" in grants:
        new = replace(new, expertise=_expertise(srd, new, list(expertise), grants["expertise"]))
    if "masteries" in grants:
        new = replace(new, weapon_masteries=_masteries(srd, ch, list(weapon_masteries)))
    return new


def choose_class_options(srd: Srd, ch: Character, *, expertise=(), weapon_masteries=(),
                         fighting_style: str | None = None) -> Character:
    """The level-1 class choices, made at character creation. Raises CreationError."""
    return apply_choices(srd, ch, 1, expertise=expertise, weapon_masteries=weapon_masteries,
                         fighting_style=fighting_style)
