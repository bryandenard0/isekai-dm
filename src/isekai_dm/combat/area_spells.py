"""Area spells on the battle board: who an area catches, from where, and what shields them. Mixed into Encounter."""
from __future__ import annotations

from dataclasses import dataclass

from isekai_dm.combat.areas import DIRECTIONS, SELF_SHAPES, area_squares, describe_area, parse_aim
from isekai_dm.combat.board import COVER_BONUS, BoardError, Square, cover
from isekai_dm.combat.reach import possessive
from isekai_dm.combat.sight import Zone
from isekai_dm.rules.invocations import has_invocation
from isekai_dm.rules.spellcasting import SpellError
from isekai_dm.srd.spell_profiles import SpellProfile

EMOJI = {"fire": "🔥", "thunder": "⚡", "lightning": "⚡"}
# spell index -> (zone kind, emoji, what the caster is told, what's said when it ends, tip)
ZONE_SPELLS = {
    "fog-cloud": ("fog", "🌫️", "", "The fog clears.", "fog"),
    "darkness": ("magical-darkness", "🌑", " Darkvision can't see through it.", "The darkness lifts.",
                 "magical-darkness"),
    "entangle": ("vines", "🌿", " It costs double to cross.", "The vines wither.", ""),
}


@dataclass(frozen=True)
class AreaCast:
    """Where an area landed: its squares, its point of origin and who it caught (in turn order)."""
    squares: frozenset[Square]
    origin: Square
    caught: tuple[str, ...]
    notes: tuple[str, ...]  # the summary line and the walls that shielded someone


def is_self_area(p: SpellProfile) -> bool:
    return p.area is not None and (p.area[0] in SELF_SHAPES or p.range_ft == 0)


