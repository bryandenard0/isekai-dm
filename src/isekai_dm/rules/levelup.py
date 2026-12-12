"""Leveling up from 1 to 3: fixed HP, subclass, class choices and prepared spells (SRD 5.2.1)."""
from __future__ import annotations

from dataclasses import replace

from isekai_dm.rules.abilities import modifier
from isekai_dm.rules.character import Character, _class_skill_choice
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.features import apply_choices, choices_at, feature_indexes
from isekai_dm.rules.spellcasting import SpellError, casting_ability, change_prepared
from isekai_dm.srd import Srd, SrdLookupError, normalize

MAX_LEVEL_NOW = 3
HUNTERS_PREY = ("colossus-slayer", "horde-breaker")
PREPARES_ON_LEVEL_UP = ("paladin", "ranger")


def hp_gain(srd: Srd, ch: Character) -> int:
    """Fixed HP for a new level: hit die / 2 + 1 + Con modifier, at least 1."""
    return max(1, srd.cls(ch.class_index)["hit_die"] // 2 + 1 + modifier(ch.ability_scores["con"]))


def _subclass(srd: Srd, ch: Character, name: str) -> str:
    options = [s for s in srd.subclasses() if s["class"]["index"] == ch.class_index]
    class_name = srd.cls(ch.class_index)["name"]
    try:
        record = srd.subclass(name)
    except SrdLookupError:
        record = None
    if record is None or record["class"]["index"] != ch.class_index:
        raise CreationError(f"'{name}' isn't a {class_name} subclass. Choose: {', '.join(s['name'] for s in options)}.")
    return record["index"]


def _primal_skill(srd: Srd, ch: Character, name: str) -> str:
    try:
        skill = srd.skill(name)["index"]
    except SrdLookupError as e:
        raise CreationError(str(e)) from e
    _, options = _class_skill_choice(srd.cls(ch.class_index))
    if skill not in options:
        raise CreationError(f"{srd.skill(skill)['name']} isn't on the Barbarian skill list.")
    if skill in ch.skill_proficiencies:
        raise CreationError(f"{ch.name} is already proficient in {srd.skill(skill)['name']}; pick another skill.")
    return skill


def level_up(srd: Srd, ch: Character, *, subclass: str | None = None, fighting_style: str | None = None,
             expertise=(), skill: str | None = None, hunters_prey: str | None = None,
             prepared: list[str] | None = None) -> Character:
    """The character at the next level. Raises CreationError and leaves `ch` unchanged on any problem."""
    if ch.level >= MAX_LEVEL_NOW:
        raise CreationError("Levels above 3 arrive with a later update.")
    level = ch.level + 1
    grants = choices_at(ch.class_index, level)
    class_name = srd.cls(ch.class_index)["name"]
    gain = hp_gain(srd, ch)
    new = replace(ch, level=level, max_hp=ch.max_hp + gain, current_hp=ch.current_hp + gain)

    if "subclass" in grants:
        if subclass is None:
            raise CreationError(f"At level {level} a {class_name} chooses a subclass.")
        new = replace(new, subclass=_subclass(srd, ch, subclass))
    elif subclass is not None:
        raise CreationError(f"A {class_name} chooses a subclass at level 3, not level {level}.")

    if "skill" in grants:
        if skill is None:
            raise CreationError(f"At level {level} a {class_name} picks one more skill (Primal Knowledge).")
        new = replace(new, skill_proficiencies=new.skill_proficiencies | {_primal_skill(srd, ch, skill)})
    elif skill is not None:
        raise CreationError(f"A level {level} {class_name} doesn't pick a new skill.")

    if "hunters_prey" in grants:
        key = normalize(hunters_prey or "")
        if key not in HUNTERS_PREY:
            raise CreationError("Choose a Hunter's Prey option: colossus-slayer or horde-breaker.")
        new = replace(new, hunters_prey=key)
    elif hunters_prey is not None:
        raise CreationError(f"A level {level} {class_name} doesn't choose a Hunter's Prey option.")

    new = apply_choices(srd, new, level, expertise=expertise, fighting_style=fighting_style)

    if casting_ability(srd, new) is not None:
        if prepared is None and ch.class_index in PREPARES_ON_LEVEL_UP:
            raise CreationError(f"At level {level} a {class_name} prepares a new list of spells; "
                                "pass `prepared` with the full list.")
        if prepared is not None:
            try:
                new = change_prepared(srd, new, prepared, occasion="level_up")
            except SpellError as e:
                raise CreationError(str(e)) from e
    elif prepared is not None:
        raise CreationError(f"A {class_name} doesn't prepare spells.")
    return new


def _feature_names(srd: Srd, indexes) -> list[str]:
    names = []
    for index in sorted(indexes):
        try:
            name = srd.feature(index)["name"]
        except SrdLookupError:
            continue
        if not name.lower().endswith("subclass"):  # the "choose a subclass" placeholder feature
            names.append(name)
    return names


def level_up_summary(srd: Srd, before: Character, after: Character) -> list[str]:
    """Plain lines for a level-up: HP gained, new class features, and new subclass features."""
    class_name = srd.cls(after.class_index)["name"]
    lines = [f"Level {after.level} {class_name}: +{after.max_hp - before.max_hp} HP ({after.max_hp})."]
    class_new = _feature_names(srd, feature_indexes(srd, after, "class") - feature_indexes(srd, before, "class"))
    sub_new = _feature_names(srd, feature_indexes(srd, after, "subclass") - feature_indexes(srd, before, "subclass"))
    if class_new:
        lines.append(f"New: {', '.join(class_new)}.")
    if after.subclass and sub_new:
        lines.append(f"New subclass: {srd.subclass(after.subclass)['name']} — {', '.join(sub_new)}.")
    return lines
