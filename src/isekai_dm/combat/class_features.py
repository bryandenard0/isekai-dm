"""Class features in a fight: the attack hook every feature plugs into, and per-class actions on Encounter."""
from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import SAVAGE, AttackMods, CombatAttack, require_can_act
from isekai_dm.combat.bard import BardFeatures
from isekai_dm.combat.cleric import ClericFeatures
from isekai_dm.combat.combatant import Combatant, combatant_save
from isekai_dm.combat.conditions import add_condition
from isekai_dm.combat.dread import DREAD, DreadFeatures
from isekai_dm.combat.druid import DruidFeatures
from isekai_dm.combat.grapple import GrappleFeatures
from isekai_dm.combat.hex import HEX_DICE, HEX_TYPE, hex_dice
from isekai_dm.combat.hp import apply_hit, heal
from isekai_dm.combat.iaijutsu import IaijutsuFeatures, blade_die
from isekai_dm.combat.monk import MonkFeatures, martial_arts_dice
from isekai_dm.combat.movement import GeometryFeatures, MovementFeatures
from isekai_dm.combat.paladin import SMITE_BONUS_TYPES, PaladinFeatures, creature_type
from isekai_dm.combat.pugilist import IMPROVISED, UNARMED, PugilistFeatures, fist_dice, fisticuffs_apply
from isekai_dm.combat.ranger import RangerFeatures
from isekai_dm.combat.reach import ReachFeatures
from isekai_dm.combat.rogue import RogueFeatures
from isekai_dm.combat.sorcerer import SorcererFeatures
from isekai_dm.combat.spells import PUSHABLE, _size
from isekai_dm.combat.warlock import WarlockFeatures
from isekai_dm.rules.abilities import modifier, proficiency_bonus
from isekai_dm.rules.dice import DiceExpr, roll
from isekai_dm.rules.feats import has_feat
from isekai_dm.rules.features import RESOURCES, class_specific, spend, uses_left
from isekai_dm.rules.invocations import has_invocation
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.rules.resolve import _attack_ability
from isekai_dm.srd import Srd, normalize

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Encounter

__all__ = ["AttackMods", "ClassFeatures", "attack_modifiers"]


def _damage_factor(target: Combatant, kind: str) -> float:
    if kind in target.immunities:
        return 0.0
    factor = 0.5 if kind in target.resistances else 1.0
    return factor * (2 if kind in target.vulnerabilities else 1)


def better_damage_type(target: Combatant, normal: str) -> str:
    """Sacred Weapon: Radiant when it would hurt this target more than the weapon's own type."""
    return "radiant" if _damage_factor(target, "radiant") > _damage_factor(target, normal) else normal


def _props(record: dict) -> set[str]:
    return {p["index"] for p in record.get("properties", [])}


def _is_melee(record: dict) -> bool:
    return "melee-weapons" in {c["index"] for c in record.get("equipment_categories", [])}


def attacks_per_action(srd: Srd, c: Combatant, weapon: str) -> int:
    """How many attacks the Attack action holds: two with Extra Attack, or with a Warlock's Thirsting Blade."""
    ch = c.character
    if ch is None:
        return 1
    if any(f.endswith("-extra-attack") for f in c.features):
        return 2
    pact = ch.pact_weapon is not None and normalize(weapon) == normalize(ch.pact_weapon)
    return 2 if pact and has_invocation(ch, "thirsting-blade") else 1


