"""`isekai-dm board`: Goro, Mira and Kaito fight through a ruined gate on the battle board."""
from __future__ import annotations

import contextlib
import io
import random
from dataclasses import replace

from isekai_dm.combat import ActionError
from isekai_dm.combat.board import board_from_layout, shortest_path, step_cost
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.present.board_text import render_board_text
from isekai_dm.present.combat_explain import explain_attack_line, explain_damage, explain_initiative
from isekai_dm.srd import load_srd

BOARD_SEED = 10
GATE = {
    "size": [10, 8],
    "terrain": {"wall": ["E1", "E2", "E3", "E5", "E6", "E7", "E8"], "rubble": ["F4", "F5"], "water": ["C7", "D7"]},
    "positions": {"goblin-1": "F2", "goblin-2": "F6", "goblin-3": "H2", "tough": "G4", "archer": "J4"},
    "party_start": ["A3", "A4", "A5"],
}


def board_demo(seed: int) -> None:
    from isekai_dm.cli import _martial_party  # the party 1 builds

    srd = load_srd()
    print("📜 Goro, Mira and Kaito reach a ruined gate. Goblins hold the far side.")
    with contextlib.redirect_stdout(io.StringIO()):  # the level-up lines are party 1's demo, not this one
        built = _martial_party(srd)
    built = [replace(ch, weapons=(*ch.weapons, "Shortbow")) if ch.name == "Kaito" else ch for ch in built]
    party = [from_character(srd, ch, protected=True) for ch in built]
    foes = [from_monster(srd, "goblin-warrior", combatant_id=f"goblin-{i}") for i in (1, 2, 3)]
    foes += [from_monster(srd, "tough", combatant_id="tough"),
             from_monster(srd, "goblin-warrior", combatant_id="archer")]
    names = {c.id: c.name for c in party} | {"goblin-1": "Goblin 1", "goblin-2": "Goblin 2", "goblin-3": "Goblin 3",
                                             "tough": "Hobgoblin Tough", "archer": "Goblin Archer"}
    everyone = party + foes
    enc = Encounter(everyone, random.Random(seed), board=board_from_layout(GATE, everyone))
    board = enc.board
    print("\n⚔️ Roll for Initiative.")
    print(explain_initiative(enc, names))
    warned = False

    def alive(side):
        return [c for c in enc.combatants.values() if c.side == side and c.conscious and c.id in board.positions]

    def nearest(c, side):
        return min(alive(side), key=lambda o: (board.distance_between(c.id, o.id), o.id))

    def show(a, target):
        print(explain_attack_line(a, names, target.ac))
        if a.damage:
            print(explain_damage(a.damage, names[target.id], kind=target.kind))

    def report(r):
        for note in r.notes:
            print(note)
        for a in r.attacks:
            target = enc.combatants[a.target_id]
            print(f"{names[a.attacker_id]} makes an opportunity attack against {names[target.id]}!")
            show(a, target)
        for reactor in r.offers:
            weapon = enc.combatants[reactor].character.weapons[0]
            target = enc.combatants[enc.offers[reactor]]
            print(f"{names[reactor]} takes an opportunity attack against {names[target.id]}!")
            show(enc.take_opportunity(srd, reactor, weapon), target)

    def approach(c, target):
        """Move toward the best square next to `target`, as far as movement allows."""
        start = board.positions[c.id]
        blocked = frozenset(sq for cid, sq in board.positions.items()
                            if enc.combatants[cid].side != c.side or enc.combatants[cid].dead)
        goal_sq = board.positions[target.id]
        options = []
        for dc in (-1, 0, 1):
            for dr in (-1, 0, 1):
                sq = type(goal_sq)(goal_sq.col + dc, goal_sq.row + dr)
                if (dc or dr) and board.in_bounds(sq) and board.terrain_at(sq) != "wall" and board.occupant(sq) is None:
                    found = shortest_path(board, start, sq, blocked=blocked)
                    if found:
                        options.append((found[0], str(sq), found[1]))
        if not options:
            return
        _, _, path = min(options)
        budget, dest = enc.turns[c.id].movement, None
        for sq in path:
            budget -= step_cost(board, sq)
            if budget < 0:
                break
            if board.occupant(sq) is None:
                dest = sq
        if dest is not None and dest != start:
            report(enc.move(srd, str(dest), confirm=True))

    def melee(c, weapon):
        target = nearest(c, "enemy" if c.side == "party" else "party")
        if board.distance_between(c.id, target.id) > 5:
            approach(c, target)
        if c.conscious and board.distance_between(c.id, target.id) <= 5:
            a = enc.attack(srd, target.id, weapon)
            print(f"{names[c.id]} attacks {names[target.id]} with {a.name}.")
            show(a, target)

    def shoot(c, weapon):
        clear = [o for o in alive("enemy" if c.side == "party" else "party") if enc._cover(c, o).level != "total"]
        if not clear:
            print(f"{names[c.id]} has no clear shot and waits.")
            return
        target = min(clear, key=lambda o: (board.distance_between(c.id, o.id), o.id))
        a = enc.attack(srd, target.id, weapon)
        print(f"{names[c.id]} shoots {names[target.id]} with {a.name}.")
        show(a, target)

    last_round = 0
    while enc.round <= 10 and not enc.is_over():
        actor = enc.actor
        for note in enc.start_turn():
            print(note)
        if enc.round != last_round:
            last_round = enc.round
            print(f"\n── Round {enc.round} ──")
            print(render_board_text(enc, names))
        if not actor.conscious:
            enc.end_turn()
            continue
        print(f"\n{names[actor.id]}'s turn.")
        try:
            if actor.id == "Kaito":
                threat = [o for o in alive("enemy") if board.distance_between("Kaito", o.id) <= 5]
                if threat and not warned:
                    warned = True
                    back = next((s for s in ("A2", "A6", "B1", "B7", "A1", "A8") if board.occupant(board.square(s)) is None),
                                None)
                    if back:
                        first = enc.move(srd, back)
                        report(first)
                        if not first.moved:
                            print("Kaito moves anyway!")
                            report(enc.move(srd, back, confirm=True))
                if actor.conscious and threat and warned and any(
                        board.distance_between("Kaito", o.id) <= 5 for o in alive("enemy")):
                    melee(actor, "Shortsword")  # cornered: blades instead of the bow
                elif actor.conscious:
                    shoot(actor, "Shortbow")
            elif actor.id == "archer":
                shoot(actor, "Shortbow")
            elif actor.kind == "monster":
                melee(actor, "Mace" if actor.monster_index == "tough" else "Scimitar")
            else:
                melee(actor, actor.character.weapons[0])
        except ActionError as e:
            print(f"({names[actor.id]} can't: {e})")
        enc.end_turn()
        for note in enc.end_turn_notes:
            print(note)
    print(f"\n── Final board ──\n{render_board_text(enc, names)}")
    winner = enc.is_over()
    print("\n🏆 The party wins!" if winner == "party" else
          "\n💤 The party is knocked out." if winner == "enemy" else "\n⏳ The fight goes on...")
