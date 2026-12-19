"""Area spells on the battle board: who an area catches, from where, and what shields them. Mixed into Encounter."""
from __future__ import annotations

from dataclasses import dataclass

from isekai_dm.combat.areas import DIRECTIONS, SELF_SHAPES, area_squares, describe_area, parse_aim
from isekai_dm.combat.board import COVER_BONUS, BoardError, Square, cover
from isekai_dm.rules.spellcasting import SpellError
from isekai_dm.srd.spell_profiles import SpellProfile

EMOJI = {"fire": "🔥", "thunder": "⚡", "lightning": "⚡"}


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

    def _area_range(self, srd, caster, p: SpellProfile) -> int | None:
        return p.range_ft  # Distant Spell and Eldritch Spear adjust this later

    def _place_area(self, srd, caster, p: SpellProfile, *, at: str | None, aim: str | None,
                    range_ft: int | None = None) -> tuple[frozenset[Square], Square, str | None]:
        """(squares, point of origin, aim) for an area spell; every refusal raises SpellError before anything
        is spent."""
        board = self.board
        shape, size = p.area
        here = board.positions[caster.id]
        if is_self_area(p):
            if aim is None:
                raise SpellError(f"{p.name} fills a {size}-foot {shape.title()} from {caster.name}: aim it with aim= "
                                 f"({', '.join(DIRECTIONS)}).")
            try:
                aim = parse_aim(aim)
            except BoardError as e:
                raise SpellError(str(e)) from None
            return area_squares(board, shape, size, origin=here, aim=aim), here, aim
        reach = range_ft if range_ft is not None else self._area_range(srd, caster, p)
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
            raise SpellError(f"{point} is {d} ft away, out of {p.name}'s range ({reach} ft).")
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
        for cid in self.order:
            c = self.combatants[cid]
            at = board.positions.get(cid)
            if c.dead or at is None or at not in squares:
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

    def _area_targets(self, p: SpellProfile, area: AreaCast, named: list[str]) -> list[str]:
        """The creatures the spell affects: everyone caught, or for 'of your choice' spells the named ones."""
        if not named:
            return list(area.caught)
        if not p.of_choice:
            raise SpellError(f"{p.name} catches everyone in its {p.area[0].title()}; aim it and leave out targets.")
        for t in named:
            if t not in area.caught:
                raise SpellError(f"{self._get(t).name} isn't in the {p.area[0].title()}.")
        return list(named)
