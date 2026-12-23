"""The Pugilist in a fight, levels 1 to 5: Fisticuffs, Moxie, Bloodied But Unbowed, Dig Deep, Haymaker, and what the four
subclasses add. Grabbing with a punch (Heavy Hitter) lives with the other grapples in `grapple.py`; Swagger Streak, which
also works outside a fight, in `rules/features.py`."""
from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import CombatAttack, require_can_act
from isekai_dm.combat.combatant import Combatant, combatant_save
from isekai_dm.combat.conditions import DUG_IN, add_condition
from isekai_dm.combat.hound import BITES
from isekai_dm.combat.hp import DamageReport, apply_hit, grant_temp_hp
from isekai_dm.rules.abilities import modifier, proficiency_bonus
from isekai_dm.rules.derived import light_or_no_armor
from isekai_dm.rules.dice import DiceExpr, parse, roll
from isekai_dm.rules.features import fist_die, spend, swagger_can_help, swagger_streak, uses_left
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.srd import Srd, load_srd

if TYPE_CHECKING:
    from isekai_dm.combat.encounter import Encounter

FISTS = "Unarmed Strike"
UNARMED = "unarmed-strike"
IMPROVISED = "improvised-weapon"
BPS = frozenset({"bludgeoning", "piercing", "slashing"})
FIST_WEAPONS = "fists, a simple melee weapon or something improvised"
BLESSINGS = ("fists", "grace")
BLESSED_ROUNDS = 10                             # one minute
BURNING, GRACE = "burning-fists", "street-grace"
CURE = 5                                        # HP of the healing pool that end Poisoned


def is_pugilist_weapon(record: dict) -> bool:
    """Fists, Simple Melee weapons and improvised weapons."""
    return (record["index"] in (UNARMED, IMPROVISED)
            or "simple-melee-weapons" in {c["index"] for c in record.get("equipment_categories", [])})


def fisticuffs_apply(srd: Srd, c: Combatant) -> bool:
    ch = c.character
    return "pugilist-fisticuffs" in c.features and ch is not None and not ch.shield and light_or_no_armor(srd, ch)


def fist_dice(srd: Srd, c: Combatant, weapon_index: str) -> str | None:
    """The fist die for this attack, or None when Fisticuffs doesn't apply."""
    if not fisticuffs_apply(srd, c) or not is_pugilist_weapon(srd.equipment(weapon_index)):
        return None
    return fist_die(srd, c.character)


