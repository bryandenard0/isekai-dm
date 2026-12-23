"""Plan 14, Tasks 5 and 6: fights to the death, from the request to the winner's choice."""
import random

import pytest

from isekai_dm.ai.client import OfflineClient
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.duels import plain
from isekai_dm.bot.fights import fighting, load_fight, start_fight
from isekai_dm.bot.profiles import change_profile
from isekai_dm.bot.store import SqliteStore
from tests.test_bot_core import Clock, _party
from tests.test_bot_duels import SRD, people, press, public
from tests.test_bot_fights import SPEC

DAY = 86400


@pytest.fixture
def core(srd):
    clock = Clock()
    c = BotCore(SqliteStore(), srd, Settings(), clock=clock, rng=random.Random(1), client=OfflineClient())
    c.clock_ = clock
    return c


def graduate(core, *names):
    for n in names or ("Kaito", "Mira"):
        change_profile(core.store, "g", n, lambda p: p.update(graduated=True))


def ask(core, reason="He sold my brother's sword"):
    people(core, "u1", "u2")
    graduate(core)
    return core.command("g", "u1", "duel_lethal", player="u2", reason=reason)


def approve(core, thread="d1", rid="pvp-1"):
    [r] = core.button("g", "a1", f"isekai:approve:g:{rid}", is_admin=True)
    return r, core.duel_thread_created("g", r.duel, thread) if r.duel else []


def begin(core):
    """Asked, approved, and both Ready."""
    ask(core)
    approve(core)
    press(core, "u1", "ready")
    out = press(core, "u2", "ready")
    return out + core.tick(["g"])


def test_plain():
    assert plain("hi\n @everyone\t <@&12>") == "hi @\u200beveryone <@\u200b&12>"
    assert len(plain("x" * 500)) == 200 and plain("  ") == ""
    assert "@everyone" not in plain("a" * 191 + "@everyone")


def test_graduates_only(core):
    people(core, "u1", "u2")
    for who, why in (("Mira", "You haven't"), ("Kaito", "Mira hasn't")):
        change_profile(core.store, "g", "Kaito", lambda p, w=who: p.update(graduated=w == "Kaito"))
        change_profile(core.store, "g", "Mira", lambda p, w=who: p.update(graduated=w == "Mira"))
        [r] = core.command("g", "u1", "duel_lethal", player="u2", reason="x")
        assert r.ephemeral and why in r.text and core.store.duels("g") == [] == core.store.requests("g")
    ask(core)
    change_profile(core.store, "g", "Mira", lambda p: p.update(graduated=False))
    out = core.button("g", "a1", "isekai:approve:g:pvp-1", is_admin=True)
    assert "hasn't graduated" in out[0].text and not any(r.thread for r in out) and core.store.duels("g") == []


def test_graduation_is_checked_at_ready_too(core):
    ask(core)
    approve(core)
    press(core, "u1", "ready")
    change_profile(core.store, "g", "Mira", lambda p: p.update(graduated=False))
    out = press(core, "u2", "ready")
    assert "hasn't graduated" in "".join(r.text for r in out) and core.store.fights("g") == []


def test_who_can_be_asked(core):
    people(core, "u1", "u2")
    graduate(core)
    for who, why in (("u1", "yourself"), ("nobody", "has no character")):
        assert why in core.command("g", "u1", "duel_lethal", player=who, reason="x")[0].text
    assert "reason" in core.command("g", "u1", "duel_lethal", player="u2", reason=" \n ")[0].text
    ask(core)
    assert "already have a duel" in core.command("g", "u1", "duel_lethal", player="u2", reason="x")[0].text


def test_the_target_is_told(core):
    out = ask(core, "For @everyone to see")
    [dm] = [r for r in out if r.dm]
    assert dm.dm == "u2"
    for part in ("Kaito (level 1 Rogue)", "For @\u200beveryone to see", "die for good", "/duel answer", "/duel withdraw",
                 "Nothing happens unless you press Ready"):
        assert part in dm.text, part
    assert out[0].ephemeral


