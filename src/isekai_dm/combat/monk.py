"""Monk features in a fight: Martial Arts, Focus, Uncanny Metabolism, Deflect Attacks, Open Hand Technique."""
from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import CombatAttack, require_can_act
from isekai_dm.combat.combatant import Combatant, combatant_save
from isekai_dm.combat.conditions import add_condition, effective_speed
from isekai_dm.combat.hp import apply_hit, heal
from isekai_dm.rules.abilities import modifier, proficiency_bonus
from isekai_dm.rules.dice import DiceExpr, parse, roll
from isekai_dm.rules.features import class_specific, spend, uses_left
from isekai_dm.srd import Srd

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Encounter


def _categories(record: dict) -> set[str]:
    return {c["index"] for c in record.get("equipment_categories", [])}


def is_monk_weapon(record: dict) -> bool:
    """Unarmed Strike, Simple Melee weapons, and Martial Melee weapons with the Light property."""
    if record["index"] == "unarmed-strike":
        return True
    cats = _categories(record)
    light = any(p["index"] == "light" for p in record.get("properties", []))
    return "simple-melee-weapons" in cats or ("martial-melee-weapons" in cats and light)


def martial_arts_applies(c: Combatant) -> bool:
    ch = c.character
    return "monk-martial-arts" in c.features and ch is not None and ch.armor is None and not ch.shield


def martial_arts_die(srd: Srd, c: Combatant) -> str:
    return f"1d{class_specific(srd, c.character).get('martial_arts_die', 6)}"


def martial_arts_dice(srd: Srd, c: Combatant, weapon_index: str) -> str | None:
    """The Martial Arts die for this attack, or None when Martial Arts doesn't apply."""
    if not martial_arts_applies(c) or not is_monk_weapon(srd.equipment(weapon_index)):
        return None
    return martial_arts_die(srd, c)


