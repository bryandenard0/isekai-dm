"""Level-ups in the tutorial: the suggested pick for every choice a class makes at levels 2 and 3, each with a
reason a beginner can follow, and the party's milestone. The rules engine checks every pick."""
from __future__ import annotations

import logging
from dataclasses import dataclass, replace

from isekai_dm.bot.kits import EXPERTISE_PREFERENCE
from isekai_dm.rules.character import Character, _class_skill_choice
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.features import LANDS, SCHOLAR_SKILLS, choices_at, wild_shape_forms
from isekai_dm.rules.invocations import INVOCATIONS
from isekai_dm.rules.levelup import PREPARES_ON_LEVEL_UP, level_up
from isekai_dm.rules.sorcery import METAMAGIC
from isekai_dm.rules.spellcasting import _check_spells, casting_ability, max_spell_level
from isekai_dm.srd import Srd, SrdLookupError

MAX_LEVEL_NOW = 3                      # the tutorial's last level
FIGHTING_STYLE = {"paladin": ("Defense", "Defense: +1 AC while you wear armor, and you always do."),
                  "ranger": ("Archery", "Archery: +2 to hit with ranged weapons, which a Ranger lives by.")}
METAMAGIC_PICKS = ("quickened", "careful")
METAMAGIC_WHY = {"quickened": "cast a spell as a Bonus Action, so you can cast two in one turn",
                 "careful": "protect your friends from your own area spells"}
INVOCATION_PICKS = ("agonizing-blast", "eldritch-mind", "armor-of-shadows", "devils-sight", "fiendish-vigor")
INVOCATION_WHY = {"agonizing-blast": "adds your Charisma to your cantrip's damage",
                  "eldritch-mind": "advantage on the saves that keep your Concentration",
                  "armor-of-shadows": "Mage Armor on yourself, whenever you like",
                  "devils-sight": "see normally in darkness, even magical darkness",
                  "fiendish-vigor": "False Life on yourself, whenever you like"}
WILD_FORMS = ("wolf", "riding-horse", "cat", "giant-badger", "mastiff", "boar", "frog", "rat")
LORE_SKILLS = ("arcana", "history", "investigation", "insight", "perception", "nature", "religion", "medicine",
               "stealth", "acrobatics", "athletics", "survival", "deception", "intimidation", "persuasion",
               "performance", "sleight-of-hand", "animal-handling")
BARD_EXPERTISE = ("persuasion", "performance", "deception", "insight", *EXPERTISE_PREFERENCE)
RANGER_EXPERTISE = ("perception", "stealth", "survival", "nature", *EXPERTISE_PREFERENCE)
SPELLS = {  # preferred new spells, in order; any other legal spell follows, highest level first
    "bard": ("Hold Person", "Heroism", "Thunderwave", "Shatter", "Invisibility"),
    "cleric": ("Spiritual Weapon", "Shield of Faith", "Sanctuary", "Prayer of Healing", "Aid"),
    "druid": ("Moonbeam", "Thunderwave", "Barkskin", "Goodberry", "Flaming Sphere"),
    "paladin": ("Shield of Faith", "Divine Smite", "Protection from Evil and Good", "Heroism"),
    "ranger": ("Hunter's Mark", "Goodberry", "Fog Cloud", "Longstrider"),
    "sorcerer": ("Scorching Ray", "Chromatic Orb", "Thunderwave", "Misty Step", "Sleep"),
    "warlock": ("Armor of Agathys", "Misty Step", "Hold Person", "Hellish Rebuke"),
    "wizard": ("Misty Step", "Scorching Ray", "Thunderwave", "Chromatic Orb", "Hold Person", "Shatter"),
}
WIZARD_BOOK = ("Misty Step", "Hold Person", "Invisibility", "Feather Fall", "Find Familiar", "Comprehend Languages")
SAVANT = ("Shatter", "Scorching Ray", "Thunderwave", "Chromatic Orb", "Magic Missile", "Burning Hands")


@dataclass(frozen=True)
class Picks:
    """The keyword arguments for `level_up`, and why each pick was made."""
    kwargs: dict
    reasons: tuple[str, ...]


def _skill_name(srd: Srd, index: str) -> str:
    return srd.skill(index)["name"]


def _spell(srd: Srd, name: str) -> dict | None:
    try:
        return srd.spell(name)
    except SrdLookupError:
        return None


def _legal(srd: Srd, ch: Character, record: dict) -> bool:
    try:
        _check_spells(srd, ch, [record], cantrip=False, error=CreationError)
    except CreationError:
        return False
    return record["level"] >= 1