def test_the_admin_sees_both_sides(core):
    [post] = [r for r in ask(core) if r.admin]
    assert "Kaito (level 1 Rogue)" in post.text and "Mira (level 1 Fighter)" in post.text
    assert "He sold my brother's sword" in post.text and "Mira hasn't answered." in post.text
    assert [b.label for b in post.buttons] == ["Approve", "Deny"]
    core.request_posted("g", "pvp-1", "m7")
    out = core.command("g", "u2", "duel_answer", text="I did, @here")
    [edit] = [r for r in out if r.admin]
    assert edit.message_id == "m7" and "Mira says: I did, @\u200bhere" in edit.text and edit.buttons and out[0].ephemeral
    assert "Mira says" in core.command("g", "a1", "admin_claims", is_admin=True)[0].text
    assert core.command("g", "u1", "duel_answer", text="ha")[0].text.startswith("Nobody has asked you")
    [r] = core.button("g", "u1", "isekai:approve:g:pvp-1")
    assert r.ephemeral and "role" in r.text
    r, _ = approve(core)
    assert r.edit and "Approved by <@a1>" in r.text and r.thread == "☠️ Kaito and Mira"
    again = core.button("g", "a2", "isekai:deny:g:pvp-1", is_admin=True)
    assert again[0].edit and "already settled" in again[1].text and core.store.load_duel("g", "⚔1")["status"] == "approved"
    assert core.command("g", "u2", "duel_answer", text="late")[0].text.startswith("Nobody has asked you")


def test_approving_twice_at_once(core):
    from concurrent.futures import ThreadPoolExecutor
    ask(core)
    with ThreadPoolExecutor(20) as pool:
        got = list(pool.map(lambda i: core.button("g", f"a{i}", "isekai:approve:g:pvp-1", is_admin=True), range(20)))
    assert sum(1 for replies in got for r in replies if r.thread) == 1


def test_ready(core):
    ask(core)
    _r, posts = approve(core)
    assert "<@u1>" in posts[0].text and "<@u2>" in posts[0].text and posts[0].channel == "d1"
    assert [b.custom_id for b in posts[-1].buttons] == ["isekai:duel:g:⚔1:ready"]
    assert core.store.fights("g") == []
    [r] = press(core, "u1", "ready")
    assert r.edit and "Kaito is ready" in r.text and r.buttons and core.store.fights("g") == []
    assert press(core, "u3", "ready")[0].ephemeral
    core.clock_.now += 601
    [r] = press(core, "u2", "ready")
    assert "Mira is ready" in r.text and "Kaito is ready" not in r.text and core.store.fights("g") == []
    core.clock_.now += 599
    out = press(core, "u1", "ready")
    assert out[0].edit and not out[0].buttons and out[1].channel == "d1"
    fight = load_fight(core.store, "g", "⚔1")
    assert not fight.practice and fighting(core.store, "g", "u1") and "He sold my brother's sword" in fight.reason
    assert press(core, "u1", "ready")[0].text and len(core.store.fights("g")) == 1


def test_ready_twice_at_once(core):
    from concurrent.futures import ThreadPoolExecutor
    ask(core)
    approve(core)
    with ThreadPoolExecutor(20) as pool:
        got = list(pool.map(lambda i: press(core, f"u{i % 2 + 1}", "ready"), range(20)))
    assert sum(1 for replies in got for r in replies if r.channel) == 1


def test_approval_lapses(core):
    ask(core)
    approve(core)
    core.clock_.now += 7 * DAY + 1
    out = core.tick(["g"])
    assert {r.dm for r in out if r.dm} == {"u1", "u2"} and core.store.duels("g") == []
    assert "over" in press(core, "u1", "ready")[0].text


def test_a_request_nobody_settles_lapses(core):
    ask(core)
    core.clock_.now += 7 * DAY + 1
    core.tick(["g"])
    assert core.store.duels("g") == [] and core.command("g", "a1", "admin_claims", is_admin=True)[0].text == "No open claims."


def test_denied(core):
    ask(core)
    out = core.button("g", "a1", "isekai:deny:g:pvp-1", is_admin=True)
    assert out[0].edit and "Denied" in out[0].text and {r.dm for r in out if r.dm} == {"u1", "u2"}
    assert core.store.duels("g") == []
    assert any(r.admin for r in ask(core)) and core.store.load_request("g", "pvp-2")


