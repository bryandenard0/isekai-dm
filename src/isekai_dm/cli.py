"""Command-line demos of the rules core: `isekai-dm demo`, `isekai-dm fight`, `isekai-dm spells`."""
from __future__ import annotations

import argparse
import random
from dataclasses import replace

from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.present.combat_explain import (
    explain_attack_line,
    explain_context,
    explain_damage,
    explain_initiative,
)
from isekai_dm.present.explain import explain_attack, explain_save
from isekai_dm.present.spell_explain import explain_spell, render_slots
from isekai_dm.present.status import render_status
from isekai_dm.rules.character import build_character
from isekai_dm.rules.features import choose_class_options
from isekai_dm.rules.levelup import level_up, level_up_summary
from isekai_dm.rules.resolve import saving_throw, weapon_attack
from isekai_dm.rules.spellcasting import choose_spells, slots_left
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


def _spellcasters(srd):
    rin = build_character(
        srd, name="Rin", class_name="Wizard", species_name="Elf", background_name="Sage",
        scores={"str": 8, "dex": 14, "con": 13, "int": 15, "wis": 12, "cha": 10},
        background_increase={"int": 2, "con": 1}, class_skills=["Investigation", "Medicine"],
    )
    rin = choose_spells(srd, rin, cantrips=["Fire Bolt", "Light", "Mage Hand"],
                        prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep"],
                        spellbook=["Magic Missile", "Burning Hands", "Shield", "Sleep", "Detect Magic", "Mage Armor"])
    sora = build_character(
        srd, name="Sora", class_name="Cleric", species_name="Human", background_name="Acolyte",
        scores={"str": 13, "dex": 10, "con": 14, "int": 8, "wis": 15, "cha": 12},
        background_increase={"wis": 2, "cha": 1}, class_skills=["Medicine", "Persuasion"],
        armor="chain-shirt", shield=True,
    )
    sora = replace(sora, level=3, max_hp=24, current_hp=24)
    sora = choose_spells(srd, sora, cantrips=["Sacred Flame", "Guidance", "Light"],
                         prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word", "Hold Person",
                                   "Spiritual Weapon"])
    return rin, sora


def _spells(seed: int) -> None:
    srd = load_srd()
    rng = random.Random(seed)
    rin, sora = _spellcasters(srd)
    mira = build_character(
        srd, name="Mira", class_name="Fighter", species_name="Dwarf", background_name="Soldier",
        scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
        background_increase={"str": 2, "con": 1}, class_skills=["Perception", "Survival"],
        armor="chain-mail", shield=True, weapons=("Katana",),
    )
    party = [from_character(srd, ch, protected=True) for ch in (mira, rin, sora)]
    goblins = [from_monster(srd, "goblin-warrior", combatant_id=f"goblin-{i}") for i in (1, 2, 3)]
    names = {c.id: c.name for c in party} | {g.id: f"Goblin {g.id[-1]}" for g in goblins}
    enc = Encounter(party + goblins, rng)
    print("⚔️ Three goblin warriors ambush Mira, Rin and Sora on the forest road! Roll for Initiative.")
    print(explain_initiative(enc, names))
    while enc.round <= 6 and not enc.is_over():
        actor = enc.actor
        for note in enc.start_turn():
            print(note)
        if not actor.conscious:
            enc.end_turn()
            continue
        print(f"\nRound {enc.round} · {names[actor.id]}'s turn.")
        foes = [c.id for c in enc.combatants.values() if c.side != actor.side and c.conscious]
        if actor.id == "Rin":
            spell = "Burning Hands" if len(foes) >= 2 and enc.combatants["Rin"].character.slots_expended == {} \
                else "Fire Bolt"
            r = enc.cast(srd, spell, targets=foes[:2] if spell == "Burning Hands" else foes[:1])
            print(explain_spell(r, names))
            print(render_slots(srd, enc.combatants["Rin"].character))
        elif actor.id == "Sora":
            hurt = [c for c in party if c.hp < c.max_hp and not c.dead]
            if "Sora" not in enc.concentration and enc.round == 1:
                print(explain_spell(enc.cast(srd, "Bless", targets=["Mira", "Rin", "Sora"]), names))
            elif hurt and slots_left(srd, enc.combatants["Sora"].character).get(1):
                print(explain_spell(enc.cast(srd, "Healing Word", targets=[min(hurt, key=lambda c: c.hp).id]), names))
            if enc.turns["Sora"].action:
                print(explain_spell(enc.cast(srd, "Sacred Flame", targets=foes[:1]), names))
            print(render_slots(srd, enc.combatants["Sora"].character))
        else:
            if actor.side == "party":
                target_id, weapon = foes[0], "Katana"
            else:
                order = ["Sora", "Mira", "Rin"] if actor.id == "goblin-1" else ["Mira", "Sora", "Rin"]
                target_id = next(i for i in order if enc.combatants[i].conscious)
                weapon = "Scimitar"
            a = enc.attack(srd, target_id, weapon, within_5ft=True, ranged=False)
            target = enc.combatants[target_id]
            total = a.roll.total + a.attack_bonus
            verdict = "Critical hit!" if a.critical else ("Hit!" if a.hit else "Miss.")
            print(f"{names[actor.id]} attacks {names[target_id]} with {a.name}: {a.roll.total} + {a.attack_bonus} "
                  f"= {total} vs AC {target.ac}. {verdict}")
            if a.damage:
                print(explain_damage(a.damage, names[target_id], kind=target.kind))
            for note in a.notes:
                print(note)
        enc.end_turn()
        for note in enc.end_turn_notes:
            print(note)
    winner = enc.is_over()
    print("\n🏆 The party wins!" if winner == "party" else
          "\n💤 The party is knocked out." if winner == "enemy" else "\n⏳ The fight goes on...")


