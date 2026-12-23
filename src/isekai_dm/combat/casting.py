"""Casting for any creature: the numbers a spell uses, from the character sheet or the stat block, and a monster casting
the spells its stat block lists. Mixed into Encounter."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from isekai_dm.combat.blessings import BOONS
from isekai_dm.combat.combatant import Combatant, stat_block
from isekai_dm.combat.reach import possessive
from isekai_dm.rules import gear
from isekai_dm.rules.abilities import modifier, proficiency_bonus
from isekai_dm.rules.spellcasting import SpellError, casting_ability, spell_ability
from isekai_dm.srd import Srd
from isekai_dm.srd.spell_profiles import SpellProfile, projectile_count, spell_profile

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Encounter
    from isekai_dm.combat.spells import SpellResult

ITEM_NUMBERS, ITEM_NUMBERS_3 = (13, 5), (15, 7)      # SRD: a scroll's save DC and attack bonus, up to level 2 and at 3

# The spells a monster may cast in a fight, each with the one sentence the thread sees
MONSTER_SPELLS = {
    "bless": "Up to three creatures add 1d4 to every attack roll and saving throw while the caster concentrates.",
    "command": "On a failed save, the target grovels on its next turn: it falls Prone and the turn ends.",
    "cone-of-cold": "Everyone in the cone takes Cold damage, or half with a Constitution save.",
    "entangle": "Vines Restrain whoever fails a Strength save. An action and an Athletics check breaks free.",
    "fireball": "Everyone in the blast takes Fire damage, or half with a Dexterity save.",
    "healing-word": "A word heals one creature from a distance.",
    "hold-person": "On a failed save, the target is Paralyzed. It saves again at the end of each of its turns.",
    "hypnotic-pattern": "Whoever fails the save stands dazed until they take damage.",
    "invisibility": "The creature is Invisible until it attacks, deals damage or casts a spell.",
    "magic-missile": "Darts of force that never miss.",
    "ray-of-sickness": "A hit deals Poison damage and leaves the target Poisoned.",
    "sleep": "Whoever fails the save is Incapacitated, then may fall asleep. Damage or an ally's action wakes them.",
    "spirit-guardians": "Foes within 15 feet move at half Speed and take Radiant damage, or half with a Wisdom save.",
    "spiritual-weapon": "A floating weapon strikes now, and again as a Bonus Action while the caster concentrates.",
    "thunderwave": "Everyone in the wave takes Thunder damage and is pushed 10 feet, or half and no push with a save.",
}


@dataclass(frozen=True)
class CastingNumbers:
    dc: int
    attack_bonus: int
    modifier: int
    level: int      # a character's level, which cantrips grow with; 1 for a monster


@dataclass(frozen=True)
class MonsterSpell:
    index: str
    level: int              # the level it's cast at
    casting: str            # "action" | "bonus_action"
    uses_key: str | None    # spells that share their uses share a key; None: at will
    self_only: bool = False


def _entries(srd: Srd, c: Combatant):
    """(the action, its casting, "action" or "bonus_action", the spell) for every spell in the stat block."""
    block = stat_block(srd, c)
    for section, casting in (("actions", "action"), ("bonus_actions", "bonus_action")):
        for act in block.get(section) or []:
            for s in (act.get("spellcasting") or {}).get("spells", []):
                yield act, act["spellcasting"], casting, s


def _index(srd: Srd, name: str) -> str:
    return srd.spell(name)["index"]


def _daily(usage: dict | None) -> int | None:
    return usage.get("times", 1) if usage and usage.get("type") == "per day" else None


def casting_numbers(srd: Srd, caster: Combatant, spell: str, item_level: int | None = None) -> CastingNumbers:
    """The save DC, attack bonus, ability modifier and level this creature casts `spell` with. `item_level`: from a wand
    or a scroll, whose own DC and attack bonus count."""
    ch = caster.character
    if ch is not None:
        ability = spell_ability(srd, ch, spell) or casting_ability(srd, ch)
        if item_level is not None:
            dc, hit = ITEM_NUMBERS if item_level < 3 else ITEM_NUMBERS_3
            mod = modifier(ch.ability_scores[ability]) if ability else 0
            return CastingNumbers(dc, hit + gear.spell_attack_bonus(ch), mod, ch.level)
        if ability is None:
            raise SpellError(f"{ch.name} can't cast spells.")
        mod, pb = modifier(ch.ability_scores[ability]), proficiency_bonus(ch.level)
        return CastingNumbers(8 + mod + pb, mod + pb + gear.spell_attack_bonus(ch), mod, ch.level)
    for _, casting, _, s in _entries(srd, caster):
        if _index(srd, s["name"]) == spell:
            mod = modifier(caster.ability_scores[casting["ability"]["index"]])
            pb = stat_block(srd, caster).get("proficiency_bonus", 2)
            return CastingNumbers(casting.get("dc") or 8 + mod + pb, casting.get("modifier") or mod + pb, mod, 1)
    raise SpellError(f"{caster.name} doesn't cast that.")


def monster_spells(srd: Srd, c: Combatant) -> list[MonsterSpell]:
    """The spells this monster can cast in a fight, in the stat block's order."""
    out = []
    for act, _, casting, s in _entries(srd, c) if c.monster_index else ():
        index = _index(srd, s["name"])
        if index not in MONSTER_SPELLS:
            continue
        key = act["name"] if _daily(act.get("usage")) else index if _daily(s.get("usage")) else None
        out.append(MonsterSpell(index, s.get("level") or 0, casting, key,
                                (s.get("notes") or "").startswith("Self only")))
    return out


