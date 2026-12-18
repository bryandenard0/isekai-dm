"""`isekai-dm board --scene night`: Kaito, Rin and Sora fight goblins in a temple courtyard at night.

Shows sight on the battle board: dim light, darkness and fog, darkvision, a dropped torch, cover from the
colonnade, Kaito hiding (the public "?" and his private view), a wolf hearing him move, and guessing squares."""
from __future__ import annotations

import contextlib
import io
import random
from dataclasses import replace

from isekai_dm.combat import ActionError
from isekai_dm.combat.board import Square, board_from_layout, shortest_path, step_cost
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.sight import can_see, torch
from isekai_dm.present.board_text import render_board_text
from isekai_dm.present.combat_explain import explain_attack_line, explain_damage, explain_initiative
from isekai_dm.present.spell_explain import explain_spell
from isekai_dm.rules.spellcasting import SpellError, slots_left
from isekai_dm.srd import load_srd

NIGHT_SEED = 280
FOG = ("E4", "E5", "F4", "F5", "G4", "G5")
NIGHT = {
    "size": [12, 8],
    "terrain": {"wall": ["D2", "D7", "H2", "H3", "I2", "I3"], "fog": list(FOG),
                "darkness": [f"{c}{r}" for c in "JKL" for r in range(1, 9)]},
    "positions": {"goblin-1": "J2", "goblin-2": "K5", "goblin-3": "J7", "wolf": "L4", "wolf-2": "L5", "archer": "L6"},
    "party_start": ["A4", "A3", "A5"],
}
NAMES = {"goblin-1": "Goblin 1", "goblin-2": "Goblin 2", "goblin-3": "Goblin 3", "wolf": "Wolf 1",
         "wolf-2": "Wolf 2", "archer": "Goblin Archer"}


