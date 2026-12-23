"""Changing a level-up pick: /character pick. A milestone records the character as it was before the level and what was
picked. A change runs the same level again with the player's pick, and only what that changes is carried over, so
damage, spent slots and everything else that has happened since stay as they are."""
from __future__ import annotations

import re
from dataclasses import fields, replace

from isekai_dm.bot.fights import fighting
from isekai_dm.bot.hound import free_name
from isekai_dm.bot.levelups import LORE_SKILLS, new_spell_count, pick_name, suggested_choices
from isekai_dm.bot.parties import party_of
from isekai_dm.bot.profiles import change_profile, load_profile
from isekai_dm.rules.abilities import ABILITY_NAMES, normalize_ability
from isekai_dm.rules.character import Character, _class_skill_choice, merged
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.feats import ABILITY_FEAT_LEVEL, FEATS, has_feat
from isekai_dm.rules.features import FIGHTING_STYLES, LANDS, SCHOLAR_SKILLS, add_mastery, wild_shape_forms
from isekai_dm.rules.invocations import INVOCATIONS, has_invocation, invocation_key
from isekai_dm.rules.levelup import HUNTERS_PREY, RING_SKILLS, level_up
from isekai_dm.rules.sorcery import METAMAGIC
from isekai_dm.rules.spellcasting import HAND_OF_DREAD, _check_spells, always_prepared, dark_spell, learn_cantrips
from isekai_dm.srd import Srd, SrdLookupError

NO_PICKS = "Your next level-up will have picks you can change."
IN_A_FIGHT = "Not during a fight: change your pick once it's over."
# what the player types -> level_up's argument, in the order the list shows them
CHOICES = {"ability": "increase", "feat": "feat", "mastery": "weapon_mastery", "subclass": "subclass",
           "style": "fighting_style", "expertise": "expertise", "skill": "skill", "prey": "hunters_prey",
           "land": "land", "lore": "bonus_skills", "metamagic": "metamagic", "invocations": "invocations",
           "forms": "wild_forms", "cantrip": "cantrips", "savant": "savant", "spells": "spells",
           "dark spells": "dark_spells"}
SINGLE = ("feat", "mastery", "subclass", "style", "skill", "prey", "land")
OPTIONS_SHOWN = 150             # characters of options for each choice in the short list
DARK_HELP = "two cantrips and one level 1 spell"
SWAP_HELP = "one old spell, then a new one of the same level, like `Hex, Bane`"
ABILITY_HELP = "+2 to one ability or +1 to two, none above 20, like `str 2` or `str 1, con 1`"


def _recorded(store, server: str, player: str) -> tuple[Character, dict] | None:
    """(the character, the picks of the level they are at), or None if there are none to change."""
    ch = store.character_of(server, player)
    if ch is None:
        return None
    picks = load_profile(store, server, ch.name).get("picks")
    return (ch, picks) if picks and picks["level"] == ch.level else None


def _style(picks: dict) -> dict:
    """The player's own subclass, if they changed it: some subclasses bring a choice of their own."""
    return {k: v for k, v in picks.get("chosen", {}).items() if k == "subclass"}


def _available(srd: Srd, before: Character, style: dict | None = None) -> list[str]:
    kwargs = suggested_choices(srd, before, style).kwargs
    return [name for name, key in CHOICES.items()
            if key in kwargs or (name == "feat" and before.level + 1 == ABILITY_FEAT_LEVEL)
            or (name == "dark spells" and before.subclass == HAND_OF_DREAD)
            or (name == "spells" and "prepared" in kwargs and new_spell_count(srd, before) > 0)]


def pick_choices(srd: Srd, store, server: str, player: str) -> list[str]:
    """The choices the player can change now."""
    found = _recorded(store, server, player)
    return _available(srd, Character.from_dict(found[1]["before"]), _style(found[1])) if found else []


# --- showing them ---------------------------------------------------------------------------------------------
def _spell_names(srd: Srd, new: Character, *, school: str | None = None) -> list[str]:
    taken = {*new.prepared_spells, *new.spellbook, *always_prepared(srd, new)}
    out = []
    for r in sorted(srd.spells(), key=lambda r: (-r["level"], r["name"])):
        if r["level"] < 1 or r["index"] in taken or (school and r["school"]["index"] != school):
            continue
        try:
            _check_spells(srd, new, [r], cantrip=False, error=CreationError)
        except CreationError:
            continue
        out.append(r["name"])
    return out


