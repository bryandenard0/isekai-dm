"""Hiding on the battle board: whether a creature can hide, being spotted, and Search (2024 Hide action).

The engine decides visibility (spec): hiding needs every enemy who can act to be unable to see the hider, or
to see it only past three-quarters or total cover. A hidden creature is found the moment an enemy sees it
clearly: no cover, and not in dim light (the spec's reading of when hiding ends)."""
from __future__ import annotations

from isekai_dm.combat.board import Square
from isekai_dm.combat.conditions import remove_condition
from isekai_dm.combat.sight import can_see, seen_level
from isekai_dm.rules import gear
from isekai_dm.srd import Srd

SIDES = ("party", "enemy")      # in a duel, each fighter's side is their own name instead


class StealthFeatures:
    """Mixed into the Encounter (which provides board, combatants, hide_totals, known, teach)."""

    def _watchers(self, c) -> list:
        """The enemies of `c` on the board who can act."""
        return [o for o in self.combatants.values()
                if o.side != c.side and o.id in self.board.positions and not o.dead and o.hp > 0
                and "incapacitated" not in o.conditions]

    def _named(self, c) -> str:
        """A creature's name, or 'an unseen enemy' while it is hiding (copy never gives a hider away)."""
        return "an unseen enemy" if c.id in self.hide_totals else c.name

    def can_hide(self, srd: Srd, c_id: str) -> tuple[bool, str]:
        """(True, 'Kaito can hide here.') or (False, why not). Changes nothing."""
        c = self.combatants[c_id]
        for w in self._watchers(c):
            if (can_see(self, srd, w.id, c.id, ignore_hiding=True)
                    and self._cover(w, c).level not in ("three-quarters", "total")):
                why = f"{c.name} can't hide here: {self._named(w)} can see {c.name} clearly."
                if any(light.carrier == c.id for light in self.lights):
                    tip = self.teach("torch")
                    why = f"{why} {tip}" if tip else why
                return False, why
        return True, f"{c.name} can hide here."

    def _end_hiding(self, c_id: str) -> None:
        """Hiding is over: the Invisible condition and the hide total go, and no one needs a '?' for it."""
        if c_id in self.hide_totals:
            if not self._spell_holds(c_id, "invisible"):
                remove_condition(self.combatants[c_id], "invisible")
            del self.hide_totals[c_id]
        for seen in self.known.values():
            seen.pop(c_id, None)

    def _reveal_hidden(self, srd: Srd) -> list[str]:
        """After a move, a push or a turn start: an enemy who sees a hidden creature clearly finds it."""
        if self.board is None:
            return []
        notes: list[str] = []
        for hider_id in list(self.hide_totals):
            hider = self.combatants[hider_id]
            if hider_id not in self.board.positions:
                continue
            where = self.board.positions[hider_id]
            for w in self._watchers(hider):
                if (can_see(self, srd, w.id, hider_id, ignore_hiding=True)
                        and self._cover(w, hider).level == "none"
                        and seen_level(self, srd, w.id, where) == "bright"):
                    self._end_hiding(hider_id)
                    notes.append(f"👁️ {self._named(w).capitalize() if w.id in self.hide_totals else w.name} "
                                 f"spots {hider.name}.")
                    tip = self.teach("spotted")
                    if tip:
                        notes.append(tip)
                    break
        return notes

    def _note_hidden(self, c_id: str) -> None:
        """A successful hide: every other side knows where the hider was last seen."""
        c = self.combatants[c_id]
        if self.board is not None and c_id in self.board.positions:
            for side, seen in self.known.items():
                if side != c.side:
                    seen[c_id] = self.board.positions[c_id]

    def _search_in_dim(self, srd: Srd, searcher_id: str, hidden_id: str) -> bool:
        """Searching for a creature in dim light (lightly obscured, as the searcher sees it): Disadvantage."""
        if self.board is None or hidden_id not in self.board.positions:
            return False
        sq: Square = self.board.positions[hidden_id]
        return seen_level(self, srd, searcher_id, sq) == "dim"


HEARING_FT = 30


def hard_to_spot(c) -> int:
    """A Cloak of Elvenkind: Disadvantage on Perception checks to notice its wearer, or 5 off a passive score."""
    return 5 if gear.ELVEN_CLOAK in gear.active(c.character) else 0


def passive_perception(srd: Srd, c) -> int:
    """10 + the Perception bonus. A monster's stat block lists it under senses; use that when it does."""
    if c.character is not None:
        from isekai_dm.rules import derived

        return derived.passive_perception(srd, c.character)
    if c.check_bonuses:
        return 10 + c.check_bonuses["wis"]
    record = srd.monster(c.monster_index) or {}
    listed = record.get("senses", {}).get("passive_perception")
    if listed is not None:
        return int(listed)
    skills = {p["proficiency"]["index"]: p["value"] for p in record.get("proficiencies", [])}
    return 10 + skills.get("skill-perception", (c.ability_scores["wis"] - 10) // 2)


class NoiseFeatures:
    """Hearing hidden creatures move (our reading of the spec's "a ? only if the party heard something")."""

    def _listen(self, srd: Srd, mover_id: str) -> list[str]:
        """After a hidden creature moves: the first enemy within 30 ft who isn't Deafened and whose passive
        Perception meets the hide total hears it, and its side learns the square. Hiding doesn't end."""
        if mover_id not in self.hide_totals:
            return []
        mover = self.combatants[mover_id]
        where = self.board.positions[mover_id]
        for w in self._watchers(mover):
            if ("deafened" in w.conditions or self.board.distance(self.board.positions[w.id], where) > HEARING_FT
                    or passive_perception(srd, w) - hard_to_spot(mover) < self.hide_totals[mover_id]):
                continue
            self.known[w.side][mover_id] = where
            who = "An unseen enemy" if w.id in self.hide_totals else w.name
            notes = [f"👂 {who} hears something near {where}."]
            tip = self.teach("heard")
            return notes + ([tip] if tip else [])
        return []
