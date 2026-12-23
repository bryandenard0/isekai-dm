"""Leveling up from 1 to 5: fixed HP, subclass, ability scores or a feat, class choices and prepared spells (SRD 5.2.1)."""
from __future__ import annotations

from dataclasses import replace

from isekai_dm.rules.abilities import modifier
from isekai_dm.rules.character import Character, _class_skill_choice
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.feats import level_choice
from isekai_dm.rules.features import LANDS, add_mastery, apply_choices, choices_at, feature_indexes, pick_wild_forms
from isekai_dm.rules.hound import DEFAULT_NAME, DOG_AND_HOUND, HP_PER_LEVEL, hound_max_hp, new_hound
from isekai_dm.rules.invocations import invocation_names
from isekai_dm.rules.sorcery import METAMAGIC
from isekai_dm.rules.spellcasting import (
    HAND_OF_DREAD,
    WIZARD_SPELLS_PER_LEVEL,
    SpellError,
    casting_ability,
    change_prepared,
    learn_cantrips,
    learn_dark_spells,
    max_spell_level,
    swap_dark_spell,
)
from isekai_dm.rules.words import a_or_an
from isekai_dm.srd import Srd, SrdLookupError, normalize

MAX_LEVEL_NOW = 5
HUNTERS_PREY = ("colossus-slayer", "horde-breaker")
PREPARES_ON_LEVEL_UP = ("paladin", "ranger")


DRACONIC_HP_AT_3 = 3
QUICK_HANDS_LEVEL = 5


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
        raise CreationError(f"'{name}' isn't {a_or_an(class_name)} subclass. Choose: {', '.join(s['name'] for s in options)}.")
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


RING_SKILLS = ("athletics", "acrobatics")


def level_up(srd: Srd, ch: Character, *, subclass: str | None = None, fighting_style: str | None = None,
             expertise=(), skill: str | None = None, hunters_prey: str | None = None,
             prepared: list[str] | None = None, cantrips: list[str] | None = None,
             spellbook_add: list[str] | None = None, bonus_skills=(), savant=(), wild_forms=(),
             land: str | None = None, metamagic=(), replace_metamagic: tuple[str, str] | None = None,
             invocations=(), replace_invocation: tuple[str, str] | None = None, pact_weapon: str | None = None,
             pact_damage: str | None = None, tome_cantrips=(), tome_rituals=(),
             increase: dict[str, int] | None = None, feat: str | None = None, feat_skills=(),
             weapon_mastery: str | None = None, dark_spells=(),
             replace_dark_spell: tuple[str, str] | None = None, hound_name: str | None = None) -> Character:
    """The character at the next level. Raises CreationError and leaves `ch` unchanged on any problem."""
    if ch.level >= MAX_LEVEL_NOW:
        raise CreationError("Levels above 5 arrive with a later update.")
    level = ch.level + 1
    grants = choices_at(ch.class_index, level)
    class_name = srd.cls(ch.class_index)["name"]
    gain = hp_gain(srd, ch)
    new = replace(ch, level=level, max_hp=ch.max_hp + gain, current_hp=ch.current_hp + gain)
    new = level_choice(srd, new, increase, feat, feat_skills)

    if "mastery" in grants:
        if weapon_mastery is None:
            raise CreationError(f"At level {level} a {class_name} picks one more weapon mastery.")
        new = replace(new, weapon_masteries=add_mastery(srd, new, new.weapon_masteries, weapon_mastery))
    elif weapon_mastery is not None:
        raise CreationError(f"A level {level} {class_name} doesn't pick a weapon mastery.")

    if "subclass" in grants:
        if subclass is None:
            raise CreationError(f"At level {level} {a_or_an(class_name)} chooses a subclass.")
        new = replace(new, subclass=_subclass(srd, ch, subclass))
    elif subclass is not None:
        raise CreationError(f"A {class_name} chooses a subclass at level 3, not level {level}.")

    wrestler = new.subclass == "squared-circle" and ch.subclass is None              # Ring Training
    if wrestler:
        pick = normalize(skill or "")
        if pick not in RING_SKILLS:
            raise CreationError("The Squared Circle trains Athletics or Acrobatics: pick one.")
        new = train_or_double(new, pick)
    if "skill" in grants:
        if skill is None:
            raise CreationError(f"At level {level} a {class_name} picks one more skill (Primal Knowledge).")
        new = replace(new, skill_proficiencies=new.skill_proficiencies | {_primal_skill(srd, ch, skill)})
    elif skill is not None and not wrestler:
        raise CreationError(f"A level {level} {class_name} doesn't pick a new skill.")

    if "wild_forms" in grants:
        if not wild_forms:
            raise CreationError(f"At level {level} a {class_name} knows {grants['wild_forms']} Wild Shape forms; pass `wild_forms`.")
        new = replace(new, wild_forms=pick_wild_forms(srd, new, wild_forms))
    elif wild_forms:
        raise CreationError(f"A level {level} {class_name} doesn't learn Wild Shape forms.")

    if new.subclass == "circle-of-the-land" and ch.subclass is None:
        key = normalize(land or "")
        if key not in LANDS:
            raise CreationError(f"The Circle of the Land chooses a land: {', '.join(LANDS)}.")
        new = replace(new, land=key)
    elif land is not None:
        raise CreationError("Only a Druid joining the Circle of the Land chooses a land.")

    if new.subclass == "draconic-sorcery":  # Draconic Resilience: +3 HP at level 3, +1 per later level
        bonus = DRACONIC_HP_AT_3 if ch.subclass is None else 1
        new = replace(new, max_hp=new.max_hp + bonus, current_hp=new.current_hp + bonus)

    if new.subclass == "school-of-silence" and ch.subclass is None:                  # Quiet Steps
        new = replace(new, skill_proficiencies=new.skill_proficiencies | {"stealth"})
    if new.subclass == "piss-and-vinegar" and ch.subclass is None:                   # Bad Attitude
        new = replace(new, skill_proficiencies=new.skill_proficiencies | {"intimidation"})
    new = _black_magic(srd, ch, new, list(dark_spells), replace_dark_spell)
    new = _best_friend(ch, new, hound_name)
    if ch.class_index == "iaijutsu-practitioner" and level == QUICK_HANDS_LEVEL:
        new = train_or_double(new, "sleight-of-hand")

    if "hunters_prey" in grants:
        key = normalize(hunters_prey or "")
        if key not in HUNTERS_PREY:
            raise CreationError("Choose a Hunter's Prey option: colossus-slayer or horde-breaker.")
        new = replace(new, hunters_prey=key)
    elif hunters_prey is not None:
        raise CreationError(f"A level {level} {class_name} doesn't choose a Hunter's Prey option.")

    new = apply_choices(srd, new, level, expertise=expertise, fighting_style=fighting_style, metamagic=metamagic,
                        replace_metamagic=replace_metamagic, invocations=invocations,
                        replace_invocation=replace_invocation, pact_weapon=pact_weapon, pact_damage=pact_damage,
                        tome_cantrips=tome_cantrips, tome_rituals=tome_rituals)
    new = _lore_skills(srd, new, list(bonus_skills))
    new = _spell_growth(srd, ch, new, prepared=prepared, cantrips=cantrips, spellbook_add=spellbook_add,
                        savant=list(savant))
    return new


