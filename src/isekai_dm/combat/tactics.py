"""An enemy's turn, played by the engine: pick the nearest foe it can see, close in, attack. Simple and readable on
purpose: every move and roll goes through the same Encounter calls a player's turn does."""
from __future__ import annotations

from dataclasses import replace

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import require_can_act
from isekai_dm.combat.board import BoardError, Square, cheapest_path, shortest_path, step_cost
from isekai_dm.combat.casting_tactics import action_plans, choose_bonus_spell, fallback_plans
from isekai_dm.combat.combatant import stat_block
from isekai_dm.combat.grapple import one_handed
from isekai_dm.combat.holding import ASLEEP, DROWSY, GROVELING
from isekai_dm.combat.movement import RANGE_RE, reach_of
from isekai_dm.combat.reactions import attack_with_reactions
from isekai_dm.combat.sight import can_see
from isekai_dm.present.combat_explain import explain_attack_line, explain_damage
from isekai_dm.present.spell_explain import explain_spell
from isekai_dm.rules.spellcasting import SpellError
from isekai_dm.srd import Srd

AFTER_A_FALL = tuple(f"🌀 {name}:" for name in ("Returning Tide", "Not Yet", "Last Word", "Bitter Aftertaste"))


def attack_text(enc, a) -> list[str]:
    """The lines for one attack, as the engine reports it."""
    if a.target_id is None:
        return list(a.notes)
    attacker, target = enc.combatants[a.attacker_id], enc.combatants[a.target_id]
    # What a Gift does because someone fell, and the HP it costs whoever was hit, read after the damage
    notes, after = list(a.notes), []
    if a.damage:
        later = (*(AFTER_A_FALL if a.damage.dropped_to_zero or a.damage.knocked_out else ()),
                 f"Drawback: {target.name} loses ")
        at = next((i for i, n in enumerate(notes) if n.startswith(later)), len(notes))
        notes, after = notes[:at], notes[at:]
        a = replace(a, notes=tuple(notes))
    lines = [f"⚔️ {attacker.name} attacks {target.name} with {a.name}.",
             explain_attack_line(a, {cid: c.name for cid, c in enc.combatants.items()}, target.ac)]
    if a.damage:
        lines.append(explain_damage(a.damage, target.name, kind="hound" if target.owner else target.kind))
    return [*lines, *after]


def _actions(srd: Srd, monster) -> tuple[list[str], list[tuple[str, int, int]]]:
    """(melee action names, ranged (name, normal range, long range)) from the monster's stat block."""
    melee, ranged = [], []
    for a in stat_block(srd, monster).get("actions", []):
        if "attack_bonus" not in a:
            continue
        desc = a.get("desc", "")
        if "Melee" in desc:
            melee.append(a["name"])
        elif "Ranged" in desc:
            m = RANGE_RE.search(desc)
            if m:
                ranged.append((a["name"], int(m.group(1)), int(m.group(2) or m.group(1))))
    return melee, ranged


def _approach(enc, srd: Srd, me, goal_squares: list[Square]) -> list[str]:
    """Walk as far as this turn's movement allows toward the cheapest of `goal_squares`."""
    board = enc.board
    blocked = enc._enemy_squares(me)
    open_to = [g for g in goal_squares if board.terrain_at(g) != "wall" and board.occupant(g) in (None, me.id)]
    best = cheapest_path(board, board.positions[me.id], open_to, blocked=blocked, extra=enc._drag_cost(me))
    if best is None:
        return []
    budget, stop = enc.turns[me.id].movement, None
    for sq in best[1]:
        budget -= step_cost(board, sq) + enc._drag_cost(me)
        if budget < 0:
            break
        if board.occupant(sq) is None:
            stop = sq
    if stop is None:
        return []
    try:
        return _walk(enc, srd, str(stop))
    except ActionError:
        return []


def beast_attacks(srd: Srd, beast: str) -> list[str]:
    """The names of a Beast's attacks, for a Druid in Wild Shape."""
    return [a["name"] for a in srd.monster(beast).get("actions", []) if "attack_bonus" in a]


def auto_opportunities(enc, srd: Srd) -> list[str]:
    """Characters offered an opportunity attack take it with their first weapon, or a Beast's attack in Wild Shape."""
    lines = []
    for reactor_id in list(enc.offers):
        reactor = enc.combatants[reactor_id]
        if reactor.character is None:
            continue
        form = enc.wild_forms.get(reactor_id)
        weapons = beast_attacks(srd, form.beast) if form else reactor.character.weapons
        if not weapons:
            continue
        try:
            held = reactor.grappling is not None and form is None
            a = enc.take_opportunity(srd, reactor_id, one_handed(srd, reactor) if held else weapons[0])
        except ActionError:
            continue
        lines.append(f"↩️ {reactor.name} takes an opportunity attack.")
        lines += attack_text(enc, a)
    return lines


