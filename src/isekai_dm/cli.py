"""Command-line demo of the rules core: `isekai-dm demo`."""
from __future__ import annotations

import argparse
import random

from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.present.combat_explain import explain_context, explain_damage, explain_initiative
from isekai_dm.present.explain import explain_attack, explain_save
from isekai_dm.present.status import render_status
from isekai_dm.rules.character import build_character
from isekai_dm.rules.resolve import saving_throw, weapon_attack
from isekai_dm.srd import load_srd


def _demo(seed: int) -> None:
    srd = load_srd()
    rng = random.Random(seed)
    kaito = build_character(
        srd, name="Kaito", class_name="Rogue", species_name="Human", background_name="Criminal",
        scores={"str": 10, "dex": 15, "con": 14, "int": 12, "wis": 13, "cha": 8},
        background_increase={"dex": 1, "con": 1, "int": 1},
        class_skills=["Acrobatics", "Deception", "Insight", "Perception"],
        armor="leather-armor", weapons=("Katana", "Kunai"),
    )
    print(render_status(srd, kaito))
    print()
    print("🎲 The floor gives way beneath you! Make a Dexterity saving throw (DC 12).")
    print(explain_save(kaito, saving_throw(kaito, "dex", dc=12, rng=rng), "Rogue"))
    print()
    print("⚔️ A goblin (AC 13) lunges at you. You strike back with your kunai.")
    print(explain_attack(weapon_attack(srd, kaito, "Kunai", target_ac=13, rng=rng)))


def _fight(seed: int) -> None:
    srd = load_srd()
    rng = random.Random(seed)
    kaito = build_character(
        srd, name="Kaito", class_name="Rogue", species_name="Human", background_name="Criminal",
        scores={"str": 10, "dex": 15, "con": 14, "int": 12, "wis": 13, "cha": 8},
        background_increase={"dex": 1, "con": 1, "int": 1},
        class_skills=["Acrobatics", "Deception", "Insight", "Perception"],
        armor="leather-armor", weapons=("Kunai",),
    )
    mira = build_character(
        srd, name="Mira", class_name="Fighter", species_name="Dwarf", background_name="Soldier",
        scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
        background_increase={"str": 2, "con": 1}, class_skills=["Perception", "Survival"],
        armor="chain-mail", shield=True, weapons=("Katana",),
    )
    party = [from_character(srd, kaito, protected=True), from_character(srd, mira, protected=True)]
    goblins = [from_monster(srd, "goblin-warrior", combatant_id=f"goblin-{i}") for i in (1, 2)]
    names = {c.id: c.name for c in party} | {g.id: f"Goblin {g.id[-1]}" for g in goblins}
    enc = Encounter(party + goblins, rng)
    print("⚔️ Two goblin warriors burst out of the bushes! Roll for Initiative.")
    print(explain_initiative(enc, names))
    while enc.round <= 5 and not enc.is_over():
        actor = enc.actor
        for note in enc.start_turn():
            print(note)
        if actor.conscious:
            foes = [c for c in enc.combatants.values() if c.side != actor.side and c.conscious]
            target = foes[0]
            weapon = actor.character.weapons[0] if actor.character else "Scimitar"
            a = enc.attack(srd, target.id, weapon, within_5ft=True, ranged=False)
            print(f"\nRound {enc.round} · {names[actor.id]} attacks {names[target.id]} with {a.name}.")
            if a.context.reasons:
                print(explain_context(a.context))
            total = a.roll.total + a.attack_bonus
            verdict = "Critical hit!" if a.critical else ("Hit!" if a.hit else "Miss.")
            print(f"→ {a.roll.total} {'+' if a.attack_bonus >= 0 else '-'} {abs(a.attack_bonus)} = {total} "
                  f"vs AC {target.ac}. {verdict}")
            if a.damage:
                print(explain_damage(a.damage, names[target.id], kind=target.kind))
        enc.end_turn()
    winner = enc.is_over()
    print("\n🏆 The party wins!" if winner == "party" else
          "\n💤 The party is knocked out." if winner == "enemy" else "\n⏳ The fight goes on...")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="isekai-dm", description="Isekai DM rules core.")
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="Build Kaito, show the Status screen, roll a save and an attack.")
    demo.add_argument("--seed", type=int, default=7, help="Random seed, for a repeatable demo.")
    fight = sub.add_parser("fight", help="Kaito and Mira fight two goblin warriors, auto-played.")
    fight.add_argument("--seed", type=int, default=3, help="Random seed, for a repeatable fight.")
    args = parser.parse_args(argv)
    if args.command == "demo":
        _demo(args.seed)
    elif args.command == "fight":
        _fight(args.seed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