@pytest.mark.parametrize("who", ["u1", "u2"])
@pytest.mark.parametrize("approved", [False, True])
@pytest.mark.parametrize("command", ["duel_withdraw", "duel_yield"])
def test_withdrawn(core, who, approved, command):
    ask(core)
    core.request_posted("g", "pvp-1", "m7")
    if approved:
        approve(core)
    out = core.command("g", who, command)
    assert out[0].ephemeral and {r.dm for r in out if r.dm} == {"u1", "u2"} - {who}
    [edit] = [r for r in out if r.admin]
    assert edit.message_id == "m7" and "Withdrawn" in edit.text and not edit.buttons
    assert core.store.duels("g") == [] and any(r.admin for r in ask(core))


def test_not_during_a_session(core):
    _party(core)
    core.command("g", "u2", "here")
    core.command("g", "u1", "session_start")
    core.tick(["g"])
    ask(core)
    approve(core)
    [r] = press(core, "u2", "ready")
    assert r.ephemeral and "Lanterns has a session" in r.text and core.store.load_duel("g", "⚔1")["ready"] == {}
    core.command("g", "u1", "session_end")
    core.tick(["g"])
    press(core, "u1", "ready")
    press(core, "u2", "ready")
    core.command("g", "u2", "here")
    [r] = core.command("g", "u1", "session_start")
    assert r.ephemeral and "Kaito, Mira are in a fight to the death" in r.text
    assert core.store.load_session("g", "Lanterns") is None


def test_not_with_the_partys_fight_waiting(core):
    _party(core)
    core.command("g", "u2", "here")
    core.command("g", "u1", "here")
    start_fight(SRD, core.store, "g", "Lanterns", SPEC, random.Random(5), core.clock())
    people(core, "u3")
    graduate(core, "Kaito", "Rin")
    core.command("g", "u1", "party_leave")
    core.command("g", "u3", "duel_lethal", player="u1", reason="x")
    approve(core)
    assert not press(core, "u3", "ready")[0].ephemeral          # Kaito left the party, and its fight with it


def test_nothing_else_changes_them(core):
    _party(core)
    begin(core)
    for who in ("u1", "u2"):
        for command, args in (("item_give", {"item": "Kunai", "to": "Mira"}), ("item_pay", {"amount": "1", "to": "Mira"}),
                              ("item_wear", {"item": "Kunai"}), ("item_remove", {"item": "Katana"}),
                              ("sell", {"item": "Kunai"}), ("character_pick", None), ("retire_now", None)):
            before = core.store.character_of("g", who)
            if command == "character_pick":
                core.command("g", who, "pick", choice="hp", value="roll")
            elif command == "retire_now":
                name = before.name
                [r] = core.button("g", who, f"isekai:retire:g:{who}:yes:{name}")
                assert r.ephemeral and "fight to the death" in r.text
            else:
                assert core.command("g", who, command, **args)[0].ephemeral
            assert core.store.character_of("g", who) == before
    from isekai_dm.bot.inventory import FIGHTING
    assert core.command("g", "u1", "item_give", item="Kunai", to="Mira")[0].text == FIGHTING


def test_no_joining_a_party(core):
    people(core, "u3")
    core.command("g", "u3", "party_create", name="Lanterns")
    core.command("g", "u3", "party_invite", invitee="u2")
    begin(core)
    [r] = core.command("g", "u2", "party_join", name="Lanterns")
    assert r.ephemeral and "fight to the death" in r.text


def test_things_changed_since(core):
    ask(core)
    approve(core)
    core.button("g", "u2", "isekai:retire:g:u2:yes:Mira")
    out = core.tick(["g"])
    assert any("Mira is gone" in r.text and r.channel == "d1" for r in out) and core.store.duels("g") == []
    assert "over" in press(core, "u1", "ready")[0].text
    core.command("g", "u2", "pregen", name="Mira")               # the same name, someone new: not a graduate
    assert "Mira hasn't" in core.command("g", "u1", "duel_lethal", player="u2", reason="x")[0].text


def test_the_thread_cannot_be_made(core):
    ask(core)
    core.button("g", "a1", "isekai:approve:g:pvp-1", is_admin=True)
    out = core.duel_abandoned("g", "⚔1")
    assert "called off" in out[0].text and {r.dm for r in out if r.dm} == {"u1", "u2"} and core.store.duels("g") == []
    assert public(out)