def attack_modifiers(enc: Encounter, srd: Srd, attacker: Combatant, target: Combatant, weapon: str, *,
                     ranged: bool, two_handed: bool, ally_adjacent: bool = False) -> AttackMods:
    """Everything an attacker's features change about one weapon attack."""
    f = attacker.features
    ch = attacker.character
    record = srd.equipment(resolve_weapon(srd, weapon).rules_index)
    props = _props(record)
    extra_parts: list[tuple[str, int]] = []
    crit_on = 20
    great_weapon = False
    advantage: list[str] = []
    extra_damage: list[tuple[str, str, str | None]] = []
    flat_damage: list[tuple[str, int]] = []
    strength = ch is not None and _attack_ability(ch, record) == "str"
    if "champion-improved-critical" in f:
        crit_on = 19
    if "sweet-science-knockout-artist" in f and record["index"] == UNARMED:
        crit_on = 19
    if "burning-fists" in attacker.effects and record["index"] == UNARMED:
        dice = "2d4" if creature_type(srd, target) in SMITE_BONUS_TYPES else "1d4"
        extra_damage.append(("Street Blessing", dice, "radiant"))
    damage_type = None
    if ch is not None and enc.sacred_weapons.get(attacker.id) == record["index"]:
        extra_parts.append(("Sacred Weapon", max(1, modifier(ch.ability_scores["cha"]))))
        normal = record["damage"]["damage_type"]["index"]
        if better_damage_type(target, normal) == "radiant":
            damage_type = "radiant"
    if (ch is not None and ch.hunters_prey == "colossus-slayer" and "hunter-hunters-prey" in f
            and record["index"] != "unarmed-strike" and target.hp < target.max_hp
            and (attacker.id, "colossus-slayer") not in enc._once_per_turn):
        extra_damage.append(("Colossus Slayer", "1d8", None))
    if enc.marks.get(attacker.id) == target.id:
        extra_damage.append(("Hunter's Mark", "1d6", "force"))
    if hex_dice(enc, attacker, target):
        extra_damage.append(("Hex", HEX_DICE, HEX_TYPE))
    if (attacker.id, target.id) in enc.vexes:
        advantage.append(f"Advantage: Vex on {target.name}.")
    if ch is not None and attacker.grappling == target.id and has_feat(srd, ch, "grappler"):
        advantage.append(f"Advantage: {attacker.name} is a Grappler, holding {target.name}.")
    if "steady-aim" in attacker.effects:
        advantage.append(f"Advantage: {attacker.name}'s Steady Aim.")
    sneak_dice = None
    if ("rogue-sneak-attack" in f and ("finesse" in props or not _is_melee(record))
            and (attacker.id, "sneak-attack") not in enc._once_per_turn):
        sa = class_specific(srd, ch).get("sneak_attack", {})
        count = sa.get("dice_count", 1) - (attacker.id in enc._cunning)       # a Cunning Strike costs one die
        sneak_dice = f"{count}d{sa.get('dice_value', 6)}"
    if "reckless" in attacker.effects and strength:
        advantage.append(f"Advantage: {attacker.name} attacks recklessly.")
    if "rage" in attacker.effects and strength:
        bonus = class_specific(srd, ch).get("rage_damage_bonus", 0)
        flat_damage.append(("Rage", bonus))
        if ("berserker-frenzy" in f and "reckless" in attacker.effects and attacker.id == enc.current
                and (attacker.id, "frenzy") not in enc._once_per_turn):
            extra_damage.append(("Frenzy", f"{bonus}d6", None))
    if ch is not None and ch.fighting_style == "archery" and not _is_melee(record):
        extra_parts.append(("Archery", 2))
    if (ch is not None and ch.fighting_style == "great-weapon-fighting" and _is_melee(record)
            and ("two-handed" in props or ("versatile" in props and two_handed))):
        great_weapon = True
    savage = (ch is not None and record["index"] != "unarmed-strike" and has_feat(srd, ch, "savage-attacker")
              and (attacker.id, "savage-attacker") not in enc._once_per_turn)
    dread = attacker.id in enc.dread_hands and record["index"] == UNARMED
    return AttackMods(extra_parts=tuple(extra_parts), crit_on=crit_on, great_weapon=great_weapon,
                      savage=savage or dread, twice=DREAD if dread else SAVAGE,
                      advantage=tuple(advantage), extra_damage=tuple(extra_damage), flat_damage=tuple(flat_damage),
                      sneak_dice=sneak_dice, ally_adjacent=ally_adjacent,
                      martial_arts=martial_arts_dice(srd, attacker, record["index"]), damage_type=damage_type,
                      weapon_die=(blade_die(srd, attacker, record["index"])
                                  or fist_dice(srd, attacker, record["index"])))