def full_uses(srd: Srd, c: Combatant) -> dict[str, int]:
    return {key: n for act, _, _, s in _entries(srd, c)
            for key, n in ((act["name"], _daily(act.get("usage"))), (_index(srd, s["name"]), _daily(s.get("usage"))))
            if n is not None}


def uses_left_today(srd: Srd, c: Combatant, s: MonsterSpell) -> bool:
    if s.uses_key is None:
        return True
    return (full_uses(srd, c) if c.spell_uses is None else c.spell_uses).get(s.uses_key, 0) > 0


# A species trait -> the conditions it gives Advantage against
STEADY_TRAITS = {"fey-ancestry": ("Fey Ancestry", "charmed"), "brave": ("Brave", "frightened"),
                 "dwarven-resilience": ("Dwarven Resilience", "poisoned")}


def spell_save_edges(srd: Srd, target: Combatant, p: SpellProfile) -> tuple[tuple[str, ...], bool]:
    """What the target has going for it on a save against this spell: (reasons for Advantage, whether it succeeds
    without rolling)."""
    whose = possessive(target.name)
    traits: set[str] = set()
    if target.character is not None:
        traits = {t["index"] for t in (srd.species(target.character.species_index) or {}).get("traits", [])}
    why = [f"{whose} {name}" for key, (name, cond) in STEADY_TRAITS.items()
           if key in traits and cond in p.conditions_on_fail]
    if "gnomish-cunning" in traits and p.save_ability in ("int", "wis", "cha"):
        why.append(f"{whose} Gnomish Cunning")
    if target.monster_index and any(a["name"] == "Magic Resistance"
                                    for a in stat_block(srd, target).get("special_abilities") or []):
        why.append(f"{whose} Magic Resistance")
    sleepless = p.index == "sleep" and ("trance" in traits or "exhaustion" in target.condition_immunities)
    return tuple(why), sleepless


class MonsterCasting:
    def monster_cast(self: Encounter, srd: Srd, spell: str, *, targets: list[str] | None = None, at: str | None = None,
                     aim: str | None = None) -> SpellResult:
        """The acting monster casts a spell from its stat block. Every check runs before anything is spent."""
        from isekai_dm.combat.area_spells import ZONE_SPELLS
        from isekai_dm.combat.reactions import counterspell
        from isekai_dm.combat.spells import SpellResult
        c = self.actor
        p = spell_profile(srd, spell)
        s = next((x for x in monster_spells(srd, c) if x.index == p.index), None)
        if s is None:
            raise SpellError(f"{c.name} doesn't cast {p.name}.")
        again = self._strikes_again(c, p, None, None)
        if not again and not uses_left_today(srd, c, s):
            raise SpellError(f"{c.name} has no {p.name} left today.")
        named = [c.id] if s.self_only else list(targets or [])
        area = zone = None
        if p.area is not None and p.kind == "save" and self.board is not None:
            squares, origin, aimed = self._place_area(srd, c, p, at=at, aim=aim, range_ft=self._spell_range(c, p))
            caught = self._area_catch(c, p, squares, origin, aimed)
            named = self._area_targets(c, p, caught, named)
            area = (caught, *self._area_save_cover(p, caught, named))
            zone = (squares, origin) if p.index in ZONE_SPELLS else None
        elif p.index in BOONS:
            named = self._boon_targets(c, p, named, s.level)
        elif p.kind in ("attack", "save", "heal", "auto_damage"):
            if not named:
                raise SpellError(f"{p.name} needs a target.")
            most = (projectile_count(p, slot_level=s.level, character_level=1) if p.kind in ("attack", "auto_damage")
                    else p.max_targets and p.max_targets + p.per_slot_targets * max(0, s.level - p.level))
            if most is not None and len(named) > most:
                raise SpellError(f"{p.name} can target at most {most} here; {len(named)} were named.")
        resolved = [self._get(t) for t in named]
        if again:
            self._weapon_ready(c, p, named)
        lines = self._spell_lines(srd, c, p, resolved if area is None else [], self._spell_range(c, p), False)
        self.use(s.casting, c.id)
        answer, stopped = ([], False) if again else counterspell(self, srd, c, s.level)
        if stopped:                       # the action is gone, but not the use for the day
            return SpellResult(c.id, p, s.level, (), None, False, None, (*answer, *self._shows_itself(c.id)), None,
                               innate=True)
        if s.uses_key is not None and not again:
            c.spell_uses = full_uses(srd, c) if c.spell_uses is None else dict(c.spell_uses)
            c.spell_uses[s.uses_key] -= 1
        return self._spell_lands(srd, c, p, resolved, s.level, lines, area=area, zone=zone, paid=answer, again=again,
                                 innate=True)
