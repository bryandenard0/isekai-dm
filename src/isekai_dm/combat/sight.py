"""What each creature on the battle board can see: light levels, light sources, darkvision, fog and walls.

Light (2024): a square is bright, dim or in darkness. Dim light is lightly obscured; darkness and fog are
heavily obscured, and a creature can't see into them. Darkvision, out to its range, sees darkness as dim
light and dim light as bright; nothing sees through fog.

Spells add zones on top of the terrain: Fog Cloud's fog, and Darkness's magical darkness, which darkvision
can't see through and only magical light (the Light cantrip) can brighten."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from isekai_dm.combat import ActionError
from isekai_dm.combat.board import Square, cover, segment_squares
from isekai_dm.srd import Srd

LEVELS = ("darkness", "dim", "bright")


@dataclass
class Light:
    kind: str
    bright: int
    dim: int
    carrier: str | None = None  # a combatant carrying it; the light moves with them
    square: Square | None = None  # where it lies when no one carries it
    magical: bool = False  # the Light cantrip: it can brighten magical darkness
    caster_id: str | None = None  # who cast it, for a magical light


@dataclass
class Zone:
    """A spell's or a Gift's effect on squares: 'fog', 'magical-darkness', 'stones', 'ice' or 'vines'."""
    kind: str
    squares: frozenset[Square] = field(default_factory=frozenset)
    caster_id: str = ""
    spell: str = ""  # the spell's index
    name: str = ""   # the spell's name, for the legend


OWN_DARK = "gift:black-tide"  # Darkness its maker can see through


def in_zone(enc, sq: Square, kind: str, observer_id: str | None = None) -> bool:
    return any(z.kind == kind and sq in z.squares and not (z.spell == OWN_DARK and z.caster_id == observer_id)
               for z in getattr(enc, "zones", ()))


def is_fog(enc, sq: Square) -> bool:
    """Fog terrain, or a Fog Cloud."""
    return enc.board.terrain_at(sq) == "fog" or in_zone(enc, sq, "fog")


TORCH = ("torch", 20, 20)  # 2024 Torch: Bright Light 20 ft and Dim Light for an additional 20 ft


def torch(carrier: str | None = None, square: Square | None = None) -> Light:
    return Light(*TORCH, carrier=carrier, square=square)


CANDLE = "candle"          # Pocket Candle: it can't be dropped or passed on
LIGHT_SPELL = ("light", 20, 20)  # 2024 Light: Bright Light in a 20-foot radius and Dim Light for 20 feet more


def lit_squares(enc, light: Light) -> set[Square]:
    """The squares this light reaches (bright or dim): within its range, with no wall's total cover."""
    board = enc.board
    src = light_source_square(enc, light)
    if src is None:
        return set()
    reach = light.bright + light.dim
    return {sq for sq in (Square(c, r) for c in range(board.width) for r in range(board.height))
            if board.distance(src, sq) <= reach and (sq == src or cover(board, src, sq).level != "total")}


def light_source_square(enc, light: Light) -> Square | None:
    if light.carrier is not None:
        return enc.board.positions.get(light.carrier)
    return light.square


def light_at(enc, sq: Square, observer_id: str | None = None) -> str:
    """The light level of a square: its base (the board's ambient light, or darkness on a darkness square),
    raised by any light source that reaches it. Walls block light. Magical darkness stays dark except where a
    magical light reaches it."""
    board = enc.board
    magic_dark = in_zone(enc, sq, "magical-darkness", observer_id)
    level = "darkness" if magic_dark or board.terrain_at(sq) == "darkness" else board.ambient
    for light in getattr(enc, "lights", ()):
        src = light_source_square(enc, light)
        if src is None or (magic_dark and not light.magical):
            continue
        d = board.distance(src, sq)
        if d > light.bright + light.dim:
            continue
        if src != sq and cover(board, src, sq).level == "total":
            continue
        lit = "bright" if d <= light.bright else "dim"
        if LEVELS.index(lit) > LEVELS.index(level):
            level = lit
    return level


_FEET = re.compile(r"(\d+)")


def darkvision(srd: Srd, c) -> int:
    """Darkvision range in feet: a character's species trait (darkvision-60/-120), or a monster's senses."""
    if c.character is not None:
        species = srd.species(c.character.species_index) or {}
        for trait in species.get("traits", []):
            if trait["index"].startswith("darkvision-"):
                return int(trait["index"].rsplit("-", 1)[1])
        return 0
    if c.monster_index:
        found = _FEET.search(str((srd.monster(c.monster_index) or {}).get("senses", {}).get("darkvision", "")))
        return int(found.group(1)) if found else 0
    return 0