def _in_reach(enc, me, target, reach: int) -> bool:
    return enc.board.distance_between(me.id, target.id) <= reach


def enemy_turn(enc, srd: Srd, act=None) -> list[str]:
    """The current (enemy) combatant's turn: target, move, attack. Returns the engine's lines. `act`: what
    they do with a turn they can take, instead of that."""
    act, me = act or _act, enc.actor
    if not me.in_fight or GROVELING in me.effects:
        return []
    if me.effects & {ASLEEP, DROWSY}:
        return [f"💤 {me.name} {'sleeps' if ASLEEP in me.effects else 'sways, half asleep'}."]
    try:
        require_can_act(me)
    except ActionError as e:             # turned, asleep or held: the turn is lost
        return [f"💫 {e}"]
    up = enc.stand_up()
    if up:
        return [*up, *act(enc, srd, me)]
    return act(enc, srd, me)


def _act(enc, srd: Srd, me) -> list[str]:
    """The turn of a creature that can act: a Bonus Action spell, the action, and another Bonus Action spell."""
    source = enc.fear_source(me)
    if source is not None:
        return _flee(enc, srd, me, source)
    lines = _cast(enc, srd, me, [choose_bonus_spell(enc, srd, me)])
    if _still_up(enc, me):
        lines += _main(enc, srd, me)
    if _still_up(enc, me):
        lines += _cast(enc, srd, me, [choose_bonus_spell(enc, srd, me, after=True)])
    return lines


def _still_up(enc, me) -> bool:
    return me.conscious and enc.is_over() is None


def _cast(enc, srd: Srd, me, plans) -> list[str]:
    """Cast the first of these the engine allows. Returns its lines, or [] when none went off."""
    lines: list[str] = []
    for plan in plans:
        if plan is None:
            continue
        try:
            if plan.move is not None and plan.move != str(enc.board.positions[me.id]):
                lines += _walk(enc, srd, plan.move)
                if not _still_up(enc, me):
                    return lines
            result = enc.monster_cast(srd, plan.spell, targets=list(plan.targets), at=plan.at, aim=plan.aim)
        except (ActionError, SpellError, BoardError):
            continue
        return lines + explain_spell(result, {cid: c.name for cid, c in enc.combatants.items()}).split("\n")
    return lines


def _walk(enc, srd: Srd, square: str) -> list[str]:
    result = enc.move(srd, square, confirm=True)
    lines = list(result.notes)
    for a in result.attacks:
        lines += attack_text(enc, a)
    return lines + auto_opportunities(enc, srd)


def _main(enc, srd: Srd, me) -> list[str]:
    """The action, with this turn's movement: a spell worth more than a blow, an attack, or what's left."""
    lines = _cast(enc, srd, me, action_plans(enc, srd, me))
    if not _still_up(enc, me) or not enc.turns[me.id].action:
        return lines
    return lines + _fight(enc, srd, me)


def _fight(enc, srd: Srd, me) -> list[str]:
    board = enc.board
    standing = [c for c in enc.combatants.values() if c.side != me.side and c.in_fight and c.id in board.positions]
    foes = [c for c in standing if can_see(enc, srd, me.id, c.id)]
    only = enc.drawn_to(me.id)
    if only is not None:                                      # All Eyes: no one else will do
        foes = [c for c in foes if c.id == only]
    if not foes and enc.grapplers_of(me.id):
        return enc.escape_grapple(srd)[1]
    if not foes and only is None:            # in Darkness or fog, whoever isn't hiding is still heard: Disadvantage
        foes = [c for c in standing if c.id not in enc.hide_totals and enc._cover(me, c).level != "total"]
    if not foes:
        known = list(enc.known.get(me.side, {}).values())
        lines = _approach(enc, srd, me, [sq for s in known for sq in _squares_near(board, s, 5)])
        if _still_up(enc, me):
            lines += _cast(enc, srd, me, fallback_plans(enc, srd, me))
        if not lines:
            enc.dodge()
            lines = [f"🛡️ {me.name} can't find anyone and takes the Dodge action."]
        return lines
    foes = [c for c in foes if c.conscious] or foes      # a sleeper only when no one else is up
    held = bool(enc.grapplers_of(me.id))      # Disadvantage against anyone but whoever holds it
    target = min(foes, key=lambda c: (held and c.grappling != me.id, board.distance_between(me.id, c.id), c.hp, c.name))
    melee, ranged = _actions(srd, me)
    reach = reach_of(srd, me)
    dist = board.distance_between(me.id, target.id)
    lines: list[str] = []
    if melee and dist <= reach:
        return lines + attack_text(enc, attack_with_reactions(enc, srd, target.id, melee[0]))
    if ranged and dist <= ranged[0][2]:
        return lines + attack_text(enc, attack_with_reactions(enc, srd, target.id, ranged[0][0]))
    if held:
        return enc.escape_grapple(srd)[1]
    near = [sq for sq in _squares_near(board, board.positions[target.id], reach if melee else ranged[0][1])]
    lines += _approach(enc, srd, me, near)
    if not me.conscious:
        return lines
    target_alive = target.in_fight and target.id in board.positions
    if melee and target_alive and _in_reach(enc, me, target, reach):
        lines += attack_text(enc, attack_with_reactions(enc, srd, target.id, melee[0]))
    elif ranged and target_alive and board.distance_between(me.id, target.id) <= ranged[0][2]:
        lines += attack_text(enc, attack_with_reactions(enc, srd, target.id, ranged[0][0]))
    elif cast := _cast(enc, srd, me, fallback_plans(enc, srd, me)):
        lines += cast
    elif not lines and enc._vines_on(me) is not None:
        return enc.escape_grapple(srd)[1]
    elif not lines:
        enc.dodge()
        lines.append(f"🛡️ {me.name} takes the Dodge action.")
    return lines


