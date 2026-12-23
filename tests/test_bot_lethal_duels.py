"""Plan 14, Tasks 5 and 6: fights to the death, from the request to the winner's choice."""
import random
from dataclasses import replace

import pytest

from isekai_dm.ai.client import OfflineClient, ScriptedClient, Usage, text_result
from isekai_dm.bot.admin import month_totals, record_spend
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.duels import plain
from isekai_dm.bot.fights import fighting, load_fight, save_fight, start_fight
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


# --- Task 6: the fight itself ---------------------------------------------------------------------------------

def dodge_all(core):
    fight = load_fight(core.store, "g", "⚔1")
    for p, name in fight.fighters.items():
        if fight.enc.combatants[name].conscious:
            core.command("g", p, "do", action="dodge")
    return core.tick(["g"])


def felled(core, *names, dead=False):
    """These duelists are at 0 HP as the round ends."""
    fight = load_fight(core.store, "g", "⚔1")
    for n in names:
        c = fight.enc.combatants[n]
        c.hp, c.dead = 0, dead
        c.conditions.add("unconscious")
    save_fight(core.store, "g", fight)
    return dodge_all(core)


def test_the_winner_chooses(core):
    begin(core)
    out = felled(core, "Mira")
    [ask_] = [r for r in out if r.buttons]
    assert [b.label for b in ask_.buttons] == ["Spare Mira", "Finish Mira"] and "Kaito" in ask_.text
    assert core.store.load_duel("g", "⚔1")["status"] == "choice" and fighting(core.store, "g", "u1")
    for _ in range(3):                                          # the rounds have stopped
        core.clock_.now += 60
        assert core.tick(["g"]) == []
    assert press(core, "u2", "spare")[0].ephemeral and press(core, "u9", "finish")[0].ephemeral
    out = press(core, "u1", "spare")
    text = "\n".join(public(out))
    assert out[0].edit and not out[0].buttons and "spares Mira" in text and "Kaito wins the duel" in text
    mira = core.store.character_of("g", "u2")
    assert mira.current_hp == 1 and not mira.dead and core.store.duels("g") == [] == core.store.fights("g")
    assert out[-1].archive and "over" in press(core, "u1", "finish")[0].text
    assert core.store.character_of("g", "u2") == mira


def test_finish(core):
    begin(core)
    felled(core, "Mira")
    out = press(core, "u1", "finish")
    assert "Kaito finishes Mira" in "\n".join(public(out))
    assert core.store.character_of("g", "u2") is None and core.store.character_of("g", "u1") is not None


@pytest.mark.parametrize("seed", range(6))
def test_no_answer(core, seed):
    begin(core)
    felled(core, "Mira")
    again = BotCore(core.store, SRD, Settings(), clock=core.clock_, rng=random.Random(seed), client=OfflineClient())
    fight = load_fight(core.store, "g", "⚔1")
    fight.enc.rng = random.Random(seed)
    save_fight(core.store, "g", fight)
    assert again.tick(["g"]) == []
    core.clock_.now += 301
    text = "\n".join(public(again.tick(["g"])))
    assert "Mira's death saving throw" in text and "Kaito wins the duel" in text
    assert "Medicine" not in text and "Spare the Dying" not in text
    assert (core.store.character_of("g", "u2") is None) == ("✝ Mira has died" in text)
    assert core.store.duels("g") == []


def test_killed_outright(core):
    begin(core)
    out = felled(core, "Mira", dead=True)
    assert not any(r.buttons for r in out) and "Kaito wins the duel" in "\n".join(public(out))
    assert core.store.character_of("g", "u2") is None


def test_a_death(core):
    _party(core)
    core.store.update_character("g", "u2", lambda ch: ch)
    gift_id = core.store.character_of("g", "u2").gift_id
    assert core.store.load_pool("g").gift_of("Mira") == gift_id
    begin(core)
    felled(core, "Mira")
    out = press(core, "u1", "finish")
    assert core.store.load_pool("g").gift_of("Mira") is None
    entry = core.store.load_entry("g", "The Fall of Mira")
    assert "Kaito" in str(entry) and "He sold my brother's sword" in str(entry)
    [note] = [r for r in out if r.dm]
    assert note.dm == "u2" and "/journal Mira" in note.text
    assert any("Mira" in e.text for e in core.store.read_log("g", "Lanterns") if e.kind == "note")
    assert "Kaito" in core.command("g", "u2", "journal", name="Mira (fallen)")[0].text


