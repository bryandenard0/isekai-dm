"""Level-ups in the tutorial: the suggested pick for every choice a class makes at levels 2 to 5, each with a
reason a beginner can follow, and the party's milestone. The rules engine checks every pick."""
from __future__ import annotations

import logging
from dataclasses import dataclass, replace

from isekai_dm.bot.kits import EXPERTISE_PREFERENCE
from isekai_dm.bot.profiles import change_profile, load_profile
from isekai_dm.gifts.library import gift
from isekai_dm.gifts.model import AnyGift, power_text
from isekai_dm.rules.abilities import ABILITY_NAMES
from isekai_dm.rules.character import Character, _class_skill_choice, merged
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.feats import ABILITY_FEAT_LEVEL, SCORE_CAP
from isekai_dm.rules.features import LANDS, SCHOLAR_SKILLS, add_mastery, choices_at, wild_shape_forms
from isekai_dm.rules.invocations import INVOCATIONS, has_invocation, invocation_key
from isekai_dm.rules.levelup import PREPARES_ON_LEVEL_UP, level_up, savant_spells
from isekai_dm.rules.sorcery import METAMAGIC
from isekai_dm.rules.spellcasting import (
    HAND_OF_DREAD,
    WIZARD_SPELLS_PER_LEVEL,
    _check_spells,
    always_prepared,
    casting_ability,
    learn_cantrips,
    max_spell_level,
)
from isekai_dm.rules.words import a_or_an
from isekai_dm.srd import Srd, SrdLookupError

MAX_LEVEL_NOW = 5
TUTORIAL_CAP = 3                       # the tutorial's last level; graduates go on
GROWS_AT = (3, 5)                      # the levels at which a Gift awakens
MAIN_ABILITY = {"barbarian": "str", "bard": "cha", "cleric": "wis", "druid": "wis", "iaijutsu-practitioner": "dex",
                "monk": "dex", "paladin": "str", "pugilist": "str",
                "ranger": "dex", "rogue": "dex", "sorcerer": "cha", "warlock": "cha", "wizard": "int"}
MASTERY_PICKS = {"barbarian": ("Greataxe", "Warhammer", "Battleaxe", "Javelin"),
                 "fighter": ("Warhammer", "Halberd", "Battleaxe", "Javelin")}
CANTRIPS = {"bard": ("Starry Wisp", "Minor Illusion", "Mage Hand"), "cleric": ("Light", "Thaumaturgy", "Resistance"),
            "druid": ("Starry Wisp", "Poison Spray", "Druidcraft"), "sorcerer": ("Ray of Frost", "Shocking Grasp"),
            "warlock": ("Poison Spray", "Mage Hand", "Minor Illusion"), "wizard": ("Ray of Frost", "Shocking Grasp")}
CANTRIP_WHY = {"Starry Wisp": "a ranged attack you never run out of", "Light": "a torch that needs no hand",
               "Ray of Frost": "damage that also slows its target",
               "Poison Spray": "a second damage type, for foes your first one doesn't hurt",
               "Shocking Grasp": "a touch that lets you step away safely"}
PICK_NAMES = {"increase": "Ability scores", "feat": "A feat", "weapon_mastery": "Weapon mastery",
              "subclass": "Subclass", "fighting_style": "Fighting Style", "expertise": "Expertise",
              "metamagic": "Metamagic", "cantrips": "New cantrip", "invocations": "Eldritch Invocations",
              "wild_forms": "Wild Shape forms", "skill": "Primal Knowledge", "hunters_prey": "Hunter's Prey",
              "land": "Circle of the Land", "bonus_skills": "College of Lore skills", "savant": "Evocation Savant",
              "spells": "New spells", "dark_spells": "Black Magic"}
# the level 3 spells the fights play out; the suggestions leave the others alone
PLAYED_LEVEL_3 = ("Fireball", "Lightning Bolt", "Mass Healing Word", "Spirit Guardians", "Call Lightning",
                  "Vampiric Touch", "Fear", "Hypnotic Pattern", "Slow")
