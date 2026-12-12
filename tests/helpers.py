"""Shared builders for fight tests: the character acts first, then goblins; `after` feeds every later roll."""
import random

from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.rules.dice import FixedRng


def fight(srd, ch, after, goblins=2, hp=None, allies=(), monsters=()):
    """`monsters`: extra (monster index, combatant id) pairs, e.g. [("zombie", "zombie-1")]."""
    hero = from_character(srd, ch)
    if hp is not None:
        hero.hp = hp
    friends = [from_character(srd, a) for a in allies]
    gobs = [from_monster(srd, "Goblin Warrior", combatant_id=f"goblin-{i + 1}") for i in range(goblins)]
    gobs += [from_monster(srd, index, combatant_id=cid) for index, cid in monsters]
    everyone = [hero, *friends, *gobs]
    enc = Encounter(everyone, random.Random(0))
    enc.order = [c.id for c in everyone]          # the hero acts first, then allies, then goblins
    enc._index, enc.current = 0, hero.id
    enc.rng = FixedRng(list(after))
    return enc, hero, gobs


def next_turn_of(enc, combatant_id):
    while True:
        enc.end_turn()
        enc.start_turn()
        if enc.current == combatant_id:
            return
