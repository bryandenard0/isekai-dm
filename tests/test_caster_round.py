"""One whole round against casters, as the thread reads it (Plan 12, Task 8)."""
import random
from dataclasses import replace

from test_bot_abilities import SRD, attack

from isekai_dm.bot.fights import check_steps, resolve_round, start_fight
from isekai_dm.bot.parties import create_party, invite, join
from isekai_dm.bot.sessions import here
from isekai_dm.bot.store import SqliteStore
from isekai_dm.combat.encounter import Concentration
from isekai_dm.rules.dice import FixedRng


def two_against(party, enemies, starts):
    store = SqliteStore()
    for n, ch in enumerate(party, 1):
        store.save_character("g", f"u{n}", ch)
    create_party(store, "g", "u1", "Lanterns")
    for n in range(2, len(party) + 1):
        invite(store, "g", "u1", f"u{n}")
        join(store, "g", f"u{n}", "Lanterns")
    for n in range(1, len(party) + 1):
        here(store, "g", f"u{n}", 0.0)
    spec = {"enemies": [{"monster": m, "count": 1, "squares": [sq]} for m, sq in enemies], "size": [10, 8], "terrain": {},
            "party_start": list(starts), "light": "bright", "surprise": "none", "reason": "The cult's cellar."}
    return store, start_fight(SRD, store, "g", "Lanterns", spec, random.Random(5), 1.0)


def caster_round(kaito, mira):
    party = [replace(kaito, level=5, species_index="human", gift_id=None), replace(mira, level=5, species_index="human", gift_id=None)]
    _, f = two_against(party, [("Priest", "G4"), ("Cultist Fanatic", "C5")], ("B4", "B5"))
    enc = f.enc
    enc.order = ["priest-1", "cultist-fanatic-1", "Mira", "Kaito"]
    enc._index, enc.current = 0, "priest-1"
    for c in enc.combatants.values():
        c.hp = c.max_hp = 60
    enc.combatants["Kaito"].save_bonuses["wis"], enc.combatants["Mira"].save_bonuses["wis"] = 0, 2
    enc.rng = FixedRng([4] * 200)
    f.plans["Mira"] = check_steps(f, "u2", [attack("Cultist Fanatic 1")])
    f.plans["Kaito"] = check_steps(f, "u1", [attack("Cultist Fanatic 1")])
    enc.combatants["cultist-fanatic-1"].ac = 1
    enc.combatants["priest-1"].hp = 30                 # Bloodied, so it reaches for its best spell
    enc.combatants["priest-1"].spell_uses = {"spirit-guardians": 1, "Divine Aid": 0}
    return resolve_round(f, SRD).lines


def test_a_casters_round_reads_well(kaito, mira, monkeypatch):
    monkeypatch.setattr("isekai_dm.bot.fights.LONE_CASTERS", frozenset())      # two at once, to read them both
    assert caster_round(kaito, mira) == [
        "🏃 Priest 1 moves to E4 (10 ft, 20 ft left).",
        "✨ Priest 1 casts Spirit Guardians.",
        "📜 Foes within 15 feet move at half Speed and take Radiant damage, or half with a Wisdom save.",
        "🔮 Priest 1 is concentrating on Spirit Guardians.",
        "✨ Cultist Fanatic 1 casts Hold Person.",
        "→ Kaito: Wisdom save 4 vs DC 12. Failure: Paralyzed.",
        "📜 On a failed save, the target is Paralyzed. It saves again at the end of each of its turns.",
        ("💡 A saving throw: some attacks and spells don't roll to hit. You roll a d20 plus your bonus with the ability it "
        "names, and resist if you reach the DC."),
        "🔮 Cultist Fanatic 1 is concentrating on Hold Person.",
        "⚔️ Mira attacks Cultist Fanatic 1 with Katana (Longsword rules).",
        ("→ 4 + 6 = 10 vs AC 1. Hit!\nSavage Attacker: rolled 4 and 4, kept 4.\n"
        "Cultist Fanatic 1 makes a Constitution save to keep concentrating on Hold Person: 5 vs DC 10.\n"
        "🔮 Cultist Fanatic 1's concentration breaks: Hold Person ends."),
        "Cultist Fanatic 1 takes 7 slashing damage. 53 HP left.",
        "⚔️ Mira attacks Cultist Fanatic 1 with Katana (Longsword rules).",
        "→ 4 + 6 = 10 vs AC 1. Hit!",
        "Cultist Fanatic 1 takes 7 slashing damage. 46 HP left.",
        "👻 Spirit Guardians: Mira fails 6 vs DC 13 and takes 12 radiant damage.",
        "⚔️ Kaito attacks Cultist Fanatic 1 with Katana (Longsword rules).",
        "→ 4 + 0 = 4 vs AC 1. Hit!",
        "Cultist Fanatic 1 takes 4 slashing damage. 42 HP left.",
        "👻 Spirit Guardians: Kaito fails 4 vs DC 13 and takes 12 radiant damage."]


def test_plain_words(cleric3, mira):
    """What the reader turns "wake Mira", "break out of the vines" and "hit it again with my spiritual weapon" into."""
    sora = replace(cleric3, prepared_spells=("spiritual-weapon",))
    _, f = two_against([sora, mira], [("Goblin Warrior", "D4")], ("B4", "B5"))
    enc, foe = f.enc, "goblin-warrior-1"
    enc.order = ["Sora", "Mira", foe]
    enc._index, enc.current = 0, "Sora"
    enc.rng = FixedRng([3] * 300)
    enc.combatants[foe].hp = enc.combatants[foe].max_hp = 90
    conc = enc.concentration[foe] = Concentration(foe, "sleep", "Sleep", [], "wis", 13)
    enc._fall_asleep(conc, enc.combatants["Mira"])
    f.plans["Sora"] = check_steps(f, "u1", [{"kind": "help", "target": "Mira"},
                                            {"kind": "cast", "spell": "spiritual weapon", "target": "Goblin Warrior 1"}])
    text = "\n".join(resolve_round(f, SRD).lines)
    assert "☀️ Sora shakes Mira awake." in text and "Sora casts Spiritual Weapon" in text
    f.plans = {"Sora": check_steps(f, "u1", [{"kind": "cast", "spell": "Spiritual Weapon", "target": "Goblin Warrior 1"}]),
               "Mira": check_steps(f, "u2", [{"kind": "escape"}])}
    enc.concentration[foe] = Concentration(foe, "entangle", "Entangle", [("Mira", "restrained"), ("Mira", "vines")], "str", 1)
    enc.combatants["Mira"].conditions.add("restrained")
    enc.combatants["Mira"].effects.add("vines")
    enc.concentration["Sora"] = Concentration("Sora", "spiritual-weapon", "Spiritual Weapon")
    text = "\n".join(resolve_round(f, SRD).lines)
    assert "calls on Spiritual Weapon again" in text and "Mira breaks out of the vines" in text
