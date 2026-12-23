"""A level-1 character built from the SRD by the 2024 creation rules."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields, replace

from isekai_dm.rules.abilities import apply_background_increase, assign_standard_array, modifier
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.srd import Srd, SrdLookupError

_SKILL_PREFIX = "skill-"
_SAVE_PREFIX = "saving-throw-"
_SPELL_LISTS = ("cantrips", "prepared_spells", "spellbook")
_TUPLES = ("wild_forms", "metamagic", "invocations", "tome_spells", "feats", "dark_spells")
_SETS = ("save_proficiencies", "skill_proficiencies", "weapon_proficiencies", "expertise")


@dataclass
class Character:
    name: str
    class_index: str
    species_index: str
    background_index: str
    level: int
    ability_scores: dict[str, int]
    save_proficiencies: frozenset[str]
    skill_proficiencies: frozenset[str]
    weapon_proficiencies: frozenset[str]
    max_hp: int
    current_hp: int
    speed: int
    armor: str | None
    shield: bool
    weapons: tuple[str, ...]
    gift_id: str | None = None
    temp_hp: int = 0
    hit_dice_spent: int = 0
    exhaustion: int = 0
    dead: bool = False
    cantrips: tuple[str, ...] = ()
    prepared_spells: tuple[str, ...] = ()
    spellbook: tuple[str, ...] = ()
    slots_expended: dict[int, int] = field(default_factory=dict)
    subclass: str | None = None
    fighting_style: str | None = None
    expertise: frozenset[str] = frozenset()
    weapon_masteries: tuple[str, ...] = ()
    hunters_prey: str | None = None
    resources_spent: dict[str, int] = field(default_factory=dict)
    order: str | None = None  # Cleric Divine Order / Druid Primal Order
    wild_forms: tuple[str, ...] = ()  # Druid Wild Shape known forms (monster indexes)
    land: str | None = None  # Circle of the Land's land type
    metamagic: tuple[str, ...] = ()  # Sorcerer Metamagic option indexes
    invocations: tuple[str, ...] = ()  # Warlock invocations; cantrip-bound ones as "<index>:<cantrip>"
    pact_weapon: str | None = None  # Pact of the Blade weapon name (one of `weapons`)
    pact_damage: str | None = None  # Pact of the Blade damage type, if changed
    tome_spells: tuple[str, ...] = ()  # Pact of the Tome cantrips and rituals
    familiar: str | None = None
    familiar_source: str | None = None  # "wild-companion" | "find-familiar" | "pact-of-the-chain"
    created_slots: dict[int, int] = field(default_factory=dict)  # Font of Magic slots (gone on a Long Rest)
    feats: tuple[str, ...] = ()  # chosen at level 4; the background's feat isn't listed here
    dark_spells: tuple[str, ...] = ()  # Hand of Dread's Black Magic: two cantrips, then the level 1 spell
    hound: dict | None = None  # the Dog and Hound Pugilist's dog (rules/hound.py)
    gift_unsteady: bool = False    # a Gift's price, still to pay: Disadvantage on the next ability check
    gift_quest_done: bool = False  # the A or S Gift quest is complete: its drawback is lessened (never removed)
    copper: int = 0                         # money, in copper pieces
    pack: tuple[dict, ...] | None = None    # everything carried (rules/gear.py); None: only the gear above
    focus: str | None = None                # the pack item to attune to, or let go, at the next rest

    def to_dict(self) -> dict:
        d = asdict(self)
        for key in _SETS:
            d[key] = sorted(d[key])
        for key in ("weapons", "weapon_masteries", *_SPELL_LISTS, *_TUPLES):
            d[key] = list(d[key])
        for key in ("slots_expended", "created_slots"):
            d[key] = {str(k): v for k, v in d[key].items()}
        d["pack"] = None if self.pack is None else list(d["pack"])
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Character:
        d = dict(d)
        for key in _SETS:
            d[key] = frozenset(d.get(key, ()))
        d["weapons"] = tuple(d["weapons"])
        d["weapon_masteries"] = tuple(d.get("weapon_masteries", ()))
        d["resources_spent"] = dict(d.get("resources_spent", {}))
        for key in _SPELL_LISTS:
            d[key] = tuple(d.get(key, ()))
        for key in _TUPLES:
            d[key] = tuple(d.get(key, ()))
        for key in ("slots_expended", "created_slots"):
            d[key] = {int(k): v for k, v in d.get(key, {}).items()}
        d["pack"] = None if d.get("pack") is None else tuple(d["pack"])
        return cls(**d)


def _skill_index(srd: Srd, name: str) -> str:
    try:
        return srd.skill(name.removeprefix(_SKILL_PREFIX))["index"]
    except SrdLookupError as e:
        raise CreationError(str(e)) from e


def _class_skill_choice(cls_record: dict) -> tuple[int, list[str]]:
    for choice in cls_record.get("proficiency_choices", []):
        options = [o["item"]["index"] for o in choice["from"]["options"] if o.get("option_type") == "reference"]
        if options and all(o.startswith(_SKILL_PREFIX) for o in options):
            return choice["choose"], [o.removeprefix(_SKILL_PREFIX) for o in options]
    raise CreationError(f"{cls_record['name']} has no skill choice in the rules data.")


def build_character(
    srd: Srd, *, name: str, class_name: str, species_name: str, background_name: str,
    scores: dict[str, int], background_increase: dict[str, int], class_skills: list[str],
    armor: str | None = None, shield: bool = False, weapons: tuple[str, ...] = (),
) -> Character:
    try:
        cls_record = srd.cls(class_name)
        species = srd.species(species_name)
        background = srd.background(background_name)
        armor_record = srd.equipment(armor) if armor else None
        for weapon in weapons:
            resolve_weapon(srd, weapon)
    except SrdLookupError as e:
        raise CreationError(str(e)) from e
    if armor_record is not None:
        categories = {c["index"] for c in armor_record.get("equipment_categories", [])}
        if "armor" not in categories or armor_record["index"] == "shield":
            raise CreationError(f"'{armor_record['name']}' is not body armor. Shields are chosen separately.")
    armor_index = armor_record["index"] if armor_record else None

    final_scores = apply_background_increase(assign_standard_array(scores), background, background_increase)

    background_skills = {p["index"].removeprefix(_SKILL_PREFIX)
                         for p in background["proficiencies"] if p["index"].startswith(_SKILL_PREFIX)}
    count, options = _class_skill_choice(cls_record)
    chosen = [_skill_index(srd, s) for s in class_skills]
    if len(set(chosen)) != count:
        raise CreationError(f"{cls_record['name']} chooses {count} different skills; you picked {len(set(chosen))}.")
    not_options = [s for s in chosen if s not in options]
    if not_options:
        raise CreationError(f"{cls_record['name']} can't choose {', '.join(not_options)}. "
                            f"Options: {', '.join(options)}.")
    duplicates = [s for s in chosen if s in background_skills]
    if duplicates:
        raise CreationError(f"Your {background['name']} background already gives you {', '.join(duplicates)}; "
                            "pick a different class skill.")

    proficiencies = [p["index"] for p in cls_record["proficiencies"]]
    hp = cls_record["hit_die"] + modifier(final_scores["con"])
    return Character(
        name=name.strip(),
        class_index=cls_record["index"],
        species_index=species["index"],
        background_index=background["index"],
        level=1,
        ability_scores=final_scores,
        save_proficiencies=frozenset(s["index"] for s in cls_record["saving_throws"]),
        skill_proficiencies=frozenset(background_skills | set(chosen)),
        weapon_proficiencies=frozenset(p for p in proficiencies
                                       if not p.startswith((_SKILL_PREFIX, _SAVE_PREFIX, "tool-"))),
        max_hp=hp,
        current_hp=hp,
        speed=species["speed"],
        armor=armor_index,
        shield=shield,
        weapons=tuple(weapons),
    )


def merged(before: Character, after: Character, now: Character) -> Character:
    """`now`, with only what changed from `before` to `after`: a slow step's result, laid over what others saved since."""
    return replace(now, **{f.name: getattr(after, f.name) for f in fields(Character)
                           if getattr(after, f.name) != getattr(before, f.name)})
