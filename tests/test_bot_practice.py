"""A practice fight: one player starts it alone, against a monster, and nothing real is at stake."""
import random
from dataclasses import replace

import pytest
from test_bot_fights import SPEC

from isekai_dm.ai.client import OfflineClient, ScriptedClient
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.fights import load_fight, save_fight, start_fight
from isekai_dm.bot.practice import FOES
from isekai_dm.bot.profiles import load_profile
from isekai_dm.bot.store import SqliteStore
from isekai_dm.srd import load_srd
from tests.test_bot_core import Clock, _party, _steps

SRD = load_srd()


@pytest.fixture
def core(srd):
    clock = Clock()
    c = BotCore(SqliteStore(), srd, Settings(), clock=clock, rng=random.Random(1), client=OfflineClient())
    c.clock_ = clock
    c.command("g", "u1", "pregen", name="Kaito")
    return c


def begin(core):
    [r] = core.command("g", "u1", "practice")
    return core.duel_thread_created("g", r.duel, "p1")


def fight(core):
    [doc] = core.store.fights("g")
    return load_fight(core.store, "g", doc["party"])


def foe(f):
    return next(c for c in f.enc.combatants.values() if c.side == "enemy")


def change(core, act):
    f = fight(core)
    act(f)
    save_fight(core.store, "g", f)


def said(replies):
    return "\n".join(r.text or "" for r in replies if r.channel == "p1")


def test_one_command_starts_it(core):
    [r] = core.command("g", "u1", "practice")
    assert r.thread == "🎯 Kaito's practice" and r.duel and "Nothing is at stake" in r.text
    out = core.duel_thread_created("g", r.duel, "p1")
    f = fight(core)
    assert said(out).startswith("<@u1>") and foe(f).name in said(out)
    assert f.practice and f.enc.nonlethal and list(f.fighters) == ["u1"]
    assert foe(f).monster_index in {SRD.monster(n)["index"] for n in FOES[1]}
    [prompt] = [x for x in core.tick(["g"]) if x.buttons]
    assert prompt.channel == "p1" and "Post what you do" in prompt.text and prompt.buttons[0].label == "What can I do?"


def test_what_you_type_is_your_turn(core):
    begin(core)
    core.tick(["g"])
    core.dm.client = ScriptedClient([_steps({"kind": "move", "square": "C4"})])
    assert core.message("g", "u2", "p1", "Go Kaito!") == core.message("g", "u1", "p1", "(good luck to me") == []
    core.message("g", "u1", "p1", "I step forward")
    assert "move to C4" in said(core.tick(["g"])) and len(core.dm.client.requests) == 1


def test_the_buttons_work_and_can_start_over(core):
    begin(core)
    core.tick(["g"])
    core.command("g", "u1", "move", square="C4")
    f = fight(core)
    assert "Start over" in [b.label for b in core._act_menu("g", f, "u1")]
    card = core.button("g", "u1", f"isekai:fight:g:{f.party}:can")
    assert "Post it in the thread" in card[-1].text or "post it in the thread" in card[-1].text


def test_winning_changes_nothing_real(core):
    core.store.update_character("g", "u1", lambda ch: replace(ch, current_hp=3, exhaustion=2))
    before = core.store.character_of("g", "u1")
    begin(core)
    assert fight(core).enc.combatants["Kaito"].hp == before.max_hp
    core.tick(["g"])
    change(core, lambda f: (setattr(foe(f), "hp", 0), setattr(foe(f), "knocked_out", True)))
    core.command("g", "u1", "do", action="dodge")
    out = core.tick(["g"])
    assert "🏁 Kaito wins the practice fight" in said(out) and "/practice" in said(out) and out[-1].archive
    assert "duel" not in said(out).lower()
    assert core.store.character_of("g", "u1") == before
    assert load_profile(core.store, "g", "Kaito")["duels"] == {"won": 0, "lost": 0}
    assert core.store.fights("g") == core.store.duels("g") == []
    assert core.command("g", "u1", "practice")[0].thread                         # and again


def test_losing_is_only_a_loss(core):
    begin(core)
    core.tick(["g"])
    change(core, lambda f: (setattr(f.enc.combatants["Kaito"], "hp", 0),
                            setattr(f.enc.combatants["Kaito"], "knocked_out", True)))
    out = core.tick(["g"])
    assert "wins the practice fight" in said(out) and "Kaito wins" not in said(out)
    assert load_profile(core.store, "g", "Kaito")["duels"] == {"won": 0, "lost": 0}
    assert not core.store.character_of("g", "u1").dead and core.store.duels("g") == []


def test_stopping(core):
    assert core.command("g", "u1", "practice_stop")[0].text == "You're not in a practice fight."
    begin(core)
    [r] = core.command("g", "u1", "practice_stop")
    assert r.ephemeral
    out = core.tick(["g"])
    assert "practice" in said(out) and "wins" not in said(out) and "draw" not in said(out) and out[-1].archive
    assert core.store.duels("g") == core.store.fights("g") == []
    core.command("g", "u2", "pregen", name="Mira")
    core.command("g", "u1", "duel_challenge", player="u2")
    assert core.command("g", "u1", "practice_stop")[0].text == "You're not in a practice fight."


def test_walking_away_ends_it(core):
    begin(core)
    core.tick(["g"])
    out = []
    for _ in range(3):
        core.clock_.now += 121
        out += core.tick(["g"])
    assert core.store.duels("g") == core.store.fights("g") == [] and "practice fight ends" in said(out)


def test_who_can_start_one(core):
    assert "/reincarnate" in core.command("g", "u9", "practice")[0].text
    begin(core)
    [r] = core.command("g", "u1", "practice")
    assert "/practice" in r.text and r.ephemeral and not r.thread
    core.command("g", "u2", "pregen", name="Mira")
    assert "Kaito" in core.command("g", "u2", "duel_challenge", player="u1")[0].text


def test_a_thread_that_cannot_be_made(core):
    [r] = core.command("g", "u1", "practice")
    [told] = core.duel_abandoned("g", r.duel)
    assert "practice fight is called off" in told.text and core.store.duels("g") == []


def test_the_partys_fight_comes_first(core):
    _party(core)
    begin(core)
    for p in ("u1", "u2"):
        core.command("g", p, "here")
    start_fight(SRD, core.store, "g", "Lanterns", SPEC, random.Random(5), core.clock())
    out = core.tick(["g"])
    assert "practice fight is called off" in said(out) and core.store.duels("g") == []