class ClassFeatures(MovementFeatures, GeometryFeatures, GrappleFeatures, IaijutsuFeatures, ReachFeatures, BardFeatures, ClericFeatures,
                    DruidFeatures, MonkFeatures, PaladinFeatures, DreadFeatures, PugilistFeatures, RangerFeatures, RogueFeatures, SorcererFeatures,
                    WarlockFeatures):
    """Per-class actions, mixed into Encounter."""

    # helpers ------------------------------------------------------------
    def _feature_user(self: Encounter, feature: str, label: str, combatant_id: str | None = None) -> Combatant:
        c = self._get(combatant_id or self.current)
        if feature not in c.features or c.character is None:
            raise ActionError(f"{c.name} doesn't have {label}.")
        return c

    def _need_uses(self: Encounter, srd: Srd, c: Combatant, key: str, amount: int = 1) -> None:
        left = uses_left(srd, c.character).get(key, 0)
        if left < amount:
            raise ActionError(f"{c.name} has no {RESOURCES[key].name} left." if left == 0 else
                              f"{c.name} has only {left} {RESOURCES[key].name} left.")

    def _once(self: Encounter, c: Combatant, key: str, label: str) -> None:
        if (c.id, key) in self._once_per_turn:
            raise ActionError(f"{label} works only once per turn.")

    # Fighter ------------------------------------------------------------
    def second_wind(self: Encounter, srd: Srd) -> str:
        c = self._feature_user("fighter-second-wind", "Second Wind")
        self._need_uses(srd, c, "second-wind")
        self.use("bonus_action")
        c.character = spend(srd, c.character, "second-wind")
        amount = roll(DiceExpr(1, 10), self.rng).total + c.character.level
        gained = heal(c, amount)
        left = uses_left(srd, c.character)["second-wind"]
        shift = ""
        if "fighter-tactical-shift" in c.features:
            shift = f" Tactical Shift: move up to {self._grant_free_move(c)} feet now without provoking."
        return f"💨 {c.name} uses Second Wind and regains {gained} HP. ({left} use{'' if left == 1 else 's'} left){shift}"

    def action_surge(self: Encounter, srd: Srd) -> str:
        c = self._feature_user("fighter-action-surge", "Action Surge")
        require_can_act(c)
        if self.turns[c.id].action:
            raise ActionError("Use your Action first; Action Surge gives you one more.")
        self._once(c, "action-surge", "Action Surge")
        self._need_uses(srd, c, "action-surge")
        c.character = spend(srd, c.character, "action-surge")
        self._once_per_turn.add((c.id, "action-surge"))
        self.turns[c.id].action = True
        return f"⚡ {c.name} surges and takes another action!"

    # Barbarian ----------------------------------------------------------
    def _check_reckless(self: Encounter, attacker: Combatant) -> None:
        if "barbarian-reckless-attack" not in attacker.features:
            raise ActionError(f"{attacker.name} doesn't have Reckless Attack.")
        if attacker.id != self.current or self.turns[attacker.id].attacks_made:
            raise ActionError("Reckless Attack is decided on your first attack roll of the turn.")

    def rage(self: Encounter, srd: Srd) -> list[str]:
        c = self._feature_user("barbarian-rage", "Rage")
        if c.id in self.rage_added:
            raise ActionError(f"{c.name} is already raging.")
        armor = c.character.armor
        if armor and "heavy-armor" in {x["index"] for x in srd.equipment(armor).get("equipment_categories", [])}:
            raise ActionError(f"{c.name} can't Rage in Heavy armor.")
        self._need_uses(srd, c, "rage")
        self.use("bonus_action")
        c.character = spend(srd, c.character, "rage")
        added = frozenset({"bludgeoning", "piercing", "slashing"}) - c.resistances
        c.resistances = c.resistances | added
        self.rage_added[c.id] = added
        self.rage_kept[c.id] = True
        c.effects.add("rage")
        left = uses_left(srd, c.character)["rage"]
        notes = [f"🔥 {c.name} enters a Rage! ({left} left)"]
        if c.id in self.concentration:  # a raging Barbarian can't maintain Concentration
            notes += self.end_concentration(c.id, f"{c.name} can't concentrate while raging.")
        return notes

    def extend_rage(self: Encounter, srd: Srd) -> str:
        c = self._get(self.current)
        if c.id not in self.rage_added:
            raise ActionError(f"{c.name} isn't raging.")
        self.use("bonus_action")
        self.rage_kept[c.id] = True
        return f"{c.name} keeps the Rage burning."

    def end_rage(self: Encounter, combatant_id: str, reason: str = "") -> list[str]:
        c = self.combatants[combatant_id]
        added = self.rage_added.pop(combatant_id, None)
        self.rage_kept.pop(combatant_id, None)
        if added is None:
            return []
        c.resistances = c.resistances - added
        c.effects.discard("rage")
        return ([reason] if reason else []) + [f"{c.name}'s Rage ends."]

    # Rogue --------------------------------------------------------------
    def _cunning_action(self: Encounter, what: str = "") -> None:
        c = self._get(self.current)
        if c.kind == "monster" and what in ("disengage", "hide") and _has_bonus_action(srd_for(c), c, "Nimble Escape"):
            return  # a goblin's Nimble Escape: Disengage or Hide as a Bonus Action
        if what == "hide" and "school-of-silence-quiet-steps" in c.features:
            return
        if "rogue-cunning-action" not in c.features:
            raise ActionError(f"{c.name} doesn't have Cunning Action, so this takes an Action.")

    def steady_aim(self: Encounter) -> str:
        c = self._feature_user("rogue-steady-aim", "Steady Aim")
        if self.turns[c.id].moved:
            raise ActionError(f"{c.name} has already moved this turn, so can't take Steady Aim.")
        self.use("bonus_action")
        self.turns[c.id].movement = 0
        self._once_per_turn.add((c.id, "steady-aim"))
        c.effects.add("steady-aim")
        return f"🎯 {c.name} takes Steady Aim."

    def fast_hands(self: Encounter, srd: Srd, dc: int):
        c = self._feature_user("thief-fast-hands", "Fast Hands")
        self.use("bonus_action")
        return self._skill_check(srd, c, "dex", "sleight-of-hand", dc)

    # Weapon Mastery -----------------------------------------------------
    def _weapon_mastery(self: Encounter, srd: Srd, attacker: Combatant, target: Combatant,
                        result: CombatAttack) -> CombatAttack:
        """Apply the weapon's mastery property if the attacker has mastered that weapon."""
        ch = attacker.character
        grabbed = result.weapon_index == IMPROVISED and fisticuffs_apply(srd, attacker)   # anything at hand saps
        if ch is None or (result.weapon_index not in ch.weapon_masteries and not grabbed):
            return result
        record = srd.equipment(result.weapon_index)
        mastery = "sap" if grabbed else (record.get("mastery") or {}).get("index")
        a, t = attacker.name, target.name
        notes: list[str] = []
        dealt = result.damage is not None and result.damage.taken > 0
        if mastery == "sap" and result.hit:
            target.effects.add("sapped")
            self.saps[target.id] = attacker.id
            notes.append(f"Sap: {t} has Disadvantage on its next attack.")
        elif mastery == "vex" and result.hit and dealt:
            self.vexes[(attacker.id, target.id)] = attacker.id != self.current
            notes.append(f"Vex: {a} has Advantage on the next attack against {t}.")
        elif mastery == "topple" and result.hit and not target.dead:
            dc = 8 + result.ability_mod + proficiency_bonus(ch.level)
            save = combatant_save(target, "con", dc, self.rng)
            shown = "automatically fails" if save.auto_fail else f"saves {save.total} vs DC {dc}"
            if save.success:
                notes.append(f"Topple: {t} {shown} and stays up.")
            else:
                fell, why = add_condition(target, "prone")
                notes.append(f"Topple: {t} {shown} and falls Prone." if fell else f"Topple: {why}")
            if attacker.id in self.rage_added and attacker.id == self.current and target.side != attacker.side:
                self.rage_kept[attacker.id] = True  # forcing an enemy to save on your turn extends the Rage
        elif mastery == "graze" and not result.hit and result.ability_mod > 0:
            kind = record["damage"]["damage_type"]["index"]
            report = apply_hit(target, [(result.ability_mod, kind)], nonlethal=self.nonlethal)
            notes.append(f"Graze: {t} takes {report.taken} {kind} damage.")
            return replace(result, damage=report, notes=result.notes + tuple(notes))
        elif mastery == "push" and result.hit:
            if self.board is not None and _size(srd, target) in PUSHABLE:
                notes.append(f"Push: {self.push(target.id, attacker.id, 10)}")
            else:
                notes.append(f"Push: {a} can push {t} up to 10 feet away (if it's Large or smaller).")
        elif mastery == "slow" and result.hit and dealt:
            target.effects.add("slowed")
            self.slows[target.id] = attacker.id
            notes.append(f"Slow: {t}'s Speed drops by 10 feet until the start of {a}'s next turn.")
        return replace(result, notes=result.notes + tuple(notes)) if notes else result

    def cleave(self: Encounter, srd: Srd, target_id: str, weapon: str) -> CombatAttack:
        """Cleave: after a hit with a mastered Cleave weapon this turn, attack a different creature once."""
        attacker = self._get(self.current)
        target = self._get(target_id)
        index = resolve_weapon(srd, weapon).rules_index
        ch = attacker.character
        if ch is None or index not in ch.weapon_masteries or mastery_of_index(srd, index) != "cleave":
            raise ActionError(f"{attacker.name} hasn't mastered a Cleave weapon called {weapon}.")
        self._once(attacker, "cleave", "Cleave")
        hits = [tid for tid, w, hit in self._turn_attacks.get(attacker.id, []) if w == index and hit]
        if not hits:
            raise ActionError("Cleave needs a hit with that weapon this turn first.")
        if target.id in hits:
            raise ActionError("Cleave must target a different creature.")
        if self.board is not None:
            first = self.combatants[hits[-1]]
            if self.board.distance_between(first.id, target.id) > 5:
                raise ActionError(f"Cleave's second target must be within 5 feet of {first.name}.")
        geo = {"within_5ft": True, "ranged": False, **self._board_kwargs(srd, attacker, target, weapon, False)}
        self._once_per_turn.add((attacker.id, "cleave"))
        return self._resolve_attack(srd, attacker, target, weapon, **geo,
                                    add_ability_to_damage=False, attack_action=False)

    def offhand_attack(self: Encounter, srd: Srd, target_id: str, weapon: str, *, within_5ft: bool = True,
                       ranged: bool = False) -> CombatAttack:
        """The Light property's extra attack: a Bonus Action, or part of the Attack action with Nick."""
        attacker = self._get(self.current)
        target = self._get(target_id)
        index = resolve_weapon(srd, weapon).rules_index
        if "light" not in _props(srd.equipment(index)):
            raise ActionError(f"{weapon} isn't a Light weapon, so it can't make the off-hand attack.")
        light_before = {w for _, w, _ in self._turn_attacks.get(attacker.id, [])
                        if w and "light" in _props(srd.equipment(w))}
        if not light_before:
            raise ActionError("An off-hand attack needs an earlier attack this turn with a Light weapon.")
        if not light_before - {index}:
            raise ActionError("The off-hand attack needs a different Light weapon from the first one.")
        if (attacker.id, "light-extra") in self._once_per_turn:
            raise ActionError("The Light property gives only one extra attack per turn.")
        require_can_act(attacker)
        geo = {"within_5ft": within_5ft, "ranged": ranged, **self._board_kwargs(srd, attacker, target, weapon, ranged)}
        ch = attacker.character
        nick = (ch is not None and (attacker.id, "nick") not in self._once_per_turn
                and any(w in ch.weapon_masteries and mastery_of_index(srd, w) == "nick" for w in light_before | {index}))
        if nick:
            self._once_per_turn.add((attacker.id, "nick"))
        else:
            self.use("bonus_action")
        self._once_per_turn.add((attacker.id, "light-extra"))
        add_mod = ch is not None and ch.fighting_style == "two-weapon-fighting"
        return self._resolve_attack(srd, attacker, target, weapon, add_ability_to_damage=add_mod, attack_action=False,
                                    **geo)


def mastery_of_index(srd: Srd, index: str) -> str | None:
    return (srd.equipment(index).get("mastery") or {}).get("index")


def srd_for(c):
    """The SRD for a combatant's stat block (the cached default data)."""
    from isekai_dm.srd import load_srd

    return load_srd()


def _has_bonus_action(srd, c, name: str) -> bool:
    return any(a.get("name") == name for a in (srd.monster(c.monster_index) or {}).get("bonus_actions", []))
