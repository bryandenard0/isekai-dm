"""Shared builders for the unique Gifts' fight tests: `[3] * n` fits any die, for rolls a test doesn't care about."""
from dataclasses import replace

from helpers import board_fight, fight

from isekai_dm.gifts.library import find

OPEN = {"size": [12, 12], "party_start": ["E5", "E6", "E7"], "positions": {"goblin-1": "F5", "goblin-2": "H5"}}
FILL = [3] * 60


def holder(ch, name, **changes):
    return replace(ch, gift_id=find(name).id, **changes)


def on_board(srd, ch, name, after=(), allies=(), **places):
    """The holder at E5, allies at E6 and E7, goblins at F5 and H5 unless `places` says otherwise (g1=, g2=, start=)."""
    layout = {**OPEN, "party_start": places.pop("start", OPEN["party_start"]),
              "terrain": places.pop("terrain", {}),
              "positions": {"goblin-1": places.pop("g1", "F5"), "goblin-2": places.pop("g2", "H5")}}
    enc, me, gobs = board_fight(srd, holder(ch, name, **places), [*after, *FILL], layout, allies=allies)
    for g in gobs:
        g.max_hp = g.hp = 60
    enc.start_turn()
    return enc, me, gobs


def no_board(srd, ch, name, after=(), allies=(), **changes):
    enc, me, gobs = fight(srd, holder(ch, name, **changes), [*after, *FILL], allies=allies)
    for g in gobs:
        g.max_hp = g.hp = 60
    enc.start_turn()
    return enc, me, gobs