class MonkFeatures:
    """Monk actions, mixed into Encounter (through ClassFeatures)."""

    def _martial_artist(self: Encounter, srd: Srd) -> Combatant:
        c = self._get(self.current)
        if not martial_arts_applies(c):
            raise ActionError(f"{c.name} can't use Martial Arts now (it needs a Monk with no armor or Shield).")
        used = {w for _, w, _ in self._turn_attacks.get(c.id, []) if w}
        if any(not is_monk_weapon(srd.equipment(w)) for w in used):
            raise ActionError(f"{c.name} can't use Martial Arts after attacking with a non-Monk weapon this turn.")
        return c

    def _deflect_ready(self: Encounter, srd: Srd, target: Combatant, redirect_to: str | None, *, melee: bool):
        """Check before the attack roll that the target can Deflect; return the damage hook."""
        if "monk-deflect-attacks" not in target.features:
            raise ActionError(f"{target.name} doesn't have Deflect Attacks.")
        if not self.may_react(target.id):
            raise ActionError(f"{target.name} has already used their reaction.")
        require_can_act(target)
        if redirect_to is not None:
            foe = self._get(redirect_to)
            if foe.id == target.id:
                raise ActionError(f"{target.name} can't redirect the blow at herself.")
            if foe.dead or foe.hp == 0:
                raise ActionError(f"{foe.name} is already down; choose another creature to redirect at.")
        return deflect_hook(self, srd, target, redirect_to=redirect_to, melee=melee)

    def bonus_unarmed_strike(self: Encounter, srd: Srd, target_id: str) -> CombatAttack:
        """Martial Arts: an Unarmed Strike as a Bonus Action."""
        c = self._martial_artist(srd)
        target = self._get(target_id)
        require_can_act(c)
        geo = {"within_5ft": True, "ranged": False, **self._board_kwargs(srd, c, target, "Unarmed Strike")}
        self.use("bonus_action")
        return self._resolve_attack(srd, c, target, "Unarmed Strike", attack_action=False, **geo)

    # Focus --------------------------------------------------------------
    def _focus_user(self: Encounter, srd: Srd, label: str, points: int) -> Combatant:
        c = self._feature_user("monk-monks-focus", label)
        require_can_act(c)
        if points:
            self._need_uses(srd, c, "focus", points)
        return c

    def flurry_of_blows(self: Encounter, srd: Srd, targets: list[str],
                        technique: str | None = None) -> list[CombatAttack]:
        """1 Focus Point: two Unarmed Strikes as a Bonus Action (Open Hand Technique on each hit)."""
        c = self._focus_user(srd, "Flurry of Blows", 1)
        if not 1 <= len(targets) <= 2:
            raise ActionError("Flurry of Blows strikes 1 or 2 targets.")
        if technique is not None:
            if "open-hand-technique" not in c.features:
                raise ActionError(f"{c.name} doesn't know the Open Hand Technique.")
            if technique not in OPEN_HAND_TECHNIQUES:
                raise ActionError("Choose an Open Hand Technique: addle, push or topple.")
        foes = [self._get(t) for t in targets]
        if all(f.dead or f.hp == 0 for f in foes):
            raise ActionError("Every target of the Flurry of Blows is already down.")
        geos = {f.id: {"within_5ft": True, "ranged": False, **self._board_kwargs(srd, c, f, "Unarmed Strike")}
                for f in foes}
        self.use("bonus_action")
        c.character = spend(srd, c.character, "focus")
        results = []
        for i in range(2):
            target = foes[i % len(foes)]
            if target.dead:  # nothing left to hit
                continue
            r = self._resolve_attack(srd, c, target, "Unarmed Strike", attack_action=False, **geos[target.id])
            if technique and r.hit and not target.dead:
                r = replace(r, notes=r.notes + (self._open_hand(srd, c, target, technique),))
            results.append(r)
        return results

    def _open_hand(self: Encounter, srd: Srd, monk: Combatant, target: Combatant, technique: str) -> str:
        t = target.name
        if technique == "addle":
            target.effects.add("addled")
            return f"Addle: {t} can't make Opportunity Attacks until its next turn."
        dc = focus_dc(srd, monk.character)
        ability = "str" if technique == "push" else "dex"
        save = combatant_save(target, ability, dc, self.rng)
        shown = "automatically fails" if save.auto_fail else f"saves {save.shown} vs DC {dc}"
        if technique == "push":
            if save.success:
                return f"Push: {t} {shown} and holds its ground."
            if self.board is not None:
                return f"Push: {t} {shown}. {self.push(target.id, monk.id, 15)}"
            return f"Push: {self._unmoved(target) or f'{t} {shown} and is pushed up to 15 feet away.'}"
        if save.success:
            return f"Topple: {t} {shown} and stays up."
        fell, why = add_condition(target, "prone")
        return f"Topple: {t} {shown} and falls Prone." if fell else f"Topple: {why}"

    def stunning_strike(self: Encounter, srd: Srd) -> str:
        """After a hit with a Monk weapon or an Unarmed Strike, once a turn, 1 Focus Point: a Constitution save or
        Stunned until the Monk's next turn. A success still halves its Speed and opens it to the next attack."""
        c = self._feature_user("monk-stunning-strike", "Stunning Strike")
        self._once(c, "stunning-strike", "Stunning Strike")
        hit, weapon = self._gift_hits.get(c.id), self._hit_weapon.get(c.id)
        if hit is None or weapon is None:
            raise ActionError(f"Stunning Strike needs a hit by {c.name} this turn first.")
        if not is_monk_weapon(srd.equipment(weapon)):
            raise ActionError("Stunning Strike needs a hit with a Monk weapon or an Unarmed Strike.")
        target = self._get(hit[0])
        if target.down:
            raise ActionError(f"{target.name} is already down.")
        c = self._focus_user(srd, "Stunning Strike", 1)
        self._once_per_turn.add((c.id, "stunning-strike"))
        c.character = spend(srd, c.character, "focus")
        dc = focus_dc(srd, c.character)
        save = combatant_save(target, "con", dc, self.rng)
        t = target.name
        shown = "automatically fails" if save.auto_fail else f"saves {save.shown} vs DC {dc}"
        if save.success:
            target.effects |= {"halved", "staggered"}
            self.staggers[target.id] = c.id
            return (f"👊 {c.name}'s Stunning Strike: {t} {shown} and reels. Its Speed is halved, and the next attack on it "
                    "has Advantage.")
        stunned, why = add_condition(target, "stunned")
        if not stunned:
            return f"👊 {c.name}'s Stunning Strike: {why}"
        self.stuns[target.id] = c.id
        return f"👊 {c.name}'s Stunning Strike: {t} {shown} and is Stunned until {c.name}'s next turn."

    def patient_defense(self: Encounter, srd: Srd, focus: bool = False) -> str:
        c = self._focus_user(srd, "Patient Defense", 1 if focus else 0)
        self.use("bonus_action")
        turn = self.turns[c.id]
        turn.disengaged = True
        if focus:
            c.character = spend(srd, c.character, "focus")
            turn.dodging = True
            return f"🧘 {c.name} takes Patient Defense: Disengage and Dodge."
        return f"🧘 {c.name} takes Patient Defense: Disengage."

    def step_of_the_wind(self: Encounter, srd: Srd, focus: bool = False) -> str:
        c = self._focus_user(srd, "Step of the Wind", 1 if focus else 0)
        self.use("bonus_action")
        turn = self.turns[c.id]
        turn.movement += effective_speed(c, c.speed)
        if focus:
            c.character = spend(srd, c.character, "focus")
            turn.disengaged = True
            return f"💨 {c.name} takes Step of the Wind: Disengage and Dash. {c.name}'s jump distance is doubled this turn."
        return f"💨 {c.name} takes Step of the Wind: Dash."

    def uncanny_metabolism(self: Encounter, srd: Srd, combatant_id: str) -> str:
        """When you roll Initiative: regain all Focus and heal Martial Arts die + Monk level. Once per Long Rest."""
        c = self._feature_user("monk-uncanny-metabolism", "Uncanny Metabolism", combatant_id)
        if self.round != 1 or c.id in self._had_turn:
            raise ActionError("Uncanny Metabolism is used when you roll Initiative, before your first turn.")
        self._need_uses(srd, c, "uncanny-metabolism")
        ch = c.character
        spent = {k: v for k, v in ch.resources_spent.items() if k != "focus"}
        c.character = spend(srd, replace(ch, resources_spent=spent), "uncanny-metabolism")
        amount = roll(parse(martial_arts_die(srd, c)), self.rng).total + ch.level
        gained = heal(c, amount)
        return f"🌀 {c.name}'s Uncanny Metabolism: Focus restored and {gained} HP regained."