def _candidates(srd: Srd, ch: Character, preferred) -> list[dict]:
    """Spells `ch` may prepare: the preferred ones first, then the rest, highest level first, then by name."""
    first = [r for r in (_spell(srd, n) for n in preferred) if r is not None and _legal(srd, ch, r)]
    rest = sorted((r for r in srd.spells() if r not in first and _legal(srd, ch, r)),
                  key=lambda r: (-r["level"], r["name"]))
    return first + rest


def _prepared(srd: Srd, ch: Character, new: Character, pool: list[dict]) -> tuple[list[str], list[str]]:
    """The full prepared list at the new level: the old spells, then new ones from `pool`."""
    want = (srd.level(new.class_index, new.level).get("spellcasting") or {}).get("prepared_spells", 0)
    names = [srd.spell(s)["name"] for s in ch.prepared_spells]
    added = []
    for record in pool:
        if len(names) >= want:
            break
        if record["name"] not in names:
            names.append(record["name"])
            added.append(record["name"])
    return names, added


def suggested_choices(srd: Srd, ch: Character) -> Picks:
    """The suggested pick for every choice `ch` makes on reaching the next level."""
    if ch.level >= MAX_LEVEL_NOW:
        raise CreationError("Levels above 3 arrive with a later update.")
    level, cls = ch.level + 1, ch.class_index
    grants = choices_at(cls, level)
    kw: dict = {}
    why: list[str] = []
    new = replace(ch, level=level)
    if "subclass" in grants:
        sub = next(s for s in srd.subclasses() if s["class"]["index"] == cls)
        kw["subclass"] = sub["name"]
        new = replace(new, subclass=sub["index"])
    if "fighting_style" in grants:
        name, reason = FIGHTING_STYLE[cls]
        kw["fighting_style"] = name
        why.append(f"Fighting Style, {reason}")
    if "expertise" in grants:
        if cls == "wizard":
            order = [s for s in ("arcana", "history", "investigation", *SCHOLAR_SKILLS)
                     if s in SCHOLAR_SKILLS and s in ch.skill_proficiencies]
        else:
            order = [s for s in (BARD_EXPERTISE if cls == "bard" else RANGER_EXPERTISE)
                     if s in ch.skill_proficiencies]
        picked = list(dict.fromkeys(s for s in order if s not in ch.expertise))[:grants["expertise"]]
        kw["expertise"] = picked
        names = " and ".join(_skill_name(srd, s) for s in picked)
        what = "skills you already use" if len(picked) > 1 else "a skill you already use"
        why.append(f"Expertise in {names}: {what}, and Expertise doubles your proficiency bonus for "
                   f"{'them' if len(picked) > 1 else 'it'}.")
    if "metamagic" in grants:
        kw["metamagic"] = [METAMAGIC[k].name for k in METAMAGIC_PICKS]
        for k in METAMAGIC_PICKS:
            why.append(f"Metamagic, {METAMAGIC[k].name}: {METAMAGIC_WHY[k]}.")
    if "invocations" in grants:
        cantrips = set(ch.cantrips)
        options = [k for k in INVOCATION_PICKS if k not in ch.invocations and INVOCATIONS[k].min_level <= level
                   and (INVOCATIONS[k].needs is None or "eldritch-blast" in cantrips)]
        picked = options[:grants["invocations"]]
        kw["invocations"] = [f"{INVOCATIONS[k].name}: Eldritch Blast" if INVOCATIONS[k].needs else INVOCATIONS[k].name
                             for k in picked]
        for k in picked:
            why.append(f"Eldritch Invocation, {INVOCATIONS[k].name}: {INVOCATION_WHY[k]}.")
    if "wild_forms" in grants:
        eligible = wild_shape_forms(srd, level)
        forms = [f for f in WILD_FORMS if f in eligible] + sorted(eligible - set(WILD_FORMS))
        kw["wild_forms"] = [srd.monster(f)["name"] for f in forms[:4]]
        why.append(f"Wild Shape forms, {', '.join(kw['wild_forms'])}: a fighter, a runner, a scout and a tough one.")
    if "skill" in grants:
        _count, options = _class_skill_choice(srd.cls(cls))
        skill = next(s for s in options if s not in ch.skill_proficiencies)
        kw["skill"] = _skill_name(srd, skill)
        why.append(f"Primal Knowledge, {kw['skill']}: a Barbarian skill you didn't have yet.")
    if "hunters_prey" in grants:
        kw["hunters_prey"] = "colossus-slayer"
        why.append("Hunter's Prey, Colossus Slayer: an extra 1d8 damage once a turn against a wounded target.")
    if new.subclass == "circle-of-the-land":
        kw["land"] = "temperate" if "temperate" in LANDS else LANDS[0]
        why.append("Circle of the Land, Temperate: its spells (Misty Step, Sleep) suit a beginner's adventures.")
    if new.subclass == "college-of-lore":
        lore = [s for s in LORE_SKILLS if s not in ch.skill_proficiencies][:3]
        kw["bonus_skills"] = [_skill_name(srd, s) for s in lore]
        why.append(f"College of Lore skills, {', '.join(kw['bonus_skills'])}: knowledge a Bard can call on.")
    if casting_ability(srd, ch):
        _spell_picks(srd, ch, new, kw, why)
    return Picks(kw, tuple(why))