SUBCLASS_WHY = {"sweet-science": "a boxer, the simplest style to play: more critical hits, and a punch back when they hit "
                                 "you",
                "school-of-resilience": "the simplest school to play: +1 AC while your blade is sheathed, and a safety net "
                                        "when a draw misses"}
DARK_SPELLS = ("Eldritch Blast", "Chill Touch", "Hex")          # the Hand of Dread's suggested Black Magic
DARK_WHY = "a long-range blast, a touch that stops healing, and a curse that adds damage to every hit, your fists' too"
FIGHTING_STYLE = {"paladin": ("Defense", "Defense: +1 AC while you wear armor, and you always do."),
                  "ranger": ("Archery", "Archery: +2 to hit with ranged weapons, which a Ranger lives by.")}
METAMAGIC_PICKS = ("quickened", "careful")
METAMAGIC_WHY = {"quickened": "cast a spell as a Bonus Action, so you can cast two in one turn",
                 "careful": "protect your friends from your own area spells"}
INVOCATION_PICKS = ("thirsting-blade", "agonizing-blast", "eldritch-mind", "armor-of-shadows", "devils-sight",
                    "fiendish-vigor", "otherworldly-leap", "misty-visions")
INVOCATION_WHY = {"thirsting-blade": "two attacks with your pact weapon instead of one",
                  "otherworldly-leap": "Jump on yourself, whenever you like",
                  "misty-visions": "Silent Image, whenever you like",
                  "agonizing-blast": "adds your Charisma to your cantrip's damage",
                  "eldritch-mind": "advantage on the saves that keep your Concentration",
                  "armor-of-shadows": "Mage Armor on yourself, whenever you like",
                  "devils-sight": "see normally in darkness, even magical darkness",
                  "fiendish-vigor": "False Life on yourself, whenever you like"}
WILD_FORMS = ("black-bear", "warhorse", "wolf", "riding-horse", "cat", "giant-badger", "mastiff", "boar", "frog", "rat")
LORE_SKILLS = ("arcana", "history", "investigation", "insight", "perception", "nature", "religion", "medicine",
               "stealth", "acrobatics", "athletics", "survival", "deception", "intimidation", "persuasion",
               "performance", "sleight-of-hand", "animal-handling")
BARD_EXPERTISE = ("persuasion", "performance", "deception", "insight", *EXPERTISE_PREFERENCE)
RANGER_EXPERTISE = ("perception", "stealth", "survival", "nature", *EXPERTISE_PREFERENCE)
SPELLS = {  # preferred new spells, in order; any other legal spell follows, highest level first
    "bard": ("Mass Healing Word", "Hypnotic Pattern", "Hold Person", "Heroism", "Thunderwave", "Shatter", "Invisibility"),
    "cleric": ("Spirit Guardians", "Mass Healing Word", "Spiritual Weapon", "Shield of Faith", "Sanctuary", "Prayer of Healing", "Aid"),
    "druid": ("Call Lightning", "Moonbeam", "Thunderwave", "Barkskin", "Goodberry", "Flaming Sphere"),
    "paladin": ("Shield of Faith", "Divine Smite", "Protection from Evil and Good", "Heroism",
                "Lesser Restoration", "Magic Weapon"),
    "ranger": ("Hunter's Mark", "Goodberry", "Fog Cloud", "Longstrider"),
    "sorcerer": ("Fireball", "Lightning Bolt", "Scorching Ray", "Chromatic Orb", "Thunderwave", "Misty Step", "Sleep"),
    "warlock": ("Vampiric Touch", "Armor of Agathys", "Misty Step", "Hold Person", "Hellish Rebuke"),
    "wizard": ("Fireball", "Lightning Bolt", "Misty Step", "Scorching Ray", "Thunderwave", "Chromatic Orb", "Hold Person", "Shatter"),
}
WIZARD_BOOK = ("Fireball", "Slow", "Misty Step", "Hold Person", "Invisibility", "Feather Fall", "Find Familiar", "Comprehend Languages")
SAVANT = ("Lightning Bolt", "Shatter", "Scorching Ray", "Thunderwave", "Chromatic Orb", "Magic Missile", "Burning Hands")


