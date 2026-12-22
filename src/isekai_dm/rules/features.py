"""What a character's class gives them: features by level, class choices and limited-use resources."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from isekai_dm.combat import ActionError
from isekai_dm.rules.abilities import modifier
from isekai_dm.rules.character import Character
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.invocations import pick_invocations
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.rules.resolve import _is_proficient
from isekai_dm.rules.sorcery import pick_metamagic, swap_metamagic
from isekai_dm.srd import Srd, SrdLookupError, normalize

FIGHTING_STYLES = ("archery", "defense", "great-weapon-fighting", "two-weapon-fighting")
MASTERIES_NOT_IN_DATA = {"paladin": 2, "ranger": 2, "rogue": 2}  # SRD Weapon Mastery counts the Levels data lacks

# Choices each class makes at each level (anything not listed: none).
LEVEL_CHOICES: dict[tuple[str, int], dict[str, int]] = {
    ("barbarian", 1): {"masteries": 1},
    ("barbarian", 3): {"subclass": 1, "skill": 1},
    ("barbarian", 4): {"mastery": 1},
    ("fighter", 1): {"fighting_style": 1, "masteries": 1},
    ("fighter", 3): {"subclass": 1},
    ("fighter", 4): {"mastery": 1},
    ("iaijutsu-practitioner", 3): {"subclass": 1},
    ("monk", 3): {"subclass": 1},
    ("pugilist", 3): {"subclass": 1},
    ("rogue", 1): {"expertise": 2, "masteries": 1},
    ("rogue", 3): {"subclass": 1},
    ("paladin", 1): {"masteries": 1},
    ("paladin", 2): {"fighting_style": 1},
    ("paladin", 3): {"subclass": 1},
    ("ranger", 1): {"masteries": 1},
    ("ranger", 2): {"fighting_style": 1, "expertise": 1},
    ("ranger", 3): {"subclass": 1, "hunters_prey": 1},
    ("bard", 2): {"expertise": 2},
    ("bard", 3): {"subclass": 1},
    ("cleric", 1): {"order": 1},
    ("cleric", 3): {"subclass": 1},
    ("druid", 1): {"order": 1},
    ("druid", 2): {"wild_forms": 4},
    ("druid", 3): {"subclass": 1},
    ("druid", 4): {"wild_forms": 6},
    ("sorcerer", 2): {"metamagic": 2},
    ("sorcerer", 3): {"subclass": 1},
    ("warlock", 1): {"invocations": 1},
    ("warlock", 2): {"invocations": 2},
    ("warlock", 3): {"subclass": 1},
    ("warlock", 5): {"invocations": 2},
    ("wizard", 2): {"expertise": 1},  # Scholar
    ("wizard", 3): {"subclass": 1},
}
ORDERS = {"cleric": ("protector", "thaumaturge"), "druid": ("magician", "warden")}
ORDER_NAMES = {"cleric": "Divine Order", "druid": "Primal Order"}
MARTIAL_ORDERS = ("protector", "warden")  # add Martial weapon proficiency (armor training isn't tracked)
LANDS = ("arid", "polar", "temperate", "tropical")
WILD_SHAPE_MAX_CR = ((4, 0.5, "1/2"), (2, 0.25, "1/4"))  # from Druid level, highest Challenge Rating, how it reads
SCHOLAR_SKILLS = ("arcana", "history", "investigation", "medicine", "nature", "religion")


def choices_at(class_index: str, level: int) -> dict[str, int]:
    return LEVEL_CHOICES.get((class_index, level), {})


def class_specific(srd: Srd, ch: Character) -> dict:
    return srd.level(ch.class_index, ch.level).get("class_specific") or {}


def feature_indexes(srd: Srd, ch: Character, part: str = "all") -> frozenset[str]:
    """Class features at levels up to the character's, plus their subclass's.
    `part`: "all", "class" (class features only) or "subclass" (subclass features only)."""
    out: set[str] = set()
    for row in srd.levels():
        if row.get("class", {}).get("index") != ch.class_index or row["level"] > ch.level:
            continue
        sub = (row.get("subclass") or {}).get("index")
        if (sub is None and part != "subclass") or (sub is not None and sub == ch.subclass and part != "class"):
            out.update(f["index"] for f in row.get("features", []))
    return frozenset(out)


def has_feature(srd: Srd, ch: Character, index: str) -> bool:
    return index in feature_indexes(srd, ch)


def mastery_count(srd: Srd, ch: Character) -> int:
    if ch.class_index in MASTERIES_NOT_IN_DATA:
        return MASTERIES_NOT_IN_DATA[ch.class_index]
    return class_specific(srd, ch).get("weapon_mastery", 0)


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
    picked: tuple[str, ...] = ()
    for name in names:
        picked = add_mastery(srd, ch, picked, name)
    return picked


def add_mastery(srd: Srd, ch: Character, known: tuple[str, ...], name: str) -> tuple[str, ...]:
    """`known` plus one more mastered weapon, checked. Raises CreationError."""
    try:
        record = srd.equipment(resolve_weapon(srd, name).rules_index)
    except SrdLookupError as e:
        raise CreationError(str(e)) from e
    if not record.get("mastery"):
        raise CreationError(f"{record['name']} has no mastery property.")
    if not _is_proficient(ch, record):
        raise CreationError(f"{ch.name} isn't proficient with {record['name']}, so can't master it.")
    if record["index"] in known:
        raise CreationError(f"{record['name']} is picked twice.")
    return (*known, record["index"])


def apply_choices(srd: Srd, ch: Character, level: int, *, expertise=(), weapon_masteries=(),
                  fighting_style: str | None = None, order: str | None = None, metamagic=(),
                  replace_metamagic: tuple[str, str] | None = None, invocations=(),
                  replace_invocation: tuple[str, str] | None = None, pact_weapon: str | None = None,
                  pact_damage: str | None = None, tome_cantrips=(), tome_rituals=()) -> Character:
    """Apply the expertise / mastery / fighting-style / order / Metamagic / invocation choices of `level`."""
    grants = choices_at(ch.class_index, level)
    cls_name = _class_name(srd, ch)
    ch = _metamagic_choices(ch, grants, level, cls_name, list(metamagic), replace_metamagic)
    if "invocations" in grants or replace_invocation is not None:
        if ch.class_index != "warlock":
            raise CreationError(f"A {cls_name} doesn't learn Eldritch Invocations.")
        ch = pick_invocations(srd, ch, invocations, grants.get("invocations", 0), swap=replace_invocation,
                              pact_weapon=pact_weapon, pact_damage=pact_damage, tome_cantrips=tome_cantrips,
                              tome_rituals=tome_rituals)
    elif invocations or pact_weapon or pact_damage or tome_cantrips or tome_rituals:
        raise CreationError(f"A level {level} {cls_name} doesn't learn Eldritch Invocations.")
    if fighting_style is not None and "fighting_style" not in grants:
        raise CreationError(f"A level {level} {cls_name} doesn't get a fighting style.")
    if "fighting_style" in grants and fighting_style is None:
        raise CreationError(f"A level {level} {cls_name} picks a fighting style: "
                            f"{', '.join(srd.feat(s)['name'] for s in FIGHTING_STYLES)}.")
    if expertise and "expertise" not in grants:
        raise CreationError(f"A level {level} {cls_name} doesn't get Expertise.")
    if weapon_masteries and "masteries" not in grants:
        raise CreationError(f"A level {level} {cls_name} doesn't pick weapon masteries.")
    if order is not None and "order" not in grants:
        raise CreationError(f"A level {level} {cls_name} doesn't choose a "
                            f"{ORDER_NAMES.get(ch.class_index, 'Divine Order')}.")
    if ch.class_index == "wizard" and expertise:
        for name in expertise:
            try:
                skill = srd.skill(name)
            except SrdLookupError as e:
                raise CreationError(str(e)) from e
            if skill["index"] not in SCHOLAR_SKILLS:
                raise CreationError("Scholar gives Expertise in Arcana, History, Investigation, Medicine, Nature "
                                    "or Religion.")
    new = ch
    if "order" in grants:
        options = ORDERS[ch.class_index]
        key = normalize(order or "")
        if key not in options:
            raise CreationError(f"A {cls_name} chooses a {ORDER_NAMES[ch.class_index]}: "
                                f"{' or '.join(o.title() for o in options)}.")
        new = replace(new, order=key)
        if key in MARTIAL_ORDERS:
            new = replace(new, weapon_proficiencies=new.weapon_proficiencies | {"martial-weapons"})
    if "fighting_style" in grants:
        new = replace(new, fighting_style=_fighting_style(srd, ch, fighting_style))
    if "expertise" in grants:
        new = replace(new, expertise=_expertise(srd, new, list(expertise), grants["expertise"]))
    if "masteries" in grants:
        new = replace(new, weapon_masteries=_masteries(srd, ch, list(weapon_masteries)))
    return new


def choose_class_options(srd: Srd, ch: Character, *, expertise=(), weapon_masteries=(),
                         fighting_style: str | None = None, order: str | None = None, invocations=(),
                         pact_weapon: str | None = None, pact_damage: str | None = None, tome_cantrips=(),
                         tome_rituals=()) -> Character:
    """The level-1 class choices, made once at character creation. Raises CreationError."""
    if ch.level != 1:
        raise CreationError("Class options are chosen at level 1; later choices come with level_up.")
    if ch.expertise or ch.weapon_masteries or ch.fighting_style or ch.order or ch.invocations:
        raise CreationError(f"{ch.name}'s class options are already chosen.")
    return apply_choices(srd, ch, 1, expertise=expertise, weapon_masteries=weapon_masteries,
                         fighting_style=fighting_style, order=order, invocations=invocations,
                         pact_weapon=pact_weapon, pact_damage=pact_damage, tome_cantrips=tome_cantrips,
                         tome_rituals=tome_rituals)


def _metamagic_choices(ch: Character, grants: dict, level: int, cls_name: str, names: list[str],
                       swap: tuple[str, str] | None) -> Character:
    if "metamagic" in grants:
        if not names:
            raise CreationError(f"At level {level} a {cls_name} learns {grants['metamagic']} Metamagic options; "
                                "pass `metamagic`.")
        ch = replace(ch, metamagic=pick_metamagic(names, grants["metamagic"]))
    elif names:
        raise CreationError(f"A level {level} {cls_name} doesn't learn Metamagic options.")
    if swap is not None:
        if not ch.metamagic or "metamagic" in grants:
            raise CreationError(f"A {cls_name} swaps a Metamagic option only on a later level-up.")
        ch = replace(ch, metamagic=swap_metamagic(ch.metamagic, swap))
    return ch


# --- Limited-use resources -------------------------------------------------------------------

@dataclass(frozen=True)
class ResourceRule:
    key: str
    name: str
    classes: dict[str, int]  # class -> first level that has it
    maximum: Callable[[dict, Character], int]  # (class_specific, character) -> max
    short_rest: str  # "one" | "all" | "none"
    all_from: int | None = None  # the level from which a Short Rest restores every use
    subclass: str | None = None  # only this subclass has it


def _cha_min_1(cs: dict, ch: Character) -> int:
    return max(1, modifier(ch.ability_scores["cha"]))


RESOURCES: dict[str, ResourceRule] = {r.key: r for r in (
    ResourceRule("rage", "Rage", {"barbarian": 1}, lambda cs, ch: cs.get("rage_count", 0), "one"),
    ResourceRule("second-wind", "Second Wind", {"fighter": 1}, lambda cs, ch: cs.get("second_wind_uses", 0), "one"),
    ResourceRule("action-surge", "Action Surge", {"fighter": 2}, lambda cs, ch: 1, "all"),
    ResourceRule("focus", "Focus Points", {"monk": 2}, lambda cs, ch: cs.get("focus_points", 0), "all"),
    ResourceRule("uncanny-metabolism", "Uncanny Metabolism", {"monk": 2}, lambda cs, ch: 1, "none"),
    ResourceRule("lay-on-hands", "Lay on Hands", {"paladin": 1}, lambda cs, ch: 5 * ch.level, "none"),
    ResourceRule("paladins-smite", "Paladin's Smite", {"paladin": 2}, lambda cs, ch: 1, "none"),
    ResourceRule("channel-divinity", "Channel Divinity", {"paladin": 3, "cleric": 2},
                 lambda cs, ch: cs.get("channel_divinity_charges", 0), "one"),
    ResourceRule("favored-enemy", "Favored Enemy", {"ranger": 1}, lambda cs, ch: cs.get("favored_enemies", 0), "none"),
    ResourceRule("bardic-inspiration", "Bardic Inspiration", {"bard": 1}, _cha_min_1, "none", all_from=5),
    ResourceRule("arcane-recovery", "Arcane Recovery", {"wizard": 1}, lambda cs, ch: 1, "none"),
    ResourceRule("wild-shape", "Wild Shape", {"druid": 2}, lambda cs, ch: cs.get("wild_shape_uses", 0), "one"),
    ResourceRule("innate-sorcery", "Innate Sorcery", {"sorcerer": 1}, lambda cs, ch: 2, "none"),
    ResourceRule("sorcery-points", "Sorcery Points", {"sorcerer": 2}, lambda cs, ch: cs.get("sorcery_points", 0),
                 "none"),
    ResourceRule("sorcerous-restoration", "Sorcerous Restoration", {"sorcerer": 5}, lambda cs, ch: 1, "none"),
    ResourceRule("wild-resurgence", "Wild Resurgence", {"druid": 5}, lambda cs, ch: 1, "none"),
    ResourceRule("faithful-steed", "Faithful Steed", {"paladin": 5}, lambda cs, ch: 1, "none"),
    ResourceRule("moxie", "Moxie", {"pugilist": 2}, lambda cs, ch: cs.get("moxie", 0), "all"),
    ResourceRule("bloodied-but-unbowed", "Bloodied But Unbowed", {"pugilist": 2}, lambda cs, ch: 1, "all"),
    ResourceRule("swagger-streak", "Swagger Streak", {"pugilist": 2}, lambda cs, ch: 1, "all"),
    ResourceRule("dig-deep", "Dig Deep", {"pugilist": 4}, lambda cs, ch: 1, "none"),
    ResourceRule("street-blessing", "Street Blessing", {"pugilist": 3}, lambda cs, ch: 1, "all", subclass="street-saint"),
    ResourceRule("healing-hands", "Healing Hands", {"pugilist": 3}, lambda cs, ch: 3 * ch.level, "none",
                 subclass="street-saint"),
    ResourceRule("black-magic", "Black Magic", {"pugilist": 3}, lambda cs, ch: 1, "none", subclass="hand-of-dread"),
    ResourceRule("dread-hand", "Dread Hand", {"pugilist": 3}, lambda cs, ch: 1, "all", subclass="hand-of-dread"),
    ResourceRule("magical-cunning", "Magical Cunning", {"warlock": 2}, lambda cs, ch: 1, "none"),
)}


# spell -> (the feature that casts it without a slot, the resource it uses)
FREE_CASTS = {"hunters-mark": ("ranger-favored-enemy", "favored-enemy"),
              "find-steed": ("paladin-faithful-steed", "faithful-steed")}


def free_cast(srd: Srd, ch: Character, spell: str) -> tuple[str, str] | None:
    """(feature, resource) that casts this spell without a slot for this character, or None."""
    has = feature_indexes(srd, ch)
    if "hand-of-dread-black-magic" in has and spell in ch.dark_spells and srd.spell(spell)["level"]:
        return "hand-of-dread-black-magic", "black-magic"
    found = FREE_CASTS.get(spell)
    return found if found and found[0] in has else None


def _max_form(level: int) -> tuple[float, str]:
    return next((cr, text) for start, cr, text in WILD_SHAPE_MAX_CR if level >= start)


def wild_shape_forms(srd: Srd, level: int) -> frozenset[str]:
    """Beasts a Druid of this level (2 or more) may learn: up to a Challenge Rating, no Fly Speed."""
    most = _max_form(level)[0]
    return frozenset(m["index"] for m in srd.monsters() if m.get("type") == "beast"
                     and m["challenge_rating"] <= most and not (m.get("speed") or {}).get("fly"))


def pick_wild_forms(srd: Srd, ch: Character, names) -> tuple[str, ...]:
    """Validate a Druid's Wild Shape known forms at the level just reached: the full list, no repeats."""
    names = list(names)
    want = choices_at("druid", ch.level)["wild_forms"]
    if len(names) != want:
        raise CreationError(f"A level {ch.level} Druid knows {want} Wild Shape forms; you picked {len(names)}.")
    eligible = wild_shape_forms(srd, ch.level)
    picked: list[str] = []
    for name in names:
        try:
            m = srd.monster(name)
        except SrdLookupError as e:
            raise CreationError(str(e)) from e
        if m.get("type") != "beast":
            raise CreationError(f"{m['name']} isn't a Beast; Wild Shape forms are Beasts.")
        if m["index"] not in eligible:
            raise CreationError(f"{m['name']} can't be a Wild Shape form yet: forms need Challenge Rating "
                                f"{_max_form(ch.level)[1]} or lower and no Fly Speed.")
        if m["index"] in picked:
            raise CreationError(f"{m['name']} is picked twice.")
        picked.append(m["index"])
    return tuple(picked)