def strike(enc, srd: Srd, me) -> list[str]:
    """One attack on the nearest foe it can see and get at with the movement it has, or [] without moving if there is
    none. For a boss, between turns."""
    board, (melee, ranged), reach = enc.board, _actions(srd, me), reach_of(srd, me)
    only = enc.drawn_to(me.id)
    foes = [c for c in enc.combatants.values() if c.side != me.side and c.in_fight and c.id in board.positions
            and only in (None, c.id) and can_see(enc, srd, me.id, c.id)]
    held = bool(enc.grapplers_of(me.id))
    foes.sort(key=lambda c: (not c.conscious, held and c.grappling != me.id, board.distance_between(me.id, c.id), c.hp,
                             c.name))
    for target in foes:
        dist, lines = board.distance_between(me.id, target.id), []
        if melee and dist <= reach:
            name = melee[0]
        elif ranged and dist <= ranged[0][2]:
            name = ranged[0][0]
        elif melee and not held and (spot := _step_to(enc, me, board.positions[target.id], reach)) is not None:
            lines, name = _walk(enc, srd, str(spot)), melee[0]
            if not me.conscious or not target.in_fight or not _in_reach(enc, me, target, reach):
                return lines
        else:
            continue
        try:
            return lines + attack_text(enc, attack_with_reactions(enc, srd, target.id, name))
        except ActionError:                        # behind total cover, say
            if lines:
                return lines
    return []


def _step_to(enc, me, center: Square, reach: int) -> Square | None:
    """The cheapest open square within `reach` of `center` that this turn's movement gets to."""
    board = enc.board
    open_to = [sq for sq in _squares_near(board, center, reach)
               if board.terrain_at(sq) != "wall" and board.occupant(sq) is None]
    best = cheapest_path(board, board.positions[me.id], open_to, blocked=enc._enemy_squares(me),
                         extra=enc._drag_cost(me))
    return best[1][-1] if best and best[1] and best[0] <= enc.turns[me.id].movement else None


def _flee(enc, srd: Srd, me, source: str) -> list[str]:
    """Fear: Dash, and get as far from the caster as this turn's movement allows."""
    board = enc.board
    enc.dash()
    here, danger = board.positions[me.id], board.positions[source]
    left = enc.turns[me.id].movement
    squares = [Square(c, r) for c in range(board.width) for r in range(board.height)]
    farther = [sq for sq in squares if board.distance(sq, danger) > board.distance(here, danger)
               and board.distance(sq, here) <= left and board.terrain_at(sq) != "wall" and board.occupant(sq) is None]
    lines = [f"😱 {me.name} flees from {enc.combatants[source].name}."]
    for sq in sorted(farther, key=lambda s: (-board.distance(s, danger), board.distance(s, here), s.col, s.row)):
        found = shortest_path(board, here, sq, blocked=enc._enemy_squares(me), extra=enc._drag_cost(me))
        if found and found[0] <= left:
            result = enc.move(srd, str(sq), confirm=True)
            lines += result.notes
            for a in result.attacks:
                lines += attack_text(enc, a)
            return lines + auto_opportunities(enc, srd)
    return [*lines, f"{me.name} has nowhere to run."]


def _squares_near(board, center: Square, feet: int) -> list[Square]:
    out = []
    for col in range(board.width):
        for row in range(board.height):
            sq = Square(col, row)
            if sq != center and board.distance(sq, center) <= feet:
                out.append(sq)
    return out