def _allowed(names, check) -> list[str]:
    out = []
    for name in names:
        try:
            check(name)
        except CreationError:
            continue
        out.append(name)
    return out


def _options(srd: Srd, before: Character, choice: str) -> list[str]:
    """What the player may name for a choice."""
    cls = before.class_index
    kwargs = suggested_choices(srd, before).kwargs
    new = replace(before, level=before.level + 1)
    if "subclass" in kwargs:
        new = replace(new, subclass=srd.subclass(kwargs["subclass"])["index"])
    skills = sorted(srd.skill(s)["name"] for s in before.skill_proficiencies - before.expertise)
    if choice == "feat":
        return [srd.feat(f)["name"] + (" with three skills, like `Skilled: Arcana, History, Nature`"
                                       if f == "skilled" else "")
                for f in FEATS if f == "skilled" or not has_feat(srd, before, f)]
    if choice == "mastery":
        weapons = sorted(r["name"] for r in srd.equipment_records() if r.get("mastery"))
        return _allowed(weapons, lambda n: add_mastery(srd, before, before.weapon_masteries, n))
    if choice == "subclass":
        return [s["name"] for s in srd.subclasses() if s["class"]["index"] == cls]
    if choice == "style":
        return [s.replace("-", " ").title() for s in FIGHTING_STYLES]
    if choice == "expertise":
        return [s for s in skills if cls != "wizard" or srd.skill(s)["index"] in SCHOLAR_SKILLS]
    if choice == "skill" and cls == "pugilist":
        return [srd.skill(s)["name"] for s in RING_SKILLS]
    if choice == "skill":
        _count, allowed = _class_skill_choice(srd.cls(cls))
        return sorted(srd.skill(s)["name"] for s in allowed if s not in before.skill_proficiencies)
    if choice == "prey":
        return list(HUNTERS_PREY)
    if choice == "land":
        return list(LANDS)
    if choice == "lore":
        return sorted(srd.skill(s)["name"] for s in LORE_SKILLS if s not in before.skill_proficiencies)
    if choice == "metamagic":
        return [m.name for k, m in METAMAGIC.items() if k not in before.metamagic]
    if choice == "invocations":
        out = []
        for key, inv in INVOCATIONS.items():
            if inv.min_level > new.level or key == "pact-of-the-tome" or (
                    has_invocation(before, key) and not inv.repeatable):
                continue
            if key == "thirsting-blade" and not has_invocation(before, "pact-of-the-blade"):
                continue
            out.append(f"{inv.name}: <cantrip>" if inv.needs else inv.name)
        return out
    if choice == "forms":
        return sorted(srd.monster(f)["name"] for f in wild_shape_forms(srd, new.level))
    if choice == "cantrip":
        every = sorted(r["name"] for r in srd.spells() if r["level"] == 0)
        return _allowed(every, lambda n: learn_cantrips(srd, new, [n], 1))
    if choice == "savant":
        return _spell_names(srd, new, school="evocation")
    if choice == "spells":
        return _spell_names(srd, new)
    if choice == "dark spells":
        every = sorted((r for r in srd.spells() if r["level"] <= 1 and r["index"] not in before.dark_spells),
                       key=lambda r: (r["level"], r["name"]))
        return _allowed([r["name"] for r in every], lambda n: dark_spell(srd, n))
    return []


def _said(value) -> str:
    if isinstance(value, dict):
        return ", ".join(f"{ABILITY_NAMES[a]} +{n}" for a, n in value.items())
    return value if isinstance(value, str) else ", ".join(value)


def _current(srd: Srd, before: Character, kwargs: dict, choice: str) -> str:
    if choice == "feat":
        return ", ".join([kwargs["feat"], *kwargs.get("feat_skills", ())]) if kwargs.get("feat") else "none"
    if choice == "ability":
        return _said(kwargs["increase"]) if kwargs.get("increase") else "none, you took a feat"
    if choice == "dark spells" and before.dark_spells:
        return " → ".join(kwargs["replace_dark_spell"]) if kwargs.get("replace_dark_spell") else "no swap"
    if choice == "spells":
        if "spellbook_add" in kwargs:
            return _said(kwargs["spellbook_add"])
        old = set(before.prepared_spells)
        return _said([n for n in kwargs["prepared"] if srd.spell(n)["index"] not in old])
    return _said(kwargs[CHOICES[choice]]) if CHOICES[choice] in kwargs else "none"


