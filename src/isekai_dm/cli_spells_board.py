"""`isekai-dm board --scene spells`: Mei, Rin and Sora fight a goblin war band in a ruined hall at dusk.

Shows spell areas and battlefield magic on the battle board: Burning Hands aimed into a cone (drawn on the
board), walls shielding creatures from an area, Darkness cast mid-fight on the archers (who then can't see
the party), and a class feature refused for range."""
from __future__ import annotations

import contextlib
import io
import random
from dataclasses import replace

from isekai_dm.combat import ActionError
from isekai_dm.combat.areas import DIRECTIONS, area_squares
from isekai_dm.combat.board import Square, board_from_layout, shortest_path, step_cost
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.sight import can_see
from isekai_dm.present.board_text import render_board_text
from isekai_dm.present.combat_explain import explain_attack_line, explain_damage, explain_initiative
from isekai_dm.present.spell_explain import explain_spell
from isekai_dm.rules.spellcasting import SpellError, slots_left
from isekai_dm.srd import load_srd

SPELLS_SEED = 13
HALL = {
    "size": [12, 10],
    "terrain": {"wall": ["D1", "D2", "D9", "D10", "H3", "H4", "H7", "H8"], "rubble": ["F5", "F6"]},
    "positions": {"goblin-1": "F3", "goblin-2": "G4", "boss": "J5",
                  "archer-1": "K2", "archer-2": "L8"},
    "party_start": ["A5", "B6", "A7"],
}
NAMES = {"goblin-1": "Goblin 1", "goblin-2": "Goblin 2", "boss": "Goblin Boss",
         "archer-1": "Archer 1", "archer-2": "Archer 2"}
RIN_PREPARED = ("magic-missile", "burning-hands", "fog-cloud", "sleep", "thunderwave", "darkness")


