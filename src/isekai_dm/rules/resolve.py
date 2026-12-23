"""Resolve ability checks, saving throws and weapon attacks, keeping a breakdown for teaching tips."""
from __future__ import annotations

from dataclasses import dataclass, replace

from isekai_dm.rules import gear
from isekai_dm.rules.abilities import ABILITY_NAMES, modifier, normalize_ability, proficiency_bonus
from isekai_dm.rules.character import Character
from isekai_dm.rules.dice import DiceExpr, Rng, RollMode, RollResult, best_roll, parse, roll
from isekai_dm.rules.items import item_name, plus
from isekai_dm.rules.reskins import WeaponRef, base_weapon, resolve_weapon
from isekai_dm.srd import Srd, normalize

EXPERTISE = "Expertise"
JACK_OF_ALL_TRADES = "Jack of All Trades"
THAUMATURGE_SKILLS = ("arcana", "religion")
MAGICIAN_SKILLS = ("arcana", "nature")


def _check_feature_parts(ch: Character, ability: str, skill_index: str | None) -> list[tuple[str, int]]:
    """Proficiency, Expertise, Jack of All Trades (Bard 2+) and Thaumaturge parts of an ability check."""
    parts: list[tuple[str, int]] = []
    pb = proficiency_bonus(ch.level)
    if skill_index and skill_index in ch.skill_proficiencies:
        parts.append((PROFICIENCY, pb))
        if skill_index in ch.expertise:
            parts.append((EXPERTISE, pb))
    elif skill_index and ch.class_index == "bard" and ch.level >= 2:
        parts.append((JACK_OF_ALL_TRADES, pb // 2))
    if ch.order == "thaumaturge" and ability == "int" and skill_index in THAUMATURGE_SKILLS:
        parts.append(("Thaumaturge", max(1, modifier(ch.ability_scores["wis"]))))
    if ch.order == "magician" and ability == "int" and skill_index in MAGICIAN_SKILLS:
        parts.append(("Magician", max(1, modifier(ch.ability_scores["wis"]))))
    if ch.subclass == "piss-and-vinegar" and skill_index == "intimidation":
        parts.append(("Bad Attitude", max(1, modifier(ch.ability_scores["str"]))))
    return parts + list(gear.luck(ch))

PROFICIENCY = "Proficiency"


@dataclass(frozen=True)
class CheckResult:
    kind: str  # "check" | "save"
    ability: str
    skill: str | None
    dc: int
    roll: RollResult
    bonus: int
    total: int
    success: bool
    parts: tuple[tuple[str, int], ...]
    notes: tuple[str, ...] = ()  # teaching tips and other lines to show with the check


@dataclass(frozen=True)
class AttackResult:
    weapon: WeaponRef
    roll: RollResult
    attack_bonus: int
    target_ac: int
    hit: bool
    critical: bool
    damage: int
    damage_roll: RollResult | None
    damage_type: str
    parts: tuple[tuple[str, int], ...]
    extra: tuple[tuple[str, int, str], ...] = ()  # (label, damage, damage type) added on a hit
    rescue: int = 0  # Bardic Inspiration added after a miss (0 = none used)
    savage: tuple[int, int] | None = None  # Savage Attacker: the weapon dice of both rolls
    mirrored: int = 0  # Mirror Wound: what a Critical Hit's extra dice rolled, when it became an ordinary hit


def _d20(rng: Rng, mode: RollMode) -> RollResult:
    return roll(DiceExpr(1, 20), rng, mode)


RESCUE = "Bardic Inspiration"


def rescue_roll(rescue_die: str | None, rng: Rng) -> int:
    """Roll a held Bardic Inspiration die (e.g. "1d6"); 0 when there is none."""
    return roll(parse(rescue_die), rng).total if rescue_die else 0


def _resolve(kind: str, ability: str, skill: str | None, dc: int, parts: list[tuple[str, int]],
             rng: Rng, mode: RollMode, rescue_die: str | None = None) -> CheckResult:
    """`rescue_die`: rolled and added only if the test failed (Bardic Inspiration)."""
    d20 = _d20(rng, mode)
    bonus = sum(v for _, v in parts)
    total = d20.total + bonus
    if total < dc and rescue_die:
        n = rescue_roll(rescue_die, rng)
        parts = [*parts, (RESCUE, n)]
        bonus, total = bonus + n, total + n
    return CheckResult(kind, ability, skill, dc, d20, bonus, total, total >= dc, tuple(parts))


def saving_throw(ch: Character, ability: str, *, dc: int, rng: Rng, mode: RollMode = RollMode.NORMAL,
                 extra_parts: tuple[tuple[str, int], ...] = ()) -> CheckResult:
    ability = normalize_ability(ability)
    parts = [(ABILITY_NAMES[ability], modifier(ch.ability_scores[ability]))]
    if ability in ch.save_proficiencies:
        parts.append((PROFICIENCY, proficiency_bonus(ch.level)))
    parts.extend(gear.save_parts(ch))
    parts.extend(extra_parts)
    return _resolve("save", ability, None, dc, parts, rng, mode)


def ability_check(srd: Srd, ch: Character, ability: str, *, dc: int, rng: Rng, skill: str | None = None,
                  mode: RollMode = RollMode.NORMAL, extra_parts: tuple[tuple[str, int], ...] = (),
                  rescue_die: str | None = None) -> CheckResult:
    ability = normalize_ability(ability)
    skill_index = srd.skill(skill)["index"] if skill else None
    parts = [(ABILITY_NAMES[ability], modifier(ch.ability_scores[ability]))]
    parts.extend(_check_feature_parts(ch, ability, skill_index))
    parts.extend(extra_parts)
    return _resolve("check", ability, skill_index, dc, parts, rng, mode, rescue_die)


def _categories(record: dict) -> set[str]:
    return {c["index"] for c in record.get("equipment_categories", [])}


def _properties(record: dict) -> set[str]:
    return {p["index"] for p in record.get("properties", [])}


def _attack_ability(ch: Character, record: dict) -> str:
    if "finesse" in _properties(record):
        return max(("str", "dex"), key=lambda a: ch.ability_scores[a])
    if "ranged-weapons" in _categories(record):
        return "dex"
    return "str"


def attack_ability(srd: Srd, ch: Character, weapon: str) -> str:
    """The ability a character attacks with, by weapon name: Charisma for a pact weapon, Dexterity for a Monk's."""
    record = srd.equipment(resolve_weapon(srd, weapon).rules_index)
    best = [_attack_ability(ch, record)]
    if ch.pact_weapon and resolve_weapon(srd, ch.pact_weapon).rules_index == record["index"]:
        best.append("cha")
    if ch.class_index == "monk" and "ranged-weapons" not in _categories(record):
        best.append("dex")
    return max(best, key=lambda a: ch.ability_scores[a])


def _is_proficient(ch: Character, record: dict) -> bool:
    if record["index"] == "unarmed-strike":
        return True
    if f"{record['index']}s" in ch.weapon_proficiencies:
        return True
    by_category = _categories(record) & {"simple-weapons", "martial-weapons"}
    return bool(by_category & ch.weapon_proficiencies) and not record.get("special_training")


def _average(dice_text: str) -> float:
    text = dice_text.strip()
    if text.isdigit():
        return float(text)
    d = parse(text)
    return d.count * (d.sides + 1) / 2 + d.modifier


def _great_weapon(r: RollResult) -> RollResult:
    """Great Weapon Fighting: a 1 or 2 on a damage die counts as a 3."""
    kept = tuple(max(v, 3) for v in r.kept)
    return replace(r, kept=kept, total=sum(kept) + r.modifier)


def weapon_attack(srd: Srd, ch: Character, weapon: str, *, target_ac: int, rng: Rng,
                  mode: RollMode = RollMode.NORMAL, two_handed: bool = False,
                  extra_parts: tuple[tuple[str, int], ...] = (), auto_crit: bool = False, crit_on: int = 20,
                  great_weapon: bool = False, savage: bool = False, add_ability_to_damage: bool = True,
                  extra_damage: tuple[tuple[str, str, str | None], ...] = (),
                  flat_damage: tuple[tuple[str, int], ...] = (),
                  martial_arts: str | None = None, damage_type: str | None = None,
                  rescue_die: str | None = None, attack_hook=None, weapon_die: str | None = None,
                  max_damage: bool = False, d20_hook=None, crit_hook=None,
                  sure: frozenset[int] = frozenset(), no_crit: bool = False) -> AttackResult:
    """One weapon attack. `extra_damage` (label, dice, type or None for the weapon's type) and `flat_damage`
    (label, n, the weapon's type) are added on a hit; extra dice double on a Critical Hit. `weapon_die` replaces the
    weapon's own damage die if it's better (an Iai Blade, a Pugilist's fists). `max_damage`: every damage die shows its
    highest number (a Haymaker), the doubled ones too. `sure`: d20 numbers that always hit. `d20_hook(d20, lands, again)`
    may change the roll; `crit_hook()` may make a Critical Hit an ordinary one, and `no_crit` (Adamantine Armor) always
    does. A magic weapon's bonus counts only while the character holds it."""
    def cast(e: DiceExpr, extra_dice: int) -> RollResult:
        return best_roll(e, extra_dice) if max_damage else roll(e, rng, extra_dice=extra_dice)

    held = gear.wielded(srd, ch, weapon)
    weapon = item_name(srd, held) if held else base_weapon(weapon)
    ref = resolve_weapon(srd, weapon)
    record = srd.equipment(ref.rules_index)
    magic = plus(held) if held else 0
    archer = gear.bow_bonus(ch, ref.rules_index)
    if magic:
        extra_parts, flat_damage = (*extra_parts, (gear.MAGIC_WEAPON, magic)), (*flat_damage, (gear.MAGIC_WEAPON, magic))
    if archer:
        flat_damage = (*flat_damage, ("Bracers of Archery", 2))
    if held and held.key == "vicious-weapon":
        extra_damage = (*extra_damage, ("Vicious", "2d6", None))
    ability = _attack_ability(ch, record)
    if martial_arts:  # Dexterous Attacks: Dexterity instead of Strength
        ability = max(("str", "dex"), key=lambda a: ch.ability_scores[a])
    pact = ch.pact_weapon is not None and normalize(weapon) == normalize(ch.pact_weapon)
    if pact and ch.ability_scores["cha"] > ch.ability_scores[ability]:  # Pact of the Blade: Charisma if higher
        ability = "cha"
    ability_mod = modifier(ch.ability_scores[ability])
    parts = [(ABILITY_NAMES[ability], ability_mod)]
    if pact or archer or _is_proficient(ch, record):
        parts.append((PROFICIENCY, proficiency_bonus(ch.level)))
    parts.extend(extra_parts)
    attack_bonus = sum(v for _, v in parts)

    d20 = _d20(rng, mode)

    def lands(r: RollResult) -> bool:
        return r.natural >= crit_on or r.natural in sure or (r.natural != 1 and r.total + attack_bonus >= target_ac)
    if d20_hook is not None:
        d20 = d20_hook(d20, lands, lambda: _d20(rng, mode))
    natural = d20.natural
    hit = lands(d20)
    rescue = 0
    if not hit and natural != 1 and rescue_die:  # Bardic Inspiration after a miss
        rescue = rescue_roll(rescue_die, rng)
        parts.append((RESCUE, rescue))
        attack_bonus += rescue
        hit = d20.total + attack_bonus >= target_ac
    if hit and natural < crit_on and natural not in sure and attack_hook is not None:  # Cutting Words can't undo an automatic hit
        new_total = attack_hook(d20.total + attack_bonus)
        attack_bonus += new_total - (d20.total + attack_bonus)
        hit = natural >= crit_on or d20.total + attack_bonus >= target_ac
    critical = hit and (natural >= crit_on or auto_crit) and not no_crit
    undone = critical and crit_hook is not None and crit_hook()
    critical = critical and not undone
    mirrored = 0

    damage_info = record["damage"]
    if two_handed and record.get("two_handed_damage"):
        damage_info = record["two_handed_damage"]
    damage_type = damage_type or (ch.pact_damage if pact else None) or damage_info["damage_type"]["index"]
    for die in (martial_arts, weapon_die):
        if die and _average(die) > _average(str(damage_info["damage_dice"])):
            damage_info = {**damage_info, "damage_dice": die}
    damage_mod = ability_mod if add_ability_to_damage else min(0, ability_mod)
    damage_roll = None
    twice = None
    damage = 0
    extra: list[tuple[str, int, str]] = []
    if hit:
        dice_text = str(damage_info["damage_dice"]).strip()
        if dice_text.isdigit():  # flat damage (Blowgun: 1); a critical has no dice to double
            damage = max(0, int(dice_text) + damage_mod)
        else:
            base = parse(dice_text)
            expr = DiceExpr(base.count, base.sides, base.modifier + damage_mod)
            rolls = [cast(expr, base.count if critical else 0) for _ in range(2 if savage and not max_damage else 1)]
            if great_weapon:
                rolls = [_great_weapon(r) for r in rolls]
            damage_roll = max(rolls, key=lambda r: r.total)
            if len(rolls) == 2:
                twice = tuple(r.total - expr.modifier for r in rolls)
            damage = max(0, damage_roll.total)
        for label, dice, kind in extra_damage:
            e = parse(dice)
            extra.append((label, cast(e, e.count if critical else 0).total, kind or damage_type))
        if undone:                                   # what the extra dice would have added
            more = [] if dice_text.isdigit() else [base]
            mirrored = sum(roll(DiceExpr(e.count, e.sides), rng).total
                           for e in (*more, *(parse(d) for _, d, _ in extra_damage)))
        extra.extend((label, n, damage_type) for label, n in flat_damage)
    return AttackResult(ref, d20, attack_bonus, target_ac, hit, critical, damage, damage_roll,
                        damage_type, tuple(parts), tuple(extra), rescue, twice, mirrored)
