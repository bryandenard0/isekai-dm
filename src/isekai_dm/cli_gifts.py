"""`isekai-dm gifts`: the library summary, three Gift offers for a new character, her Status screen, and a fight in
which the engine runs her Gift and its drawback."""
from __future__ import annotations

import random

from isekai_dm.combat import ActionError
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.gifts.generate import summary_lines
from isekai_dm.gifts.library import find, load_library
from isekai_dm.gifts.parts import RANKS, TRIGGERS
from isekai_dm.gifts.pool import GiftPool
from isekai_dm.gifts.use import holder_gift
from isekai_dm.present.combat_explain import explain_damage, explain_initiative
from isekai_dm.present.gift_explain import offer_lines
from isekai_dm.present.status import render_status
from isekai_dm.rules.character import build_character
from isekai_dm.rules.gift_uses import gift_uses_left
from isekai_dm.srd import load_srd

GIFTS_SEED = 1
PLAYER = "player-hana"


def _hana(srd):
    return build_character(
        srd, name="Hana", class_name="Fighter", species_name="Human", background_name="Soldier",
        scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
        background_increase={"str": 2, "con": 1}, class_skills=["Perception", "Survival"],
        armor="chain-mail", shield=True, weapons=("Katana",),
    )


def _pick(offers):
    """Hana takes the highest rank on offer (the first of equals)."""
    return max(offers, key=lambda g: RANKS.index(g.rank))


def _print_attack(a, target_name, target_kind):
    verdict = "Critical hit!" if a.critical else ("Hit!" if a.hit else "Miss.")
    total = a.roll.total + a.attack_bonus
    print(f"→ {a.roll.total} {'+' if a.attack_bonus >= 0 else '-'} {abs(a.attack_bonus)} = {total}. {verdict}")
    if a.damage:
        print(explain_damage(a.damage, target_name, kind=target_kind))
    for note in a.notes:
        print(note)


def gifts_demo(seed: int) -> None:
    srd = load_srd()
    rng = random.Random(seed)
    print("\n".join(summary_lines(load_library().summary)))

    pool = GiftPool()
    pool.holders[find("Ember Veins").id] = ["Kaito"]  # someone on the server already holds one
    print("\n🌸 Hana wakes in the goddess's hall. \"Choose one Gift,\" she says. \"Each comes with a price.\"")
    print("(Each offer's rank is rolled on its own: C 50% · B 30% · A 15% · S 5%. Ember Veins is held by Kaito.)\n")
    offers = pool.roll_offers(PLAYER, rng)
    for i, g in enumerate(offers, 1):
        print("\n".join(offer_lines(g, number=i)))
        print()
    chosen = _pick(offers)
    pool.pick(PLAYER, "Hana", chosen.id)
    others = [g.name for g in offers if g.id != chosen.id]
    print(f"Hana takes {chosen.name} (Rank {chosen.rank}). It is hers alone on this server; "
          f"{' and '.join(others)} return to the pool.\n")

    hana = _hana(srd)
    hana = type(hana).from_dict({**hana.to_dict(), "gift_id": chosen.id})
    print(render_status(srd, hana))

    hero = from_character(srd, hana, protected=True)
    goblins = [from_monster(srd, "goblin-warrior", combatant_id=f"goblin-{i}") for i in (1, 2)]
    names = {"Hana": "Hana"} | {g.id: f"Goblin {g.id[-1]}" for g in goblins}
    enc = Encounter([hero, *goblins], rng)
    g = holder_gift(hero)
    when = TRIGGERS[g.trigger].when
    if when == "always":
        print("\n🐾 Hana follows the goblins' trail into the woods.")
        check = enc._skill_check(srd, hero, "wis", "survival", 12)
        print(f"→ Survival {check.total} vs DC 12: {'found them' if check.success else 'lost the trail, then found it'}.")
        for note in check.notes:
            print(note)
    print("\n⚔️ Two goblin warriors leap from the brush! Roll for Initiative.")
    print(explain_initiative(enc, names))
    while enc.round <= 6 and not enc.is_over():
        actor = enc.actor
        for note in enc.start_turn():
            print(note)
        if actor.conscious and actor.id == "Hana":
            _hana_turn(srd, enc, hero, names, when)
        elif actor.conscious and hero.conscious:
            print(f"\nRound {enc.round} · {names[actor.id]} slashes at Hana with its Scimitar.")
            react = (when in ("attacked", "hurt") and enc.turns["Hana"].reaction
                     and gift_uses_left(hero.character))
            try:
                a = enc.attack(srd, "Hana", "Scimitar", within_5ft=True, ranged=False, target_gift=bool(react))
            except ActionError:
                a = enc.attack(srd, "Hana", "Scimitar", within_5ft=True, ranged=False)
            _print_attack(a, "Hana", "character")
        enc.end_turn()
        for note in enc.end_turn_notes:
            print(note)
    winner = enc.is_over()
    print("\n🏆 The party wins!" if winner == "party" else
          "\n💤 The party is knocked out." if winner == "enemy" else "\n⏳ The fight goes on...")
    left = gift_uses_left(hero.character)
    uses = "always on" if left is None else f"{left} use{'s' if left != 1 else ''} left"
    print(f"🌀 {g.name}: {uses}. Exhaustion {hero.exhaustion}. HP {hero.hp}/{hero.max_hp}.")


def _hana_turn(srd, enc, hero, names, when):
    if when == "bonus" and gift_uses_left(hero.character):
        kind = holder_gift(hero).effect
        if kind != "heal" or hero.hp <= hero.max_hp // 2:
            print(f"\nRound {enc.round} · Hana calls on her Gift.")
            print(enc.use_gift(srd))
    foes = [c for c in enc.combatants.values() if c.side == "enemy" and c.conscious]
    if not foes:
        return
    target = foes[0]
    print(f"\nRound {enc.round} · Hana attacks {names[target.id]} with her Katana.")
    a = enc.attack(srd, target.id, "Katana", within_5ft=True, ranged=False)
    _print_attack(a, names[target.id], "monster")
    if when == "hit" and a.hit and target.conscious and gift_uses_left(hero.character):
        print(enc.use_gift(srd))
