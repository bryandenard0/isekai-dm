"""Command-line demos of the rules core: `isekai-dm demo`, `fight`, `spells` and `classes --party 1|2|3|4`, `board`, `gifts` and `bot`."""
from __future__ import annotations

import argparse
import random
import sys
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
from isekai_dm.rules.features import choose_class_options, uses_left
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


def _mystic_party(srd):
    lin = build_character(
        srd, name="Lin", class_name="Monk", species_name="Human", background_name="Sage",
        scores={"str": 10, "dex": 15, "con": 13, "int": 8, "wis": 14, "cha": 12},
        background_increase={"con": 1, "wis": 2}, class_skills=["Acrobatics", "Stealth"],
    )
    aria = build_character(
        srd, name="Aria", class_name="Paladin", species_name="Human", background_name="Acolyte",
        scores={"str": 15, "dex": 10, "con": 13, "int": 8, "wis": 12, "cha": 14},
        background_increase={"wis": 1, "cha": 2}, class_skills=["Athletics", "Persuasion"],
        armor="chain-mail", shield=True, weapons=("Katana",),
    )
    fen = build_character(
        srd, name="Fen", class_name="Ranger", species_name="Elf", background_name="Sage",
        scores={"str": 12, "dex": 15, "con": 13, "int": 10, "wis": 14, "cha": 8},
        background_increase={"con": 1, "wis": 2}, class_skills=["Perception", "Stealth", "Survival"],
        armor="leather-armor", weapons=("Yumi",),
    )
    aria = choose_spells(srd, choose_class_options(srd, aria, weapon_masteries=["Katana", "javelin"]),
                         cantrips=[], prepared=["Bless", "Cure Wounds"])
    fen = choose_spells(srd, choose_class_options(srd, fen, weapon_masteries=["Yumi", "shortsword"]),
                        cantrips=[], prepared=["Cure Wounds", "Ensnaring Strike"])
    steps = {
        "Lin": [{}, {"subclass": "Warrior of the Open Hand"}],
        "Aria": [{"fighting_style": "Defense", "prepared": ["Bless", "Cure Wounds", "Heroism"]},
                 {"subclass": "Oath of Devotion", "prepared": ["Bless", "Cure Wounds", "Heroism", "Command"]}],
        "Fen": [{"fighting_style": "Archery", "expertise": ["Stealth"],
                 "prepared": ["Cure Wounds", "Ensnaring Strike", "Goodberry"]},
                {"subclass": "Hunter", "hunters_prey": "colossus-slayer",
                 "prepared": ["Cure Wounds", "Ensnaring Strike", "Goodberry", "Longstrider"]}],
    }
    party = []
    for ch in (lin, aria, fen):
        for choices in steps[ch.name]:
            before, ch = ch, level_up(srd, ch, **choices)
            for line in level_up_summary(srd, before, ch):
                print(f"⬆️ {ch.name}: {line}")
        party.append(ch)
    return party


