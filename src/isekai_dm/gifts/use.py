"""Gifts in a fight: using one, and the engine applying its drawback. Mixed into Encounter.

C drawbacks follow a use, B drawbacks stand (applied in combatant.from_character), A drawbacks cost something on
every use, S drawbacks are severe. None takes control away, kills, or pushes Exhaustion past 5."""
from __future__ import annotations

from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import require_can_act
from isekai_dm.combat.conditions import add_condition, effective_speed, remove_condition
from isekai_dm.combat.hp import apply_hit, grant_temp_hp, heal
from isekai_dm.gifts import GiftError
from isekai_dm.gifts.library import gift
from isekai_dm.gifts.model import AnyGift, Gift, UniqueGift, drawback_text, effect_value, sense_bonus
from isekai_dm.gifts.parts import EFFECTS, MAX_GIFT_EXHAUSTION, THEMES, TRIGGERS
from isekai_dm.gifts.prices import drags
from isekai_dm.rules.abilities import proficiency_bonus
from isekai_dm.rules.dice import DiceExpr, parse, roll
from isekai_dm.rules.gift_uses import gift_uses_left, spend_gift_use
from isekai_dm.srd import Srd

if TYPE_CHECKING:
    from isekai_dm.combat.combatant import Combatant
    from isekai_dm.combat.encounter import Encounter

GLOW, SLOWED, NEXT_CHECK, NEXT_ATTACK = "gift-glow", "gift-slowed", "gift-next-check", "gift-next-attack"
SLOW_START = "gift-slow-start"
BAD_ROLL, BAD_ROLL_LESSENED = 5, 2      # S drawbacks: a d20 roll of 1–5 (1–2 after the quest)
EXHAUSTION_LESSENED = 10                # A Exhaustion after the quest: only on a d20 roll of 1–10


def holder_gift(c: Combatant) -> AnyGift | None:
    ch = c.character
    return gift(ch.gift_id) if ch is not None and ch.gift_id else None


def standing_drawback(ch) -> dict:
    """What a B-rank drawback changes on a combatant built from this character (empty for other ranks)."""
    unsteady = {"effects": {NEXT_CHECK}} if ch.gift_unsteady else {}      # paid for in the story, not yet felt
    if not ch.gift_id:
        return unsteady
    g = gift(ch.gift_id)
    return {"weak-type": {"weak_save_types": frozenset({g.opposite})},
            "weak-ability": {"weak_saves": frozenset({g.weak_save})},
            "slow": {"speed": -5}, "thin-guard": {"ac": -1},
            "slow-start": {"effects": {SLOW_START}}}.get(g.drawback, unsteady) | (
                {"initiative": g.number(ch.level)} if getattr(g, "trick", "") == "first-to-the-door" else {})


def not_in_a_fight(g: UniqueGift) -> str:
    return f"{g.name} works in the story, not in a fight: outside one, say how you use it, in your own words."


def _lessened(c: Combatant, g: Gift) -> bool:
    return g.rank in ("A", "S") and c.character is not None and c.character.gift_quest_done


