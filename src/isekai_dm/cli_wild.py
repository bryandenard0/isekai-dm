"""`isekai-dm classes --party 4`: Hana (Druid), Ren (Sorcerer) and Akira (Warlock) against a bandit crew."""
from __future__ import annotations

import random

from isekai_dm.combat import ActionError
from isekai_dm.combat.combatant import from_character, from_monster
from isekai_dm.combat.encounter import Encounter
from isekai_dm.present.combat_explain import explain_attack_line, explain_damage, explain_initiative
from isekai_dm.present.spell_explain import explain_spell
from isekai_dm.rules.character import build_character
from isekai_dm.rules.features import choose_class_options, uses_left
from isekai_dm.rules.levelup import level_up, level_up_summary
from isekai_dm.rules.spellcasting import choose_spells, slots_left
from isekai_dm.srd import load_srd

PARTY_4_SEED = 20
SCORES = {"str": 8, "dex": 14, "con": 13, "int": 10, "wis": 12, "cha": 15}
HANA_4 = ["Cure Wounds", "Healing Word", "Entangle", "Faerie Fire"]
REN_2 = ["Magic Missile", "Shield"]
AKIRA_2 = ["Hex", "Charm Person"]
FOE_ATTACK = {"bandit": "Scimitar", "tough": "Mace", "goblin-warrior": "Scimitar"}


def _wild_party(srd):
    hana = build_character(
        srd, name="Hana", class_name="Druid", species_name="Elf", background_name="Sage",
        scores={**SCORES, "wis": 15, "cha": 12}, background_increase={"wis": 2, "con": 1},
        class_skills=["Medicine", "Perception"], armor="leather-armor", shield=True,
    )
    ren = build_character(
        srd, name="Ren", class_name="Sorcerer", species_name="Dragonborn", background_name="Acolyte",
        scores=SCORES, background_increase={"cha": 2, "wis": 1}, class_skills=["Arcana", "Persuasion"],
    )
    akira = build_character(
        srd, name="Akira", class_name="Warlock", species_name="Tiefling", background_name="Acolyte",
        scores=SCORES, background_increase={"cha": 2, "wis": 1}, class_skills=["Deception", "Intimidation"],
        armor="leather-armor", weapons=("Katana",),
    )
    hana = choose_spells(srd, choose_class_options(srd, hana, order="Magician"),
                         cantrips=["Produce Flame", "Shillelagh", "Guidance"], prepared=HANA_4)
    ren = choose_spells(srd, ren, cantrips=["Fire Bolt", "Sorcerous Burst", "Light", "Mage Hand"], prepared=REN_2)
    akira = choose_spells(srd, choose_class_options(srd, akira, invocations=["Pact of the Blade"],
                                                    pact_weapon="Katana"),
                          cantrips=["Eldritch Blast", "Chill Touch"], prepared=AKIRA_2)
    steps = {
        "Hana": [{"wild_forms": ["Wolf", "Rat", "Riding Horse", "Spider"], "prepared": [*HANA_4, "Thunderwave"]},
                 {"subclass": "Circle of the Land", "land": "arid",
                  "prepared": [*HANA_4, "Thunderwave", "Moonbeam"]}],
        "Ren": [{"metamagic": ["Quickened Spell", "Transmuted Spell"], "prepared": [*REN_2, "Sleep", "Thunderwave"]},
                {"subclass": "Draconic Sorcery",
                 "prepared": [*REN_2, "Sleep", "Thunderwave", "Scorching Ray", "Ray of Sickness"]}],
        "Akira": [{"invocations": ["Agonizing Blast: Eldritch Blast", "Fiendish Vigor"],
                   "prepared": [*AKIRA_2, "Hellish Rebuke"]},
                  {"subclass": "Fiend Patron", "prepared": [*AKIRA_2, "Hellish Rebuke", "Misty Step"]}],
    }
    party = []
    for ch in (hana, ren, akira):
        for choices in steps[ch.name]:
            before, ch = ch, level_up(srd, ch, **choices)
            for line in level_up_summary(srd, before, ch):
                print(f"⬆️ {ch.name}: {line}")
        party.append(ch)
    return party


