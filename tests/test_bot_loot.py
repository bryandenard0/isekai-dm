"""Plan 13, Task 6: treasure when a fight in Discord ends."""
import random
from dataclasses import replace

from isekai_dm.ai.client import Usage, text_result
from isekai_dm.ai.primer import dm_rules
from isekai_dm.bot.fights import load_fight, save_fight
from isekai_dm.bot.loot import defeated, spoils
from isekai_dm.bot.pregens import build_pregen
from isekai_dm.combat.hp import apply_damage
from isekai_dm.rules import gear
from isekai_dm.rules.items import GP, Item, rarity
from isekai_dm.srd import load_srd
from tests.test_bot_death import _kill_in_fight, adventure, core, core_fight  # noqa: F401 - core is a fixture
from tests.test_bot_fights import SPEC, party
from tests.test_bot_fights import fight as bot_fight

SRD = load_srd()
SAY = [text_result("So it goes.", Usage(10, 5))] * 3


def packs(store):
    return {p: [i.key for i in gear.items_of(SRD, ch)] for p in ("u1", "u2")
            if (ch := store.character_of("g", p)) is not None}


def beat(f, winner="party"):
    side = "enemy" if winner == "party" else "party"
    for c in f.enc.combatants.values():
        if c.side == side:
            c.dead, c.hp = side == "enemy", 0


def finish(core, *dead):  # noqa: F811
    _kill_in_fight(core, *dead)
    if core.store.load_fight("g", "Lanterns") and "Mira" not in dead:
        core.command("g", "u2", "do", action="dodge")
    if "Kaito" not in dead:
        core.command("g", "u1", "do", action="dodge")
    return core.tick(["g"])


def test_a_win_gives_treasure(core):  # noqa: F811
    core_fight(core, *SAY)
    out = finish(core)
    [text] = [r.text for r in out if "💰" in r.text]
    assert "Treasure" in text and "house rule" in text and "gp" in text
    assert core.store.character_of("g", "u1").copper > 0 and core.store.character_of("g", "u2").copper > 0
    note = core.store.read_log("g", "Lanterns")[-1].text
    assert "gp" in note and "already" in note


def test_treasure_is_given_once(core):  # noqa: F811
    core_fight(core, *SAY)
    finish(core)
    had = [core.store.character_of("g", p) for p in ("u1", "u2")]
    from isekai_dm.bot.core import BotCore, Turn
    again = BotCore(core.store, SRD, core.settings, clock=core.clock, rng=random.Random(9))
    for c in (core, again):
        assert c._round_turn(Turn("g", "Lanterns", "t1", fight_round=True)) == []
        c.tick(["g"])
    assert [core.store.character_of("g", p) for p in ("u1", "u2")] == had


def test_who_gets_treasure():
    party_of = {"Kaito": build_pregen(SRD, "kaito"), "Mira": build_pregen(SRD, "mira")}
    for kind, allowed in (("tutorial", {"Common"}), ("adventure", {"Common", "Uncommon"})):
        _store, f = bot_fight()
        f.kind = kind
        beat(f)
        seen = set()
        for n in range(300):
            f.enc.rng = random.Random(n)
            new, lines, note = spoils(SRD, f, "party", party_of)
            assert lines and note
            seen |= {rarity(i) for name, ch in new.items() for i in gear.items_of(SRD, ch)[len(gear.items_of(
                SRD, party_of[name])):]}
        assert seen == allowed
    f.kind = "tournament"
    assert spoils(SRD, f, "party", party_of) == (party_of, [], "")
    f.kind = "adventure"
    assert spoils(SRD, f, "enemy", party_of) == (party_of, [], "")


def test_an_enemy_that_ran_off_isnt_counted():
    _store, f = bot_fight()
    beat(f)
    assert len(defeated(SRD, f)) == 2
    f.enc.combatants["goblin-warrior-1"].left = True
    assert len(defeated(SRD, f)) == 1
    f.enc.combatants["goblin-warrior-2"].dead, f.enc.combatants["goblin-warrior-2"].hp = False, 3
    assert defeated(SRD, f) == []