def test_the_killer_gains_nothing(core):
    people(core, "u1", "u2")
    core.store.update_character("g", "u2", lambda ch: replace(ch, copper=5000))
    begin(core)
    fight = load_fight(core.store, "g", "⚔1")
    fight.enc.combatants["Kaito"].hp = 4
    save_fight(core.store, "g", fight)
    before = core.store.character_of("g", "u1")
    felled(core, "Mira")
    out = press(core, "u1", "finish")
    after = core.store.character_of("g", "u1")
    assert (after.copper, after.pack, after.current_hp) == (before.copper, before.pack, 4)
    assert "💰" not in "\n".join(public(out))


def test_yielding_in_time(core):
    begin(core)
    fight = load_fight(core.store, "g", "⚔1")
    fight.enc.combatants["Mira"].hp = 1
    save_fight(core.store, "g", fight)
    core.command("g", "u2", "duel_yield")
    text = "\n".join(public(core.tick(["g"])))
    assert "Mira yields" in text and "Kaito wins the duel" in text
    mira = core.store.character_of("g", "u2")
    assert mira is not None and not mira.dead and mira.current_hp == 1


def test_too_late_to_yield(core):
    begin(core)
    felled(core, "Mira")
    [r] = core.command("g", "u2", "duel_yield")
    assert r.ephemeral and "dying" in r.text
    [r] = core.command("g", "u1", "duel_yield")
    assert r.ephemeral and "yours to decide" in r.text
    assert core.store.load_duel("g", "⚔1")["status"] == "choice"


def test_going_quiet_saves_you_too(core):
    begin(core)
    for _ in range(2):
        core.command("g", "u1", "do", action="dodge")
        core.clock_.now += 121
        out = core.tick(["g"])
    assert "Kaito wins the duel" in "\n".join(public(out))
    assert core.store.character_of("g", "u2") is not None and core.store.duels("g") == []


def test_both_give_up(core):
    begin(core)
    core.command("g", "u1", "duel_yield")
    core.command("g", "u2", "duel_yield")
    assert "nobody wins" in "\n".join(public(core.tick(["g"])))
    assert core.store.character_of("g", "u1") and core.store.character_of("g", "u2")


def test_both_fall(core):
    begin(core)
    out = felled(core, "Kaito", "Mira")
    text = "\n".join(public(out))
    assert not any(r.buttons for r in out) and "nobody wins" in text
    assert "Kaito's death saving throw" in text and "Mira's death saving throw" in text
    assert core.store.duels("g") == [] == core.store.fights("g")


def test_twenty_rounds_to_a_draw(core):
    begin(core)
    for _ in range(20):
        out = dodge_all(core)
    assert "nobody wins" in "\n".join(public(out)) and core.store.character_of("g", "u2").current_hp > 0


def test_finish_and_the_clock_at_once(core):
    from concurrent.futures import ThreadPoolExecutor
    begin(core)
    felled(core, "Mira")
    core.clock_.now += 301
    with ThreadPoolExecutor(12) as pool:
        got = list(pool.map(lambda i: core.tick(["g"]) if i % 2 else press(core, "u1", "finish"), range(12)))
    assert sum("wins the duel" in r.text for replies in got for r in replies) == 1


def test_a_round_the_dice_decide(core):
    """Real plans, no hand on the scales: whatever happens, it ends in the choice, a death or a clean result."""
    begin(core)
    for _ in range(25):
        if (core.store.load_duel("g", "⚔1") or {"status": ""})["status"] != "on":
            break
        fight = load_fight(core.store, "g", "⚔1")
        fight.enc.board.positions["Mira"] = fight.enc.board.square("B4")
        fight.enc.board.positions["Kaito"] = fight.enc.board.square("A4")
        save_fight(core.store, "g", fight)
        core.command("g", "u1", "attack", target="Mira")
        core.command("g", "u2", "attack", target="Kaito")
        core.tick(["g"])
    duel = core.store.load_duel("g", "⚔1")
    assert duel is None or duel["status"] == "choice"


def test_it_is_narrated(core):
    begin(core)
    core.dm.client = ScriptedClient([text_result("Steel sings.", Usage(1000, 500))])
    assert "Steel sings." in public(dodge_all(core))
    assert month_totals(core.store, "g", core.clock())["ai"][1] == 1 and core.store.read_log("g", "⚔1") == []
    core.dm.client = ScriptedClient([])
    record_spend(core.store, "g", "ai", 10**6, "test", core.clock())
    assert public(dodge_all(core)) and core.dm.client.requests == []