def spells_demo(seed: int) -> None:
    from isekai_dm.cli import _caster_party

    srd = load_srd()
    print("🌆 Dusk. Mei, Rin and Sora step into a ruined hall. A goblin war band waits among the pillars,")
    print("   archers at the far end. Rin has prepared Darkness for the archers.")
    with contextlib.redirect_stdout(io.StringIO()):  # the level-up lines belong to the class demos
        casters = {ch.name: ch for ch in _caster_party(srd)}
    rin = replace(casters["Rin"], prepared_spells=RIN_PREPARED)
    party = [from_character(srd, ch, protected=True) for ch in (casters["Mei"], rin, casters["Sora"])]
    foes = [from_monster(srd, "goblin-warrior", combatant_id=f"goblin-{i}") for i in (1, 2)]
    foes += [from_monster(srd, "goblin-boss", combatant_id="boss")]
    foes += [from_monster(srd, "goblin-warrior", combatant_id=f"archer-{i}") for i in (1, 2)]
    for f in foes:  # the engine's own notes ("catches Goblin 1 and Goblin 2") use these names too
        f.name = NAMES[f.id]
    names = {c.id: c.name for c in party} | NAMES
    everyone = party + foes
    enc = Encounter(everyone, random.Random(seed), board=board_from_layout(HALL, everyone, ambient="dim"))
    board = enc.board
    print("\n⚔️ Roll for Initiative.")
    print(explain_initiative(enc, names))
    state = {"darkness": False, "spark": False, "inspired": False}

    def alive(side):
        return [c for c in enc.combatants.values() if c.side == side and c.conscious and c.id in board.positions]

    def dist(a, b) -> int:
        return board.distance(board.positions[a], board.positions[b] if isinstance(b, str) else b)

    def nearest(c, options):
        return min(options, key=lambda o: (dist(c.id, o.id), o.id)) if options else None

    def seen_by(c):
        side = "enemy" if c.side == "party" else "party"
        return [o for o in alive(side) if can_see(enc, srd, c.id, o.id) and enc._cover(c, o).level != "total"]

    def show(a):
        if a.target_id is None:
            for n in a.notes:
                print(n)
            return
        target = enc.combatants[a.target_id]
        print(explain_attack_line(a, names, target.ac))
        if a.damage:
            print(explain_damage(a.damage, names[target.id], kind=target.kind))

    def report(r):
        for note in r.notes:
            print(note)
        for a in r.attacks:
            print(f"{names[a.attacker_id]} makes an opportunity attack against {names[a.target_id]}!")
            show(a)
        for reactor in r.offers:
            print(f"{names[reactor]} lets the chance for an opportunity attack pass.")

    def cast(c, spell, **kw):
        r = enc.cast(srd, spell, **kw)
        print(explain_spell(r, names))
        for o in r.outcomes:
            for n in o.notes:
                if " is pushed" in n:
                    print(n)
        return r

    def walk_to(c, goal: Square, *, next_to: bool) -> None:
        """Move toward `goal` (or a free square next to it), as far as movement allows."""
        start = board.positions[c.id]
        blocked = frozenset(sq for cid, sq in board.positions.items()
                            if enc.combatants[cid].side != c.side or enc.combatants[cid].dead)
        ends = [goal] if not next_to else [Square(goal.col + dc, goal.row + dr) for dc in (-1, 0, 1)
                                           for dr in (-1, 0, 1) if dc or dr]
        options = []
        for sq in ends:
            if board.in_bounds(sq) and board.terrain_at(sq) != "wall" and board.occupant(sq) in (None, c.id):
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

    def best_cone(c):
        """The aim that catches the most enemies and no ally: (enemies caught, aim, squares), or None."""
        here = board.positions[c.id]
        best = None
        for aim in DIRECTIONS:
            squares = area_squares(board, "cone", 15, origin=here, aim=aim)
            inside = [cid for cid, sq in board.positions.items() if sq in squares and enc.combatants[cid].conscious]
            if any(enc.combatants[cid].side == c.side for cid in inside):
                continue
            hit = sum(1 for cid in inside if enc._cover(c, enc.combatants[cid]).level != "total")
            if hit and (best is None or hit > best[0]):
                best = (hit, aim, squares)
        return best

    def rin_turn(c) -> None:
        archers = [a for a in alive("enemy") if a.id.startswith("archer")]
        if not state["darkness"] and enc.round >= 2 and archers and slots_left(srd, c.character).get(2):
            target = min(archers, key=lambda a: (dist(c.id, a.id), a.id))
            before = {a.id: [names[p.id] for p in seen_by(a)] for a in archers}
            try:
                cast(c, "Darkness", at=str(board.positions[target.id]))
                state["darkness"] = True
            except (SpellError, ActionError) as e:
                print(f"(Rin can't cast Darkness: {e})")
            else:
                for a in archers:
                    now = [names[p.id] for p in seen_by(a)]
                    lost = [n for n in before[a.id] if n not in now]
                    if lost:
                        print(f"👁️ {names[a.id]} can't see {', '.join(lost)} anymore.")
                print(render_board_text(enc, names))
                return
        cone = best_cone(c)
        if cone is None and slots_left(srd, c.character).get(1):
            target = nearest(c, alive("enemy"))
            if target and dist(c.id, target.id) > 10:
                walk_to(c, board.positions[target.id], next_to=True)
                cone = best_cone(c)
        if cone and (cone[0] >= 2 or enc.round >= 3) and slots_left(srd, c.character).get(1):
            print(f"\n🔥 Rin aims Burning Hands {cone[1]}:")
            print(render_board_text(enc, names, area=cone[2]))
            cast(c, "Burning Hands", aim=cone[1])
            return
        for o in sorted(seen_by(c), key=lambda o: (dist(c.id, o.id), o.id)):
            try:
                cast(c, "Fire Bolt", targets=[o.id])
                return
            except (SpellError, ActionError):
                continue
        print("Rin can't see a target.")

    def mei_turn(c) -> None:
        if not state["inspired"]:
            state["inspired"] = True
            try:
                print(enc.inspire(srd, "Rin"))
            except ActionError as e:
                print(f"(Mei can't inspire Rin: {e})")
        for o in sorted(seen_by(c), key=lambda o: (dist(c.id, o.id), o.id)):
            try:
                cast(c, "Vicious Mockery", targets=[o.id])
                return
            except (SpellError, ActionError):
                continue
        target = nearest(c, alive("enemy"))
        if target:
            walk_to(c, board.positions[target.id], next_to=True)

    def sora_turn(c) -> None:
        hurt = [p for p in alive("party") if p.hp <= p.max_hp // 2]
        if hurt and slots_left(srd, c.character).get(1):
            try:
                cast(c, "Healing Word", targets=[hurt[0].id], slot_level=1)
                return
            except (SpellError, ActionError):
                pass
        seen = sorted(seen_by(c), key=lambda o: (dist(c.id, o.id), o.id))
        foes = sorted(alive("enemy"), key=lambda o: (dist(c.id, o.id), o.id))
        if foes and not state["spark"]:
            state["spark"] = True
            far = foes[-1]
            print(f"Sora raises a holy symbol toward {names[far.id]} for a Divine Spark.")
            try:
                print(enc.divine_spark(srd, far.id, "radiant"))
                return
            except ActionError as e:
                print(f"(Sora can't: {e})")
        for o in seen:
            try:
                cast(c, "Sacred Flame", targets=[o.id])
                return
            except (SpellError, ActionError):
                continue
        print("Sora can't make out a target.")

    def foe_turn(c) -> None:
        archer = c.id.startswith("archer")
        weapon = "Shortbow" if archer else "Scimitar"
        seen = seen_by(c)
        if not seen:
            if archer:
                print(f"{names[c.id]} can't see anyone to shoot.")
                return
            target = nearest(c, alive("party"))
            if target:
                walk_to(c, board.positions[target.id], next_to=True)
            return
        target = nearest(c, seen)
        if not archer and dist(c.id, target.id) > 5:
            walk_to(c, board.positions[target.id], next_to=True)
        if c.conscious and (archer or dist(c.id, target.id) <= 5):
            a = enc.attack(srd, target.id, weapon)
            print(f"{names[c.id]} attacks {names[target.id]}.")
            show(a)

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
            {"Mei": mei_turn, "Rin": rin_turn, "Sora": sora_turn}.get(actor.id, foe_turn)(actor)
        except (ActionError, SpellError) as e:
            print(f"({names[actor.id]} can't: {e})")
        enc.end_turn()
        for note in enc.end_turn_notes:
            print(note)
    print(f"\n── Final board ──\n{render_board_text(enc, names)}")
    winner = enc.is_over()
    print("\n🏆 The party wins!" if winner == "party" else
          "\n💤 The party is knocked out." if winner == "enemy" else "\n⏳ The fight goes on...")