def _shorten(names: list[str], room: int) -> str:
    shown: list[str] = []
    for n in names:
        if shown and len(", ".join([*shown, n])) > room:
            return f"{', '.join(shown)} and {len(names) - len(shown)} more"
        shown.append(n)
    return ", ".join(shown)


def _help(before: Character, choice: str, options: str) -> str:
    if choice == "ability":
        return ABILITY_HELP
    if choice == "dark spells":
        return f"{SWAP_HELP if before.dark_spells else DARK_HELP}. {options}"
    return options


def picks_text(srd: Srd, store, server: str, player: str) -> str:
    """This level's choices: each one's pick now, and what else there is."""
    found = _recorded(store, server, player)
    if found is None:
        return NO_PICKS
    ch, picks = found
    before = Character.from_dict(picks["before"])
    lines = [f"🎯 {ch.name}'s picks for level {ch.level}"]
    for choice in _available(srd, before, _style(picks)):
        options = _help(before, choice, _shorten(_options(srd, before, choice), OPTIONS_SHOWN))
        lines.append(f"**{choice}:** {_current(srd, before, picks['kwargs'], choice)}\n   Options: {options}")
    how = ("Change one: /character pick, with the choice and its new value. Leave the value out to see every option. "
           "You can change picks until your next level, outside fights.")
    return "\n".join([*lines, "", how])


def options_text(srd: Srd, store, server: str, player: str, choice: str) -> str:
    """Every option for one choice."""
    found = _recorded(store, server, player)
    if found is None:
        return NO_PICKS
    before = Character.from_dict(found[1]["before"])
    choice = _named(srd, before, choice, _style(found[1]))
    options = _help(before, choice, ", ".join(_options(srd, before, choice)))
    return f"🎯 {choice}: {_current(srd, before, found[1]['kwargs'], choice)}\nOptions: {options}"


# --- changing one ---------------------------------------------------------------------------------------------
def _named(srd: Srd, before: Character, choice: str, style: dict) -> str:
    available = _available(srd, before, style)
    want = choice.strip().lower()
    if want not in available:
        raise CreationError(f"This level's choices are: {', '.join(available)}.")
    return want


def _increase(text: str) -> dict[str, int]:
    found = [re.fullmatch(r"\s*([A-Za-z]+)\s*\+?\s*(\d)\s*", part) for part in text.split(",")]
    if not all(found):
        raise CreationError("Write ability scores like `str 2` or `str 1, con 1`.")
    return {normalize_ability(m.group(1)): int(m.group(2)) for m in found}


def _check_new_spells(srd: Srd, before: Character, names: list[str]) -> None:
    count = new_spell_count(srd, before)
    if len(names) > count:
        raise CreationError(f"This level brings {count} new spell{'s' if count != 1 else ''}; you named {len(names)}.")
    ready = {*before.prepared_spells, *always_prepared(srd, replace(before, level=before.level + 1))}
    seen = set()
    for name in names:
        record = srd.spell(name)
        if record["index"] in (seen if before.class_index == "wizard" else ready | seen):
            raise CreationError(f"{record['name']} is already one of your spells.")
        seen.add(record["index"])


def _parse(srd: Srd, before: Character, choice: str, value: str) -> dict:
    """The player's words as level_up's arguments. The rules engine checks what they mean."""
    if choice == "ability":
        return {"increase": _increase(value)}
    if choice == "feat":
        name, _, skills = value.partition(":")
        return {"feat": name.strip(), "feat_skills": [s.strip() for s in skills.split(",") if s.strip()]}
    if choice in SINGLE:
        return {CHOICES[choice]: value.strip()}
    names = [n.strip() for n in value.split(",") if n.strip()]
    if not names:
        raise CreationError(f"Name what you want for {choice}, separated by commas.")
    if choice == "dark spells" and before.dark_spells:
        if len(names) != 2:
            raise CreationError(f"Write {SWAP_HELP}.")
        return {"replace_dark_spell": names}
    if choice == "dark spells":
        return {"dark_spells": names}
    if choice == "spells":
        _check_new_spells(srd, before, names)
    else:
        want = len(suggested_choices(srd, before).kwargs[CHOICES[choice]])
        if len(names) != want:
            raise CreationError(f"This level gives {want} for {choice}; you named {len(names)}.")
    if choice == "invocations" and "pact-of-the-tome" in [invocation_key(n.partition(":")[0]) for n in names]:
        raise CreationError("Pact of the Tome comes with a later update.")
    return {CHOICES[choice]: names}