def max_uses(srd: Srd, ch: Character) -> dict[str, int]:
    cs = class_specific(srd, ch)
    out = {}
    for rule in RESOURCES.values():
        if (ch.class_index in rule.classes and ch.level >= rule.classes[ch.class_index]
                and rule.subclass in (None, ch.subclass)):
            out[rule.key] = rule.maximum(cs, ch)
    return out


def uses_left(srd: Srd, ch: Character) -> dict[str, int]:
    return {k: max(0, m - ch.resources_spent.get(k, 0)) for k, m in max_uses(srd, ch).items()}


def spend(srd: Srd, ch: Character, key: str, amount: int = 1) -> Character:
    rule = RESOURCES.get(key)
    left = uses_left(srd, ch)
    if rule is None or key not in left:
        name = rule.name if rule else key
        raise ActionError(f"{ch.name} doesn't have {name}.")
    if amount <= 0:
        raise ActionError(f"Spend at least 1 from {rule.name}.")
    if left[key] < amount:
        raise ActionError(f"{ch.name} has only {left[key]} {rule.name} left.")
    spent = dict(ch.resources_spent)
    spent[key] = spent.get(key, 0) + amount
    return replace(ch, resources_spent=spent)


def short_rest_resources(srd: Srd, ch: Character) -> tuple[dict[str, int], list[str]]:
    """What a Short Rest gives back: the new resources_spent and a note per resource restored."""
    spent = dict(ch.resources_spent)
    notes = []
    for key, used in ch.resources_spent.items():
        rule = RESOURCES.get(key)
        everything = rule is not None and rule.all_from is not None and ch.level >= rule.all_from
        if rule is None or used <= 0 or (rule.short_rest == "none" and not everything):
            continue
        back = used if everything or rule.short_rest == "all" else 1
        spent[key] = used - back
        notes.append(f"{rule.name}: {back} {'use' if back == 1 else 'uses'} restored.")
    points = min(ch.level // 2, spent.get("sorcery-points", 0))
    if points > 0 and uses_left(srd, ch).get("sorcerous-restoration", 0):
        spent["sorcery-points"] -= points
        spent["sorcerous-restoration"] = 1
        notes.append(f"Sorcerous Restoration: {points} Sorcery Point{'' if points == 1 else 's'} restored.")
    return {k: v for k, v in spent.items() if v}, notes


def check_advantage_reasons(srd: Srd, ch: Character, ability: str, skill: str | None) -> list[str]:
    """Why a feature gives this character Advantage on an ability check (empty: none)."""
    reasons = []
    if skill and srd.skill(skill)["index"] == "athletics" and has_feature(srd, ch, "champion-remarkable-athlete"):
        reasons.append(f"Advantage: {ch.name}'s Remarkable Athlete.")
    return reasons


def tactical_mind(srd: Srd, ch: Character, failed, rng) -> tuple:
    """Fighter's Tactical Mind: after a failed ability check, add 1d10; the Second Wind use is spent
    only if the check then succeeds. Returns (new CheckResult, character)."""
    from isekai_dm.rules.dice import DiceExpr, roll

    if not has_feature(srd, ch, "fighter-tactical-mind"):
        raise ActionError(f"{ch.name} doesn't have Tactical Mind.")
    if failed.kind != "check" or failed.success:
        raise ActionError("Tactical Mind only turns a failed ability check around.")
    if uses_left(srd, ch).get("second-wind", 0) < 1:
        raise ActionError(f"{ch.name} has no Second Wind left.")
    bonus = roll(DiceExpr(1, 10), rng).total
    total = failed.total + bonus
    result = replace(failed, bonus=failed.bonus + bonus, total=total, success=total >= failed.dc,
                     parts=failed.parts + (("Tactical Mind", bonus),))
    return result, (spend(srd, ch, "second-wind") if result.success else ch)


SWAGGER_ABILITIES = ("str", "dex", "con", "cha")
SWAGGER = "Swagger Streak"


def fist_die(srd: Srd, ch: Character) -> str:
    """The Pugilist's fist die at this level."""
    return f"1d{class_specific(srd, ch)['fist_die']}"


def swagger_can_help(srd: Srd, ch: Character, result) -> bool:
    """Whether Swagger Streak is there to use on this check, and a good roll would be enough."""
    from isekai_dm.rules.dice import parse

    left = uses_left(srd, ch)
    return (has_feature(srd, ch, "pugilist-swagger-streak") and result.kind == "check" and not result.success
            and result.ability in SWAGGER_ABILITIES and left["moxie"] > 0 and left["swagger-streak"] > 0
            and result.dc - result.total <= parse(fist_die(srd, ch)).sides)


def swagger_streak(srd: Srd, ch: Character, failed, rng) -> tuple:
    """Pugilist's Swagger Streak: a Moxie Point adds the fist die to a failed Strength, Dexterity, Constitution or
    Charisma check. If it still fails the point stays, but the feature is spent until a rest. Returns (new
    CheckResult, character)."""
    from isekai_dm.rules.dice import parse, roll

    if not has_feature(srd, ch, "pugilist-swagger-streak"):
        raise ActionError(f"{ch.name} doesn't have {SWAGGER}.")
    if failed.kind != "check" or failed.success:
        raise ActionError(f"{SWAGGER} only turns a failed ability check around.")
    if failed.ability not in SWAGGER_ABILITIES:
        raise ActionError(f"{SWAGGER} helps Strength, Dexterity, Constitution or Charisma checks.")
    left = uses_left(srd, ch)
    if left["swagger-streak"] < 1:
        raise ActionError(f"{ch.name} has to rest before another {SWAGGER}.")
    if left["moxie"] < 1:
        raise ActionError(f"{ch.name} has no Moxie left.")
    bonus = roll(parse(fist_die(srd, ch)), rng).total
    total = failed.total + bonus
    success = total >= failed.dc
    note = (f"😎 {SWAGGER}: {ch.name} adds {bonus}" + (", and that does it. (1 Moxie Point)" if success else
            ". Not enough: the Moxie Point stays, but no more swagger until a rest."))
    result = replace(failed, bonus=failed.bonus + bonus, total=total, success=success,
                     parts=(*failed.parts, (SWAGGER, bonus)), notes=(*failed.notes, note))
    return result, spend(srd, ch, "moxie" if success else "swagger-streak")
