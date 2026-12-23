"""A Senpai in a fight (Plan 15): a mentor on the party's side, with a monster's stat block. They hold back, stepping up
to the foe nearest whoever is weakest and helping the others hit it, until one of the characters falls. From then on the
engine plays them as it plays an enemy, for the other side."""
from __future__ import annotations

from dataclasses import replace

from isekai_dm.combat import ActionError
from isekai_dm.combat.combatant import ROUSED, SENPAI, Combatant, from_monster, holding_back
from isekai_dm.combat.sight import can_see
from isekai_dm.combat.tactics import _approach, _flee, _squares_near, enemy_turn
from isekai_dm.srd import Srd

__all__ = ["ROUSED", "SENPAI", "from_senpai", "holding_back", "senpai_turn", "stir"]


def from_senpai(srd: Srd, monster: str, name: str) -> Combatant:
    """Never killed: at 0 HP they are down and stable, as a character in the tutorial is."""
    return replace(from_monster(srd, monster, combatant_id=SENPAI, side="party"), name=name, protected=True)


def stir(enc) -> list[str]:
    """Someone they look after is down: the Senpai fights for real until the end. Says so once."""
    me = enc.combatants.get(SENPAI)
    if me is None or not holding_back(me) or not me.in_fight:
        return []
    if not any(c.character is not None and c.side == me.side and c.down for c in enc.combatants.values()):
        return []
    me.effects.add(ROUSED)
    return [f"🔥 {me.name} stops holding back."]


def senpai_turn(enc, srd: Srd) -> list[str]:
    return enemy_turn(enc, srd, act=_guard if holding_back(enc.actor) else None)


def _guard(enc, srd: Srd, me: Combatant) -> list[str]:
    """Between the weakest and the foe closest to them, making openings for the others."""
    source = enc.fear_source(me)
    if source is not None:
        return _flee(enc, srd, me, source)
    board = enc.board
    there = [c for c in enc.combatants.values() if c.id in board.positions and c.conscious]
    foes = [c for c in there if c.side != me.side and can_see(enc, srd, me.id, c.id)]
    young = [c for c in there if c.side == me.side and c.character is not None]
    lines: list[str] = []
    if foes and young:
        weakest = min(young, key=lambda c: (c.hp / c.max_hp, c.name))
        foe = min(foes, key=lambda c: (board.distance_between(weakest.id, c.id), board.distance_between(me.id, c.id),
                                       c.name))
        if board.distance_between(me.id, foe.id) > 5:
            lines += _approach(enc, srd, me, _squares_near(board, board.positions[foe.id], 5))
        if not me.conscious or enc.is_over() is not None:
            return lines
        try:
            enc.help_attack(foe.id)
            return [*lines, f"🤝 {me.name} makes an opening: the next attack against {foe.name} has Advantage."]
        except ActionError:                       # too far away, or something is in between
            pass
    enc.dodge()
    return [*lines, f"🛡️ {me.name} stands guard and takes the Dodge action."]
