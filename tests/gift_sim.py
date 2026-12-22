"""Whole fights through the bot's own path, to see that each fight Gift works in one and how much it is worth.

Four level 1 fighters who move to the nearest foe and hit it, against goblins; the holder uses the Gift the first turn
it could help. The suite plays one or two fights with every Gift. To measure win rates (not part of the suite):

    python tests/gift_sim.py 200              every fight Gift, 200 fights each
    python tests/gift_sim.py 1000 rising-shadow heavy-shadow
"""
from __future__ import annotations

import random
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

from isekai_dm.bot.fights import Fight, FightError, attack_names, castable, check_steps, resolve_round
from isekai_dm.bot.pregens import PREGENS
from isekai_dm.combat.board import board_from_layout, reachable
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.gifts.library import find, unique_library
from isekai_dm.gifts.tricks import trick
from isekai_dm.rules.character import build_character
from isekai_dm.srd import load_srd

SRD = load_srd()
LIMIT = {"C": 5, "B": 8, "A": 12, "S": 15}          # points of the party's win rate one Gift may add
STARTS = ["C5", "C6", "B5", "B6"]
FOES = ["H3", "H6", "H9", "J4", "J8", "J2", "J6", "J10"]              # 10 to 15 ft apart, as the DM lays fights out


def characters(holder: str = "mira"):
    names = [holder, *(k for k in ("mira", "goro", "kaito", "sora") if k != holder)][:4]
    return [build_character(SRD, name=k.title(), **PREGENS[k]) for k in names]


BASE = {}


def new_fight(name: str | None, seed: int, foes: int, holder: str = "mira", level: int = 1) -> Fight:
    if holder not in BASE:
        BASE[holder] = characters(holder)
    party = [replace(c, gift_id="") for c in BASE[holder]]
    if name:
        party[0] = replace(party[0], gift_id=find(name).id)
    heroes = [from_character(SRD, c, protected=True) for c in party]
    enemies = [replace(from_monster(SRD, "Goblin Warrior", combatant_id=f"goblin-{i + 1}"), name=f"Goblin {i + 1}")
               for i in range(foes)]
    everyone = [*heroes, *enemies]
    layout = {"size": [12, 12], "terrain": {}, "party_start": STARTS,
              "positions": {c.id: sq for c, sq in zip(enemies, FOES, strict=False)}}
    enc = Encounter(everyone, random.Random(seed), board=board_from_layout(layout, everyone))
    return Fight("Sim", "", enc, {f"u{i}": c.id for i, c in enumerate(heroes)})


def _nearest(enc, me, foes):
    return min(foes, key=lambda c: (enc.board.distance_between(me.id, c.id), c.hp, c.id))


def _plan(fight: Fight, me, claimed: set) -> list[dict]:
    """Go to the nearest foe and hit it. `claimed`: squares the others are heading for."""
    enc = fight.enc
    foes = [c for c in enc.combatants.values() if c.side != me.side and not c.down]
    if not foes:
        return []
    foe = _nearest(enc, me, foes)
    if "Sacred Flame" in castable(SRD, me.character) and enc.board.distance_between(me.id, foe.id) <= 60:
        return [{"kind": "cast", "spell": "Sacred Flame", "target": foe.id}]
    steps = []
    names = attack_names(fight, me, [])
    weapon = "Kunai" if "Kunai" in names else names[0]           # Kaito fights with the light blade
    if enc.board.distance_between(me.id, foe.id) > 5:
        taken = frozenset(enc.board.positions.values())
        taken |= claimed
        spots = reachable(enc.board, enc.board.positions[me.id], me.speed, blocked=enc._enemy_squares(me), occupied=taken)
        if spots:
            there = enc.board.positions[foe.id]
            best = min(spots, key=lambda sq: (max(abs(sq.col - there.col), abs(sq.row - there.row)), str(sq)))
            claimed.add(best)
            steps.append({"kind": "move", "square": str(best)})
    steps.append({"kind": "attack", "target": foe.id, "weapon": weapon})
    return steps


