"""Spellcasting state on a character: ability, DC, attack bonus and spell slots (SRD 5.2.1)."""
from __future__ import annotations

from dataclasses import replace

from isekai_dm.rules.abilities import modifier, proficiency_bonus
from isekai_dm.rules.character import Character
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.words import a_or_an
from isekai_dm.srd import Srd, SrdLookupError
from isekai_dm.srd.spell_profiles import SpellProfile, spell_profile

PACT_CLASSES = frozenset({"warlock"})


class SpellError(ValueError):
    """A spell can't be chosen or cast. The message is written for the player."""


HAND_OF_DREAD = "hand-of-dread"


def casting_ability(srd: Srd, ch: Character) -> str | None:
    """'int', 'wis' or 'cha' for casting classes; None for Barbarian, Fighter, Monk and Rogue."""
    spellcasting = srd.cls(ch.class_index).get("spellcasting")
    return spellcasting["spellcasting_ability"]["index"] if spellcasting else None


def spell_ability(srd: Srd, ch: Character, spell: str | None = None) -> str | None:
    """The ability this character casts `spell` with: Constitution for Black Magic, else the class's own."""
    return "con" if spell is not None and spell in _dark(ch) else casting_ability(srd, ch)


def _dark(ch: Character) -> tuple[str, ...]:
    return ch.dark_spells if ch.subclass == HAND_OF_DREAD else ()


def _ability_mod(srd: Srd, ch: Character, spell: str | None = None) -> int:
    ability = spell_ability(srd, ch, spell)
    if ability is None:
        raise SpellError(f"{ch.name} can't cast spells as {a_or_an(srd.cls(ch.class_index)['name'])}.")
    return modifier(ch.ability_scores[ability])


def spell_save_dc(srd: Srd, ch: Character, spell: str | None = None) -> int:
    """8 + spellcasting ability modifier + Proficiency Bonus."""
    return 8 + _ability_mod(srd, ch, spell) + proficiency_bonus(ch.level)


def spell_attack_bonus(srd: Srd, ch: Character, spell: str | None = None) -> int:
    """Spellcasting ability modifier + Proficiency Bonus."""
    return _ability_mod(srd, ch, spell) + proficiency_bonus(ch.level)


def is_pact_caster(ch: Character) -> bool:
    return ch.class_index in PACT_CLASSES


def spellcasting_level(srd: Srd, ch: Character) -> dict:
    """The class level's spellcasting row (cantrips_known, prepared_spells, spell_slots_level_N), or {}."""
    return srd.level(ch.class_index, ch.level).get("spellcasting") or {}


def max_slots(srd: Srd, ch: Character) -> dict[int, int]:
    row = spellcasting_level(srd, ch)
    slots = {n: row.get(f"spell_slots_level_{n}", 0) for n in range(1, 10)}
    return {n: count for n, count in slots.items() if count}


def slots_left(srd: Srd, ch: Character) -> dict[int, int]:
    """Slots left: the class's own minus those expended, plus Font of Magic slots not yet spent."""
    left = {n: max(0, count - ch.slots_expended.get(n, 0)) for n, count in max_slots(srd, ch).items()}
    for n, extra in ch.created_slots.items():
        left[n] = left.get(n, 0) + extra
    return dict(sorted(left.items()))


def expend_slot(srd: Srd, ch: Character, level: int) -> Character:
    left = slots_left(srd, ch)
    if level not in left:
        have = ", ".join(str(n) for n in left) or "none"
        raise SpellError(f"{ch.name} has no level {level} spell slots (slot levels: {have}).")
    if left[level] == 0:
        raise SpellError(f"{ch.name} has no level {level} spell slots left.")
    if max_slots(srd, ch).get(level, 0) - ch.slots_expended.get(level, 0) > 0:  # the class's own slots first
        spent = dict(ch.slots_expended)
        spent[level] = spent.get(level, 0) + 1
        return replace(ch, slots_expended=spent)
    made = dict(ch.created_slots)
    made[level] -= 1
    return replace(ch, created_slots={k: v for k, v in made.items() if v})


ARCANE_RECOVERY_MAX_SLOT = 5


