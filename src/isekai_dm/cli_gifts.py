"""`isekai-dm gifts`: three Gift offers for a new character, her Status screen, and a short fight in which five Gifts each
get their moment. `isekai-dm gifts list`: all 120 Gifts by rank."""
from __future__ import annotations

import random

from isekai_dm.bot.pregens import build_pregen
from isekai_dm.combat.board import board_from_layout
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.tactics import attack_text
from isekai_dm.gifts.library import find, unique_library
from isekai_dm.gifts.model import where_text
from isekai_dm.gifts.parts import RANK_WORDS, RANKS
from isekai_dm.gifts.pool import GiftPool
from isekai_dm.present.gift_explain import offer_lines
from isekai_dm.present.status import render_status
from isekai_dm.rules.character import build_character
from isekai_dm.srd import load_srd

GIFTS_SEED = 1
PLAYER = "player-hana"
HOLDERS = {"Mira": "Marching Song", "Kaito": "Second Glance", "Goro": "Mirror Wound", "Rin": "Nail Rain",
           "Sora": "Returning Tide"}
SHRINE = {"size": [10, 8], "party_start": ["B3", "B4", "B5", "A3", "A5"],
          "positions": {"goblin-1": "F3", "goblin-2": "G4", "goblin-3": "F6"}}


class Dice(random.Random):
    """Seeded dice that show the scripted numbers first."""

    def __init__(self, seed: int) -> None:
        super().__init__(seed)
        self.next: list[int] = []

    def randint(self, a: int, b: int) -> int:
        return min(b, self.next.pop(0)) if self.next else super().randint(a, b)


def _hana(srd):
    return build_character(
        srd, name="Hana", class_name="Fighter", species_name="Human", background_name="Soldier",
        scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
        background_increase={"str": 2, "con": 1}, class_skills=["Perception", "Survival"],
        armor="chain-mail", shield=True, weapons=("Katana",),
    )


def _with_gift(ch, gift_id: str):
    return type(ch).from_dict({**ch.to_dict(), "gift_id": gift_id})


def gifts_list() -> None:
    """Every Gift that can be offered, by rank: what it does and its price."""
    print("🌀 The 120 Gifts, each held by one character on a server. They are a house rule, never official D&D.")
    for rank in RANKS:
        gifts = sorted((g for g in unique_library() if g.rank == rank), key=lambda g: (g.where, g.name))
        fights = sum(g.where == "fight" for g in gifts)
        print(f"\n=== Rank {rank} ({RANK_WORDS[rank]}): {len(gifts)} Gifts, {fights} for fights and "
              f"{len(gifts) - fights} for the story ===\n")
        for g in gifts:
            print("\n".join(offer_lines(g)))
            print()


def gifts_demo(seed: int) -> None:
    srd = load_srd()
    gifts = unique_library()
    fights = sum(g.where == "fight" for g in gifts)
    print(f"The library: {len(gifts)} Gifts, {fights} for fights and {len(gifts) - fights} for the story. "
          f"({' · '.join(f'{r} {sum(g.rank == r for g in gifts)}' for r in RANKS)}.) `isekai-dm gifts list` shows them all.")

    pool = GiftPool()
    pool.holders[find("Paper Double").id] = ["Kaito"]  # someone on the server already holds one
    print("\n🌸 Hana wakes in the goddess's hall. \"Choose one Gift,\" she says. \"Each comes with a price.\"")
    print("(Each offer's rank is rolled on its own: C 50% · B 30% · A 15% · S 5%. At least one is always for fights. "
          "Paper Double is held by Kaito.)\n")
    offers = pool.roll_offers(PLAYER, random.Random(seed))
    for i, g in enumerate(offers, 1):
        print("\n".join(offer_lines(g, number=i)))
        print()
    chosen = max(offers, key=lambda g: RANKS.index(g.rank))
    pool.pick(PLAYER, "Hana", chosen.id)
    others = [g.name for g in offers if g.id != chosen.id]
    print(f"Hana takes {chosen.name} (Rank {chosen.rank}). It is hers alone on this server; "
          f"{' and '.join(others)} return to the pool.\n")
    print(render_status(srd, _with_gift(_hana(srd), chosen.id)))
    _fight(srd, seed)


def _fight(srd, seed: int) -> None:
    """Five holders against three goblins at a shrine; the dice are set so that each Gift has its moment."""
    print("\n⚔️ Three goblins hold a shrine gate. Five other holders walk in, each with a Gift for a different moment:")
    for name, held in HOLDERS.items():
        print(f"   {name}: {held} (Rank {find(held).rank}, {where_text(find(held)).split(' ', 1)[1].lower()})")
    print("(Scripted for the demo: the dice are set so that every Gift gets its moment.)")
    heroes = [from_character(srd, _with_gift(build_pregen(srd, n.lower()), find(held).id), protected=True)
              for n, held in HOLDERS.items()]
    goblins = [from_monster(srd, "goblin-warrior", combatant_id=f"goblin-{i}") for i in (1, 2, 3)]
    for i, g in enumerate(goblins, 1):
        g.name = f"Goblin {i}"
    everyone, dice = [*heroes, *goblins], Dice(seed)
    enc = Encounter(everyone, dice, board=board_from_layout(SHRINE, everyone))
    enc.order = ["Mira", "Rin", "Kaito", "goblin-1", "goblin-2", "Goro", "Sora", "goblin-3"]
    enc.current, enc._index = "Mira", 0

    def turn(who: str, *numbers: int) -> None:
        while enc.current != who:
            enc.end_turn()
            _say(enc.start_turn())
        dice.next = list(numbers)

    def _say(lines) -> None:
        for line in [*lines, *enc._drain_gifts()]:
            if line:
                print(line)

    def walk(square: str) -> None:
        r = enc.move(srd, square, confirm=True)
        _say(r.notes)
        for a in r.attacks:
            _say(attack_text(enc, a))

    print("\n— As the fight starts: Marching Song —")
    _say(enc.start_turn())
    walk("E3")
    dice.next = [4]
    _say(attack_text(enc, enc.attack(srd, "goblin-1", "Katana")))

    print("\n— On your turn: Nail Rain —")
    turn("Rin", 4, 3, 5, 6)
    _say([enc.use_gift(srd, option="F3")])

    print("\n— When you miss: Second Glance —")
    turn("Kaito", 2, 17, 1)
    walk("E6")
    _say(attack_text(enc, enc.attack(srd, "goblin-3", "Kunai", gift=True)))

    print("\n— When you're hit: Mirror Wound —")
    turn("Goro")
    walk("F5")
    turn("goblin-3", 20, 4, 5)
    _say(attack_text(enc, enc.attack(srd, "Goro", "Scimitar")))

    print("\n— When an ally falls: Returning Tide —")
    kaito = enc.combatants["Kaito"]
    kaito.hp = min(kaito.hp, 3)
    print("(Scripted for the demo: Kaito is down to 3 HP.)")
    enc.end_turn()
    _say(enc.start_turn())
    turn("goblin-3", 18, 5, 6, 3, 15)
    _say(attack_text(enc, enc.attack(srd, "Kaito", "Scimitar")))
    print("\n🌀 Every Gift paid its price, and none comes back before a rest. The bot plays the other Gifts the same way.")