def seen_level(enc, srd: Srd, observer_id: str, sq: Square) -> str:
    """How a square looks to this observer: 'bright', 'dim', 'darkness', or 'obscured' (fog)."""
    if is_fog(enc, sq):
        return "obscured"
    level = light_at(enc, sq, observer_id)
    observer = enc.combatants[observer_id]
    reach = darkvision(srd, observer)
    if reach and level != "bright" and not in_zone(enc, sq, "magical-darkness", observer_id) and enc.board.distance(enc.board.positions[observer_id], sq) <= reach:
        level = LEVELS[LEVELS.index(level) + 1]
    return level


def heavily_obscured(enc, srd: Srd, observer_id: str, sq: Square) -> bool:
    return seen_level(enc, srd, observer_id, sq) in ("darkness", "obscured")


def can_see(enc, srd: Srd, observer_id: str, target_id: str, *, ignore_hiding: bool = False) -> bool:
    """Whether the observer can see the target. `ignore_hiding` sets aside the Invisible condition that
    hiding gives (the question is then whether the hider is in plain view), but not real invisibility."""
    observer, target = enc.combatants[observer_id], enc.combatants[target_id]
    if "blinded" in observer.conditions:
        return False
    if "invisible" in target.conditions and not (
            ignore_hiding and target_id in enc.hide_totals and not enc._spell_holds(target_id, "invisible")):
        return False
    board = enc.board
    if board is None:
        return True
    here, there = board.positions[observer_id], board.positions[target_id]
    if cover(board, here, there).level == "total":
        return False
    if is_fog(enc, here) and board.distance(here, there) > 5:
        return False
    return not any(heavily_obscured(enc, srd, observer_id, sq) for sq in [*segment_squares(here, there), there])


class LightFeatures:
    """Light sources in a fight. Mixed into the Encounter."""

    def _place_light(self, caster, p, at: str | None, reach: int | None = None) -> Square | None:
        """Where a Light spell goes: None for an object the caster carries, or a square within reach (Touch).
        Raises SpellError before anything is spent."""
        from isekai_dm.combat.board import BoardError
        from isekai_dm.combat.reach import possessive
        from isekai_dm.rules.spellcasting import SpellError

        if at is None:
            return None
        reach = p.range_ft if reach is None else reach
        try:
            sq = self.board.square(at)
        except BoardError as e:
            raise SpellError(str(e)) from None
        if self.board.terrain_at(sq) == "wall":
            raise SpellError(f"{sq} is a wall; Light needs an object to shine from.")
        d = self.board.distance(self.board.positions[caster.id], sq)
        if d > reach:
            raise SpellError(f"{sq} is {d} ft away, out of {possessive(p.name)} range ({reach} ft).")
        return sq

    def _shine_light(self, caster, p, where: Square | None) -> list[str]:
        """The Light spell takes hold; casting it again ends the caster's earlier one."""
        self.lights = [x for x in self.lights if not (x.magical and x.caster_id == caster.id and x.kind == "light")]
        self.lights.append(Light(*LIGHT_SPELL, carrier=caster.id if where is None else None, square=where,
                                 magical=True, caster_id=caster.id))
        thing = f"{caster.name}'s gear" if where is None else f"the object at {where}"
        return [(f"✨ {caster.name}'s {p.name}: {thing} sheds Bright Light for {LIGHT_SPELL[1]} ft and Dim Light "
                f"for {LIGHT_SPELL[2]} ft more.")]

    def _dispel_lights(self, squares: frozenset[Square], caster, spell_name: str) -> list[str]:
        """Darkness dispels any Light (a spell of level 2 or lower) whose light overlaps its area."""
        notes = []
        for light in list(self.lights):
            if light.magical and light.kind == "light" and lit_squares(self, light) & squares:
                self.lights.remove(light)
                owner = self.combatants[light.caster_id].name if light.caster_id else "a"
                notes.append(f"{caster.name}'s {spell_name} snuffs out {owner}'s Light.")
        return notes

    def drop_light(self, srd: Srd) -> str:
        """The current combatant drops a light it carries: free, once per turn (the free object interaction)."""
        me = self.combatants[self.current]
        light = next((x for x in self.lights if x.carrier == me.id and x.kind != CANDLE), None)
        if light is None:
            raise ActionError(f"{me.name} isn't carrying a light.")
        if (me.id, "object-interaction") in self._once_per_turn:
            raise ActionError(f"{me.name} has already handled an object this turn.")
        self._once_per_turn.add((me.id, "object-interaction"))
        light.carrier, light.square = None, self.board.positions[me.id]
        return f"{me.name} drops the {light.kind} at {light.square}."