def _merge(now: Character, old: Character, new: Character) -> dict:
    """The fields of `now` that change when the level-up that gave `old` gives `new` instead."""
    out: dict = {}
    for f in fields(Character):
        a, b, c = (getattr(x, f.name) for x in (old, new, now))
        if a == b or f.name in ("max_hp", "current_hp"):
            continue
        if f.name == "dark_spells":               # nothing but a level-up changes them
            out[f.name] = b
        elif f.name == "ability_scores":
            out[f.name] = {k: c[k] + b[k] - a[k] for k in c}
        elif isinstance(a, frozenset):
            out[f.name] = (c - (a - b)) | (b - a)
        elif isinstance(a, tuple):
            kept = tuple(x for x in c if x in b or x not in a)
            out[f.name] = kept + tuple(x for x in b if x not in kept and x not in a)
        else:
            out[f.name] = b
    if now.familiar_source == "pact-of-the-chain" and not has_invocation(new, "pact-of-the-chain"):
        out.update(familiar=None, familiar_source=None)
    return out


def _hit_points(now: Character, change: int, owed: int) -> tuple[int, int, int]:
    """(maximum, current, owed): the damage taken stays. A drop that would go below 1 is owed, and paid back first if
    the maximum rises again, so changing a pick back and forth never heals."""
    most = now.max_hp + change
    if now.current_hp < 1:
        return most, now.current_hp, 0
    if now.current_hp > 1:                       # healed or hurt since: nothing is owed any more
        owed = 0
    exact = now.current_hp - owed + change
    current = min(most, max(1, exact))
    return most, current, max(0, current - exact)


def change_pick(srd: Srd, store, server: str, player: str, choice: str, value: str) -> tuple[Character, list[str]]:
    """Change one pick of the level just reached. Raises CreationError and changes nothing if it isn't allowed."""
    party = party_of(store, server, player)
    if (party is not None and store.load_fight(server, party["name"]) is not None) or fighting(store, server, player):
        raise CreationError(IN_A_FIGHT)
    found = _recorded(store, server, player)
    if found is None:
        raise CreationError(NO_PICKS)
    now, picks = found
    before = Character.from_dict(picks["before"])
    choice = _named(srd, before, choice, _style(picks))
    try:
        mine = _parse(srd, before, choice, value)
        chosen = {**picks.get("chosen", {}), **mine}
        for gone in {"ability": ("feat", "feat_skills"), "feat": ("increase",)}.get(choice, ()):
            chosen.pop(gone, None)
        kwargs = suggested_choices(srd, before, chosen).kwargs
        new = level_up(srd, before, **kwargs)
    except SrdLookupError as e:
        raise CreationError(str(e)) from e
    old = level_up(srd, before, **picks["kwargs"])
    most, current, owed = _hit_points(now, new.max_hp - old.max_hp, picks.get("owed", 0))
    after = replace(now, **_merge(now, old, new), max_hp=most, current_hp=current)
    if after.hound and not now.hound:                 # a new dog, under a name no one else has
        after = replace(after, hound={**after.hound, "name": free_name(srd, store, server, player)})
    store.update_character(server, player, lambda current: merged(now, after, current))
    record = {**picks, "kwargs": kwargs, "chosen": chosen, "owed": owed}
    change_profile(store, server, now.name, lambda p: p.update(picks=record))
    return after, _changes(srd, before, picks["kwargs"], kwargs, now, after)


def _changes(srd: Srd, before: Character, old: dict, new: dict, was: Character, now: Character) -> list[str]:
    lines = []
    for choice in _available(srd, before, {"subclass": new["subclass"]} if "subclass" in new else None):
        a, b = (_current(srd, before, kw, choice) for kw in (old, new))
        if a != b:
            lines.append(f"{pick_name(CHOICES[choice], before.class_index)}: {a} → {b}")
    if now.hound and not was.hound:
        lines.append(f"A dog called {now.hound['name']} follows you now: see /hound")
    if now.max_hp != was.max_hp:
        lines.append(f"Hit points: {was.current_hp}/{was.max_hp} → {now.current_hp}/{now.max_hp}")
    return lines or ["That was already your pick."]