class GiftFeatures:
    """Gift actions and hooks, mixed into Encounter. `gift_timers` end drawbacks on time."""

    # --- helpers -------------------------------------------------------------
    def _holder(self: Encounter, c: Combatant) -> Gift:
        g = holder_gift(c)
        if g is None:
            raise ActionError(f"{c.name} has no Gift.")
        return g

    def _check_gift_uses(self: Encounter, c: Combatant, g: Gift) -> None:
        left = gift_uses_left(c.character)
        if left is not None and left < 1:
            raise ActionError(f"{g.name} has no uses left until a {'Short' if TRIGGERS[g.trigger].uses == 'short' else 'Long'} Rest.")

    def _spend_gift(self: Encounter, c: Combatant) -> None:
        try:
            c.character = spend_gift_use(c.character)
        except GiftError as e:
            raise ActionError(str(e)) from e

    def _gift_tip(self: Encounter) -> list[str]:
        tip = self.teach("gift")
        return [tip] if tip else []

    def _timer(self: Encounter, c: Combatant, ends: str, undo: tuple, *, own_turn: bool | None = None) -> None:
        """`ends`: 'start' (the holder's next turn start), 'end' (the end of the holder's next turn) or 'now' (the end
        of the current turn). `undo`: ('effect', name) | ('condition', name) | ('vulnerability', type)."""
        own = self.current == c.id if own_turn is None else own_turn
        self.gift_timers.append({"holder": c.id, "ends": ends, "skip": 1 if ends == "end" and own else 0,
                                 "turn_of": self.current, "undo": undo})

    def _undo(self: Encounter, timer: dict) -> list[str]:
        c = self.combatants[timer["holder"]]
        kind, what = timer["undo"]
        if kind == "effect":
            c.effects.discard(what)
            return []
        if kind == "condition":
            if what in c.conditions:
                remove_condition(c, what)
                return [f"🌀 {c.name} is no longer {what.title()}."]
            return []
        c.vulnerabilities = frozenset(c.vulnerabilities - {what})
        return [f"🌀 {c.name} is no longer Vulnerable to {what} damage."]

    # --- turn hooks ----------------------------------------------------------
    def _gift_turn_start(self: Encounter, c: Combatant) -> list[str]:
        notes: list[str] = []
        for timer in [t for t in self.gift_timers if t["holder"] == c.id and t["ends"] == "start"]:
            self.gift_timers.remove(timer)
            notes += self._undo(timer)
        if SLOWED in c.effects:
            turn = self.turns[c.id]
            turn.movement = max(0, turn.movement - 10)
        return notes

    def _gift_turn_end(self: Encounter, combatant_id: str) -> list[str]:
        notes: list[str] = []
        for timer in list(self.gift_timers):
            if timer["ends"] == "now" and timer["turn_of"] == combatant_id:
                pass
            elif timer["ends"] == "end" and timer["holder"] == combatant_id:
                if timer["skip"]:
                    timer["skip"] -= 1
                    continue
            else:
                continue
            self.gift_timers.remove(timer)
            notes += self._undo(timer)
        return notes

    # --- drawbacks -------------------------------------------------------------
    def _exhaust(self: Encounter, c: Combatant, levels: int) -> str:
        before = c.exhaustion
        c.exhaustion = max(before, min(MAX_GIFT_EXHAUSTION, before + levels))
        if c.exhaustion:
            c.conditions.add("exhaustion")
        gained = c.exhaustion - before
        if gained == 0:
            return f"{c.name}'s Exhaustion stays at {c.exhaustion} (a Gift never takes it further)."
        word = "a level" if gained == 1 else f"{gained} levels"
        return f"{c.name} gains {word} of Exhaustion (now {c.exhaustion})."

    def _d20(self: Encounter) -> int:
        return roll(DiceExpr(1, 20), self.rng).total

    def _gift_drawback(self: Encounter, c: Combatant, g: Gift) -> list[str]:
        """Apply a C, A or S drawback after a use; B drawbacks are standing and add nothing here."""
        lessened = _lessened(c, g)
        d = g.drawback
        bad = BAD_ROLL_LESSENED if lessened else BAD_ROLL
        if d == "next-check":
            c.effects.add(NEXT_CHECK)
            return [f"Drawback: {c.name}'s next ability check has Disadvantage."]
        if d == "next-attack":
            c.effects.add(NEXT_ATTACK)
            return [f"Drawback: {c.name}'s next attack roll has Disadvantage."]
        if d == "no-hide":
            c.effects.add(GLOW)
            self._timer(c, "end", ("effect", GLOW))
            return [f"Drawback: {c.name} glows and can't Hide until the end of their next turn."]
        if d == "slowed":
            c.effects.add(SLOWED)
            self._timer(c, "end", ("effect", SLOWED))
            if self.current == c.id:
                self.turns[c.id].movement = max(0, self.turns[c.id].movement - 10)
            return [f"Drawback: {c.name}'s speed drops by 10 ft until the end of their next turn."]
        if d == "exhaustion":
            if lessened:
                r = self._d20()
                if r > EXHAUSTION_LESSENED:
                    return [f"Drawback (lessened): d20 = {r}, no Exhaustion this time."]
                return [f"Drawback (lessened): d20 = {r}. {self._exhaust(c, 1)}"]
            return [f"Drawback: {self._exhaust(c, 1)}"]
        if d == "blood-price":
            pb = proficiency_bonus(c.character.level)
            cost = pb if lessened else 2 * pb
            lost = max(0, min(cost, c.hp - 1))
            c.hp -= lost
            return [f"Drawback: {c.name} loses {lost} HP (HP {c.hp}; never below 1)."]
        if d == "poisoned":
            added = "poisoned" not in c.conditions and add_condition(c, "poisoned")[0]
            if added:
                self._timer(c, "now" if lessened else "end", ("condition", "poisoned"))
            until = "the end of this turn" if lessened else "the end of their next turn"
            return [f"Drawback: {c.name} is Poisoned until {until}."]
        if d in ("blinded", "restrained"):
            r = self._d20()
            if r > bad:
                return [f"Drawback: d20 = {r}, safe this time (1–{bad} would leave {c.name} {d.title()})."]
            added = d not in c.conditions and add_condition(c, d)[0]
            if added:
                self._timer(c, "start" if d == "blinded" else "end", ("condition", d))
            until = "the start of their next turn" if d == "blinded" else "the end of their next turn"
            return [f"Drawback: d20 = {r}. {c.name} is {d.title()} until {until}."]
        if d == "exhaustion-plus":
            first = self._exhaust(c, 1)
            if lessened:
                return [f"Drawback (lessened): {first}"]
            r = self._d20()
            if r > BAD_ROLL:
                return [f"Drawback: {first} d20 = {r}, no more."]
            return [f"Drawback: {first} d20 = {r}: {self._exhaust(c, 1)}"]
        if g.rank == "B":  # standing: already applied; remind once per fight
            reminded = self.__dict__.setdefault("_gift_reminded", set())
            if c.id in reminded:
                return []
            reminded.add(c.id)
            return [f"Drawback (always on): {drawback_text(g)}"]
        if d == "vulnerable":
            kind = g.opposite
            if kind not in c.vulnerabilities:
                c.vulnerabilities = frozenset(c.vulnerabilities | {kind})
                if lessened:
                    self._timer(c, "end", ("vulnerability", kind))
            until = "until the end of their next turn" if lessened else "for the rest of the fight"
            return [f"Drawback: {c.name} is Vulnerable to {kind} damage {until}."]
        return []

    # --- using a Gift ------------------------------------------------------------
    def use_gift(self: Encounter, srd: Srd, target_id: str | None = None, *, option: str | None = None,
                 amount: int | None = None) -> str:
        """Use the current creature's Gift: an on-hit Gift right after a hit this turn (no action, once per turn), or a
        Bonus Action Gift. Reaction Gifts go through attack(target_gift=True); last-stand Gifts fire by themselves. A unique Gift
        (gifts/tricks) takes whatever it needs: a target, a square or another option, an amount."""
        c = self.actor
        g = self._holder(c)
        if isinstance(g, UniqueGift):
            if g.where != "fight":
                raise ActionError(not_in_a_fight(g))
            return "\n".join(self._use_trick(srd, c, g, {"target": target_id, "option": option, "amount": amount}))
        trigger = TRIGGERS[g.trigger]
        if trigger.when in ("hurt", "attacked"):
            raise ActionError(f"{g.name} is a Reaction: use it with target_gift=True when {c.name} is attacked.")
        if trigger.when in ("zero", "always"):
            raise ActionError(f"{g.name} fires by itself ({trigger.text[0].lower()}{trigger.text[1:]}).")
        self._check_gift_uses(c, g)
        theme, level = THEMES[g.theme], c.character.level
        if trigger.when == "hit":
            hit = self._gift_hits.get(c.id)
            if hit is None:
                raise ActionError(f"{g.name} needs a hit by {c.name} this turn.")
            if (c.id, "gift") in self._once_per_turn:
                raise ActionError(f"{g.name} works once per turn.")
            target = self._get(hit[0])
            if target.dead or target.hp == 0:
                raise ActionError(f"{target.name} is already down.")
            require_can_act(c)
            self._spend_gift(c)
            self._once_per_turn.add((c.id, "gift"))
            dice = parse(effect_value(g, level))
            amount = roll(dice, self.rng, extra_dice=dice.count if hit[1] else 0).total
            report = apply_hit(target, [(amount, theme.damage)], nonlethal=self.nonlethal)
            lines = [f"🌀 {g.name}: +{report.taken} {theme.damage} damage to {target.name}."]
            lines += self.after_damage(target.id, report)
        else:
            require_can_act(c)
            self.use("bonus_action")
            self._spend_gift(c)
            lines = [self._bonus_gift(c, g)]
        lines += self._gift_drawback(c, g) + self._gift_tip()
        return "\n".join(lines)

    def _bonus_gift(self: Encounter, c: Combatant, g: Gift) -> str:
        effect, level = EFFECTS[g.effect], c.character.level
        value = effect_value(g, level)
        if effect.kind in ("heal", "temp-hp"):
            amount = roll(parse(value), self.rng).total + proficiency_bonus(level)
            if effect.kind == "heal":
                return f"🌀 {g.name}: {c.name} regains {heal(c, amount)} HP."
            grant_temp_hp(c, amount)
            return f"🌀 {g.name}: {c.name} gains {amount} Temporary HP."
        turn = self.turns[c.id]
        if value == "+10 ft speed":
            turn.movement += 10
            return f"🌀 {g.name}: {c.name} has 10 ft more movement this turn."
        turn.movement += effective_speed(c, c.speed)
        if value == "Dash":
            return f"🌀 {g.name}: {c.name} Dashes."
        turn.disengaged = True
        return f"🌀 {g.name}: {c.name} Dashes and Disengages."

    # --- reactions and the last stand ---------------------------------------------
    def _gift_reaction_ready(self: Encounter, target: Combatant, attacker: Combatant, within_5ft: bool):
        """Check, before the attack roll, that the target can answer with its Gift. Returns (attack_hook, damage_hook,
        notes): the hooks spend the Reaction and a use only when they fire, and fill `notes`."""
        g = self._holder(target)
        when = TRIGGERS[g.trigger].when
        if when not in ("hurt", "attacked"):
            raise ActionError(f"{g.name} isn't a Reaction Gift.")
        self._check_gift_uses(target, g)
        if not self.may_react(target.id):
            raise ActionError(f"{target.name} has already used their reaction this round.")
        require_can_act(target)
        effect, theme = EFFECTS[g.effect], THEMES[g.theme]
        value = effect_value(g, target.character.level)
        if effect.kind == "riposte" and not within_5ft:
            raise ActionError(f"{g.name} strikes back only at an attacker within 5 ft.")
        notes: list[str] = []

        def fire() -> None:
            self.use("reaction", target.id)
            self._spend_gift(target)

        def after(line: str) -> None:
            notes.append(line)
            notes.extend(self._gift_drawback(target, g) + self._gift_tip())

        if when == "attacked":
            def attack_hook(total: int) -> int:
                fire()
                if value == "the attack misses":
                    after(f"🌀 {g.name}: the attack misses {target.name}.")
                    return -1000
                bonus = int(value.split()[0])
                after(f"🌀 {g.name}: +{bonus} AC against the attack.")
                return total - bonus
            return attack_hook, None, notes

        def damage_hook(parts):
            fire()
            amount = roll(parse(value), self.rng).total
            if effect.kind == "reduce":
                left, out = amount, []
                for n, kind in parts:
                    cut = min(n, left)
                    left -= cut
                    out.append((n - cut, kind))
                after(f"🌀 {g.name}: reduces the damage by {amount - left}.")
                return out, []
            report = apply_hit(attacker, [(amount, theme.damage)], nonlethal=self.nonlethal)
            after(f"🌀 {g.name}: {report.taken} {theme.damage} damage to {attacker.name}.")
            notes.extend(self.after_damage(attacker.id, report))
            return parts, []
        return None, damage_hook, notes

    def _gift_last_stand(self: Encounter, c: Combatant) -> list[str]:
        """A 'when you drop to 0 HP' Gift fires by itself, unless the holder was killed outright or is out of uses."""
        g = holder_gift(c)
        if g is None or isinstance(g, UniqueGift) or g.effect != "survive" or c.dead or c.hp != 0:
            return []
        left = gift_uses_left(c.character)
        if left is not None and left < 1:
            return []
        self._spend_gift(c)
        remove_condition(c, "unconscious")
        if "prone" not in c.direct_conditions:
            c.conditions.discard("prone")
        c.hp, c.death_successes, c.death_failures, c.stable = 1, 0, 0, False
        line = f"🌀 {g.name}: {c.name} drops to 1 HP instead of 0."
        if g.magnitude == 2:
            grant_temp_hp(c, c.character.level)
            line += f" {c.name} gains {c.character.level} Temporary HP."
        return [line, *self._gift_drawback(c, g), *self._gift_tip()]

    # --- checks, attacks and hiding -------------------------------------------------
    def _gift_check(self: Encounter, c: Combatant, skill: str | None) -> tuple[bool, bool, int, list[str]]:
        """(advantage, disadvantage, bonus, notes) a Gift adds to this ability check."""
        disadvantage = NEXT_CHECK in c.effects
        c.effects.discard(NEXT_CHECK)
        g = holder_gift(c)
        if isinstance(g, UniqueGift):
            return False, disadvantage or drags(c.character, "check", "", skill), 0, []
        if g is None or g.effect != "sense" or not skill:
            return False, disadvantage, 0, []
        skills = EFFECTS["sense"].magnitudes[g.magnitude - 1][0].lower().split(" and ")
        if skill.lower() not in skills:
            return False, disadvantage, 0, []
        bonus = sense_bonus(g, c.character.level)
        notes = [f"🌀 {g.name}: Advantage on {skill.title()}" + (f", +{bonus}" if bonus else "") + "."]
        return True, disadvantage, bonus, notes + self._gift_drawback(c, g) + self._gift_tip()

    def _gift_attack_disadvantage(self: Encounter, attacker: Combatant) -> tuple[str, ...]:
        if NEXT_ATTACK in attacker.effects:
            attacker.effects.discard(NEXT_ATTACK)
            return (f"{attacker.name}'s Gift drawback",)
        return ()

    def _gift_hide_check(self: Encounter, c: Combatant) -> None:
        if GLOW in c.effects:
            raise ActionError(f"{c.name} glows from their Gift and can't Hide until the end of their next turn.")