def pick_name(key: str, cls: str) -> str:
    """What a choice is called: a "skill" is Primal Knowledge for a Barbarian, Ring Training for a Pugilist."""
    return "Ring Training" if key == "skill" and cls == "pugilist" else PICK_NAMES[key]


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
    rest = sorted((r for r in srd.spells() if r not in first and _legal(srd, ch, r)
                   and (r["level"] < 3 or r["name"] in PLAYED_LEVEL_3)),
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


def _increase(cls: str, scores: dict[str, int]) -> dict[str, int]:
    """+1 to the main ability and Constitution if both are odd, otherwise +2 to the main ability; what doesn't fit
    under 20 goes to Constitution, then to the best score left."""
    main = max(("str", "dex"), key=lambda a: scores[a]) if cls == "fighter" else MAIN_ABILITY[cls]
    if scores[main] % 2 and scores["con"] % 2 and max(scores[main], scores["con"]) < SCORE_CAP:
        return {main: 1, "con": 1}
    others = sorted((a for a in scores if a not in (main, "con")), key=lambda a: -scores[a])
    out: dict[str, int] = {}
    left = 2
    for ability in (main, "con", *others):
        points = min(left, SCORE_CAP - scores[ability])
        if points:
            out[ability] = points
            left -= points
    return out


def _mastery(srd: Srd, ch: Character) -> str:
    """One more weapon to master: one they carry, or the first of the class's list."""
    known = {srd.equipment(w)["index"] for w in ch.weapon_masteries}
    for name in (*ch.weapons, *MASTERY_PICKS[ch.class_index]):
        try:
            add_mastery(srd, ch, tuple(known), name)
        except CreationError:
            continue
        return name
    raise CreationError(f"{ch.name} has no weapon left to master.")


def _text(value) -> str:
    """A pick as the player reads it."""
    if isinstance(value, dict):
        return ", ".join(f"{ABILITY_NAMES[a]} +{n}" for a, n in value.items())
    return value if isinstance(value, str) else ", ".join(value)


def suggested_choices(srd: Srd, ch: Character, fixed: dict | None = None) -> Picks:
    """The suggested pick for every choice `ch` makes on reaching the next level. `fixed`: the player's own picks,
    kept as they are (level_up's arguments, plus "spells": the new spells of this level)."""
    if ch.level >= MAX_LEVEL_NOW:
        raise CreationError(f"Levels above {MAX_LEVEL_NOW} arrive with a later update.")
    level, cls = ch.level + 1, ch.class_index
    grants = choices_at(cls, level)
    fixed = dict(fixed or {})
    kw: dict = {}
    why: list[str] = []
    new = replace(ch, level=level)

    def pick(key: str, value, *reasons: str) -> None:
        if key in fixed:
            kw[key] = fixed[key]
            why.append(f"{pick_name(key, cls)}, your pick: {_text(fixed[key])}.")
        else:
            kw[key] = value
            why.extend(reasons)

    if level == ABILITY_FEAT_LEVEL:
        if "feat" in fixed:
            kw["feat"] = fixed["feat"]
            if fixed.get("feat_skills"):
                kw["feat_skills"] = fixed["feat_skills"]
            why.append(f"A feat, your pick: {', '.join([fixed['feat'], *fixed.get('feat_skills', ())])}.")
        else:
            up = _increase(cls, ch.ability_scores)
            why_up = ("both were odd, so each bonus goes up" if len(up) == 2 and set(up.values()) == {1}
                      and all(ch.ability_scores[a] % 2 for a in up)
                      else f"what {a_or_an(srd.cls(cls)['name'])} leans on most" if "con" not in up
                      else "your main ability is as high as it goes, and Constitution is hit points")
            pick("increase", up, f"Ability scores, {_text(up)}: {why_up}.")
    if "mastery" in grants:
        name = _mastery(srd, ch) if "weapon_mastery" not in fixed else ""
        pick("weapon_mastery", name, f"Weapon mastery, {name}: one more weapon whose special effect you can use.")
    if "subclass" in grants:
        sub = next(s for s in srd.subclasses() if s["class"]["index"] == cls)
        reasons = [f"Subclass, {sub['name']}: {SUBCLASS_WHY[sub['index']]}."] if sub["index"] in SUBCLASS_WHY else []
        pick("subclass", sub["name"], *reasons)
        try:
            new = replace(new, subclass=srd.subclass(kw["subclass"])["index"])
        except SrdLookupError:
            pass                                     # level_up refuses it, with the class's own list
    if "fighting_style" in grants:
        name, reason = FIGHTING_STYLE[cls]
        pick("fighting_style", name, f"Fighting Style, {reason}")
    if "expertise" in grants:
        if cls == "wizard":
            order = [s for s in ("arcana", "history", "investigation", *SCHOLAR_SKILLS)
                     if s in SCHOLAR_SKILLS and s in ch.skill_proficiencies]
        else:
            order = [s for s in (BARD_EXPERTISE if cls == "bard" else RANGER_EXPERTISE)
                     if s in ch.skill_proficiencies]
        picked = list(dict.fromkeys(s for s in order if s not in ch.expertise))[:grants["expertise"]]
        names = " and ".join(_skill_name(srd, s) for s in picked)
        what = "skills you already use" if len(picked) > 1 else "a skill you already use"
        pick("expertise", picked, f"Expertise in {names}: {what}, and Expertise doubles your proficiency bonus for "
                                  f"{'them' if len(picked) > 1 else 'it'}.")
    if "metamagic" in grants:
        pick("metamagic", [METAMAGIC[k].name for k in METAMAGIC_PICKS],
             *(f"Metamagic, {METAMAGIC[k].name}: {METAMAGIC_WHY[k]}." for k in METAMAGIC_PICKS))
    if casting_ability(srd, ch):
        _cantrip_pick(srd, ch, new, pick)
    if "invocations" in grants:
        options = [k for k in INVOCATION_PICKS if not has_invocation(ch, k) and INVOCATIONS[k].min_level <= level
                   and (INVOCATIONS[k].needs is None or "eldritch-blast" in ch.cantrips)
                   and (k != "thirsting-blade" or has_invocation(ch, "pact-of-the-blade"))]
        picked = options[:grants["invocations"]]
        pick("invocations", [f"{INVOCATIONS[k].name}: Eldritch Blast" if INVOCATIONS[k].needs else INVOCATIONS[k].name
                             for k in picked],
             *(f"Eldritch Invocation, {INVOCATIONS[k].name}: {INVOCATION_WHY[k]}." for k in picked))
        if ch.weapons and "pact-of-the-blade" in [invocation_key(n) for n in kw["invocations"]]:
            kw["pact_weapon"] = ch.weapons[0]
    if "wild_forms" in grants:
        eligible = wild_shape_forms(srd, level)
        forms = list(dict.fromkeys([*(f for f in (*ch.wild_forms, *WILD_FORMS) if f in eligible), *sorted(eligible)]))
        names = [srd.monster(f)["name"] for f in forms[:grants["wild_forms"]]]
        pick("wild_forms", names, f"Wild Shape forms, {', '.join(names)}: "
             + ("stronger beasts to fight and travel as." if ch.wild_forms
                else "a fighter, a runner, a scout and a tough one."))
    if "skill" in grants:
        _count, options = _class_skill_choice(srd.cls(cls))
        skill = _skill_name(srd, next(s for s in options if s not in ch.skill_proficiencies))
        pick("skill", skill, f"Primal Knowledge, {skill}: a Barbarian skill you didn't have yet.")
    if new.subclass == "squared-circle" and ch.subclass is None:
        better = "doubles" if "athletics" in ch.skill_proficiencies else "adds"
        pick("skill", "Athletics", f"Ring Training, Athletics: the skill of wrestlers. It {better} your proficiency bonus.")
    if new.subclass == HAND_OF_DREAD and ch.subclass is None:
        pick("dark_spells", list(DARK_SPELLS), f"Black Magic, {', '.join(DARK_SPELLS)}: {DARK_WHY}.")
    elif new.subclass == HAND_OF_DREAD and fixed.get("replace_dark_spell"):
        kw["replace_dark_spell"] = tuple(fixed["replace_dark_spell"])
        why.append("Black Magic, your swap: {} for {}.".format(*kw["replace_dark_spell"]))
    if "hunters_prey" in grants:
        pick("hunters_prey", "colossus-slayer",
             "Hunter's Prey, Colossus Slayer: an extra 1d8 damage once a turn against a wounded target.")
    if new.subclass == "circle-of-the-land" and ch.subclass is None:
        pick("land", "temperate" if "temperate" in LANDS else LANDS[0],
             "Circle of the Land, Temperate: its spells (Misty Step, Sleep) suit a beginner's adventures.")
        new = replace(new, land=str(kw["land"]).strip().lower())
    if new.subclass == "college-of-lore" and ch.subclass is None:
        lore = [_skill_name(srd, s) for s in LORE_SKILLS if s not in ch.skill_proficiencies][:3]
        pick("bonus_skills", lore, f"College of Lore skills, {', '.join(lore)}: knowledge a Bard can call on.")
    if casting_ability(srd, ch):
        _spell_picks(srd, ch, new, kw, why, fixed)
    return Picks(kw, tuple(why))


def new_cantrips(srd: Srd, cls: str, level: int) -> int:
    """How many cantrips the class learns on reaching `level`."""
    def known(n: int) -> int:
        return (srd.level(cls, n).get("spellcasting") or {}).get("cantrips_known", 0)
    return known(level) - known(level - 1)


def _cantrip_pick(srd: Srd, ch: Character, new: Character, pick) -> None:
    count = new_cantrips(srd, ch.class_index, new.level)
    if count < 1:
        return
    every = sorted((r for r in srd.spells() if r["level"] == 0), key=lambda r: r["name"])
    names = []
    for name in (*CANTRIPS.get(ch.class_index, ()), *(r["name"] for r in every)):
        try:
            learn_cantrips(srd, new, [name], 1)
        except CreationError:
            continue
        if name not in names:
            names.append(name)
    names = names[:count]
    pick("cantrips", names, f"New cantrip, {', '.join(names)}: {CANTRIP_WHY.get(names[0], 'cast it as often as you like')}.")


def new_spell_count(srd: Srd, ch: Character) -> int:
    """How many spells `ch` adds on reaching the next level: to the book for a Wizard, else to the prepared list."""
    if ch.class_index == "wizard":
        return WIZARD_SPELLS_PER_LEVEL
    row = srd.level(ch.class_index, ch.level + 1).get("spellcasting") or {}
    return max(0, row.get("prepared_spells", 0) - len(ch.prepared_spells))


def _spell_picks(srd: Srd, ch: Character, new: Character, kw: dict, why: list[str], fixed: dict) -> None:
    cls = ch.class_index
    mine = [srd.spell(n) for n in fixed.get("spells", ())]             # checked by change_pick
    ready = set(always_prepared(srd, new))                             # always ready anyway: a pick would be wasted
    top = max_spell_level(srd, new)
    if cls == "wizard":
        book = set(ch.spellbook)
        adds = list(mine)
        adds += [r for r in _candidates(srd, new, WIZARD_BOOK)
                 if r["index"] not in book and r not in mine][:WIZARD_SPELLS_PER_LEVEL - len(adds)]
        kw["spellbook_add"] = [r["name"] for r in adds]
        why.append(f"Spellbook, {' and '.join(kw['spellbook_add'])}: a Wizard copies two new spells each level; "
                   f"you can now cast spells up to level {top}.")
        book |= {r["index"] for r in adds}
        free = savant_spells(new.subclass, new.level)
        if free and "savant" in fixed:
            kw["savant"] = fixed["savant"]
            why.append(f"{PICK_NAMES['savant']}, your pick: {_text(fixed['savant'])}.")
            book |= {srd.spell(n)["index"] for n in fixed["savant"]}
        elif free:
            savant = [r for r in _candidates(srd, new, SAVANT) if r["index"] not in book
                      and r["school"]["index"] == "evocation"][:free]
            kw["savant"] = [r["name"] for r in savant]
            what = "two free Evocation spells" if free == 2 else "a free Evocation spell"
            why.append(f"Evocation Savant, {' and '.join(kw['savant'])}: {what} for your book.")
            book |= {r["index"] for r in savant}
        pool = mine + [r for r in _candidates(srd, new, SPELLS["wizard"]) if r["index"] in book]
    else:
        pool = mine + [r for r in _candidates(srd, new, SPELLS.get(cls, ())) if r["index"] not in ready]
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
MILESTONE_CAP = ("Everyone in the party is as high as they can go for now: level 3 in the tutorial, level 5 after "
                 "graduating.")
MILESTONE_FIGHT = "Not during a fight: mark the milestone once it's over."


@dataclass(frozen=True)
class LevelUp:
    player: str
    name: str
    level: int
    update: str          # the private Status Update
    awakened: str | None     # the Gift that awakened, if one did
    before: Character        # for the card
    after: Character


def level_cap(profile: dict) -> int:
    """How high this character's milestones go: past the tutorial only after graduating."""
    return MAX_LEVEL_NOW if profile.get("graduated") else TUTORIAL_CAP


def _awakenings(told: list[int], level: int) -> list[int]:
    return [n for n in GROWS_AT if n <= level and n not in told]


def awakening_text(g: AnyGift, told: list[int], level: int) -> str | None:
    """What a Gift gained since the last awakening its holder was told about, or None."""
    if not _awakenings(told, level) or power_text(g, level) == power_text(g, max(told, default=1)):
        return None
    return (f"🌀 Your Gift awakens: {g.name}\n   Before: {power_text(g, max(told, default=1))}\n"
            f"   Now: {power_text(g, level)}\n   Its price is unchanged.")


def _climbers(store, server: str, party: dict) -> list[tuple[str, Character, dict]]:
    """(player, character, profile) for each member who can still go up."""
    out = []
    for player in party["members"]:
        ch = store.character_of(server, player)
        if ch is None:
            continue
        profile = load_profile(store, server, ch.name)
        if ch.level < level_cap(profile):
            out.append((player, ch, profile))
    return out


MILESTONE_QUEST = "Quests never give a level: only the campaign does."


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
    if "quest" in party:
        return MILESTONE_QUEST
    if not _climbers(store, server, party):
        return MILESTONE_CAP
    return None


def milestone(srd: Srd, store, server: str, party_name: str) -> list[LevelUp]:
    """Every member below their cap (3, or 5 for a graduate) goes up a level with the suggested picks, present or not. Marks the session.
    Raises CreationError with the refusal if the party can't reach a milestone now."""
    refusal = milestone_refusal(store, server, party_name)
    if refusal:
        raise CreationError(refusal)
    from isekai_dm.present.status_update import status_update
    out = []
    for player, ch, profile in _climbers(store, server, store.load_party(server, party_name)):
        try:
            new, picks = apply_level_up(srd, ch)
        except CreationError as e:
            log.warning("No level-up for %s on %s: %s", ch.name, server, e)
            continue
        store.update_character(server, player, lambda now, ch=ch, new=new: merged(ch, new, now))
        told = list(profile["awakened"])
        g = gift(new.gift_id) if new.gift_id else None
        awakening = awakening_text(g, told, new.level) if g else None
        if awakening:
            told += _awakenings(told, new.level)
        record = {"level": new.level, "before": ch.to_dict(), "kwargs": picks.kwargs}      # for /character pick
        change_profile(store, server, ch.name, lambda p, now=told, r=record: p.update(awakened=now, picks=r))
        out.append(LevelUp(player, ch.name, new.level,
                           status_update(srd, ch, new, picks.reasons, awakening=awakening),
                           g.name if awakening else None, ch, new))
    session = store.load_session(server, party_name)
    session["milestone"] = True
    store.save_session(server, party_name, session)
    return out