def night_demo(seed: int) -> None:
    from isekai_dm.cli import _caster_party, _martial_party

    srd = load_srd()
    print("🌙 Night. Kaito, Rin and Sora slip into a ruined temple courtyard. Fog hangs between the columns;")
    print("   the east side is pitch dark, and something there has seen them. Sora carries a torch.")
    with contextlib.redirect_stdout(io.StringIO()):  # the level-up lines belong to the class demos
        kaito = next(ch for ch in _martial_party(srd) if ch.name == "Kaito")
        casters = {ch.name: ch for ch in _caster_party(srd)}
    kaito = replace(kaito, weapons=(*kaito.weapons, "Shortbow"))
    party = [from_character(srd, ch, protected=True) for ch in (kaito, casters["Rin"], casters["Sora"])]
    foes = [from_monster(srd, "goblin-warrior", combatant_id=f"goblin-{i}") for i in (1, 2, 3)]
    foes += [from_monster(srd, "wolf", combatant_id="wolf"), from_monster(srd, "wolf", combatant_id="wolf-2"),
             from_monster(srd, "goblin-warrior", combatant_id="archer")]
    names = {c.id: c.name for c in party} | NAMES
    everyone = party + foes
    enc = Encounter(everyone, random.Random(seed), board=board_from_layout(NIGHT, everyone, ambient="dim"),
                    lights=[torch(carrier="Sora")])
    board = enc.board
    print("\n⚔️ Roll for Initiative.")
    print(explain_initiative(enc, names))
    shown_private = False
    torch_dropped = False

    def alive(side):
        return [c for c in enc.combatants.values() if c.side == side and c.conscious and c.id in board.positions]

    def dist(a, b) -> int:
        return board.distance(board.positions[a], board.positions[b] if isinstance(b, str) else b)

    def nearest(c, options):
        return min(options, key=lambda o: (dist(c.id, o.id), o.id)) if options else None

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
            weapon = "Shortsword" if reactor == "Kaito" else enc.combatants[reactor].character.weapons[0]
            print(f"{names[reactor]} takes an opportunity attack!")
            show(enc.take_opportunity(srd, reactor, weapon))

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

    def try_hide(c) -> None:
        nonlocal shown_private
        if not enc.turns[c.id].bonus_action:
            return
        ok, _ = enc.can_hide(srd, c.id)
        if not ok:
            return
        r = enc.hide(srd, bonus=True)
        for n in r.notes:
            print(n)
        if r.success:
            print(f"🫥 {names[c.id]} hides (Stealth {r.total}).")
            if c.id == "Kaito" and not shown_private:
                shown_private = True
                print(f"\n(only Kaito sees this)\n{render_board_text(enc, names, viewer='Kaito')}\n")
        else:
            print(f"{names[c.id]} tries to hide (Stealth {r.total}) but makes too much noise.")

    def targets_for(c):
        """Enemies this creature can aim at: not hidden from it, and not behind total cover."""
        return [o for o in alive("enemy" if c.side == "party" else "party")
                if o.id not in enc.hide_totals and enc._cover(c, o).level != "total"]

    def kaito_turn(c) -> None:
        foes = targets_for(c)
        close = [o for o in foes if dist(c.id, o.id) <= 5]
        if close:
            target = nearest(c, close)
            a = enc.attack(srd, target.id, "Shortsword")
            print(f"Kaito strikes {names[target.id]} from the fog with his shortsword.")
            show(a)
        else:
            fog = [board.square(s) for s in FOG if board.occupant(board.square(s)) in (None, "Kaito")]
            target = nearest(c, foes)
            if "Kaito" in enc.hide_totals and fog and target:  # creep to the fog's near edge
                best = min(fog, key=lambda s: (board.distance(s, board.positions[target.id]), s))
                if best != board.positions["Kaito"]:
                    walk_to(c, best, next_to=False)
            if target:
                a = enc.attack(srd, target.id, "Shortbow")
                print(f"Kaito looses an arrow at {names[target.id]}.")
                show(a)
        if str(board.positions["Kaito"]) not in FOG and not any(dist(c.id, o.id) <= 5 for o in alive("enemy")):
            free = [board.square(s) for s in FOG if board.occupant(board.square(s)) is None]
            if free:
                walk_to(c, min(free, key=lambda s: (board.distance(board.positions["Kaito"], s), s)), next_to=False)
        try_hide(c)

    def rin_turn(c) -> None:
        seen = sorted((o for o in targets_for(c) if can_see(enc, srd, c.id, o.id)), key=lambda o: (dist(c.id, o.id), o.id))
        for o in seen:
            spell = "Magic Missile" if enc.round == 1 and slots_left(srd, c.character).get(1) else "Fire Bolt"
            try:
                print(explain_spell(enc.cast(srd, spell, targets=[o.id]), names))
                return
            except (SpellError, ActionError):
                continue
        print("Rin can't see a target in the dark.")

    def sora_turn(c) -> None:
        nonlocal torch_dropped
        if not torch_dropped:
            torch_dropped = True
            walk_to(c, board.square("C5"), next_to=False)
            print(enc.drop_light(srd))
            walk_to(c, board.square("B5"), next_to=False)
        hurt = [p for p in alive("party") if p.hp <= p.max_hp // 2]
        if hurt and slots_left(srd, c.character).get(1):
            try:
                print(explain_spell(enc.cast(srd, "Healing Word", targets=[hurt[0].id], slot_level=1), names))
                return
            except (SpellError, ActionError):
                pass
        seen = sorted((o for o in targets_for(c) if can_see(enc, srd, c.id, o.id)), key=lambda o: (dist(c.id, o.id), o.id))
        for o in seen:
            try:
                print(explain_spell(enc.cast(srd, "Sacred Flame", targets=[o.id]), names))
                return
            except (SpellError, ActionError):
                continue
        print("Sora can't make out a target in the dark.")

    def foe_turn(c) -> None:
        wolf = c.monster_index == "wolf"
        weapon = "Bite" if wolf else "Shortbow" if c.id == "archer" else "Scimitar"
        seen = [p for p in targets_for(c) if can_see(enc, srd, c.id, p.id)]
        if seen:
            target = nearest(c, seen)
            if c.id != "archer" and dist(c.id, target.id) > 5:
                walk_to(c, board.positions[target.id], next_to=True)
            if c.conscious and (c.id == "archer" or dist(c.id, target.id) <= 5):
                a = enc.attack(srd, target.id, weapon)
                print(f"{names[c.id]} attacks {names[target.id]}.")
                show(a)
        else:
            guesses = [(sq, cid) for cid, sq in enc.known["enemy"].items() if enc.combatants[cid].conscious]
            if guesses:
                sq, cid = min(guesses, key=lambda g: (board.distance(board.positions[c.id], g[0]), g[1]))
                if c.id != "archer" and board.distance(board.positions[c.id], sq) > 5:
                    walk_to(c, sq, next_to=True)
                if board.distance(board.positions[c.id], sq) <= 5 and wolf:
                    r = enc.search(srd, cid)
                    found = "finds" if r.success else "finds nothing"
                    print(f"{names[c.id]} sniffs around {sq}: Perception {r.total} vs Stealth {r.dc}, {found}"
                          + (f" {names[cid]}!" if r.success else "."))
                    for n in r.notes:
                        print(n)
                elif c.id == "archer" or board.distance(board.positions[c.id], sq) <= 5:
                    print(f"{names[c.id]} attacks the spot where {names[cid]} was last seen or heard, {sq}.")
                    show(enc.attack_square(srd, str(sq), weapon))
            else:
                target = nearest(c, alive("party"))
                if target:
                    walk_to(c, board.positions[target.id], next_to=True)
        if c.monster_index == "goblin-warrior" and c.conscious:
            try_hide(c)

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
            {"Kaito": kaito_turn, "Rin": rin_turn, "Sora": sora_turn}.get(actor.id, foe_turn)(actor)
        except (ActionError, SpellError) as e:
            print(f"({names[actor.id]} can't: {e})")
        enc.end_turn()
        for note in enc.end_turn_notes:
            print(note)
    print(f"\n── Final board ──\n{render_board_text(enc, names)}")
    winner = enc.is_over()
    print("\n🏆 The party wins!" if winner == "party" else
          "\n💤 The party is knocked out." if winner == "enemy" else "\n⏳ The fight goes on...")