def _rich(core):  # noqa: F811
    core_fight(core, *SAY)
    f = load_fight(core.store, "g", "Lanterns")
    k = f.enc.combatants["Kaito"]
    k.character = gear.add(SRD, replace(k.character, copper=8 * GP), Item("", "ring-of-protection"))
    save_fight(core.store, "g", f)


def test_the_fallen_leave_their_things(core):  # noqa: F811
    _rich(core)
    out = finish(core, "Kaito")
    text = "\n".join(r.text for r in out)
    assert "Kaito" in text and "Ring of Protection" in text and "8 gp" in text
    mira = core.store.character_of("g", "u2")
    assert {"ring-of-protection", "leather-armor"} <= set(packs(core.store)["u2"]) and mira.copper >= 9 * GP
    _, kaito = core.store.fallen_named("g", "Kaito")
    assert kaito.copper == 0 and gear.items_of(SRD, kaito) == []


def test_after_a_loss_the_things_are_lost(core):  # noqa: F811
    core.senpai = ()                                   # no one is left standing
    _rich(core)
    f = load_fight(core.store, "g", "Lanterns")
    k, m = f.enc.combatants["Kaito"], f.enc.combatants["Mira"]
    apply_damage(k, k.hp + k.max_hp, "slashing")
    k.died_round = 1
    apply_damage(m, m.hp, "slashing")
    save_fight(core.store, "g", f)
    out = core.tick(["g"])
    assert not any("💰" in r.text for r in out) and "ring-of-protection" not in packs(core.store)["u2"]
    _, kaito = core.store.fallen_named("g", "Kaito")
    assert kaito.copper == 8 * GP
    core.store.save_character("g", "u1", build_pregen(SRD, "goro"))
    [r] = core.command("g", "u1", "inventory")
    assert "Ring of Protection" not in r.text and "Gold: 0 gp" in r.text


def test_the_dm_is_told(core):  # noqa: F811
    _rich(core)
    finish(core, "Kaito")
    note = core.store.read_log("g", "Lanterns")[-1].text
    assert "Ring of Protection" in note and "Mira" in note and "lost gold" not in note
    rules = dm_rules()
    assert "Fights are not run in this channel yet" not in rules
    assert "## Treasure" in rules and "Only the engine gives or takes" in rules


def test_a_knockout_never_costs_coins(core):  # noqa: F811
    core_fight(core, *SAY)
    f = load_fight(core.store, "g", "Lanterns")
    m = f.enc.combatants["Mira"]
    apply_damage(m, m.hp, "slashing")
    save_fight(core.store, "g", f)
    finish(core)
    note = core.store.read_log("g", "Lanterns")[-1].text
    assert "Knocked out" in note and "lost gold" not in note and "never their coins" in note


def test_someone_who_retired_mid_fight_stays_retired(core):  # noqa: F811
    core_fight(core, *SAY)
    from isekai_dm.bot.void import retire
    retire(core.store, "g", "u2", "Mira", 5.0)
    _kill_in_fight(core)
    core.command("g", "u1", "do", action="dodge")
    core.clock_.now += 1000                                # the round no longer waits for Mira
    core.tick(["g"])
    assert core.store.character_of("g", "u2") is None and core.store.character_of("g", "u1").copper > 0


def test_the_fallen_with_nothing_to_leave():
    _store, f = adventure(party(), spec=SPEC)
    beat(f)
    k = f.enc.combatants["Kaito"]
    k.dead, k.hp = True, 0
    chars = {n: build_pregen(SRD, n.lower()) for n in ("Kaito", "Mira")}
    chars["Kaito"] = replace(chars["Kaito"], pack=(), weapons=(), armor=None)
    _new, lines, _note = spoils(SRD, f, "party", chars)
    assert not any("Kaito" in line for line in lines)