# --- the whole-branch review --------------------------------------------------------------------------------

class Meddler:
    """A client that lets something happen while the model is thinking."""
    offline = False

    def __init__(self):
        self.hook, self.calls = None, 0

    def respond(self, request):
        import json
        self.calls += 1
        hook, self.hook = self.hook, None
        if hook:
            hook()
        return text_result(json.dumps({"steps": [{"kind": "dodge"}]}), Usage(10, 5))


def test_a_plan_read_too_late_cannot_bring_the_fight_back(core):
    begin(core)
    core.dm.client = client = Meddler()
    core.command("g", "u1", "plan", text="I attack again")
    turns, _ = core.due(["g"])
    client.hook = lambda: (felled(core, "Mira"), press(core, "u1", "finish"))
    out = [r for t in turns for r in core.run(t)]
    assert core.store.fights("g") == [] == core.store.duels("g") and not fighting(core.store, "g", "u1")
    assert [r.dm for r in out] == ["u1"] and "over" in out[0].text
    calls = client.calls
    for _ in range(3):
        core.clock_.now += 5
        core.tick(["g"])
    assert client.calls == calls


def test_no_plans_while_the_winner_chooses(core):
    begin(core)
    core.dm.client = Meddler()
    felled(core, "Mira")
    for command, args in (("plan", {"text": "I attack"}), ("do", {"action": "dodge"})):
        [r] = core.command("g", "u1", command, **args)
        assert r.ephemeral and "over" in r.text


def test_reading_a_plan_keeps_the_other_ones_plan(core):
    begin(core)
    core.dm.client = client = Meddler()
    core.command("g", "u1", "plan", text="I dodge")
    turns, _ = core.due(["g"])
    client.hook = lambda: core.command("g", "u2", "do", action="dash")
    for t in turns:
        core.run(t)
    assert set(load_fight(core.store, "g", "⚔1").plans) == {"Kaito", "Mira"}


def test_no_plan_is_taken_and_lost_while_a_round_plays(core):
    begin(core)
    core.dm.client = client = Meddler()
    for p in ("u1", "u2"):
        core.command("g", p, "do", action="dodge")
    said = []
    client.hook = lambda: said.extend(core.command("g", "u2", "do", action="dash"))
    core.tick(["g"])
    assert [r.ephemeral for r in said] == [True] and "round is playing" in said[0].text
    assert core.command("g", "u2", "do", action="dash")[-1].text.startswith("📝")


def test_a_fight_whose_duel_is_gone_is_cleared_away(core):
    begin(core)
    core.store.delete_duel("g", "⚔1")
    core.tick(["g"])
    assert core.store.fights("g") == [] and not fighting(core.store, "g", "u1")


def test_no_healing_someone_in_a_duel_from_outside(core):
    from isekai_dm.rules.gear import add, items_of
    from isekai_dm.rules.items import Item
    begin(core)
    people(core, "u3", "u4")
    core.command("g", "u1", "party_create", name="Lanterns")
    for p in ("u3", "u4"):
        core.command("g", "u1", "party_invite", invitee=p)
        core.command("g", p, "party_join", name="Lanterns")
    for p in ("u1", "u3"):
        core.store.update_character("g", p, lambda ch: replace(ch, current_hp=1))
    for item in (Item("", "potion-of-healing"), Item("", "potion-of-invisibility"),
                 Item("", "spell-scroll", spell="cure-wounds"), Item("", "spell-scroll", spell="mass-healing-word")):
        core.store.update_character("g", "u4", lambda ch, item=item: add(SRD, ch, item))
    before = items_of(SRD, core.store.character_of("g", "u4"))
    for item in ("potion of healing", "potion of invisibility", "cure wounds"):
        [r] = core.command("g", "u4", "item_use", item=item, target="Kaito")
        assert r.ephemeral and "still in a fight" in r.text
    assert items_of(SRD, core.store.character_of("g", "u4")) == before
    core.command("g", "u4", "item_use", item="mass healing word")
    assert core.store.character_of("g", "u1").current_hp == 1
    assert len(items_of(SRD, core.store.character_of("g", "u4"))) == len(before) - 1