OPEN_HAND_TECHNIQUES = ("addle", "push", "topple")


def focus_dc(srd: Srd, ch) -> int:
    """Monk save DC: 8 + Wisdom modifier + Proficiency Bonus."""
    return 8 + modifier(ch.ability_scores["wis"]) + proficiency_bonus(ch.level)


BPS = frozenset({"bludgeoning", "piercing", "slashing"})


def deflect_hook(enc: Encounter, srd: Srd, monk: Combatant, *, redirect_to: str | None, melee: bool):
    """Deflect Attacks as a damage hook: on a hit with Bludgeoning, Piercing or Slashing damage, spend the
    Monk's Reaction and cut the damage by 1d10 + Dex + Monk level; at 0, optionally redirect it for 1 Focus."""
    def hook(parts: list[tuple[int, str]]) -> tuple[list[tuple[int, str]], list[str]]:
        if not any(kind in BPS for _, kind in parts) or sum(n for n, _ in parts) <= 0:
            return parts, []  # nothing left to deflect (e.g. Cutting Words took it all)
        enc.use("reaction", monk.id)
        ch = monk.character
        reduction = roll(DiceExpr(1, 10), enc.rng).total + modifier(ch.ability_scores["dex"]) + ch.level
        total = sum(n for n, _ in parts)
        left, cut = reduction, []
        for n, kind in parts:
            taken = min(n, left)
            left -= taken
            cut.append((n - taken, kind))
        notes = [f"🛡️ {monk.name} deflects {min(reduction, total)} damage."]
        if redirect_to is None:
            return cut, notes
        if any(n for n, _ in cut):
            return cut, notes + [f"{monk.name} can't redirect: the damage wasn't reduced to 0."]
        if uses_left(srd, ch).get("focus", 0) < 1:
            return cut, notes + [f"{monk.name} has no Focus left to redirect the blow."]
        foe = enc.combatants[redirect_to]
        refusal = enc._redirect_refusal(srd, monk, foe, melee=melee)
        if refusal:
            return cut, notes + [refusal]
        monk.character = spend(srd, ch, "focus")
        dc = focus_dc(srd, ch)
        save = combatant_save(foe, "dex", dc, enc.rng, harm=True)
        shown = "automatically fails" if save.auto_fail else f"saves {save.shown} vs DC {dc}"
        kind = next(k for _, k in parts if k in BPS)
        if save.success:
            return cut, notes + [f"🛡️ {monk.name} redirects the blow: {foe.name} {shown} and dodges it."]
        die = parse(martial_arts_die(srd, monk))
        amount = roll(DiceExpr(die.count * 2, die.sides, modifier(ch.ability_scores["dex"])), enc.rng).total
        report = apply_hit(foe, [(max(0, amount), kind)], nonlethal=enc.nonlethal)
        notes.append(f"🛡️ {monk.name} redirects the blow: {foe.name} {shown} and takes {report.taken} {kind} damage.")
        return cut, notes + enc.after_damage(foe.id, report)
    return hook