def _martial_party(srd):
    goro = build_character(
        srd, name="Goro", class_name="Barbarian", species_name="Orc", background_name="Soldier",
        scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
        background_increase={"str": 2, "con": 1}, class_skills=["Perception", "Survival"],
        weapons=("Nodachi", "Handaxe"),
    )
    mira = build_character(
        srd, name="Mira", class_name="Fighter", species_name="Dwarf", background_name="Soldier",
        scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
        background_increase={"str": 2, "con": 1}, class_skills=["Perception", "Survival"],
        armor="chain-mail", shield=True, weapons=("Katana",),
    )
    kaito = build_character(
        srd, name="Kaito", class_name="Rogue", species_name="Human", background_name="Criminal",
        scores={"str": 10, "dex": 15, "con": 14, "int": 12, "wis": 13, "cha": 8},
        background_increase={"dex": 1, "con": 1, "int": 1},
        class_skills=["Acrobatics", "Deception", "Insight", "Perception"],
        armor="leather-armor", weapons=("Kunai", "Shortsword"),
    )
    goro = choose_class_options(srd, goro, weapon_masteries=["Nodachi", "Handaxe"])
    mira = choose_class_options(srd, mira, fighting_style="Defense", weapon_masteries=["Katana", "greatsword", "longbow"])
    kaito = choose_class_options(srd, kaito, expertise=["Stealth", "Perception"], weapon_masteries=["Kunai", "shortbow"])
    plans = {"Goro": {"subclass": "Path of the Berserker", "skill": "Nature"},
             "Mira": {"subclass": "Champion"}, "Kaito": {"subclass": "Thief"}}
    party = []
    for ch in (goro, mira, kaito):
        for level in (2, 3):
            before, ch = ch, level_up(srd, ch, **(plans[ch.name] if level == 3 else {}))
            for line in level_up_summary(srd, before, ch):
                print(f"⬆️ {ch.name}: {line}")
        party.append(ch)
    return party


def _classes(seed: int) -> None:
    srd = load_srd()
    rng = random.Random(seed)
    print("📜 Goro, Mira and Kaito train for the tournament and reach level 3.")
    party = [from_character(srd, ch, protected=True) for ch in _martial_party(srd)]
    goblins = [from_monster(srd, "goblin-warrior", combatant_id=f"goblin-{i}") for i in (1, 2, 3, 4)]
    names = {c.id: c.name for c in party} | {g.id: f"Goblin {g.id[-1]}" for g in goblins}
    enc = Encounter(party + goblins, rng)
    print("\n⚔️ Four goblin warriors charge out of the reeds! Roll for Initiative.")
    print(explain_initiative(enc, names))

    def strike(attacker_id, weapon, **kwargs):
        foes = [c for c in enc.combatants.values() if c.side == "enemy" and c.conscious]
        if not foes:
            return
        target = foes[0]
        a = enc.attack(srd, target.id, weapon, within_5ft=True, ranged=False, **kwargs)
        print(f"{names[attacker_id]} attacks {names[target.id]} with {a.name}.")
        print(explain_attack_line(a, names, target.ac))
        if a.damage:
            print(explain_damage(a.damage, names[target.id], kind=target.kind))

    while enc.round <= 8 and not enc.is_over():
        actor = enc.actor
        for note in enc.start_turn():
            print(note)
        if not actor.conscious:
            enc.end_turn()
            continue
        print(f"\nRound {enc.round} · {names[actor.id]}'s turn.")
        allies_up = any(c.conscious for c in party if c.id != actor.id)
        if actor.id == "Goro":
            if "rage" not in actor.effects and not enc.rage_added.get("Goro"):
                for line in enc.rage(srd):
                    print(line)
            strike("Goro", "Nodachi", reckless=True)
        elif actor.id == "Mira":
            if actor.hp < actor.max_hp // 2 and enc.turns["Mira"].bonus_action:
                from isekai_dm.rules.features import uses_left
                if uses_left(srd, actor.character).get("second-wind"):
                    print(enc.second_wind(srd))
            strike("Mira", "Katana")
            if enc.round == 1 and not enc.is_over():
                print(enc.action_surge(srd))
                strike("Mira", "Katana")
        elif actor.id == "Kaito":
            print(enc.steady_aim())
            strike("Kaito", "Kunai", ally_adjacent=allies_up)
        else:
            up = [c for c in party if c.conscious]
            target = up[int(actor.id[-1]) % len(up)]
            a = enc.attack(srd, target.id, "Scimitar", within_5ft=True, ranged=False)
            print(f"{names[actor.id]} attacks {names[target.id]} with Scimitar.")
            print(explain_attack_line(a, names, target.ac))
            if a.damage:
                print(explain_damage(a.damage, names[target.id], kind=target.kind))
        enc.end_turn()
        for note in enc.end_turn_notes:
            print(note)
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
    spells = sub.add_parser("spells", help="Mira, Rin (Wizard) and Sora (Cleric) fight three goblins with spells.")
    spells.add_argument("--seed", type=int, default=8, help="Random seed, for a repeatable fight.")
    classes = sub.add_parser("classes", help="Goro, Mira and Kaito level up to 3 and use their class features.")
    classes.add_argument("--seed", type=int, default=4, help="Random seed, for a repeatable fight.")
    args = parser.parse_args(argv)
    if args.command == "demo":
        _demo(args.seed)
    elif args.command == "fight":
        _fight(args.seed)
    elif args.command == "spells":
        _spells(args.seed)
    elif args.command == "classes":
        _classes(args.seed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