def with_gift(fight: Fight, me, steps: list[dict]) -> list[list[dict]]:
    """Plans that use the Gift, best first; the first that checks out is taken."""
    from isekai_dm.gifts.library import gift
    enc, g = fight.enc, gift(me.character.gift_id)
    t = trick(g.trick)
    if (t.run is None and not t.next_attack) or enc._trick_left(me, g) == 0:
        return []
    if g.trick == "handy-shadow" or (g.trick == "storms-ledger" and enc.charges.get(me.id, 0) < 2):
        return []
    if any(x["by"] == me.id for x in enc.lasting_gifts):
        return []
    foes = [c for c in enc.combatants.values() if c.side != me.side and not c.down]
    allies = [c for c in enc.combatants.values() if c.side == me.side and c.id != me.id and c.conscious]
    use = {"kind": "ability", "name": "gift"}
    target = next((s["target"] for s in steps if s["kind"] == "attack"), None)
    if t.target == "ally" or g.trick == "gate-step":
        order = sorted(allies, key=lambda c: (enc.board.distance_between(me.id, c.id), c.hp))
        choices = [{**use, "target": c.id} for c in order]
    elif t.target:
        choices = [{**use, "target": c.id} for c in sorted(foes, key=lambda c: c.id != target)]
    else:
        choices = [use]
    if g.trick in ("nail-rain", "falling-star", "loose-stones", "gate-step", "black-tide"):
        choices = [{**c, "option": str(enc.board.positions[f.id])} for c in choices for f in foes]
        if g.trick == "gate-step":
            choices = [{**c, "option": "G9"} for c in choices[:1]]
    if g.trick == "storms-ledger" and target:
        choices = [{**use, "target": target}]
    if t.options and g.trick == "struck-from-the-book":
        choices = [{**use, "option": "slashing"}]
    if g.trick == "hearts-exchange":
        choices = [{**c, "amount": max(1, me.hp // 2)} for c in choices if enc.combatants[c["target"]].hp <= 3]
    if g.trick == "green-hour" and not any(c.hp <= c.max_hp // 2 for c in allies):
        return []
    if g.trick == "statue-breath":
        return [[choices[0]]]
    if g.trick == "spare-moment":
        choices = [{**use}]
    after = t.moment == "hit" and not t.next_attack or g.trick in ("low-sun", "frost-print")
    if after or g.trick in ("bramble-pelt", "all-eyes", "pocket-gale", "stillwater-hush"):
        return [[*steps, c] for c in choices]
    cut = next((i for i, s in enumerate(steps) if s["kind"] == "attack"), 0)
    return [[*steps[:cut], c, *steps[cut:]] for c in choices]


def play(name: str | None, seed: int, foes: int = 5, holder: str = "mira", rounds: int = 12) -> tuple[str, list[str]]:
    """One whole fight. Returns who won and everything that was said."""
    fight = new_fight(name, seed, foes, holder)
    enc, said = fight.enc, []
    for _ in range(rounds):
        claimed: set = set()
        for player, cid in fight.fighters.items():
            me = enc.combatants[cid]
            if not me.conscious:
                continue
            steps = _plan(fight, me, claimed)
            for plan in (with_gift(fight, me, steps) if name and player == "u0" else []):
                try:
                    fight.plans[cid] = check_steps(fight, player, plan)
                    break
                except FightError as e:
                    said.append(f"(refused: {e})")
            else:
                fight.plans[cid] = check_steps(fight, player, steps) if steps else [{"kind": "dodge"}]
        result = resolve_round(fight, SRD)
        said += result.lines
        fight.plans = {}
        if result.over:
            return result.over, said
    return "neither", said


def wins(name: str | None, seeds: range, foes: int = 5) -> int:
    return sum(play(name, s, foes)[0] == "party" for s in seeds)


def _measure(job):
    return job[0], wins(*job)


def main(fights: int, tricks: list[str], foes: int = 5) -> None:
    gifts = [g for g in unique_library() if g.where == "fight" and (not tricks or g.trick in tricks)]
    seeds = range(fights)
    with ProcessPoolExecutor(6) as pool:
        got = dict(pool.map(_measure, [(None, seeds, foes), *((g.name, seeds, foes) for g in gifts)]))
    plain = 100 * got[None] / fights
    print(f"Without a Gift the party wins {plain:.1f}% of {fights} fights against {foes} goblins.")
    for g in sorted(gifts, key=lambda g: ("CBAS".index(g.rank), g.name)):
        more = 100 * got[g.name] / fights - plain
        print(f"{g.rank}  {g.name:<22} {more:+6.1f}  {'OVER ' + str(LIMIT[g.rank]) if more > LIMIT[g.rank] else ''}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 200, sys.argv[2:])
