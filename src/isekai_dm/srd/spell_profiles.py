"""What each SRD 5.2.1 spell does, in numbers the engine can roll.

The vendored data gives damage dice for most damage spells but no saving throw or healing data, so the rest
is read from each spell's rules text. Spells the text rules can't express are fixed in OVERRIDES, each with
the rule it encodes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

from isekai_dm.srd.loader import Srd

ABILITY_INDEX = {"Strength": "str", "Dexterity": "dex", "Constitution": "con",
                 "Intelligence": "int", "Wisdom": "wis", "Charisma": "cha"}
CANTRIP_TIERS = (5, 11, 17)

_DICE = r"\d+d\d+(?:\s*\+\s*\d+)?"
_SAVE = re.compile(r"(Strength|Dexterity|Constitution|Intelligence|Wisdom|Charisma) saving throw")
_HEAL = re.compile(rf"regains? (?:a number of )?Hit Points equal to ({_DICE})( plus your spellcasting ability modifier)?")
_DAMAGE = re.compile(rf"({_DICE}) ([A-Z][a-z]+ )?damage")
_PER_SLOT = re.compile(r"(?:damage|healing) increases by (\d+d\d+) for (?:each|every) (?:spell )?slot level above")
_DAMAGE_PLUS_MOD = re.compile(rf"takes ([A-Z][a-z]+) damage equal to ({_DICE}) plus your spellcasting ability modifier")
_CANTRIP = re.compile(r"Cantrip Upgrade\. The damage increases by (\d+d\d+)")
_CONDITION = re.compile(r"saving throw or ha(?:ve|s) the ([A-Z][a-z]+) condition")
_REPEAT = re.compile(r"end of each of its turns[^.]*repeats the save")
_UP_TO = re.compile(r"[Uu]p to (two|three|four|five|six|seven|eight|nine|ten) creatures")
_AREA = re.compile(r"[Ee]ach (?:creature|Humanoid)|any number of creatures|creatures of your choice"
                   r"|\b(?:Cube|Sphere|Cylinder|Cone|Line|Emanation)\b|-foot square|-foot-radius")
_MORE_TARGETS = re.compile(r"(?:target|affect) one additional (?:creature|Humanoid|Beast|target) for each")
_AREA_SHAPE = re.compile(r"(\d+)-foot(-radius)?(?:-[a-z]+)*(?:,? [\w-]+)*? (Cone|Cube|Sphere|Cylinder|Line|Emanation)\b")
_OF_CHOICE = re.compile(r"(?:creatures? of your choice|creatures you choose) in")
_NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


@dataclass(frozen=True)
class SpellProfile:
    index: str
    name: str
    level: int
    casting: str                     # "action" | "bonus_action" | "reaction" | "long"
    concentration: bool
    ritual: bool
    kind: str                        # "attack" | "save" | "heal" | "auto_damage" | "rider" | "utility"
    #   rider: damage that lands on a later trigger (a weapon hit, a later action, entering an area), not on
    #   casting; casting it spends the slot and returns the rules text for the DM.
    attack: str | None               # "melee" | "ranged"
    save_ability: str | None
    dice: str | None                 # one projectile/target at the spell's own level, e.g. "3d6"
    damage_type: str | None
    add_mod: bool                    # spellcasting modifier added (Cure Wounds)
    half_on_success: bool
    per_slot: str | None             # dice added per slot level above `level`
    cantrip_die: str | None          # die added at character levels 5, 11 and 17
    conditions_on_fail: tuple[str, ...]
    repeat_save: bool                # target repeats the save at the end of each of its turns
    rules_text: str
    projectiles: int = 1
    per_slot_projectiles: int = 0
    beams_at_upgrade: bool = False   # Eldritch Blast: one more beam at 5, 11 and 17 instead of more dice
    max_targets: int | None = 1      # creatures one casting can affect; None = an area or any number
    per_slot_targets: int = 0        # extra targets per slot level above `level` (Hold Person, Bless)
    ends_next_turn: bool = False     # its conditions last "until the end of your next turn"
    range_ft: int | None = None      # feet; 5 for Touch, 0 for Self, None for no limit (Sight, miles, Special)
    area: tuple[str, int] | None = None  # (shape, feet): ("cone", 15), ("sphere", 10) = radius
    of_choice: bool = False          # the caster picks which creatures in the area are affected


OVERRIDES: dict[str, dict] = {
    # "You create three glowing darts... A dart deals 1d4 + 1 Force damage... one more dart for each slot level above 1."
    "magic-missile": {"kind": "auto_damage", "dice": "1d4+1", "damage_type": "force", "projectiles": 3,
                      "per_slot_projectiles": 1, "per_slot": None},
    # "The spell creates two beams at level 5, three beams at level 11, and four beams at level 17."
    "eldritch-blast": {"cantrip_die": None, "beams_at_upgrade": True},
    # "You hurl three fiery rays... You create one additional ray for each spell slot level above 2."
    # "As a Magic action, you can make a melee spell attack with the fiery blade" — the attack comes later.
    "flame-blade": {"kind": "rider", "attack": None},
    # Damage on later triggers, not on casting ("ends its turn within 5 feet", "enters the Emanation",
    # "on each of your later turns", a summoned creature's or a granted action's attacks, a chosen curse).
    "flaming-sphere": {"kind": "rider"},
    "spirit-guardians": {"kind": "rider"},
    "heat-metal": {"kind": "rider"},
    "conjure-animals": {"kind": "rider"},
    "phantasmal-force": {"kind": "rider"},
    "bestow-curse": {"kind": "rider"},
    "dragons-breath": {"kind": "rider"},
    # The save decides Restrained; the fire damage only happens if the webs burn.
    "web": {"dice": None, "damage_type": None},
    # The save is for an unwilling target; the 1d4 is a weapon-damage change while the spell lasts.
    "enlarge-reduce": {"dice": None, "damage_type": None},
    # "If you hit, the target takes 1d10 Piercing damage... the ice then explodes... 2d6 Cold damage" and only
    # the explosion grows with slot level; the explosion is left to the DM until areas exist (Plan 3).
    "ice-knife": {"per_slot": None},
    # "Each creature within 5 feet of that point": the cloud's 60 feet only bounds where the bolt can fall.
    "call-lightning": {"area": ("sphere", 5)},
    # "Grasping plants sprout from the ground in a 20-foot square": each creature in it saves.
    "entangle": {"area": ("cube", 20)},
    # Its range is Self, but it is a touch: "one creature within reach".
    "vampiric-touch": {"range_ft": 5},
    # "must succeed... or drop whatever it is holding and have the Frightened condition"; the save repeats only out of
    # the caster's sight (combat/lasting.py).
    "fear": {"conditions_on_fail": ("frightened",), "repeat_save": True},
    # "An affected target repeats the save at the end of each of its turns".
    "slow": {"repeat_save": True},
    "scorching-ray": {"kind": "attack", "dice": "2d6", "damage_type": "fire", "projectiles": 3,
                      "per_slot_projectiles": 1, "per_slot": None},
}


def _casting(casting_time: str) -> str:
    if casting_time == "Action":
        return "action"
    if casting_time.startswith("Bonus Action"):
        return "bonus_action"
    if casting_time.startswith("Reaction"):
        return "reaction"
    return "long"


def _first_save(description: str) -> re.Match | None:
    """The spell's own saving throw, skipping buffs like "Advantage on Dexterity saving throws"."""
    for m in _SAVE.finditer(description):
        sentence = description[description.rfind(".", 0, m.start()) + 1: m.start()]
        if not re.search(r"[Aa]dvantage on", sentence):
            return m
    return None


