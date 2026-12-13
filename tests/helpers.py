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


# Spell lists for the Druid / Sorcerer / Warlock fixtures (Plan 2c-4)
HANA_4 = ["Cure Wounds", "Healing Word", "Entangle", "Faerie Fire"]
HANA_5 = [*HANA_4, "Thunderwave"]
HANA_6 = [*HANA_5, "Moonbeam"]
HANA_FORMS = ["Wolf", "Rat", "Riding Horse", "Spider"]
REN_2 = ["Magic Missile", "Shield"]
REN_4 = [*REN_2, "Sleep", "Thunderwave"]
REN_6 = [*REN_4, "Scorching Ray", "Ray of Sickness"]
AKIRA_2 = ["Hex", "Charm Person"]
AKIRA_3 = [*AKIRA_2, "Hellish Rebuke"]
AKIRA_4 = [*AKIRA_3, "Misty Step"]


def board_fight(srd, ch, after, layout, allies=(), monsters=None):
    """Like `fight`, on a battle board. `monsters`: (monster index, combatant id) pairs; default two goblins.
    `layout` places them (`positions`) and the party (`party_start`, hero first)."""
    from isekai_dm.combat.board import board_from_layout

    hero = from_character(srd, ch)
    friends = [from_character(srd, a) for a in allies]
    monsters = monsters if monsters is not None else [("goblin-warrior", "goblin-1"), ("goblin-warrior", "goblin-2")]
    foes = [from_monster(srd, index, combatant_id=cid) for index, cid in monsters]
    everyone = [hero, *friends, *foes]
    enc = Encounter(everyone, random.Random(0), board=board_from_layout(layout, everyone))
    enc.order = [c.id for c in everyone]
    enc._index, enc.current = 0, hero.id
    enc.rng = FixedRng(list(after))
    return enc, hero, foes