def _spell_picks(srd: Srd, ch: Character, new: Character, kw: dict, why: list[str]) -> None:
    cls = ch.class_index
    if cls == "wizard":
        top = max_spell_level(srd, new)
        book = set(ch.spellbook)
        adds = [r for r in _candidates(srd, new, WIZARD_BOOK) if r["index"] not in book][:2]
        kw["spellbook_add"] = [r["name"] for r in adds]
        why.append(f"Spellbook, {' and '.join(kw['spellbook_add'])}: a Wizard copies two new spells each level; "
                   f"you can now cast spells up to level {top}.")
        book |= {r["index"] for r in adds}
        if new.subclass == "evoker" and new.level == 3:
            others = sorted(srd.spells(), key=lambda r: (-r["level"], r["name"]))
            savant = [r for r in [*(_spell(srd, n) for n in SAVANT), *others] if r is not None
                      and r["index"] not in book and r["school"]["index"] == "evocation" and 1 <= r["level"] <= 2
                      and any(c["index"] == "wizard" for c in r["classes"])]
            savant = list({r["index"]: r for r in savant}.values())[:2]
            kw["savant"] = [r["name"] for r in savant]
            why.append(f"Evocation Savant, {' and '.join(kw['savant'])}: two free Evocation spells for your book.")
            book |= {r["index"] for r in savant}
        pool = [r for r in _candidates(srd, new, SPELLS["wizard"]) if r["index"] in book]
    else:
        pool = _candidates(srd, new, SPELLS.get(cls, ()))
    old = (srd.level(cls, ch.level).get("spellcasting") or {}).get("prepared_spells", 0)
    want = (srd.level(cls, new.level).get("spellcasting") or {}).get("prepared_spells", 0)
    if want > old or cls in PREPARES_ON_LEVEL_UP or cls == "wizard":
        names, added = _prepared(srd, ch, new, pool)
        kw["prepared"] = names
        if added:
            why.append(f"New prepared spell{'s' if len(added) > 1 else ''}: {', '.join(added)}. You keep the "
                       "ones you had.")


def apply_level_up(srd: Srd, ch: Character) -> tuple[Character, Picks]:
    """`ch` at the next level with the suggested picks. Raises CreationError if the engine refuses."""
    picks = suggested_choices(srd, ch)
    return level_up(srd, ch, **picks.kwargs), picks


# --- the party's milestone ------------------------------------------------------------------------------------
log = logging.getLogger(__name__)
MILESTONE_DONE = "The party already went up a level this session."
MILESTONE_CAP = "The party is at level 3, the tutorial's last level."
MILESTONE_FIGHT = "Not during a fight: mark the milestone once it's over."


@dataclass(frozen=True)
class LevelUp:
    player: str
    name: str
    level: int
    update: str          # the private Status Update


def milestone_refusal(store, server: str, party_name: str) -> str | None:
    """Why the party can't reach a milestone now, or None."""
    session = store.load_session(server, party_name)
    if session is None:
        return "Milestones happen during a session."
    if session.get("milestone"):
        return MILESTONE_DONE
    if store.load_fight(server, party_name) is not None:
        return MILESTONE_FIGHT
    party = store.load_party(server, party_name)
    levels = [ch.level for ch in (store.character_of(server, p) for p in party["members"]) if ch]
    if not levels or min(levels) >= MAX_LEVEL_NOW:
        return MILESTONE_CAP
    return None


def milestone(srd: Srd, store, server: str, party_name: str) -> list[LevelUp]:
    """Every member below level 3 goes up a level with the suggested picks, present or not. Marks the session.
    Raises CreationError with the refusal if the party can't reach a milestone now."""
    refusal = milestone_refusal(store, server, party_name)
    if refusal:
        raise CreationError(refusal)
    from isekai_dm.present.status_update import status_update
    out = []
    for player in store.load_party(server, party_name)["members"]:
        ch = store.character_of(server, player)
        if ch is None or ch.level >= MAX_LEVEL_NOW:
            continue
        try:
            new, picks = apply_level_up(srd, ch)
        except CreationError as e:
            log.warning("No level-up for %s on %s: %s", ch.name, server, e)
            continue
        store.save_character(server, player, new)
        out.append(LevelUp(player, ch.name, new.level, status_update(srd, ch, new, picks.reasons)))
    session = store.load_session(server, party_name)
    session["milestone"] = True
    store.save_session(server, party_name, session)
    return out