def arcane_recovery(srd: Srd, ch: Character, slots: dict[int, int]) -> Character:
    """After a Short Rest, once per Long Rest: regain expended slots (each level 5 or lower) whose levels add
    up to at most half the Wizard level, rounded up. `slots` maps slot level -> how many to regain."""
    from isekai_dm.rules.features import spend, uses_left  # features imports this module

    if "arcane-recovery" not in uses_left(srd, ch):
        raise SpellError(f"{ch.name} doesn't have Arcane Recovery (Wizard).")
    if uses_left(srd, ch)["arcane-recovery"] == 0:
        raise SpellError("Arcane Recovery is already used; it returns on a Long Rest.")
    wanted = {int(k): v for k, v in slots.items() if v}
    if not wanted or any(v < 0 for v in wanted.values()):
        raise SpellError("Name at least one expended spell slot to recover.")
    limit = -(-ch.level // 2)
    for level, count in sorted(wanted.items()):
        if level > ARCANE_RECOVERY_MAX_SLOT:
            raise SpellError(f"Arcane Recovery can't regain a level {level} slot; only level 5 or lower.")
        if count > ch.slots_expended.get(level, 0):
            raise SpellError(f"{ch.name} has only {ch.slots_expended.get(level, 0)} level {level} slot(s) "
                             "expended to regain.")
    total = sum(level * count for level, count in wanted.items())
    if total > limit:
        raise SpellError(f"Arcane Recovery regains up to {limit} levels of slots at Wizard level {ch.level}; "
                         f"you asked for {total}.")
    spent = dict(ch.slots_expended)
    for level, count in wanted.items():
        spent[level] -= count
    spent = {k: v for k, v in spent.items() if v}
    return spend(srd, replace(ch, slots_expended=spent), "arcane-recovery")


def magical_cunning(srd: Srd, ch: Character) -> Character:
    """A 1-minute rite, once per Long Rest: regain expended Pact Magic slots, up to half the maximum (rounded up)."""
    from isekai_dm.rules.features import spend, uses_left  # features imports this module

    if "magical-cunning" not in uses_left(srd, ch):
        raise SpellError(f"{ch.name} doesn't have Magical Cunning (Warlock level 2).")
    if uses_left(srd, ch)["magical-cunning"] == 0:
        raise SpellError("Magical Cunning is already used; it returns on a Long Rest.")
    level, top = next(iter(max_slots(srd, ch).items()))
    spent = ch.slots_expended.get(level, 0)
    if spent == 0:
        raise SpellError(f"{ch.name} has no Pact Magic slots expended to regain.")
    back = min(spent, -(-top // 2))
    left = {**ch.slots_expended, level: spent - back}
    return spend(srd, replace(ch, slots_expended={k: v for k, v in left.items() if v}), "magical-cunning")


# --- Choosing and changing spells -------------------------------------------------------------

WIZARD_STARTING_SPELLBOOK = 6
WIZARD_SPELLS_PER_LEVEL = 2
_SWAP_RULES = {  # class -> {occasion: how many prepared spells may be replaced (None = any number)}
    "cleric": {"long_rest": None, "level_up": None},
    "druid": {"long_rest": None, "level_up": None},
    "wizard": {"long_rest": None, "level_up": None},
    "paladin": {"long_rest": 1, "level_up": 1},
    "ranger": {"long_rest": 1, "level_up": 1},
    "bard": {"level_up": 1},
    "sorcerer": {"level_up": 1},
    "warlock": {"level_up": 1},
}
OCCASIONS = ("long_rest", "level_up")


def class_spells(srd: Srd, class_index: str, max_level: int) -> list[dict]:
    """Spells on the class's list with spell level 0..max_level, in data order."""
    index = srd.cls(class_index)["index"]
    return [s for s in srd.spells()
            if s["level"] <= max_level and any(c["index"] == index for c in s["classes"])]


def max_spell_level(srd: Srd, ch: Character) -> int:
    """The highest spell slot level the character has; 0 if none."""
    return max(max_slots(srd, ch), default=0)


def _lookup(srd: Srd, names: list[str], error: type[Exception]) -> list[dict]:
    records = []
    for name in names:
        try:
            records.append(srd.spell(name))
        except SrdLookupError as e:
            raise error(str(e)) from e
    seen: set[str] = set()
    for r in records:
        if r["index"] in seen:
            raise error(f"{r['name']} is listed twice.")
        seen.add(r["index"])
    return records


def _check_spells(srd: Srd, ch: Character, records: list[dict], *, cantrip: bool,
                  error: type[Exception]) -> None:
    class_name = srd.cls(ch.class_index)["name"]
    top = max_spell_level(srd, ch)
    for r in records:
        if not any(c["index"] == ch.class_index for c in r["classes"]):
            raise error(f"{r['name']} isn't a {class_name} spell.")
        if cantrip and r["level"] != 0:
            raise error(f"{r['name']} is a level {r['level']} spell, not a cantrip.")
        if not cantrip and r["level"] == 0:
            raise error(f"{r['name']} is a cantrip; choose it as a cantrip, not a prepared spell.")
        if not cantrip and r["level"] > top:
            raise error(f"{r['name']} is a level {r['level']} spell; at level {ch.level} a {class_name} "
                        f"can prepare spells up to level {top}.")


def _require_caster(srd: Srd, ch: Character, error: type[Exception]) -> dict:
    if casting_ability(srd, ch) is None:
        raise error(f"{ch.name} can't cast spells as {a_or_an(srd.cls(ch.class_index)['name'])}.")
    return spellcasting_level(srd, ch)


def choose_spells(srd: Srd, ch: Character, *, cantrips: list[str], prepared: list[str],
                  spellbook: list[str] | None = None) -> Character:
    """Pick cantrips, prepared spells and (Wizards only) the spellbook. Raises CreationError."""
    row = _require_caster(srd, ch, CreationError)
    class_name = srd.cls(ch.class_index)["name"]
    cantrip_records = _lookup(srd, cantrips, CreationError)
    prepared_records = _lookup(srd, prepared, CreationError)
    _check_spells(srd, ch, cantrip_records, cantrip=True, error=CreationError)
    _check_spells(srd, ch, prepared_records, cantrip=False, error=CreationError)
    want_cantrips, want_prepared = row.get("cantrips_known", 0), row.get("prepared_spells", 0)
    if ch.order in EXTRA_CANTRIP_ORDERS:
        want_cantrips += 1
    if len(cantrip_records) != want_cantrips:
        raise CreationError(f"A level {ch.level} {class_name} knows {want_cantrips} cantrips; "
                            f"you picked {len(cantrip_records)}.")
    if len(prepared_records) != want_prepared:
        raise CreationError(f"A level {ch.level} {class_name} prepares {want_prepared} spells; "
                            f"you picked {len(prepared_records)}.")
    book: tuple[str, ...] = ()
    if ch.class_index == "wizard":
        want_book = WIZARD_STARTING_SPELLBOOK + WIZARD_SPELLS_PER_LEVEL * (ch.level - 1)
        book_records = _lookup(srd, spellbook or [], CreationError)
        _check_spells(srd, ch, book_records, cantrip=False, error=CreationError)
        if len(book_records) != want_book:
            raise CreationError(f"A level {ch.level} Wizard's spellbook holds {want_book} spells; "
                                f"you listed {len(book_records)}.")
        book = tuple(r["index"] for r in book_records)
        outside = [r["name"] for r in prepared_records if r["index"] not in book]
        if outside:
            raise CreationError(f"A Wizard prepares spells from their spellbook; {', '.join(outside)} isn't in it.")
    elif spellbook:
        raise CreationError(f"Only Wizards keep a spellbook; {a_or_an(class_name)} doesn't.")
    return replace(ch, cantrips=tuple(r["index"] for r in cantrip_records),
                   prepared_spells=tuple(r["index"] for r in prepared_records), spellbook=book)


def change_prepared(srd: Srd, ch: Character, prepared: list[str], *, occasion: str) -> Character:
    """Replace the prepared-spell list after a Long Rest or on gaining a level, within the class's swap limit."""
    if occasion not in OCCASIONS:
        raise SpellError(f"Unknown occasion '{occasion}'; use one of: {', '.join(OCCASIONS)}.")
    row = _require_caster(srd, ch, SpellError)
    class_name = srd.cls(ch.class_index)["name"]
    rules = _SWAP_RULES.get(ch.class_index, {})
    if occasion not in rules:
        when = " or ".join("after a Long Rest" if o == "long_rest" else "when you gain a level" for o in rules)
        raise SpellError(f"A {class_name} changes prepared spells only {when}.")
    records = _lookup(srd, prepared, SpellError)
    _check_spells(srd, ch, records, cantrip=False, error=SpellError)
    want = row.get("prepared_spells", 0)
    if len(records) != want:
        raise SpellError(f"A level {ch.level} {class_name} prepares {want} spells; you listed {len(records)}.")
    if ch.class_index == "wizard":
        outside = [r["name"] for r in records if r["index"] not in ch.spellbook]
        if outside:
            raise SpellError(f"A Wizard prepares spells from their spellbook; {', '.join(outside)} isn't in it.")
    new = [r["index"] for r in records]
    added = [s for s in new if s not in ch.prepared_spells]
    swaps = len(added) - max(0, len(new) - len(ch.prepared_spells))
    limit = rules[occasion]
    if limit is not None and swaps > limit:
        raise SpellError(f"A {class_name} can replace only one spell at a time; you replaced {swaps}.")
    return replace(ch, prepared_spells=tuple(new))


def learn_cantrips(srd: Srd, ch: Character, names: list[str], count: int) -> Character:
    """Add the cantrips a new level brings. Raises CreationError."""
    class_name = srd.cls(ch.class_index)["name"]
    records = _lookup(srd, names, CreationError)
    if len(records) != count:
        raise CreationError(f"At level {ch.level} a {class_name} learns a new cantrip; pass `cantrips` with {count}.")
    _check_spells(srd, ch, records, cantrip=True, error=CreationError)
    for r in records:
        if knows_cantrip(srd, ch, r["index"]):
            raise CreationError(f"{ch.name} already knows {r['name']}.")
    return replace(ch, cantrips=(*ch.cantrips, *(r["index"] for r in records)))


def dark_spell(srd: Srd, name: str) -> dict:
    """The record of a spell Black Magic may teach. Raises CreationError."""
    record = _lookup(srd, [name], CreationError)[0]
    if not any(c["index"] == "warlock" for c in record["classes"]):
        raise CreationError(f"{record['name']} isn't a Warlock spell, and Black Magic takes only those.")
    if record["index"] == "hellish-rebuke":
        raise CreationError("Hellish Rebuke is a reaction, and spells cast as reactions aren't in the game yet.")
    if record["level"] > 1:
        raise CreationError(f"{record['name']} is a level {record['level']} spell; Black Magic takes cantrips and level 1.")
    return record


def learn_dark_spells(srd: Srd, ch: Character, names) -> Character:
    """Black Magic: two cantrips and one level 1 spell from the Warlock list. Raises CreationError."""
    records = [dark_spell(srd, n) for n in names]
    if len({r["index"] for r in records}) != len(records):
        raise CreationError("You named a spell twice; Black Magic takes three different ones.")
    if sorted(r["level"] for r in records) != [0, 0, 1]:
        raise CreationError("Black Magic teaches two cantrips and one level 1 spell from the Warlock list.")
    return replace(ch, dark_spells=tuple(r["index"] for r in sorted(records, key=lambda r: r["level"])))


def swap_dark_spell(srd: Srd, ch: Character, old: str, new: str) -> Character:
    """One of the three for another of the same level, on gaining a level. Raises CreationError."""
    out = _lookup(srd, [old], CreationError)[0]
    if out["index"] not in ch.dark_spells:
        raise CreationError(f"{out['name']} isn't one of {ch.name}'s Black Magic spells.")
    into = dark_spell(srd, new)
    if into["index"] in ch.dark_spells:
        raise CreationError(f"{ch.name} already knows {into['name']}.")
    if into["level"] != out["level"]:
        kind = "a cantrip" if out["level"] == 0 else "a level 1 spell"
        raise CreationError(f"{out['name']} is {kind}, so it's swapped for another one, not {into['name']}.")
    return replace(ch, dark_spells=tuple(into["index"] if s == out["index"] else s for s in ch.dark_spells))


def cast_ritual(srd: Srd, ch: Character, spell: str) -> SpellProfile:
    """Cast a prepared Ritual spell as a ritual: 10 minutes longer, no spell slot. Out of combat only.
    A Wizard (Ritual Adept) may also cast any Ritual in the spellbook without preparing it."""
    p = spell_profile(srd, spell)
    adept = ch.class_index == "wizard" and p.index in ch.spellbook
    if p.index not in ch.prepared_spells and not adept:
        where = " or in the spellbook" if ch.class_index == "wizard" else ""
        raise SpellError(f"{p.name} is not prepared{where}, so it can't be cast as a ritual.")
    if not p.ritual:
        raise SpellError(f"{p.name} is not a ritual; it needs a spell slot.")
    return p


# Spells a class or subclass always has prepared; they don't count against the prepared limit.
_ALWAYS_PREPARED = (  # (class, subclass or None, from level, spell index)
    ("ranger", None, 1, "hunters-mark"),                 # Favored Enemy
    ("paladin", None, 2, "divine-smite"),                # Paladin's Smite
    ("paladin", "oath-of-devotion", 3, "protection-from-evil-and-good"),
    ("paladin", "oath-of-devotion", 3, "shield-of-faith"),
    ("cleric", "life-domain", 3, "aid"),
    ("cleric", "life-domain", 3, "bless"),
    ("cleric", "life-domain", 3, "cure-wounds"),
    ("cleric", "life-domain", 3, "lesser-restoration"),
    ("sorcerer", "draconic-sorcery", 3, "alter-self"),
    ("sorcerer", "draconic-sorcery", 3, "chromatic-orb"),
    ("sorcerer", "draconic-sorcery", 3, "command"),
    ("sorcerer", "draconic-sorcery", 3, "dragons-breath"),
    ("warlock", "fiend-patron", 3, "burning-hands"),
    ("warlock", "fiend-patron", 3, "command"),
    ("warlock", "fiend-patron", 3, "scorching-ray"),
    ("warlock", "fiend-patron", 3, "suggestion"),
    ("paladin", None, 5, "find-steed"),                  # Faithful Steed
    ("paladin", "oath-of-devotion", 5, "aid"),
    ("paladin", "oath-of-devotion", 5, "zone-of-truth"),
    ("cleric", "life-domain", 5, "mass-healing-word"),
    ("cleric", "life-domain", 5, "revivify"),
    ("sorcerer", "draconic-sorcery", 5, "fear"),
    ("sorcerer", "draconic-sorcery", 5, "fly"),
    ("warlock", "fiend-patron", 5, "fireball"),
    ("warlock", "fiend-patron", 5, "stinking-cloud"),
)
LAND_SPELLS = {  # Circle of the Land spells at Druid level 3, by the land chosen
    "arid": ("blur", "burning-hands", "fire-bolt"),
    "polar": ("fog-cloud", "hold-person"),
    "temperate": ("misty-step",),
    "tropical": ("acid-splash", "ray-of-sickness", "web"),
}
LAND_SPELLS_5 = {"arid": "fireball", "polar": "sleet-storm", "temperate": "lightning-bolt", "tropical": "stinking-cloud"}
EXTRA_CANTRIP_ORDERS = ("thaumaturge", "magician")


def always_prepared(srd: Srd, ch: Character) -> tuple[str, ...]:
    """Spells (and cantrips) a class or subclass always has ready; they don't count against the limits."""
    spells = [spell for cls, sub, level, spell in _ALWAYS_PREPARED
              if ch.class_index == cls and ch.level >= level and (sub is None or ch.subclass == sub)]
    if ch.subclass == "circle-of-the-land" and ch.level >= 3 and ch.land:
        spells += LAND_SPELLS[ch.land]
        if ch.level >= 5:
            spells.append(LAND_SPELLS_5[ch.land])
    if any(i == "pact-of-the-tome" for i in ch.invocations):
        spells += ch.tome_spells
    spells += _dark(ch)
    return tuple(dict.fromkeys(spells))


def knows_cantrip(srd: Srd, ch: Character, index: str) -> bool:
    return index in ch.cantrips or index in always_prepared(srd, ch)