def _classes_mystic(seed: int) -> None:
    srd = load_srd()
    rng = random.Random(seed)
    print("📜 Lin, Aria and Fen train for the tournament and reach level 3.")
    party = [from_character(srd, ch, protected=True) for ch in _mystic_party(srd)]
    foes = [from_monster(srd, "goblin-warrior", combatant_id="goblin-1"),
            from_monster(srd, "goblin-warrior", combatant_id="goblin-2"),
            from_monster(srd, "zombie", combatant_id="zombie"),
            from_monster(srd, "skeleton", combatant_id="skeleton")]
    names = {c.id: c.name for c in party} | {"goblin-1": "Goblin 1", "goblin-2": "Goblin 2",
                                             "zombie": "Zombie", "skeleton": "Skeleton"}
    enc = Encounter(party + foes, rng)
    print("\n⚔️ Goblins and the restless dead rise from the old shrine! Roll for Initiative.")
    print(explain_initiative(enc, names))

    def up(side):
        return [c for c in enc.combatants.values() if c.side == side and c.conscious]

    def show(a, target):
        print(explain_attack_line(a, names, target.ac))
        if a.damage:
            print(explain_damage(a.damage, names[target.id], kind=target.kind))

    def strike(attacker, target, weapon, ranged=False, **kwargs):
        a = enc.attack(srd, target.id, weapon, within_5ft=not ranged, ranged=ranged, **kwargs)
        print(f"{names[attacker.id]} attacks {names[target.id]} with {a.name}.")
        show(a, target)
        return a

    while enc.round <= 8 and not enc.is_over():
        actor = enc.actor
        for note in enc.start_turn():
            print(note)
        if not actor.conscious:
            enc.end_turn()
            continue
        print(f"\nRound {enc.round} · {names[actor.id]}'s turn.")
        enemies, allies = up("enemy"), up("party")
        if actor.id == "Lin":
            target = enemies[0]
            strike(actor, target, "Unarmed Strike")
            if target.conscious or up("enemy"):
                target = target if target.conscious else up("enemy")[0]
                if uses_left(srd, actor.character).get("focus", 0):
                    print(f"Lin uses Flurry of Blows (Topple) on {names[target.id]}.")
                    for r in enc.flurry_of_blows(srd, [target.id], technique="topple"):
                        show(r, target)
                else:
                    show(enc.bonus_unarmed_strike(srd, target.id), target)
        elif actor.id == "Aria":
            hurt = [c for c in allies if c.hp < c.max_hp // 2]
            if enc.round == 1:
                print(enc.divine_sense(srd))
            elif hurt and uses_left(srd, actor.character).get("lay-on-hands", 0):
                need = min(hurt[0].max_hp - hurt[0].hp, uses_left(srd, actor.character)["lay-on-hands"])
                print(enc.lay_on_hands(srd, hurt[0].id, need))
            undead = [c for c in enemies if c.monster_index in ("zombie", "skeleton")]
            target = (undead or enemies)[0]
            sacred = enc.round == 2 and uses_left(srd, actor.character).get("channel-divinity", 0) > 0
            a = strike(actor, target, "Katana", sacred_weapon=sacred)
            if a.hit and target.conscious and enc.turns["Aria"].bonus_action and target in undead:
                if uses_left(srd, actor.character).get("paladins-smite", 0):
                    print(enc.smite(srd, free=True))
                elif slots_left(srd, actor.character).get(1, 0):
                    print(enc.smite(srd))
        elif actor.id == "Fen":
            if "Fen" not in enc.marks and enc.round == 1:
                r = enc.cast(srd, "Hunter's Mark", targets=[enemies[0].id], free=True)
                print(f"🎯 Fen casts Hunter's Mark on {names[enemies[0].id]}.")
                for note in r.notes:
                    if not note.startswith(srd.spell("hunters-mark")["description"][:20]):
                        print(note)
            marked = enc.combatants.get(enc.marks.get("Fen", ""))
            if marked is not None and not marked.conscious and enc.turns["Fen"].bonus_action and enemies:
                print(enc.move_mark(srd, up("enemy")[0].id))
                marked = up("enemy")[0]
            target = marked if marked is not None and marked.conscious else up("enemy")[0]
            strike(actor, target, "Yumi", ranged=True)
        else:
            lin = enc.combatants["Lin"]
            if actor.monster_index in ("zombie", "skeleton") and enc.combatants["Aria"].conscious:
                target, action = enc.combatants["Aria"], "Slam" if actor.monster_index == "zombie" else "Shortsword"
                strike(actor, target, action)
            elif lin.conscious:
                can_deflect = enc.turns["Lin"].reaction and "incapacitated" not in lin.conditions
                others = [c for c in up("enemy") if c.id != actor.id]
                redirect = (others[0] if others else actor).id
                action = "Scimitar"
                strike(actor, lin, action, deflect=can_deflect, redirect_to=redirect if can_deflect else None)
            else:
                strike(actor, allies[0], "Scimitar" if actor.monster_index == "goblin-warrior" else "Slam")
        enc.end_turn()
        for note in enc.end_turn_notes:
            print(note)
        if not up("enemy"):
            break
    winner = enc.is_over()
    print("\n🏆 The party wins!" if winner == "party" else
          "\n💤 The party is knocked out." if winner == "enemy" else "\n⏳ The fight goes on...")


def _caster_party(srd):
    mei = build_character(
        srd, name="Mei", class_name="Bard", species_name="Human", background_name="Acolyte",
        scores={"str": 8, "dex": 14, "con": 13, "int": 10, "wis": 12, "cha": 15},
        background_increase={"cha": 2, "wis": 1}, class_skills=["Performance", "Persuasion", "Deception"],
        armor="leather-armor", weapons=("Kunai",),
    )
    sora = build_character(
        srd, name="Sora", class_name="Cleric", species_name="Human", background_name="Acolyte",
        scores={"str": 13, "dex": 10, "con": 14, "int": 8, "wis": 15, "cha": 12},
        background_increase={"wis": 2, "cha": 1}, class_skills=["Medicine", "Persuasion"],
        armor="chain-shirt", shield=True,
    )
    rin = build_character(
        srd, name="Rin", class_name="Wizard", species_name="Elf", background_name="Sage",
        scores={"str": 8, "dex": 14, "con": 13, "int": 15, "wis": 12, "cha": 10},
        background_increase={"int": 2, "con": 1}, class_skills=["Investigation", "Medicine"],
    )
    mei = choose_spells(srd, mei, cantrips=["Vicious Mockery", "Light"],
                        prepared=["Healing Word", "Dissonant Whispers", "Charm Person", "Color Spray"])
    sora = choose_spells(srd, choose_class_options(srd, sora, order="Protector"),
                         cantrips=["Sacred Flame", "Guidance", "Spare the Dying"],
                         prepared=["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word"])
    book = ["Magic Missile", "Burning Hands", "Shield", "Sleep", "Detect Magic", "Mage Armor"]
    rin = choose_spells(srd, rin, cantrips=["Fire Bolt", "Light", "Mage Hand"],
                        prepared=["Magic Missile", "Burning Hands", "Shield", "Sleep"], spellbook=book)
    wiz4 = ["Magic Missile", "Burning Hands", "Shield", "Sleep"]
    steps = {
        "Mei": [{"expertise": ["Performance", "Persuasion"],
                 "prepared": ["Healing Word", "Dissonant Whispers", "Charm Person", "Color Spray", "Thunderwave"]},
                {"subclass": "College of Lore", "bonus_skills": ["Arcana", "History", "Nature"],
                 "prepared": ["Healing Word", "Dissonant Whispers", "Charm Person", "Color Spray", "Thunderwave",
                              "Hold Person"]}],
        "Sora": [{"prepared": ["Bless", "Cure Wounds", "Guiding Bolt", "Healing Word", "Shield of Faith"]},
                 {"subclass": "Life Domain", "prepared": ["Guiding Bolt", "Healing Word", "Shield of Faith",
                                                          "Spiritual Weapon", "Prayer of Healing", "Sanctuary"]}],
        "Rin": [{"expertise": ["Investigation"], "spellbook_add": ["Chromatic Orb", "Thunderwave"],
                 "prepared": [*wiz4, "Thunderwave"]},
                {"subclass": "Evoker", "spellbook_add": ["Misty Step", "Hold Person"],
                 "savant": ["Scorching Ray", "Shatter"], "prepared": [*wiz4, "Thunderwave", "Scorching Ray"]}],
    }
    party = []
    for ch in (mei, sora, rin):
        for choices in steps[ch.name]:
            before, ch = ch, level_up(srd, ch, **choices)
            for line in level_up_summary(srd, before, ch):
                print(f"⬆️ {ch.name}: {line}")
        party.append(ch)
    return party


def _classes_casters(seed: int) -> None:
    srd = load_srd()
    rng = random.Random(seed)
    print("📜 Mei, Sora and Rin study for the tournament and reach level 3.")
    party = [from_character(srd, ch, protected=True) for ch in _caster_party(srd)]
    foes = [from_monster(srd, "zombie", combatant_id="zombie"),
            from_monster(srd, "skeleton", combatant_id="skeleton"),
            from_monster(srd, "goblin-warrior", combatant_id="goblin-1"),
            from_monster(srd, "goblin-warrior", combatant_id="goblin-2")]
    names = {c.id: c.name for c in party} | {"goblin-1": "Goblin 1", "goblin-2": "Goblin 2",
                                             "zombie": "Zombie", "skeleton": "Skeleton"}
    enc = Encounter(party + foes, rng)
    print("\n⚔️ A crypt-raiding gang of goblins and their undead guards! Roll for Initiative.")
    print(explain_initiative(enc, names))
    cut_used = False

    def up(side):
        return [c for c in enc.combatants.values() if c.side == side and c.conscious]

    def cast(spell, targets, **kwargs):
        print(explain_spell(enc.cast(srd, spell, targets=targets, **kwargs), names))

    while enc.round <= 8 and not enc.is_over():
        actor = enc.actor
        for note in enc.start_turn():
            print(note)
        if not actor.conscious:
            enc.end_turn()
            continue
        print(f"\nRound {enc.round} · {names[actor.id]}'s turn.")
        enemies, allies = up("enemy"), up("party")
        if "incapacitated" in actor.conditions:
            print(f"{names[actor.id]} cowers from the holy light and can't act.")
        elif actor.id == "Mei":
            if "Rin" not in enc.inspiration and enc.combatants["Rin"].conscious \
                    and uses_left(srd, actor.character)["bardic-inspiration"] > 1:
                print(enc.inspire(srd, "Rin"))
            cast("Vicious Mockery", [enemies[-1].id])
        elif actor.id == "Sora":
            bloodied = [c for c in party if not c.dead and c.hp <= c.max_hp // 2]
            undead = [c for c in enemies if c.monster_index in ("zombie", "skeleton")
                      and "incapacitated" not in c.conditions]
            cd = uses_left(srd, actor.character)["channel-divinity"]
            if enc.round == 1 and undead and cd:
                for line in enc.turn_undead(srd, [c.id for c in undead]):
                    print(line)
            elif len(bloodied) >= 2 and cd:
                pool, allot = 5 * actor.character.level, {}
                for c in sorted(bloodied, key=lambda c: c.hp):
                    give = min(pool, c.max_hp // 2 - c.hp)
                    if give > 0:
                        allot[c.id], pool = give, pool - give
                print(enc.preserve_life(srd, allot))
            else:
                cast("Sacred Flame", [enemies[0].id])
        elif actor.id == "Rin":
            if len(enemies) >= 2 and not actor.character.slots_expended:
                cast("Burning Hands", [c.id for c in enemies[:2]])
            else:
                cast("Fire Bolt", [enemies[0].id])
        else:
            target = next((c for c in (enc.combatants[i] for i in ("Mei", "Rin", "Sora")) if c.conscious), allies[0])
            if actor.monster_index == "skeleton" or actor.monster_index == "zombie":
                target = next((c for c in allies if c.id == "Sora"), target)
            weapon = {"zombie": "Slam", "skeleton": "Shortsword"}.get(actor.monster_index, "Scimitar")
            mei = enc.combatants["Mei"]
            cut = (None if cut_used or not mei.conscious or not enc.turns["Mei"].reaction
                   or uses_left(srd, mei.character)["bardic-inspiration"] == 0 else ("Mei", "attack"))
            a = enc.attack(srd, target.id, weapon, within_5ft=True, ranged=False, cutting_words=cut)
            cut_used = cut_used or any(n.startswith("✂️") for n in a.notes)
            print(f"{names[actor.id]} attacks {names[target.id]} with {a.name}.")
            print(explain_attack_line(a, names, target.ac))
            if a.damage:
                print(explain_damage(a.damage, names[target.id], kind=target.kind))
        enc.end_turn()
        for note in enc.end_turn_notes:
            print(note)
        if not up("enemy"):
            break
    winner = enc.is_over()
    print("\n🏆 The party wins!" if winner == "party" else
          "\n💤 The party is knocked out." if winner == "enemy" else "\n⏳ The fight goes on...")


PARTY_1_SEED = 4
PARTY_2_SEED = 1
PARTY_3_SEED = 21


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


def _utf8_stdout() -> None:
    """Write UTF-8 even where the console or a redirect defaults to another code page (cp1252 on Windows)."""
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    _utf8_stdout()
    parser = argparse.ArgumentParser(prog="isekai-dm", description="Isekai DM rules core.")
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="Build Kaito, show the Status screen, roll a save and an attack.")
    demo.add_argument("--seed", type=int, default=7, help="Random seed, for a repeatable demo.")
    fight = sub.add_parser("fight", help="Kaito and Mira fight two goblin warriors, auto-played.")
    fight.add_argument("--seed", type=int, default=3, help="Random seed, for a repeatable fight.")
    spells = sub.add_parser("spells", help="Mira, Rin (Wizard) and Sora (Cleric) fight three goblins with spells.")
    spells.add_argument("--seed", type=int, default=8, help="Random seed, for a repeatable fight.")
    board = sub.add_parser("board", help="A fight on the battle board: the ruined gate, or a night ambush.")
    board.add_argument("--seed", type=int, default=None, help="Random seed, for a repeatable fight.")
    board.add_argument("--scene", choices=("gate", "night", "spells"), default="gate",
                       help="gate: Goro, Mira and Kaito at a ruined gate (default). night: Kaito, Rin and Sora "
                            "in a dark temple courtyard (sight, light and hiding). spells: Mei, Rin and Sora in a "
                            "ruined hall at dusk (spell areas, Darkness and ranges).")
    classes = sub.add_parser("classes", help="Goro, Mira and Kaito level up to 3 and use their class features.")
    classes.add_argument("--seed", type=int, default=None, help="Random seed, for a repeatable fight.")
    classes.add_argument("--party", type=int, choices=(1, 2, 3, 4), default=1,
                         help="1: Goro, Mira and Kaito (default). 2: Lin, Aria and Fen. 3: Mei, Sora and Rin. "
                              "4: Hana, Ren and Akira.")
    gifts = sub.add_parser("gifts", help="Gifts: roll three offers for a new character and see five Gifts in a "
                                         "fight, or list all 120.")
    gifts.add_argument("action", nargs="?", choices=("demo", "list", "build"), default="demo",
                       help="demo (default): offers, Status screen and a fight. list: every Gift by rank. build: "
                            "regenerate the 1,000 generated Gifts from before, which older characters may hold.")
    gifts.add_argument("--seed", type=int, default=None, help="Random seed, for a repeatable demo.")
    gifts.add_argument("--out", default=None, help="build: where to write gifts.json (default: the package data).")
    sub.add_parser("art", help="Paint the pictures every game shares: art list, art paint, art sheet FILE.", add_help=False)
    sub.add_parser("health", help="Exit 0 if the running bot's heartbeat is fresh (Docker's healthcheck).")
    backup = sub.add_parser("backup", help="Write every table to a gzipped JSON file in a folder or on S3.")
    backup.add_argument("--to", default=None, metavar="URL", help="A folder or s3://bucket/prefix/ (default BACKUP_URL).")
    restore = sub.add_parser("restore", help="Load a backup file (a path or an s3:// key) into the database.")
    restore.add_argument("source", metavar="URL", help="The backup file: a path or s3://bucket/key.")
    restore.add_argument("--replace", action="store_true", help="Empty a database that has data first.")
    bot = sub.add_parser("bot", help="Run the Discord bot (needs DISCORD_TOKEN), or --dry-run a scripted session.")
    bot.add_argument("--dry-run", action="store_true", help="Play a scripted session offline and print it.")
    bot.add_argument("scene", nargs="?", choices=("party", "admin", "dm", "story", "teach", "void", "fight",
                                                        "tournament", "death", "abilities", "levels", "classes", "hound",
                                                        "casters", "treasure", "duels", "senpai", "art",
                                                        "places", "quests", "raids", "welcome", "solo"),
                     default="party",
                     help="With --dry-run: a party's evening (default), the admin desk, an evening with the DM, "
                          "story memory across two sessions, teaching, the White Void, a fight, or levelling up "
                          "and the tournament, death for graduates, class abilities, levels 4 and 5, the two "
                          "homebrew classes, a Pugilist's hound and the Dread Hand, enemies that cast spells, treasure, "
                          "shops and prizes, duels between players, the Senpai, portraits, places and maps, or the tutorial for one.")
    bot.add_argument("--boards", default=None, metavar="DIR",
                     help="With --dry-run fight or art: save every picture it posts into this folder.")
    bot.add_argument("--live-check", action="store_true",
                     help="Make two real DM calls (needs ANTHROPIC_API_KEY; costs a few cents) and show tokens and cost.")
    args, rest = parser.parse_known_args(argv)
    if args.command == "art":
        from isekai_dm.cli_art import art_command
        return art_command(rest)
    if rest:
        parser.error(f"unrecognized arguments: {' '.join(rest)}")
    if args.command == "demo":
        _demo(args.seed)
    elif args.command == "fight":
        _fight(args.seed)
    elif args.command == "spells":
        _spells(args.seed)
    elif args.command == "board" and args.scene == "spells":
        from isekai_dm.cli_spells_board import SPELLS_SEED, spells_demo
        spells_demo(SPELLS_SEED if args.seed is None else args.seed)
    elif args.command == "board" and args.scene == "night":
        from isekai_dm.cli_night import NIGHT_SEED, night_demo
        night_demo(NIGHT_SEED if args.seed is None else args.seed)
    elif args.command == "board":
        from isekai_dm.cli_board import BOARD_SEED, board_demo
        board_demo(BOARD_SEED if args.seed is None else args.seed)
    elif args.command == "gifts" and args.action == "build":
        from pathlib import Path

        from isekai_dm.gifts.generate import DATA_PATH, summary_lines, write_library
        out = Path(args.out) if args.out else DATA_PATH
        print("\n".join(summary_lines(write_library(out).summary)))
        print(f"Wrote {out.name}.")
    elif args.command == "gifts" and args.action == "list":
        from isekai_dm.cli_gifts import gifts_list
        gifts_list()
    elif args.command == "gifts":
        from isekai_dm.cli_gifts import GIFTS_SEED, gifts_demo
        gifts_demo(GIFTS_SEED if args.seed is None else args.seed)
    elif args.command == "backup":
        from isekai_dm.cli_bot import backup_command
        return backup_command(args.to)
    elif args.command == "restore":
        from isekai_dm.cli_bot import restore_command
        return restore_command(args.source, args.replace)
    elif args.command == "health":
        from isekai_dm.cli_bot import health
        return health()
    elif args.command == "bot" and args.live_check:
        from isekai_dm.cli_bot import live_check
        return live_check()
    elif args.command == "bot" and args.dry_run and args.scene == "abilities":
        from isekai_dm.cli_abilities import abilities_dry_run
        abilities_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "levels":
        from isekai_dm.cli_levels import levels_dry_run
        levels_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "classes":
        from isekai_dm.cli_classes import classes_dry_run
        classes_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "hound":
        from isekai_dm.cli_hound import hound_dry_run
        hound_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "casters":
        from isekai_dm.cli_casters import casters_dry_run
        casters_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "treasure":
        from isekai_dm.cli_treasure import treasure_dry_run
        treasure_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "duels":
        from isekai_dm.cli_duels import duels_dry_run
        duels_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "senpai":
        from isekai_dm.cli_senpai import senpai_dry_run
        senpai_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "solo":
        from isekai_dm.cli_solo import solo_dry_run
        solo_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "welcome":
        from isekai_dm.cli_welcome import welcome_dry_run
        welcome_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "raids":
        from isekai_dm.cli_raids import raids_dry_run
        raids_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "quests":
        from isekai_dm.cli_quests import quests_dry_run
        quests_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "art":
        from isekai_dm.cli_portraits import portraits_dry_run
        portraits_dry_run(boards=args.boards)
    elif args.command == "bot" and args.dry_run and args.scene == "places":
        from isekai_dm.cli_places import places_dry_run
        places_dry_run(boards=args.boards)
    elif args.command == "bot" and args.dry_run and args.scene == "death":
        from isekai_dm.cli_bot import death_dry_run
        death_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "tournament":
        from isekai_dm.cli_bot import tournament_dry_run
        tournament_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "fight":
        from isekai_dm.cli_bot import fight_dry_run
        fight_dry_run(boards=args.boards)
    elif args.command == "bot" and args.dry_run and args.scene == "void":
        from isekai_dm.cli_bot import void_dry_run
        void_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "teach":
        from isekai_dm.cli_bot import teach_dry_run
        teach_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "story":
        from isekai_dm.cli_bot import story_dry_run
        story_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "dm":
        from isekai_dm.cli_bot import dm_dry_run
        dm_dry_run()
    elif args.command == "bot" and args.dry_run and args.scene == "admin":
        from isekai_dm.cli_bot import admin_dry_run
        admin_dry_run()
    elif args.command == "bot" and args.dry_run:
        from isekai_dm.cli_bot import dry_run
        dry_run()
    elif args.command == "bot":
        from isekai_dm.cli_bot import run_bot
        return run_bot()
    elif args.command == "classes":
        if args.party == 4:
            from isekai_dm.cli_wild import PARTY_4_SEED, classes_wild
            classes_wild(PARTY_4_SEED if args.seed is None else args.seed)
        elif args.party == 3:
            _classes_casters(PARTY_3_SEED if args.seed is None else args.seed)
        elif args.party == 2:
            _classes_mystic(PARTY_2_SEED if args.seed is None else args.seed)
        else:
            _classes(PARTY_1_SEED if args.seed is None else args.seed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