def _black_magic(srd: Srd, before: Character, new: Character, spells: list[str], swap) -> Character:
    if new.subclass != HAND_OF_DREAD:
        if spells or swap:
            raise CreationError("Only a Pugilist with the Hand of Dread learns Black Magic spells.")
        return new
    if before.subclass is None:
        if swap:
            raise CreationError("You're only now learning Black Magic; swap a spell at a later level.")
        return learn_dark_spells(srd, new, spells)
    if spells:
        raise CreationError("At a later level, Black Magic swaps one spell for another; pass `replace_dark_spell`.")
    return swap_dark_spell(srd, new, *swap) if swap else new


def _best_friend(before: Character, new: Character, name: str | None) -> Character:
    """Dog and Hound: the dog arrives with the subclass, and grows with each level."""
    if new.subclass != DOG_AND_HOUND or before.subclass is not None:
        if name is not None:
            raise CreationError("Only a Pugilist joining Dog and Hound names a hound.")
        dog = new.hound
        return replace(new, hound={**dog, "hp": dog["hp"] + HP_PER_LEVEL}) if dog and not dog["fallen"] else new
    return replace(new, hound=new_hound(new, name or DEFAULT_NAME))


def train_or_double(ch: Character, skill: str) -> Character:
    """Proficiency in a skill, or Expertise for someone already proficient."""
    if skill in ch.skill_proficiencies:
        return replace(ch, expertise=ch.expertise | {skill})
    return replace(ch, skill_proficiencies=ch.skill_proficiencies | {skill})


def _lore_skills(srd: Srd, ch: Character, names: list[str]) -> Character:
    """College of Lore's Bonus Proficiencies: three new skills at Bard level 3."""
    lore = ch.class_index == "bard" and ch.subclass == "college-of-lore" and ch.level == 3
    if not lore:
        if names:
            raise CreationError("Only a level 3 College of Lore Bard picks bonus skills.")
        return ch
    if len(names) != 3:
        raise CreationError(f"The College of Lore gives proficiency in 3 skills; you picked {len(names)}.")
    picked: set[str] = set()
    for name in names:
        try:
            skill = srd.skill(name)
        except SrdLookupError as e:
            raise CreationError(str(e)) from e
        if skill["index"] in ch.skill_proficiencies or skill["index"] in picked:
            raise CreationError(f"{ch.name} is already proficient in {skill['name']}; pick another skill.")
        picked.add(skill["index"])
    return replace(ch, skill_proficiencies=ch.skill_proficiencies | picked)


def savant_spells(subclass: str | None, level: int) -> int:
    """How many free Evocation spells an Evoker adds: two on joining, one with each new level of slots."""
    return {3: 2, 5: 1}.get(level, 0) if subclass == "evoker" else 0