def _max_targets(description: str) -> int | None:
    up_to = _UP_TO.search(description)
    if up_to:
        return _NUMBERS[up_to.group(1)]
    return None if _AREA.search(description) else 1


def parse_area(description: str) -> tuple[str, int] | None:
    """The spell's first area: '15-foot Cone' -> ("cone", 15); '10-foot-radius Sphere' -> ("sphere", 10)."""
    m = _AREA_SHAPE.search(description)
    return (m.group(3).lower(), int(m.group(1))) if m else None


def _compact(dice: str) -> str:
    return re.sub(r"\s+", "", dice)


def _parse(record: dict) -> SpellProfile:
    description = record.get("description", "")
    higher = record.get("higher_level") or ""
    text = f"{description}\n{higher}".strip()
    damage = record.get("damage") or {}
    by_level = damage.get("damage_at_slot_level") or {}
    dice = by_level.get(str(record["level"])) or (next(iter(by_level.values())) if by_level else None)
    damage_type = damage["damage_type"]["index"] if damage.get("damage_type") else None
    text_damage = _DAMAGE.search(description)
    if dice is None and text_damage:
        dice = _compact(text_damage.group(1))
    if damage_type is None and text_damage and text_damage.group(2):
        damage_type = text_damage.group(2).strip().lower()

    add_mod = False
    plus_mod = _DAMAGE_PLUS_MOD.search(description)
    if dice is None and plus_mod:
        dice, damage_type, add_mod = _compact(plus_mod.group(2)), plus_mod.group(1).lower(), True
    save = _first_save(description)
    heal = _HEAL.search(description)
    if record.get("attack_type"):
        kind = "attack"
    elif save:
        kind = "save"
    elif heal:
        kind, dice, damage_type, add_mod = "heal", _compact(heal.group(1)), None, bool(heal.group(2))
    else:
        kind = "utility" if dice is None else "rider"
    if "immediately after hitting" in record.get("casting_time", ""):
        kind = "rider"  # smites: extra damage on the weapon hit that triggered the casting
    if kind == "utility":
        dice = damage_type = None

    per_slot = _PER_SLOT.search(text)
    cantrip = _CANTRIP.search(text)
    return SpellProfile(
        index=record["index"], name=record["name"], level=record["level"],
        casting=_casting(record.get("casting_time", "Action")),
        concentration=bool(record.get("concentration")), ritual=bool(record.get("ritual")),
        kind=kind, attack=record.get("attack_type"),
        save_ability=ABILITY_INDEX[save.group(1)] if save and kind == "save" else None,
        dice=dice, damage_type=damage_type, add_mod=add_mod,
        half_on_success=kind == "save" and "half as much damage" in description,
        per_slot=per_slot.group(1) if per_slot and record["level"] > 0 else None,
        cantrip_die=cantrip.group(1) if cantrip and record["level"] == 0 else None,
        conditions_on_fail=tuple(c.lower() for c in _CONDITION.findall(description)) if kind == "save" else (),
        repeat_save=kind == "save" and bool(_REPEAT.search(description)),
        rules_text=text,
        max_targets=_max_targets(description),
        per_slot_targets=1 if _MORE_TARGETS.search(text) else 0,
        ends_next_turn="until the end of your next turn" in description,
        range_ft=parse_range(record.get("range", "")),
        area=parse_area(description),
        of_choice=bool(_OF_CHOICE.search(description)),
    )


