"""Gifts that change an attack or follow one: the holder's own, and attacks against the holder."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import CombatAttack
from isekai_dm.combat.conditions import add_condition
from isekai_dm.gifts.library import holds
from isekai_dm.gifts.model import growth_steps
from isekai_dm.gifts.tricks import Trick
from isekai_dm.gifts.tricks.common import dice, hurt, near, saves
from isekai_dm.rules.abilities import modifier
from isekai_dm.rules.dice import DiceExpr, RollMode, roll
from isekai_dm.rules.reskins import resolve_weapon
from isekai_dm.rules.resolve import attack_ability

if TYPE_CHECKING:
    from isekai_dm.combat.combatant import Combatant
    from isekai_dm.combat.encounter import Encounter

FUMBLE = "gift-fumble"
GRUDGE, KINDLED, GIANT, PYRE = "Old Grudge", "Kindled Blade", "Giant's Minute", "Pyre Oath"
RHYME, FUSE, ASH = "Knuckle Rhyme", "Short Fuse", "Debt of Ash"


@dataclass
class Swing:
    """What Gifts add to one attack while it is rolled."""
    armed: str | None = None                     # the trick the attacker planned for this attack
    ranged: bool = False
    shadow: bool = False                         # the Rising Shadow's own copy
    extra: list = field(default_factory=list)    # (label, dice, type)
    flat: list = field(default_factory=list)     # (label, number)
    notes: list = field(default_factory=list)
    held: list | None = None                     # Delayed Thunder: the damage that waits
    fired: bool = False
    fist: bool = False                           # an Unarmed Strike of their own (the Dread Hand's reroll)
    owed: list = field(default_factory=list)     # (holder, Gift): prices that wait for the damage


# --- after a hit ---------------------------------------------------------------------------------------------
def _struck(enc, me, g):
    """The foe this turn's latest hit landed on, still up."""
    hit = enc._gift_hits.get(me.id)
    if hit is None:
        raise ActionError(f"{g.name} needs a hit by {me.name} this turn.")
    foe = enc.combatants[hit[0]]
    if foe.down:
        raise ActionError(f"{foe.name} is already down.")
    return foe


