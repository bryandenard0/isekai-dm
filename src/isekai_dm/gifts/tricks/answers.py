"""Gifts that answer for the holder or an ally at the worst moment: Reactions, and falling to 0 HP. Those that spend a
Reaction for an ally fire only when they change the result."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import TYPE_CHECKING

from isekai_dm.combat import ActionError
from isekai_dm.combat.board import BoardError
from isekai_dm.combat.combatant import stat_block
from isekai_dm.gifts.tricks import Trick
from isekai_dm.gifts.tricks.common import dice, free_squares, hurt, put, spot
from isekai_dm.rules.abilities import ABILITY_NAMES, proficiency_bonus
from isekai_dm.srd import SrdLookupError, load_srd

OUT_OF_TIME = "gift-out-of-time"             # while Not Yet lets its holder fall

if TYPE_CHECKING:
    from isekai_dm.combat.combatant import Combatant
    from isekai_dm.combat.encounter import Encounter

MOST_ASH = 10
TRICKS = (
    Trick("cowards-door", "hurt"), Trick("loaned-courage", "save"), Trick("debt-of-ash", "ally_hurt"),
    Trick("last-word", "down"), Trick("not-yet", "down"), Trick("mirror-wound", "hurt"),
    Trick("traded-fate", "ally_attacked"), Trick("returning-tide", "ally_down"),
)


class AnswerTricks:
    def _answer(self: Encounter, c: Combatant) -> None:
        """Spend the Reaction on a Gift; no class reaction answers this attack any more."""
        self.use("reaction", c.id)
        self.answered = "gift"

    # --- the holder is hit ----------------------------------------------------------------------------------------
    def _coward(self: Encounter, c: Combatant) -> list[str]:
        """Coward's Door: to the farthest free square from every foe, if that is farther than here."""
        g = self._trick_ready(c, "cowards-door")
        if g is None or self.board is None or c.id not in self.board.positions or self._lasting("living-wall", c.id):
            return []
        feet, b, here = g.number(c.character.level), self.board, self.board.positions[c.id]
        foes = [b.positions[o.id] for o in self.combatants.values()
                if o.side != c.side and o.conscious and o.id in b.positions]

        def far(sq) -> int:
            return min((b.distance(sq, f) for f in foes), default=0)
        best = max(free_squares(self, here, feet), key=lambda sq: (far(sq), -b.distance(sq, here)), default=None)
        if best is None or far(best) <= far(here):
            return []
        after = put(self, c, best)
        return [f"🌀 Coward's Door: {c.name} vanishes and appears {spot(self, c)}.", *after, *self._pay_trick(c, g)]

    def _mirror(self: Encounter, t: Combatant, s) -> Callable[[], bool]:
        """Asked when a Critical Hit lands: whether Mirror Wound makes it an ordinary one."""
        def undo() -> bool:
            g = self._trick_ready(t, "mirror-wound")
            if g is None or self.answered or not self.may_react(t.id):
                return False
            self._answer(t)
            self._spend_trick(t, g)
            self.reacted.append((t.id, "gift"))
            s.owed.append((t, g))                       # paid once the blow has landed: the price never fells anyone
            s.notes.append(f"🌀 Mirror Wound: the Critical Hit on {t.name} becomes an ordinary one.")
            return True
        return undo

    # --- an ally is in trouble -------------------------------------------------------------------------------------
    def _trade_fate(self: Encounter, a: Combatant, t: Combatant, d20, lands: Callable, notes: list):
        """Traded Fate: a foe's roll against an ally becomes the holder's last one, when that turns a hit into a miss."""
        if a.side == t.side or self.answered or not lands(d20):
            return d20
        for c, g in self._holders("traded-fate"):
            n = c.last_d20
            if c.id == t.id or c.side != t.side or n is None or not self.may_react(c.id):
                continue
            swapped = replace(d20, rolls=(n,), kept=(n,), natural=n, total=n)
            if lands(swapped):
                continue
            self._answer(c)
            notes += [f"🌀 Traded Fate: {c.name} swaps {a.name}'s {d20.natural} for their own last roll, {n}.",
                      *self._pay_trick(c, g)]
            return swapped
        return d20

    def _lend(self: Encounter, t: Combatant, ability: str, dc: int, total: int) -> int:
        """Loaned Courage: what an ally's better save bonus adds, when it turns a failure into a success."""
        for c, g in self._holders("loaned-courage"):
            more = c.save_bonuses[ability] - t.save_bonuses[ability]
            if c.id == t.id or c.side != t.side or more <= 0 or total + more < dc or not self.may_react(c.id):
                continue
            self.use("reaction", c.id)
            self.gift_notes += [f"🌀 Loaned Courage: {t.name} saves with {c.name}'s {ABILITY_NAMES[ability]} bonus.",
                                *self._pay_trick(c, g)]
            return more
        return 0

    def _debt_of_ash(self: Encounter, t: Combatant, damage: int) -> int:
        """Half of the damage that would drop an ally, taken by the holder when that keeps the ally up."""
        half = damage // 2
        if damage < t.hp or damage - half >= t.hp or self.answered:
            return 0
        for c, g in self._holders("debt-of-ash"):
            if c.id == t.id or c.side != t.side or c.hp + c.temp_hp <= half or not self.may_react(c.id):
                continue
            self._answer(c)
            _, after = hurt(self, c, half, "")
            self.ash[c.id] = min(MOST_ASH, half)
            self.gift_notes += [(f"🌀 Debt of Ash: {c.name} takes {half} of the damage to {t.name}. Their next hit deals "
                                f"{self.ash[c.id]} more."), *after, *self._pay_trick(c, g)]
            return half
        return 0

    def _struck_out(self: Encounter, kind: str) -> bool:
        """Struck from the Book: this damage type harms no one for now."""
        return any(x["trick"] == "struck-from-the-book" and x["kind"] == kind for x in self.lasting_gifts)

    def _takes_half(self: Encounter, c: Combatant) -> bool:
        return "gift-statue" in c.effects or self._lasting("all-eyes", c.id) is not None

    def _not_yet_fallen(self: Encounter, c: Combatant, damage: int) -> int:
        """Not Yet: nothing drops them before their time is up. Returns the damage that comes to nothing."""
        return max(0, damage - (c.hp - 1)) if self._lasting("not-yet", c.id) else 0

    # --- someone falls ------------------------------------------------------------------------------------------------
    def _on_the_brink(self: Encounter, c: Combatant) -> list[str]:
        """The holder has just dropped: Last Word, then Not Yet."""
        if c.dead:
            return []
        return self._last_word(c) or self._not_yet(c)

    def _last_word(self: Encounter, c: Combatant) -> list[str]:
        g = self._trick_ready(c, "last-word", awake=False)
        if g is None:
            return []
        saved = (c.hp, c.knocked_out, c.stable, set(c.conditions), set(c.direct_conditions))
        _upright(c)
        found = self._reachable_foe(c)
        lines: list[str] = []
        if found is not None:
            foe, weapon, kw = found
            price = self._pay_trick(c, g)            # first, so that nothing in the attack can start it again
            r = self._resolve_attack(load_srd(), c, foe, weapon, attack_action=False, **kw)
            what = f"hits for {r.damage.taken} damage" if r.hit and r.damage else "misses"
            lines = [f"🌀 Last Word: before falling, {c.name} attacks {foe.name} with the {weapon} and {what}.", *r.notes,
                     *price]
        c.hp, c.knocked_out, c.stable, c.conditions, c.direct_conditions = saved
        return lines

    def _reachable_foe(self: Encounter, c: Combatant):
        """(foe, weapon, attack arguments): whoever struck last if a weapon reaches them, else the nearest foe."""
        srd = load_srd()
        foes = [o for o in self.combatants.values() if o.side != c.side and o.conscious and not self._hidden_from(c, o)]
        foes.sort(key=lambda o: (o.id != self.hurt_by.get(c.id) and o.id != self.striker,
                                 self.board.distance_between(c.id, o.id) if self.board is not None else 0, o.name))
        for foe in foes:
            for w in (*c.character.weapons, "Unarmed Strike") if c.character else (
                    a["name"] for a in stat_block(srd, c)["actions"]):
                if self.board is None:
                    return foe, w, {"within_5ft": True, "ranged": self._attack_shape(srd, c, w, None)[0]}
                try:
                    return foe, w, self._board_kwargs(srd, c, foe, w)
                except (ActionError, BoardError, SrdLookupError):
                    pass
                try:
                    return foe, w, self._board_kwargs(srd, c, foe, w, True)
                except (ActionError, BoardError, SrdLookupError):
                    continue
        return None

    def _not_yet(self: Encounter, c: Combatant) -> list[str]:
        g = self._trick_ready(c, "not-yet", awake=False)
        if g is None or OUT_OF_TIME in c.effects:
            return []
        _upright(c)
        self._last("not-yet", c.id, "end", c.id, self._next_end(c.id))
        return [f"🌀 Not Yet: {c.name} stays on their feet until the end of their next turn.", *self._pay_trick(c, g)]

    def _time_runs_out(self: Encounter, x: dict) -> list[str]:
        """Not Yet ends: they fall now, unless someone healed them in time."""
        from isekai_dm.combat.hp import collapse
        c = self.combatants[x["by"]]
        if c.dead or c.down:
            return []
        if c.hp > 1:
            return [f"🌀 Not Yet: {c.name} was healed in time and stays up."]
        c.effects.add(OUT_OF_TIME)                   # this fall is the one it put off: no second delay
        try:
            after = self.after_damage(c.id, collapse(c, nonlethal=self.nonlethal))
        finally:
            c.effects.discard(OUT_OF_TIME)
        return [f"🌀 Not Yet: {c.name}'s time is up, and they fall.", *after]

    def _tide_returns(self: Encounter, t: Combatant) -> list[str]:
        """Returning Tide: an ally of the holder has dropped, and gets back up."""
        from isekai_dm.combat.hp import heal
        if t.dead or not t.down:
            return []
        for c, g in self._holders("returning-tide"):
            if c.id == t.id or c.side != t.side or not self._gift_near(c.id, t.id, 30):
                continue
            level = c.character.level
            n = heal(t, dice(self, f"{g.number(level)}d8") + proficiency_bonus(level))
            return [f"🌀 Returning Tide: {t.name} regains {n} HP.", *self._pay_trick(c, g)]
        return []


def _upright(c: Combatant) -> None:
    """At 0 HP, and still on their feet at 1 for now."""
    from isekai_dm.combat.conditions import remove_condition
    remove_condition(c, "unconscious")
    if "prone" not in c.direct_conditions:
        c.conditions.discard("prone")
    c.hp, c.knocked_out, c.stable, c.death_successes, c.death_failures = 1, False, False, 0, 0