def parse_range(text: str) -> int | None:
    """'120 feet' -> 120, 'Touch' -> 5, 'Self' -> 0; Sight, Unlimited, miles and Special -> None (no limit).
    A trailing 'Component: …' in the data is ignored."""
    text = (text or "").split("Component:")[0].strip()
    m = re.match(r"^(\d+) feet$", text)
    if m:
        return int(m.group(1))
    return {"Touch": 5, "Self": 0}.get(text)


_CACHE: dict[tuple[int, str], SpellProfile] = {}


def spell_profile(srd: Srd, name: str) -> SpellProfile:
    """The profile of a spell by name or index; unknown names raise SrdLookupError with suggestions."""
    record = srd.spell(name)
    key = (id(srd), record["index"])
    if key not in _CACHE:
        profile = _parse(record)
        if record["index"] in OVERRIDES:
            profile = replace(profile, **OVERRIDES[record["index"]])
        _CACHE[key] = profile
    return _CACHE[key]


def _tier(character_level: int) -> int:
    return sum(character_level >= t for t in CANTRIP_TIERS)


def _add_dice(base: str, extra: str, times: int) -> str:
    if times <= 0:
        return base
    m = re.fullmatch(r"(\d+)d(\d+)(.*)", base)
    e = re.fullmatch(r"(\d+)d(\d+)", extra)
    if not m or not e or m.group(2) != e.group(2):
        raise ValueError(f"Can't add {extra} to {base}.")
    return f"{int(m.group(1)) + int(e.group(1)) * times}d{m.group(2)}{m.group(3)}"


def damage_dice(p: SpellProfile, *, slot_level: int, character_level: int) -> str | None:
    """Final dice for one projectile or target after upcasting and the cantrip upgrade."""
    if p.dice is None:
        return None
    if p.level == 0:
        return _add_dice(p.dice, p.cantrip_die, _tier(character_level)) if p.cantrip_die else p.dice
    return _add_dice(p.dice, p.per_slot, slot_level - p.level) if p.per_slot else p.dice


def projectile_count(p: SpellProfile, *, slot_level: int, character_level: int) -> int:
    """Darts, rays or beams: each one is its own attack or hit."""
    if p.beams_at_upgrade:
        return p.projectiles + _tier(character_level)
    return p.projectiles + p.per_slot_projectiles * max(0, slot_level - p.level)