class PugilistFeatures:
    """Mixed into Encounter (through ClassFeatures)."""

    # --- helpers --------------------------------------------------------------------------------------------
    def _roll_fist(self: Encounter, srd: Srd, c: Combatant) -> int:
        return roll(parse(fist_die(srd, c.character)), self.rng).total

    def _by_itself(self: Encounter, c: Combatant, key: str) -> bool:
        """Whether this feature fires by itself in this fight: a Discord fight, and not switched off."""
        off = self.auto_reactions
        return off is not None and c.id in off and key not in off[c.id]

    def _bruiser(self: Encounter, srd: Srd) -> Combatant:
        """The current combatant, ready to throw a punch as a Bonus Action."""
        c = self._feature_user("pugilist-fisticuffs", "Fisticuffs")
        if not fisticuffs_apply(srd, c):
            raise ActionError(f"{c.name}'s extra punch needs light or no armor and no Shield.")
        used = {w for _, w, _ in self._turn_attacks.get(c.id, []) if w}
        if any(not is_pugilist_weapon(srd.equipment(w)) for w in used):
            raise ActionError(f"{c.name} can't throw an extra punch this turn: it goes only with {FIST_WEAPONS}.")
        require_can_act(c)
        return c

    def _moxie_user(self: Encounter, srd: Srd, label: str) -> Combatant:
        c = self._feature_user("pugilist-moxie", label)
        require_can_act(c)
        self._need_uses(srd, c, "moxie")
        return c

    def _punches(self: Encounter, srd: Srd, target_ids: list[str], count: int, *, points: int = 0,
                 then: str | None = None) -> list[CombatAttack]:
        """`count` Unarmed Strikes with one Bonus Action. `then` (Heavy Hitter): what one that lands also does."""
        c = self._bruiser(srd)
        foes = [self._get(t) for t in target_ids]
        if not 1 <= len(foes) <= count:
            raise ActionError(f"Choose 1 to {count} targets." if count > 1 else "Choose one target.")
        if all(f.down for f in foes):
            raise ActionError(f"{foes[0].name} is already down.")
        if then is not None:
            self._then_ready(srd, c, foes[0], FISTS, (then,), reaction=False)
        geos = {f.id: {"within_5ft": True, "ranged": False, **self._board_kwargs(srd, c, f, FISTS)} for f in foes}
        self.use("bonus_action")
        if points:
            c.character = spend(srd, c.character, "moxie", points)
        results = []
        for i in range(count):
            t = foes[i % len(foes)]
            if t.down or not c.conscious:
                continue
            r = self._resolve_attack(srd, c, t, FISTS, attack_action=False, **geos[t.id])
            # one push, with the last punch, or the next one couldn't reach; one grab, one fall
            done = {"grapple": c.grappling is not None, "prone": "prone" in t.conditions, "push": i < count - 1}
            if then is not None and r.hit and not done[then]:
                r = replace(r, notes=(*r.notes, *self._land_then(srd, c, t, (then,))))
            results.append(r)
        return results

    # --- Fisticuffs and Moxie -------------------------------------------------------------------------------
    def bonus_punch(self: Encounter, srd: Srd, target_id: str, then: str | None = None) -> CombatAttack:
        """Fisticuffs: an Unarmed Strike as a Bonus Action."""
        return self._punches(srd, [target_id], 1, then=then)[0]

    def brace_up(self: Encounter, srd: Srd) -> str:
        c = self._moxie_user(srd, "Moxie")
        self.use("bonus_action")
        c.character = spend(srd, c.character, "moxie")
        amount = max(1, self._roll_fist(srd, c) + c.character.level + modifier(c.ability_scores["con"]))
        now = grant_temp_hp(c, amount)
        dog = self.hound_of(c.id)
        if dog is None or dog.down:
            return f"💪 {c.name} braces up: {now} temporary HP."
        return f"💪 {c.name} braces up: {now} temporary HP. {dog.name} has {grant_temp_hp(dog, amount)}."

    def one_two_punch(self: Encounter, srd: Srd, targets: list[str], then: str | None = None) -> list:
        self._moxie_user(srd, "Moxie")
        if then in BITES:
            return self._punch_and_bite(srd, targets, BITES[then])
        return self._punches(srd, targets, 2, points=1, then=then)

    def stick_and_move(self: Encounter, srd: Srd, target_id: str, how: str) -> list:
        """One punch, then Dash or Disengage. Returns the attack and a line."""
        c = self._moxie_user(srd, "Moxie")
        if how not in ("dash", "disengage"):
            raise ActionError("Stick and Move ends in a Dash (dash) or a Disengage (disengage).")
        out: list = self._punches(srd, [target_id], 1, points=1)
        if not c.conscious:
            return out
        turn = self.turns[c.id]
        if how == "dash":
            turn.movement += self._speed_now(c)
            out.append(f"💨 {c.name} keeps moving: Dash.")
        else:
            turn.disengaged = True
            out.append(f"🦶 {c.name} slips out of reach: Disengage.")
        return [*out, *self._hound_joins(srd, self._get(target_id))]

    # --- Bloodied But Unbowed ---------------------------------------------------------------------------------
    def bloodied_but_unbowed(self: Encounter, srd: Srd, combatant_id: str) -> str:
        """A Reaction to taking damage: all Moxie back and, if Bloodied, temporary HP. Once per rest."""
        c = self._feature_user("pugilist-bloodied-but-unbowed", "Bloodied But Unbowed", combatant_id)
        require_can_act(c)
        self._need_uses(srd, c, "bloodied-but-unbowed")
        self.use("reaction", c.id)
        spent = {k: v for k, v in c.character.resources_spent.items() if k != "moxie"}
        c.character = spend(srd, replace(c.character, resources_spent=spent), "bloodied-but-unbowed")
        line = f"🔥 {c.name} is Bloodied But Unbowed: all Moxie is back"
        if not c.bloodied:
            return f"{line}."
        return f"{line}, and {c.name} has {grant_temp_hp(c, 4 * c.character.level)} temporary HP."

    def _unbowed(self: Encounter, c: Combatant, report: DamageReport) -> list[str]:
        """By itself: hurt but standing, and either Bloodied or out of Moxie."""
        if ("pugilist-bloodied-but-unbowed" not in c.features or report.taken <= 0 or c.down
                or "incapacitated" in c.conditions or not self.may_react(c.id)
                or not self._by_itself(c, "bloodied-but-unbowed")):
            return []
        srd = load_srd()
        left = uses_left(srd, c.character)
        if not left["bloodied-but-unbowed"] or not (c.bloodied or left["moxie"] == 0) or self._revenge_first(srd, c):
            return []
        self.reacted.append((c.id, "bloodied-but-unbowed"))
        return [self.bloodied_but_unbowed(srd, c.id)]

    # --- Swagger Streak -----------------------------------------------------------------------------------------
    def _swagger(self: Encounter, srd: Srd, c: Combatant, result):
        """A failed check, with Swagger Streak if it fires by itself here and could turn it."""
        if not self._by_itself(c, "swagger-streak") or not swagger_can_help(srd, c.character, result):
            return result
        result, c.character = swagger_streak(srd, c.character, result, self.rng)
        self.reacted.append((c.id, "swagger-streak"))
        return result

    # --- Dig Deep and Haymaker ----------------------------------------------------------------------------------
    def dig_deep(self: Encounter, srd: Srd, tired: bool = False) -> str:
        """For 10 minutes, Resistance to weapon damage and no trouble from Exhaustion. `tired`: a level of Exhaustion
        pays for another use when it's spent."""
        c = self._feature_user("pugilist-dig-deep", "Dig Deep")
        require_can_act(c)
        if DUG_IN in c.effects:
            raise ActionError(f"{c.name} has already dug deep.")
        pays = not uses_left(srd, c.character)["dig-deep"]
        if pays and not tired:
            raise ActionError(f"{c.name} has no Dig Deep left until a Long Rest. The option exhaustion brings it back "
                              "for a level of Exhaustion.")
        if pays and c.exhaustion >= 5:
            raise ActionError(f"{c.name} is too exhausted: one more level would be fatal.")
        self.use("bonus_action")
        before, cost = self._speed_now(c), ""
        if pays:
            cost = f" It costs a level of Exhaustion ({c.exhaustion + 1})."
            add_condition(c, "exhaustion")
        else:
            c.character = spend(srd, c.character, "dig-deep")
        c.effects.add(DUG_IN)
        c.resistances = c.resistances | BPS
        self.turns[c.id].movement += max(0, self._speed_now(c) - before)
        return f"🪨 {c.name} digs deep: half damage from ordinary blows, and exhaustion can't slow {c.name}.{cost}"

    def _haymaker_ready(self: Encounter, srd: Srd, c: Combatant, weapon: str) -> None:
        self._feature_user("pugilist-haymaker", "Haymaker", c.id)
        if c.id in self.wild_forms or not is_pugilist_weapon(srd.equipment(resolve_weapon(srd, weapon).rules_index)):
            raise ActionError(f"A Haymaker needs {FIST_WEAPONS}.")
        self._need_uses(srd, c, "moxie")

    def _haymaker_lands(self: Encounter, srd: Srd, c: Combatant, hit: bool) -> str:
        """The point was spent on the swing; a hit gives that one point back."""
        if not hit:
            return f"🥊 Haymaker: it misses, and the Moxie Point is gone. ({uses_left(srd, c.character)['moxie']} left)"
        spent = dict(c.character.resources_spent)
        if spent.get("moxie", 0) > 0:
            spent["moxie"] -= 1
        c.character = replace(c.character, resources_spent={k: v for k, v in spent.items() if v})
        return "🥊 Haymaker: full damage, and the Moxie Point comes back."

    # --- Sweet Science --------------------------------------------------------------------------------------------
    def _cross_counter_ready(self: Encounter, srd: Srd, me: Combatant, *, melee: bool):
        """Checks before the attack roll. Returns (damage hook, what it did), or (None, {}) against a ranged attack."""
        if "sweet-science-cross-counter" not in me.features or me.character is None:
            raise ActionError(f"{me.name} doesn't have Cross Counter.")
        if not self.may_react(me.id):
            raise ActionError(f"{me.name} has already used their reaction.")
        require_can_act(me)
        self._need_uses(srd, me, "moxie")
        done: dict[str, bool] = {}
        if not melee:
            return None, done

        def hook(parts):
            total = sum(n for n, _ in parts)
            if total <= 0:
                return parts, []
            self.use("reaction", me.id)
            me.character = spend(srd, me.character, "moxie")
            cut = max(0, roll(DiceExpr(1, 10), self.rng).total + modifier(me.ability_scores["str"]) + me.character.level)
            left, out = cut, []
            for n, kind in parts:
                taken = min(n, left)
                left -= taken
                out.append((n - taken, kind))
            done["back"] = cut >= total
            return out, [f"🥊 Cross Counter: {me.name} rolls with it and takes {min(cut, total)} less damage."]
        return hook, done

    def _punch_back_at(self: Encounter, srd: Srd, me: Combatant, foe: Combatant) -> dict | None:
        """How a punch at the attacker would go, or None if it can't be thrown."""
        if foe.down or not me.conscious:
            return None
        try:
            return {"within_5ft": True, "ranged": False, **self._board_kwargs(srd, me, foe, FISTS)}
        except ActionError:                      # out of reach (a long weapon), or behind something
            return None

    def _strike_back(self: Encounter, srd: Srd, me: Combatant, foe: Combatant) -> list[str]:
        """A punch at the attacker, as part of a Reaction already spent (Cross Counter, Revenging Strike)."""
        from isekai_dm.combat.tactics import attack_text
        geo = self._punch_back_at(srd, me, foe)
        if geo is None:
            return []
        r = self._resolve_attack(srd, me, foe, FISTS, attack_action=False, **geo)
        return [f"↩️ {me.name} strikes back.", *attack_text(self, r)]

    # --- Squared Circle ------------------------------------------------------------------------------------------
    def _grip_hurts(self: Encounter, c: Combatant) -> list[str]:
        """Bone Bender, at the start of the turn. A grip that lapsed is already gone."""
        if c.grappling is None or "squared-circle-bone-bender" not in c.features:
            return []
        srd, t = load_srd(), self.combatants[c.grappling]
        amount = max(0, self._roll_fist(srd, c) + modifier(c.ability_scores["str"]))
        report = apply_hit(t, [(amount, "bludgeoning")], nonlethal=self.nonlethal)
        return [f"🤼 {c.name}'s grip grinds {t.name}: {report.taken} bludgeoning damage.",
                *self.after_damage(t.id, report)]

    def _bends_bones(self: Encounter, srd: Srd, holder: Combatant) -> str | None:
        """A Moxie Point for Disadvantage on an escape, by itself. Returns the line, or None."""
        if ("squared-circle-bone-bender" not in holder.features or not self._by_itself(holder, "bone-bender")
                or not uses_left(srd, holder.character)["moxie"]):
            return None
        holder.character = spend(srd, holder.character, "moxie")
        self.reacted.append((holder.id, "bone-bender"))
        return f"🦴 {holder.name} spends a Moxie Point and tightens the grip: Disadvantage."

    # --- Street Saint --------------------------------------------------------------------------------------------
    def street_blessing(self: Encounter, srd: Srd, which: str) -> str:
        """For a minute: "fists" (Radiant damage with every punch) or "grace" (saves and Necrotic Resistance)."""
        c = self._feature_user("street-saint-street-blessing", "Street Blessing")
        if which not in BLESSINGS:
            raise ActionError("Choose a blessing: fists or grace.")
        require_can_act(c)
        self._need_uses(srd, c, "street-blessing")
        self.use("bonus_action")
        self._blessing_ends(c)
        c.character = spend(srd, c.character, "street-blessing")
        added = frozenset({"necrotic"}) - c.resistances if which == "grace" else frozenset()
        c.resistances = c.resistances | added
        c.effects.add(GRACE if which == "grace" else BURNING)
        self.blessed[c.id] = (self.round + BLESSED_ROUNDS, added)
        if which == "fists":
            return f"✨ {c.name}'s fists burn with holy light."
        return f"✨ Grace settles on {c.name}: Resistance to Necrotic damage, and 1d4 on every save."

    def _blessing_ends(self: Encounter, c: Combatant) -> bool:
        held = self.blessed.pop(c.id, None)
        if held is None:
            return False
        c.resistances = c.resistances - held[1]
        c.effects -= {GRACE, BURNING}
        return True

    def _blessing_fades(self: Encounter, c: Combatant) -> list[str]:
        held = self.blessed.get(c.id)
        if held is None or self.round < held[0]:
            return []
        self._blessing_ends(c)
        return [f"✨ {c.name}'s Street Blessing fades."]

    # --- Piss and Vinegar ----------------------------------------------------------------------------------------
    def fighting_words(self: Encounter, srd: Srd, target_id: str) -> str:
        """An insult: a Wisdom save, or Psychic damage and Disadvantage against anyone but the Pugilist until their next
        turn."""
        from isekai_dm.combat.sight import can_see
        c = self._feature_user("piss-and-vinegar-fighting-words", "Fighting Words")
        t = self._get(target_id)
        if t.side == c.side:
            raise ActionError(f"{t.name} is on your side.")
        if t.down:
            raise ActionError(f"{t.name} is already down.")
        if self._hidden_from(c, t):
            raise ActionError(f"You can't see {t.name}.")
        self._require_within(c, t, 60, "Fighting Words")
        sees = "blinded" not in t.conditions and (self.board is None or can_see(self, srd, t.id, c.id))
        if not sees and "deafened" in t.conditions:
            raise ActionError(f"{t.name} can't see or hear {c.name}.")
        require_can_act(c)
        self.use("bonus_action")
        con = modifier(c.ability_scores["con"])
        dc = 8 + con + proficiency_bonus(c.character.level)
        save = combatant_save(t, "wis", dc, self.rng, rescue_die=self._held_die(t.id))
        lines = [self._rescue_note(t, save.rescue)] if save.rescue else []
        shown = "automatically fails" if save.auto_fail else f"Wisdom save {save.shown} vs DC {dc}"
        if save.success:
            return "\n".join([f"🤬 {c.name} insults {t.name}: {shown}. It shrugs it off.", *lines])
        report = apply_hit(t, [(max(0, self._roll_fist(srd, c) + con), "psychic")], nonlethal=self.nonlethal)
        self.insults[t.id] = c.id
        lines.append(f"😡 {t.name} takes {report.taken} psychic damage"
                     + ("." if t.down else f" and has Disadvantage against anyone but {c.name}."))
        return "\n".join([f"🤬 {c.name} insults {t.name}: {shown}.", *lines, *self.after_damage(t.id, report)])