class AreaSpellFeatures:
    """Placing an area spell and finding who it catches."""

    def _spell_range(self, caster, p: SpellProfile, *, distant: bool = False) -> int | None:
        """The range this caster casts the spell at: Eldritch Spear adds 30 ft per Warlock level to its chosen
        cantrip; Distant Spell doubles a range, or makes Touch 30 ft. Self (0) and unlimited (None) stay."""
        reach = p.range_ft
        if not reach:
            return reach
        ch = caster.character
        if ch is not None and ch.class_index == "warlock" and has_invocation(ch, "eldritch-spear", p.index):
            reach += 30 * ch.level
        if distant:
            reach = 30 if reach == 5 else reach * 2
        return reach

    def _place_area(self, srd, caster, p: SpellProfile, *, at: str | None, aim: str | None,
                    range_ft: int | None = None) -> tuple[frozenset[Square], Square, str | None]:
        """(squares, point of origin, aim) for an area spell; every refusal raises SpellError before anything
        is spent."""
        board = self.board
        shape, size = p.area
        here = board.positions[caster.id]
        if is_self_area(p):
            if at is not None:
                raise SpellError(f"{p.name} goes out from {caster.name}: aim it with aim=, not at=.")
            if aim is None:
                raise SpellError(f"{p.name} fills a {size}-foot {shape.title()} from {caster.name}: aim it with aim= "
                                 f"({', '.join(DIRECTIONS)}).")
            try:
                aim = parse_aim(aim)
            except BoardError as e:
                raise SpellError(str(e)) from None
            return area_squares(board, shape, size, origin=here, aim=aim), here, aim
        reach = range_ft if range_ft is not None else self._spell_range(caster, p)
        if aim is not None:
            raise SpellError(f"{p.name} is placed at a point: use at=, not aim=.")
        if at is None:
            radius = "-radius" if shape in ("sphere", "cylinder") else ""
            raise SpellError(f"{p.name} fills a {size}-foot{radius} {shape.title()}: place it with at= "
                             f"(a square within {reach} ft).")
        try:
            point = board.square(at)
        except BoardError as e:
            raise SpellError(str(e)) from None
        d = board.distance(here, point)
        if reach is not None and d > reach:
            raise SpellError(f"{point} is {d} ft away, out of {possessive(p.name)} range ({reach} ft).")
        if point != here and cover(board, here, point).level == "total":
            raise SpellError(f"There's no clear line from {caster.name} to {point}.")
        return area_squares(board, shape, size, origin=point), point, None

    def _area_catch(self, caster, p: SpellProfile, squares: frozenset[Square], origin: Square,
                    aim: str | None) -> AreaCast:
        """Every living creature in the area, unless walls give it total cover from the point of origin."""
        board = self.board
        shape, size = p.area
        caught: list[str] = []
        notes: list[str] = []
        for cid in self.turn_order():
            c = self.combatants[cid]
            at = board.positions.get(cid)
            if c.dead or at is None or at not in squares or (p.index == "entangle" and cid == caster.id):
                continue
            if at != origin:
                walls = cover(board, origin, at)
                if walls.level == "total":
                    wall = f" by the wall at {walls.walls[0]}" if walls.walls else ""
                    notes.append(f"{c.name} is shielded from the {shape.title()}{wall}.")
                    continue
            caught.append(cid)
        where = describe_area(shape, size, origin=origin, aim=aim, caster=caster.name)
        emoji = EMOJI.get(p.damage_type or "", "💥")
        if caught:
            who = [self.combatants[cid].name for cid in caught]
            listed = who[0] if len(who) == 1 else ", ".join(who[:-1]) + " and " + who[-1]
            head = f"{emoji} {p.name}: {where} catches {listed}."
        else:
            head = f"{p.name} catches no one."
        return AreaCast(squares, origin, tuple(caught), (head, *notes))

    def _area_save_cover(self, p: SpellProfile, area: AreaCast,
                         targets: list[str]) -> tuple[dict[str, tuple[int, str]], list[str]]:
        """Dexterity saves against an area add the cover walls give from its point of origin."""
        bonus: dict[str, tuple[int, str]] = {}
        notes: list[str] = []
        if p.save_ability != "dex":
            return bonus, notes
        for tid in targets:
            at = self.board.positions[tid]
            found = cover(self.board, area.origin, at) if at != area.origin else None
            if found is None or found.level not in COVER_BONUS or not COVER_BONUS[found.level]:
                continue
            n = COVER_BONUS[found.level]
            bonus[tid] = (n, f"{found.level} cover")
            notes.append(f"{self.combatants[tid].name} has {found.level} cover from the wall at {found.walls[0]}: "
                         f"+{n} to its Dexterity save.")
        return bonus, notes

    def _open_zone(self, srd, caster, p: SpellProfile, squares: frozenset[Square], origin: Square) -> list[str]:
        """Fog Cloud or Darkness takes hold: the zone lasts as long as the caster's concentration."""
        kind, emoji, tail, _, tip_key = ZONE_SPELLS[p.index]
        self.zones.append(Zone(kind, squares, caster.id, p.index, p.name))
        shape, size = p.area
        notes = [f"{emoji} {caster.name}'s {p.name} fills {describe_area(shape, size, origin=origin)}.{tail}"]
        if kind == "magical-darkness":
            notes += self._dispel_lights(squares, caster, p.name)
        notes += [x for x in (self.teach(tip_key) if tip_key else "",) if x]
        self._roughen()
        return notes + self._reveal_hidden(srd)

    def _close_zones(self, caster_id: str, spell: str) -> list[str]:
        """The caster's concentration on a zone spell ended: the zone goes, and anyone it hid may be seen."""
        gone = [z for z in self.zones if z.caster_id == caster_id and z.spell == spell]
        if not gone:
            return []
        self.zones = [z for z in self.zones if z not in gone]
        self._roughen()
        from isekai_dm.srd import load_srd

        return [ZONE_SPELLS[spell][3], *self._reveal_hidden(load_srd())]

    def _area_targets(self, caster, p: SpellProfile, area: AreaCast, named: list[str]) -> list[str]:
        """The creatures the spell affects: everyone caught, or for 'of your choice' spells the named ones."""
        if not named and p.of_choice and p.max_targets:  # Slow: up to six, and the caster would pick foes
            foes = [t for t in area.caught if self.combatants[t].side != caster.side]
            return sorted(foes, key=lambda t: self.board.distance(area.origin, self.board.positions[t]))[:p.max_targets]
        if not named:
            return list(area.caught)
        if not p.of_choice:
            raise SpellError(f"{p.name} catches everyone in its {p.area[0].title()}; aim it and leave out targets.")
        for t in named:
            if t not in area.caught:
                raise SpellError(f"{self._get(t).name} isn't in the {p.area[0].title()}.")
        return list(named)