def classes_wild(seed: int) -> None:
    srd = load_srd()
    rng = random.Random(seed)
    print("📜 Hana, Ren and Akira train on the road and reach level 3.")
    party = [from_character(srd, ch, protected=True) for ch in _wild_party(srd)]
    foes = [from_monster(srd, "bandit", combatant_id="bandit-1"), from_monster(srd, "bandit", combatant_id="bandit-2"),
            from_monster(srd, "tough", combatant_id="tough"),
            from_monster(srd, "goblin-warrior", combatant_id="goblin")]
    names = {c.id: c.name for c in party} | {"bandit-1": "Bandit 1", "bandit-2": "Bandit 2", "tough": "Tough",
                                             "goblin": "Goblin"}
    enc = Encounter(party + foes, rng)
    print("\n⚔️ A bandit crew ambushes the road! Roll for Initiative.")
    print(explain_initiative(enc, names))
    turns_taken: dict[str, int] = {}

    def up(side):
        return [c for c in enc.combatants.values() if c.side == side and c.conscious]

    def cast(spell, targets, **kwargs):
        print(explain_spell(enc.cast(srd, spell, targets=targets, **kwargs), names))

    def strike(actor, target, weapon):
        a = enc.attack(srd, target.id, weapon, within_5ft=True, ranged=False)
        print(f"{names[actor.id]} attacks {names[target.id]} with {a.name}.")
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
        foes_up, allies = up("enemy"), up("party")
        weakest = min(foes_up, key=lambda c: c.hp)
        turn = turns_taken[actor.id] = turns_taken.get(actor.id, 0) + 1
        if actor.id == "Hana":
            bloodied = [c for c in party if not c.dead and c.hp <= c.max_hp // 2]
            shape = uses_left(srd, actor.character).get("wild-shape", 0)
            if turn == 1:
                print(enc.wild_shape(srd, "Wolf"))
            if turn > 1 and len(foes_up) >= 2 and bloodied and shape:
                hurt = min(bloodied, key=lambda c: c.hp)
                for line in enc.lands_aid(srd, [c.id for c in foes_up[:2]], hurt.id):
                    print(line)
            elif "Hana" in enc.wild_forms:
                strike(actor, weakest, "Bite")
            else:
                cast("Fire Bolt", [weakest.id])
        elif actor.id == "Ren":
            if turn == 1:
                print(enc.innate_sorcery(srd))
            elif turn == 2:
                cast("Fire Bolt", [weakest.id], metamagic={"quickened": True})
            if turn != 2 and slots_left(srd, actor.character).get(2, 0) and len(foes_up) >= 2:
                cast("Scorching Ray", [c.id for c in sorted(foes_up, key=lambda c: c.hp)[:3]], slot_level=2)
            else:
                cast("Fire Bolt", [min(up("enemy") or foes_up, key=lambda c: c.hp).id])
        elif actor.id == "Akira":
            if turn == 1:
                print(enc.invoke(srd, "Fiendish Vigor"))
            elif weakest.hp <= 6:
                strike(actor, weakest, "Katana")
            else:
                cast("Eldritch Blast", [weakest.id])
        else:
            target = min(allies, key=lambda c: (c.ac, c.id))
            try:
                strike(actor, target, FOE_ATTACK[actor.monster_index])
            except ActionError as e:
                print(f"{names[actor.id]} can't act: {e}")
        enc.end_turn()
        for note in enc.end_turn_notes:
            print(note)
        if not up("enemy"):
            break
    winner = enc.is_over()
    print("\n🏆 The party wins!" if winner == "party" else
          "\n💤 The party is knocked out." if winner == "enemy" else "\n⏳ The fight goes on...")