def _wizard_spells(srd: Srd, ch: Character, names: list[str], *, label: str) -> list[str]:
    top = max_spell_level(srd, ch)
    out: list[str] = []
    for name in names:
        try:
            record = srd.spell(name)
        except SrdLookupError as e:
            raise CreationError(str(e)) from e
        if not any(c["index"] == "wizard" for c in record["classes"]):
            raise CreationError(f"{record['name']} isn't a Wizard spell, so it can't go in the {label}.")
        if record["level"] < 1 or record["level"] > top:
            raise CreationError(f"{record['name']} is level {record['level']}; a level {ch.level} Wizard's "
                                f"{label} takes spells of level 1 to {top}.")
        if record["index"] in ch.spellbook or record["index"] in out:
            raise CreationError(f"{record['name']} is already in the spellbook.")
        out.append(record["index"])
    return out


def _spell_growth(srd: Srd, before: Character, ch: Character, *, prepared, cantrips, spellbook_add,
                  savant) -> Character:
    """Spells on level-up: the prepared list (and cantrips) when they grow, a Wizard's two new spellbook
    spells, and an Evoker's two free Evocation spells."""
    class_name = srd.cls(ch.class_index)["name"]
    if casting_ability(srd, ch) is None:
        if prepared is not None or cantrips is not None or spellbook_add or savant:
            raise CreationError(f"A {class_name} doesn't prepare spells.")
        return ch
    old_row = srd.level(before.class_index, before.level).get("spellcasting") or {}
    new_row = srd.level(ch.class_index, ch.level).get("spellcasting") or {}
    if ch.class_index == "wizard":
        if len(spellbook_add or []) != WIZARD_SPELLS_PER_LEVEL:
            raise CreationError(f"A Wizard adds {WIZARD_SPELLS_PER_LEVEL} spells to the spellbook each level; "
                                f"you added {len(spellbook_add or [])}.")
        book = list(ch.spellbook) + _wizard_spells(srd, ch, list(spellbook_add), label="spellbook")
        ch = replace(ch, spellbook=tuple(book))
        free = savant_spells(ch.subclass, ch.level)
        if free:
            top = max_spell_level(srd, ch)
            if len(savant) != free:
                raise CreationError(f"Evocation Savant adds {free} Evocation spell{'s' if free > 1 else ''} to the "
                                    f"spellbook; you named {len(savant)}.")
            for name in savant:
                try:
                    record = srd.spell(name)
                except SrdLookupError as e:
                    raise CreationError(str(e)) from e
                if record["school"]["index"] != "evocation" or record["level"] > top:
                    raise CreationError(f"Evocation Savant takes Evocation spells of level 1 to {top}; "
                                        f"{record['name']} isn't one.")
            ch = replace(ch, spellbook=ch.spellbook + tuple(_wizard_spells(srd, ch, savant, label="spellbook")))
        elif savant:
            raise CreationError("Only an Evoker picks Evocation Savant spells, at levels 3 and 5.")
    elif spellbook_add or savant:
        raise CreationError("Only Wizards keep a spellbook.")
    grows = new_row.get("prepared_spells", 0) > old_row.get("prepared_spells", 0)
    if prepared is None and (grows or ch.class_index in PREPARES_ON_LEVEL_UP):
        raise CreationError(f"At level {ch.level} a {class_name} prepares a new list of spells; "
                            "pass `prepared` with the full list.")
    more = new_row.get("cantrips_known", 0) - old_row.get("cantrips_known", 0)
    if more > 0:
        ch = learn_cantrips(srd, ch, list(cantrips or []), more)
    elif cantrips is not None:
        raise CreationError(f"A level {ch.level} {class_name} doesn't learn a new cantrip.")
    try:
        if prepared is not None:
            ch = change_prepared(srd, ch, prepared, occasion="level_up")
    except SpellError as e:
        raise CreationError(str(e)) from e
    return ch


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
    raised = [f"{a.upper()} {n} → {after.ability_scores[a]}" for a, n in before.ability_scores.items()
              if after.ability_scores[a] != n]
    if raised:
        lines.append(f"Ability scores: {', '.join(raised)}.")
    if after.feats != before.feats:
        lines.append(f"Feat: {', '.join(srd.feat(f)['name'] for f in after.feats if f not in before.feats)}.")
    if after.wild_forms != before.wild_forms:
        lines.append(f"Wild Shape forms: {', '.join(srd.monster(f)['name'] for f in after.wild_forms)}.")
    if after.dark_spells != before.dark_spells:
        lines.append(f"Black Magic: {', '.join(srd.spell(s)['name'] for s in after.dark_spells)}.")
    if after.hound and not before.hound:
        lines.append(f"Hound: {after.hound['name']}, {hound_max_hp(after)} HP.")
    if after.land != before.land and after.land:
        lines.append(f"Land: {after.land.title()}.")
    if after.metamagic != before.metamagic:
        lines.append(f"Metamagic: {', '.join(METAMAGIC[k].name for k in after.metamagic)}.")
    if after.invocations != before.invocations:
        gained = replace(after, invocations=tuple(i for i in after.invocations if i not in before.invocations))
        lines.append(f"Invocations: {', '.join(invocation_names(gained, srd))}.")
    return lines
