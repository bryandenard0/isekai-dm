"""What a caster does to a fight's difficulty (Plan 12, Task 9).

Four ready-made characters meet a full XP budget at the lowest level that allows the caster. One time it includes the
caster, the other time the same XP in monsters that don't cast; everything else is the same, square for square and
seed for seed. The party plays the plain turns a beginner would: walk up and swing."""
import random
from functools import cache

import pytest
from test_bot_levelups import SRD, kit, to_three

from isekai_dm.bot.fights import LONE_CASTERS, MAX_PER_MONSTER, XP_PER_FIGHTER, cr_cap
from isekai_dm.bot.kits import ARRANGEMENTS
from isekai_dm.bot.levelups import suggested_choices
from isekai_dm.bot.pregens import build_pregen
from isekai_dm.combat import ActionError
from isekai_dm.combat.board import BoardError, Square, board_from_layout, reachable
from isekai_dm.combat.class_features import attacks_per_action
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.holding import ASLEEP, DROWSY, VINES, why_idle
from isekai_dm.combat.tactics import enemy_turn
from isekai_dm.rules.levelup import level_up

CASTERS = ("priest-acolyte", "sprite", "dust-mephit", "dryad", "imp", "quasit", "cultist-fanatic", "druid", "priest")
PARTY = ("kaito", "mira", "sora", "goro")
PLAIN = {50: ("goblin-warrior", "skeleton", "zombie"), 100: ("hobgoblin-warrior", "scout", "tough"),
         200: ("bugbear-warrior", "pirate", "goblin-boss"), 450: ("ogre", "berserker", "bandit-captain")}
FIGHTS, LONGEST = 150, 25


def lowest_level(monster: str) -> int:
    return next(n for n in range(1, 6) if SRD.monster(monster)["challenge_rating"] <= cr_cap(n))


@cache
def party_at(level: int) -> tuple:
    out = []
    for key in PARTY:
        ch = build_pregen(SRD, key)
        while ch.level < level:
            ch = level_up(SRD, ch, **suggested_choices(SRD, ch).kwargs)
        out.append(ch)
    return tuple(out)


def _tries(what) -> bool:
    try:
        what()
    except (ActionError, BoardError):
        return False
    return True


def _hero(enc) -> None:
    me, board = enc.actor, enc.board
    if why_idle(me) or me.effects & {ASLEEP, DROWSY}:
        return
    _tries(enc.stand_up)
    if VINES in me.effects:
        _tries(lambda: enc.escape_grapple(SRD))
        return
    if me.character.class_index == "barbarian":
        _tries(lambda: enc.extend_rage(SRD) if me.id in enc.rage_added else enc.rage(SRD))
    if me.character.class_index == "fighter" and me.bloodied:
        _tries(lambda: enc.second_wind(SRD))
    weapon = (*me.character.weapons, "Unarmed Strike")[0]
    for _ in range(attacks_per_action(SRD, me, weapon)):
        foes = [c for c in enc.combatants.values() if c.side == "enemy" and c.conscious]
        if not foes or not me.conscious:
            return
        foe = min(foes, key=lambda c: (board.distance_between(me.id, c.id), c.hp, c.name))
        if board.distance_between(me.id, foe.id) > 5:
            here, there = board.positions[me.id], board.positions[foe.id]
            taken = frozenset(board.positions.values())
            enemy = frozenset(board.positions[c.id] for c in foes)
            spots = reachable(board, here, enc.turns[me.id].movement, blocked=enemy, occupied=taken)
            if spots:
                best = min(spots, key=lambda s: (board.distance(s, there), spots[s], s))
                _tries(lambda best=best: enc.move(SRD, str(best), confirm=True))
        if not me.conscious or board.distance_between(me.id, foe.id) > 5:
            break
        _tries(lambda foe=foe: enc.attack(SRD, foe.id, weapon))
    if enc.turns[me.id].action:
        _tries(enc.dodge)


def _fight(heroes, monsters: list[str], seed: int) -> bool:
    """True when the party wins."""
    rng = random.Random(seed)
    foes = [from_monster(SRD, m, combatant_id=f"foe-{i}") for i, m in enumerate(monsters)]
    mine = [from_character(SRD, ch) for ch in heroes]
    for c in mine:
        c.protected = True
    spots = rng.sample([Square(c, r) for c in range(6, 11) for r in range(8)], len(foes))
    starts = rng.sample([Square(c, r) for c in range(3) for r in range(8)], len(mine))
    board = board_from_layout({"size": [12, 8], "positions": {f.id: str(s) for f, s in zip(foes, spots, strict=True)},
                               "party_start": [str(s) for s in starts]}, [*foes, *mine])
    enc = Encounter([*foes, *mine], rng, board=board)
    while enc.round <= LONGEST and enc.is_over() is None:
        enc.start_turn()
        if enc.actor.in_fight and enc.is_over() is None:
            if enc.actor.side == "enemy":
                enemy_turn(enc, SRD)
            else:
                _hero(enc)
        enc.end_turn()
    return enc.is_over() == "party"


def lineup(caster: str | None, xp: int, level: int, seed: int) -> list[str]:
    """A full budget of plain monsters worth `xp` each, with casters in the first places: one of a kind that start_fight
    allows once, two of a kind that may come in groups."""
    count = min(MAX_PER_MONSTER, len(PARTY) * XP_PER_FIGHTER[level] // xp)
    monsters = [PLAIN[xp][(seed + i) % 3] for i in range(count)]
    many = 0 if caster is None else 1 if caster in LONE_CASTERS else 2
    return [caster] * many + monsters[many:]


@cache
def win_rate(caster: str | None, xp: int, level: int) -> float:
    """Of 100: how often the party wins."""
    return 100 * sum(_fight(party_at(level), lineup(caster, xp, level, seed), seed) for seed in range(FIGHTS)) / FIGHTS


@pytest.mark.parametrize("caster", CASTERS)
def test_casters_are_fair(caster):
    xp, level = SRD.monster(caster)["xp"], lowest_level(caster)
    plain, found = win_rate(None, xp, level), win_rate(caster, xp, level)
    print(f"{caster} (level {level}): {found:.0f}% won, {plain:.0f}% without it")
    assert plain > 15 and found >= plain - 15, f"{caster}: {found:.0f}%, against {plain:.0f}% without it"


CLASSES = tuple(ARRANGEMENTS)


@cache
def duels(monster: str) -> float:
    """Of 100: how often a level 3 character beats this challenger alone, averaged over the classes."""
    each = 24
    won = 0
    for cls in CLASSES:
        ch = to_three(kit(cls, "Soldier"))[0]
        won += sum(_fight((ch,), [monster], seed) for seed in range(each))
    return 100 * won / (each * len(CLASSES))


def test_the_dryads_match():
    spy, dryad = duels("spy"), duels("dryad")
    print(f"dryad: {dryad:.0f}% won, spy: {spy:.0f}%")
    assert spy > 10 and dryad >= spy - 10, f"{dryad:.0f}% against the Dryad, {spy:.0f}% against the Spy"
