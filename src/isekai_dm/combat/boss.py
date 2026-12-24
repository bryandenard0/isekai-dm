"""A raid's boss (Plan 18): it acts again between the raiders' turns, and shrugs off its first two failed saves. House
rules, after the SRD's Legendary Actions and Legendary Resistance. A fight without a boss has `enc.boss` None."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from isekai_dm.combat import ActionError
from isekai_dm.combat.attack import require_can_act

log = logging.getLogger(__name__)


@dataclass
class Boss:
    id: str                                        # its combatant id
    uses: int                                      # boss actions a round
    left: int
    resolve: int = 2                               # failed saves it can still turn into successes


def make_boss(enc, combatant_id: str, uses: int) -> None:
    enc.boss = Boss(combatant_id, uses, uses)


def boss_moment(enc, srd) -> list[str]:
    """Right after a turn of the party's side: if the boss has a use left and could hit someone, it moves up to half its
    Speed, provoking nothing, and makes one attack. Otherwise it keeps the use. Its own turn is left as it was."""
    from isekai_dm.combat.encounter import TurnState  # it builds on this module's callers
    boss = enc.boss
    if boss is None or boss.left <= 0 or enc.is_over() is not None or not _can_act(enc, boss):
        return []
    me, turn, mine = enc.combatants[boss.id], enc.current, enc.turns[boss.id]
    enc.current = boss.id
    enc.turns[boss.id] = TurnState(movement=enc._speed_now(me) // 2, disengaged=True, dodging=mine.dodging)
    try:
        lines = strike_now(enc, srd, me)
    except (ValueError, LookupError):              # as with any enemy's turn: it costs the moment, never the round
        log.exception("A boss's action failed")
        lines = [f"👑 {me.name} hesitates."]
        boss.left -= 1
        return lines
    finally:
        enc.current, enc.turns[boss.id] = turn, mine
    if not lines:
        return []
    boss.left -= 1
    return [f"👑 {me.name} acts out of turn ({boss.left or 'none'} left this round).", *lines]


def _can_act(enc, boss: Boss) -> bool:
    from isekai_dm.combat.holding import DROWSY, GROVELING
    me = enc.combatants.get(boss.id)
    if me is None or not me.conscious or me.effects & {GROVELING, DROWSY} or enc.fear_source(me) is not None:
        return False
    try:
        require_can_act(me)
    except ActionError:
        return False
    return True


def strike_now(enc, srd, me) -> list[str]:
    from isekai_dm.combat.tactics import strike
    return strike(enc, srd, me)


def resolves(c) -> bool:
    """A failed save that isn't against damage alone: a boss with Resolve left succeeds instead, and it's said once the
    turn is over."""
    boss = getattr(c.fight, "boss", None)
    if boss is None or boss.id != c.id or boss.resolve <= 0:
        return False
    boss.resolve -= 1
    c.fight.gift_notes.append(f"👑 {c.name} shrugs that off: with Resolve, a failed save succeeds "
                              f"({boss.resolve or 'none'} left).")
    return True