def _ricochet(enc, srd, me, g, s):
    hit = enc._gift_hits.get(me.id)
    if hit is None or me.id not in enc.last_blow:
        raise ActionError(f"{g.name} needs a hit by {me.name} this turn.")
    first, taken, kind = enc.last_blow[me.id]
    if s.get("target") and s["target"] != first:
        foe = enc._get(s["target"])
        if foe.side == me.side or not foe.conscious or not near(enc, enc.combatants[first], foe, 10):
            raise ActionError(f"{g.name} needs a standing foe within 10 ft of {enc.combatants[first].name}.")
    else:
        foe = enc._nearest_foe(me, 10, start=first, skip=first)
        if foe is None:
            raise ActionError(f"There's no other foe within 10 ft of {enc.combatants[first].name}.")

    def go():
        n, after = hurt(enc, foe, taken // 2, kind)
        return [f"the blow leaps on to {foe.name} for {n} {kind} damage.", *after]
    return go


def _butterfingers(enc, srd, me, g, s):
    foe = _struck(enc, me, g)

    def go():
        saved, how = saves(enc, me, foe, "str")
        if saved:
            return [f"{how}. {foe.name} keeps a firm grip."]
        foe.effects.add(FUMBLE)
        return [f"{how}. {foe.name}'s next attack has Disadvantage."]
    return go


def _echo(enc, srd, me, g, s):
    foe = _struck(enc, me, g)

    def go():
        enc._last("hunters-echo", me.id, "fight", foe=foe.id)
        return [f"the next ally to attack {foe.name} has Advantage."]
    return go


def _armed(enc, srd, me, g, s):
    raise ActionError(f"{g.name} works with an attack.")


TRICKS = (
    Trick("ricochet", "hit", _ricochet), Trick("butterfingers", "hit", _butterfingers),
    Trick("hunters-echo", "hit", _echo),
    Trick("delayed-thunder", "hit", _armed, next_attack=True), Trick("second-glance", "miss", _armed, next_attack=True),
    Trick("long-eye", "free", _armed, next_attack=True), Trick("hollow-point", "free", _armed, next_attack=True),
    *(Trick(k, "attacked") for k in ("old-grudge", "borrowed-shade", "short-fuse", "bitter-aftertaste")),
    Trick("knuckle-rhyme", "miss"), Trick("lucky-thirteen", "always"), Trick("grave-dirt", "kill"),
)


class StrikeTricks:
    def _arm_ready(self: Encounter, srd, me: Combatant, weapon: str, target: Combatant) -> str:
        """Check a Gift planned for the next attack. Returns its trick; raises ActionError, and nothing is spent."""
        from isekai_dm.gifts.tricks import all_tricks
        from isekai_dm.gifts.use import holder_gift
        g = holder_gift(me)
        t = all_tricks().get(getattr(g, "trick", ""))
        if t is None or not t.next_attack:
            raise ActionError(f"{me.name} has no Gift that changes an attack.")
        left = self._trick_left(me, g)
        if left is not None and left < 1:
            raise ActionError(f"{g.name} has no uses left until a Long Rest.")
        if t.key == "long-eye":
            ranged, _, (normal, _long) = self._attack_shape(srd, me, weapon, None)
            if not ranged or self._gift_near(me.id, target.id, normal):
                raise ActionError(f"{g.name} is for a ranged attack past its normal range.")
        return t.key

    # --- before the roll -----------------------------------------------------------------------------------------
    def _swing(self: Encounter, srd, a: Combatant, t: Combatant, kw: dict, armed: str | None, shadow: bool) -> Swing:
        """Fold what Gifts change into the attack's keyword arguments."""
        s = Swing(armed, kw.get("ranged", False), shadow)
        adv, dis = list(kw.get("advantage_from", ())), list(kw.get("disadvantage_from", ()))
        if armed == "hollow-point":
            kw["cover_bonus"], kw["pierce"] = 0, True
            kw["board_notes"] = tuple(n for n in kw.get("board_notes", ()) if " cover from " not in n)
        elif armed == "long-eye":
            dis = [why for why in dis if "'s normal range" not in why]
        if armed in ("hollow-point", "long-eye"):
            s.fired = True
        level = a.character.level if a.character else 0
        ledger = self._trick_ready(a, "old-grudge")
        if ledger is not None and self.hurt_by.get(a.id) == t.id:
            s.extra.append((GRUDGE, f"{ledger.number(level)}d6", None))
        for x in self.lasting_gifts:
            if x["trick"] == "kindled-blade" and x["ally"] == a.id:
                s.extra.append((KINDLED, x["dice"], "fire"))
            elif x["trick"] == "giants-minute" and x["by"] == a.id:
                s.extra.append((GIANT, x["dice"], None))
            elif x["trick"] == "pyre-oath" and x["by"] == a.id:
                if x["foe"] == t.id:
                    s.extra.append((PYRE, x["dice"], "fire"))
                elif t.side != a.side and not self.combatants[x["foe"]].down:
                    kw["damage_hook"] = _then(kw.get("damage_hook"), _halve)
            elif x["trick"] == "hunters-echo" and x["foe"] == t.id and x["by"] != a.id and a.side != t.side:
                adv.append(f"{self.combatants[x['by']].name}'s Hunter's Echo")
        if self.rhymes.get(a.id):
            s.flat.append((RHYME, self.rhymes[a.id]))
        if a.id in self.fuses:
            adv.append(f"{a.name}'s Short Fuse")
            if growth_steps(level):
                s.flat.append((FUSE, 2 * growth_steps(level)))
        if self.ash.get(a.id):
            s.flat.append((ASH, self.ash[a.id]))
        shade = self._trick_ready(t, "borrowed-shade") if s.ranged and a.side != t.side and not dis else None
        if shade is not None:
            dis.append(f"{t.name}'s Borrowed Shade")
            s.notes += self._pay_trick(t, shade)
        if armed == "delayed-thunder":
            def hold(parts):
                s.held = [p for p in parts if p[0] > 0]
                return [], []
            kw["damage_hook"] = _then(kw.get("damage_hook"), hold)
        lucky = holds(a.character, "lucky-thirteen")
        if lucky is not None:
            kw["sure"] = frozenset(range(13 - growth_steps(level), 14))
        kw["advantage_from"], kw["disadvantage_from"] = tuple(adv), tuple(dis)
        kw["extra_damage"], kw["flat_damage"] = tuple(s.extra), (*kw.get("flat_damage", ()), *s.flat)
        kw["d20_hook"] = self._d20_answers(a, t, s)
        kw["crit_hook"] = self._mirror(t, s)
        return s

    def _one_answer(self: Encounter, hook: Callable | None) -> Callable | None:
        """One Reaction answers each attack, and the Gift goes first: a class reaction waits for the next one."""
        if hook is None:
            return None

        def only(parts):
            if self.answered == "gift":
                return parts, []
            self.answered = "class"
            return hook(parts)
        return only

    def _one_word(self: Encounter, hook: Callable | None) -> Callable | None:
        """The same for a class reaction that answers the attack roll."""
        if hook is None:
            return None

        def only(total: int) -> int:
            if self.answered == "gift":
                return total
            self.answered = "class"
            return hook(total)
        return only

    def _d20_answers(self: Encounter, a: Combatant, t: Combatant, s: Swing) -> Callable:
        def hook(d20, lands: Callable, again: Callable):
            if s.armed == "second-glance" and not lands(d20):
                s.fired = True
                new = again()
                s.notes.append(f"🌀 Second Glance: {a.name} rolls again: {d20.natural} becomes {new.natural}.")
                d20 = new
            if s.fist:
                d20 = self._dread_again(a, d20, lands, again, s.notes)
            return self._trade_fate(a, t, d20, lands, s.notes)
        return hook

    # --- after it ----------------------------------------------------------------------------------------------------
    def _swung(self: Encounter, srd, a: Combatant, t: Combatant, weapon: str, r: CombatAttack, s: Swing) -> CombatAttack:
        """Everything Gifts do once an attack is resolved."""
        early, notes = list(s.notes), []             # what changed the roll reads before what the blow did
        a.last_d20 = r.roll.natural
        taken = r.damage.taken if r.damage else 0
        fell = r.damage is not None and (r.damage.dropped_to_zero or r.damage.knocked_out)
        labels = {label for label, _, _ in r.extra}
        if taken and a.side != t.side:
            self.hurt_by[t.id] = a.id
        if r.hit:
            self.last_blow[a.id] = (t.id, taken, (r.damage.damage_type if r.damage else "").split(" and ")[0])
        if s.armed and (s.fired or (s.armed == "delayed-thunder" and s.held)):
            g = holds(a.character, s.armed)
            if s.armed == "delayed-thunder":
                notes.append(self._hold_blow(a, t, g, s.held))
            elif s.armed != "second-glance":
                notes.append(f"🌀 {g.name}: " + ("the shot ignores the distance." if s.armed == "long-eye"
                                                  else "nothing shields the target from this one."))
            self._spend_trick(a, g)
            notes += self._gift_drawback(a, g) + self._gift_tip()
        elif s.armed:
            notes.append(f"{a.name}'s {holds(a.character, s.armed).name} wasn't needed, so nothing was spent.")
        if GRUDGE in labels:
            notes += [f"🌀 Old Grudge: {a.name} pays {t.name} back.", *self._pay_trick(a, holds(a.character, "old-grudge"))]
        for x in list(self.lasting_gifts):
            if x["trick"] == "kindled-blade" and x["ally"] == a.id and KINDLED in labels:
                x["hits"] -= 1
                if not x["hits"]:
                    self.lasting_gifts.remove(x)
            elif x["trick"] == "hunters-echo" and x["foe"] == t.id and x["by"] != a.id and a.side != t.side:
                self.lasting_gifts.remove(x)
        if ASH in labels:
            del self.ash[a.id]
        self.fuses.discard(a.id)
        rhyme = holds(a.character, "knuckle-rhyme")
        if rhyme is not None:
            self.rhymes[a.id] = 0 if r.hit else min(rhyme.number(a.character.level), self.rhymes.get(a.id, 0) + 1)
        if r.mirrored and not a.dead:
            n, after = hurt(self, a, r.mirrored, self.last_blow[a.id][2])
            notes += [f"🌀 Mirror Wound: {a.name} takes {n} damage from their own blow.", *after]
        for c, g in s.owed:
            notes += self._gift_drawback(c, g) + self._gift_tip()
        if a.side != t.side:
            notes += self._struck_back(srd, a, t, r, s, taken, fell)
            if fell:
                notes += self._grave_dirt(a, t)
        if (r.hit or r.roll) and not s.shadow and a.id == self.current:
            notes += self._shadow_copies(srd, a, t, weapon)
        return replace(r, notes=(*early, *r.notes, *notes, *self._drain_gifts()))

    def _struck_back(self: Encounter, srd, a: Combatant, t: Combatant, r: CombatAttack, s: Swing, taken: int,
                     fell: bool) -> list[str]:
        """What the target's own Gift does about it."""
        lines: list[str] = []
        if r.critical and t.conscious and holds(t.character, "short-fuse"):
            self.fuses.add(t.id)
            lines.append(f"🌀 Short Fuse: {t.name}'s next attack has Advantage.")
        store = holds(t.character, "storms-ledger")
        if store is not None and r.hit:
            top = store.number(t.character.level)
            self.charges[t.id] = min(top, self.charges.get(t.id, 0) + 1)
            lines.append(f"🌀 Storm's Ledger: {t.name} holds {self.charges[t.id]} of {top} charges.")
        steel = self._lasting("answering-steel", t.id)
        if steel is not None and not r.hit and not s.ranged and t.conscious and a.id not in steel["done"] and not a.down:
            steel["done"].append(a.id)
            n, kind = weapon_damage(self, srd, t)
            n, after = hurt(self, a, n, kind)
            lines += [f"🌀 Answering Steel: {a.name} misses and takes {n} {kind} damage.", *after]
        bitter = self._trick_ready(t, "bitter-aftertaste", awake=False) if fell and not a.down else None
        if bitter is not None and "poisoned" not in a.conditions and add_condition(a, "poisoned")[0]:
            self._last("bitter-aftertaste", t.id, "end", a.id, self._next_end(a.id), undo=[("condition", a.id, "poisoned")])
            lines += [f"🌀 Bitter Aftertaste: {a.name} is Poisoned until the end of its next turn.",
                      *self._pay_trick(t, bitter)]
        if taken and t.conscious:
            lines += self._coward(t)
        return lines

    def _grave_dirt(self: Encounter, a: Combatant, fallen: Combatant) -> list[str]:
        g = self._trick_ready(a, "grave-dirt")
        if g is None or not fallen.down or fallen.side == a.side:
            return []
        foe = self._nearest_foe(a, 10_000, start=fallen.id if self._on_board(fallen) else a.id, skip=fallen.id)
        if foe is None or "frightened" in foe.conditions or "frightened" in foe.condition_immunities:
            return []
        saved, how = saves(self, a, foe, "wis")
        if saved:
            line = f"🌀 Grave Dirt: {how}. {foe.name} holds its nerve."
        else:
            add_condition(foe, "frightened")
            self._last("grave-dirt", a.id, "end", a.id, self._next_end(a.id), undo=[("condition", foe.id, "frightened")])
            line = f"🌀 Grave Dirt: {how}. {foe.name} is Frightened until {a.name}'s next turn ends."
        return [line, *self._pay_trick(a, g)]

    def _on_board(self: Encounter, c: Combatant) -> bool:
        return self.board is None or c.id in self.board.positions

    def _hold_blow(self: Encounter, a: Combatant, t: Combatant, g, held: list) -> str:
        self._last("delayed-thunder", a.id, "end", t.id, self._next_end(t.id), foe=t.id, parts=held,
                   dice=f"{g.number(a.character.level)}d6")
        return (f"🌀 Delayed Thunder: {a.name} holds the blow. It lands at the end of {t.name}'s next turn: "
                f"{sum(n for n, _ in held)} damage, and thunder with it.")

    def _thunder_lands(self: Encounter, x: dict) -> list[str]:
        from isekai_dm.combat.hp import apply_hit
        foe = self.combatants[x["foe"]]
        if foe.down:
            return []
        parts = [*(tuple(p) for p in x["parts"]), (dice(self, x["dice"]), "thunder")]
        report = apply_hit(foe, parts, nonlethal=self.nonlethal)
        return [f"🌀 Delayed Thunder: the blow lands on {foe.name} for {report.taken} damage.",
                *self.after_damage(foe.id, report)]

    def _shadow_copies(self: Encounter, srd, a: Combatant, t: Combatant, weapon: str) -> list[str]:
        """Rising Shadow: once a turn it copies the holder's weapon attack, for half damage."""
        if self._lasting("rising-shadow", a.id) is None or (a.id, "shadow") in self._once_per_turn or t.down:
            return []
        self._once_per_turn.add((a.id, "shadow"))
        kw = self._shadow_reach(srd, a, t, weapon)
        r = self._resolve_attack(srd, a, t, weapon, attack_action=False, damage_hook=_halve, shadow=True, **kw)
        what = f"hits for {r.damage.taken} damage" if r.hit and r.damage else "misses"
        return [f"🌀 Rising Shadow: the shadow copies the attack on {t.name} and {what}.", *r.notes]

    def _shadow_reach(self: Encounter, srd, a: Combatant, t: Combatant, weapon: str) -> dict:
        if self.board is None:
            return {"within_5ft": True, "ranged": False}
        geo = self._geometry(srd, a, t, weapon, None, opportunity=True)
        return {"within_5ft": geo.within_5ft, "ranged": geo.ranged, "ally_adjacent": geo.ally_adjacent,
                "disadvantage_from": geo.disadvantage, "advantage_from": geo.advantage, "cover_bonus": geo.cover_bonus}

    def _paper_double(self: Encounter, a: Combatant, t: Combatant, weapon: str) -> CombatAttack | None:
        """The attack hits the paper copy: it is rolled, and spent on nothing."""
        x = self._lasting("paper-double", t.id)
        if x is None or a.side == t.side:
            return None
        self.lasting_gifts.remove(x)
        if a.id in self.hide_totals:
            self._end_hiding(a.id)
        from isekai_dm.combat.conditions import RollContext
        d20 = roll(DiceExpr(1, 20), self.rng)
        return CombatAttack(a.id, None, weapon, d20, 0, False, False, None, RollContext(RollMode.NORMAL, ()), (),
                            (f"⚔️ {a.name} attacks {t.name} with {weapon}.",
                             f"🌀 Paper Double: the attack tears the paper copy of {t.name} in half instead."))


def _then(first: Callable | None, second: Callable) -> Callable:
    """Two damage hooks in order."""
    if first is None:
        return second

    def both(parts):
        parts, a = first(parts)
        parts, b = second(parts)
        return parts, [*a, *b]
    return both


def _halve(parts):
    """Half of the whole hit, rounded down, taken off type by type."""
    left, out = sum(n for n, _ in parts) // 2, []
    for n, kind in parts:
        keep = min(n, left)
        left -= keep
        out.append((keep, kind))
    return out, []


def weapon_damage(enc, srd, c) -> tuple[int, str]:
    """One roll of the damage of the first melee weapon they carry, or of a fist: (amount, type)."""
    from isekai_dm.combat.iaijutsu import blade_die
    from isekai_dm.combat.pugilist import fist_dice
    for w in (*c.character.weapons, "Unarmed Strike"):
        record = srd.equipment(resolve_weapon(srd, w).rules_index)
        if any(x["index"] == "ranged-weapons" for x in record.get("equipment_categories", [])):
            continue
        text = str(blade_die(srd, c, record["index"]) or fist_dice(srd, c, record["index"])
                   or record["damage"]["damage_dice"])
        amount = (int(text) if text.isdigit() else dice(enc, text)) + modifier(
            c.ability_scores[attack_ability(srd, c.character, w)])
        return max(0, amount), record["damage"]["damage_type"]["index"]
    raise AssertionError("an Unarmed Strike is always there")
