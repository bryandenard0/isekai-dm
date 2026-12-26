"""Raids (Plan 18): the seat that waits, the call, the fights, and what a raid leaves behind."""
import contextlib
import random
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
import raidkit
import test_quest_play as play
from raidkit import DAY, NEWCOMER, RAIDERS, called, group_of, here, members, press, raid, raid_text, seated
from test_bot_quests import G, campaign, graduate, session, texts
from test_quest_play import join, opened, post, status

from isekai_dm.ai.client import OfflineClient
from isekai_dm.bot import BotError
from isekai_dm.bot import quests as qs
from isekai_dm.bot import raids as rs
from isekai_dm.bot.backup import export_all, import_all
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.death import leave_the_world
from isekai_dm.bot.fights import Fight, load_fight, save_fight, start_fight, to_remind
from isekai_dm.bot.parties import party_of, playing_with, quest_group, raid_seat
from isekai_dm.bot.rests import breather
from isekai_dm.bot.store import SqliteStore
from isekai_dm.combat.hp import apply_damage, heal

core, clock = raidkit.core, raidkit.clock          # its fixtures
P1, P2, P3, P4, P5, P6, P7, P8 = RAIDERS


# --- on the board ----------------------------------------------------------------------------------------------
def wants_raid(core):
    return (qs.RAID, "hard") in qs.wanted(core.store, G, core.clock())


def test_one_raid(core, clock):
    assert len(qs.wanted(core.store, G, clock())) == 9 and wants_raid(core)
    n = raid(core)
    assert not wants_raid(core)
    with pytest.raises(BotError, match="one raid at a time"):
        raid(core, "Another")
    for state in ("starting", "on"):
        core.store.save_quest(G, {**core.store.load_quest(G, n), "status": state, "since": clock()})
        assert not wants_raid(core)
    core.store.save_quest(G, {**core.store.load_quest(G, n), "status": "ended", "outcome": "success", "at": clock()})
    clock.t += qs.RAID_REST - 1
    assert not wants_raid(core)
    clock.t += 1
    assert wants_raid(core)


def test_the_boss_kinds_take_turns(core, clock):
    kinds = []
    for i in range(6):
        kinds.append(qs.next_boss(core.store, G))
        n = raid(core, f"Raid {i}", boss=kinds[-1])
        core.store.save_quest(G, {**core.store.load_quest(G, n), "status": "ended", "at": clock()})
        clock.t += 100 * DAY                       # by then the board has forgotten the last one
        qs.expire(core.store, G, clock())
    assert kinds == [*qs.BOSS_KINDS, qs.BOSS_KINDS[0]]


def test_a_raid_needs_its_boss(core):
    for bad in ({"boss": "dragon"}, {"boss_name": " "}):
        with pytest.raises(BotError, match="boss"):
            raid(core, **bad)
    with pytest.raises(BotError, match="raid is hard"):
        qs.add_quest(core.store, G, {**raid_text(), "kind": "raid", "difficulty": "easy", "boss": "giant"}, "board",
                     core.clock())
    n = raid(core, boss_name="Grist " * 20)
    assert len(core.store.load_quest(G, n)["boss_name"]) <= 60


# --- a seat that waits -------------------------------------------------------------------------------------------
def test_a_seat_blocks_nothing(core):
    n = seated(core, 1)
    solo = post(core, "solo")
    opened(core, join(core, P1, solo))
    assert quest_group(core.store, G, P1)["quest"] == solo and raid_seat(core.store, G, P1)["quest"] == n
    assert playing_with(core.store, G, P1)["quest"] == solo
    press(core, P2, n)
    core.command(G, P1, "quest_leave")
    assert members(core, n) == [P1, P2] and members(core, solo) == []
    assert quest_group(core.store, G, P1) is None
    solo = post(core, "solo", title="The Cart")
    opened(core, join(core, P3, solo))
    press(core, P3, n)                             # and the other way round
    assert members(core, n) == [P1, P2, P3]


def test_joining_a_raid(core, aria):
    campaign(core, P1, P2)
    campaign(core, P3, P4, name="Owls")
    n = raid(core)
    asked = join(core, P1, n)
    assert asked[0].ephemeral and "die" in asked[0].text and members(core, n) == []
    assert "aren't your" in texts(press(core, P2, n, f"sure:{P1}")) or members(core, n) == []
    for p in RAIDERS:
        assert not any(r.thread for r in press(core, p, n))
    assert members(core, n) == RAIDERS and status(core, n)[0] == "open"
    assert "already" in texts(press(core, P1, n))
    core.store.save_character(G, NEWCOMER, aria)
    assert "for graduates" in texts(join(core, NEWCOMER, n))
    graduate(core, NEWCOMER)
    assert "full" in texts(press(core, NEWCOMER, n)) and members(core, n) == RAIDERS
    assert party_of(core.store, G, P1)["name"] == "Lanterns" == playing_with(core.store, G, P1)["name"]


def test_leaving_a_seat(core):
    n = seated(core, 2)
    solo = post(core, "solo")
    opened(core, join(core, P1, solo))
    out = press(core, P1, n, "leave")               # the button is for the raid, whatever else they're on
    assert members(core, n) == [P2] and members(core, solo) == [P1]
    assert out[-1].board == n and "Mira" in out[-1].text and "Kaito" not in out[-1].text
    assert "haven't joined" in texts(press(core, P1, n, "leave"))
    assert "left The Quarry King" in texts(core.command(G, P2, "quest_leave"))
    assert core.store.load_party(G, f"❖{n}") is None and status(core, n)[0] == "open"


def test_dying_gives_up_both(core):
    n = seated(core, 2)
    both = post(core)
    join(core, P1, both)
    out = core.button(G, P1, f"isekai:retire:{G}:{P1}:yes:Kaito")
    assert members(core, n) == [P2] and members(core, both) == []
    assert {r.board for r in out if r.board} == {n, both}


def test_expired(core, clock):
    n = raid(core)
    clock.t += 30 * DAY
    assert qs.expire(core.store, G, clock()) == []
    press(core, P1, n)
    clock.t += DAY
    assert qs.expire(core.store, G, clock()) == []
    press(core, P1, n, "leave")
    assert [q["id"] for q in qs.expire(core.store, G, clock())] == [n]


def test_old_board(core, clock):
    """A server from before raids: its quests and groups go on, and its board wants a raid."""
    old = post(core)
    join(core, P1, old)
    doc = export_all(core.store, clock())
    fresh = SqliteStore()
    import_all(fresh, doc)
    assert quest_group(fresh, G, P1)["quest"] == old and raid_seat(fresh, G, P1) is None
    assert (qs.RAID, "hard") in qs.wanted(fresh, G, clock()) and qs.next_boss(fresh, G) == qs.BOSS_KINDS[0]


def test_what_the_board_says(core):
    n = seated(core, 2)
    said = qs.post_text(core.store, G, core.store.load_quest(G, n))
    assert "⚔️ Raid" in said and "2 of 8" in said and "5 can start" in said and "Old Grist" in said
    assert "only if the whole raid falls" in said and "brother" not in said


# --- the call --------------------------------------------------------------------------------------------------------
def calls(replies):
    return [r for r in replies if r.call]


def starts(replies):
    return [r.quest for r in replies if r.thread]


def test_calling(core):
    n = seated(core, 4)
    assert "needs 5" in texts(press(core, P1, n, "call"))
    press(core, P5, n)
    [post] = calls(press(core, P1, n, "call"))
    assert all(f"<@{p}>" in post.text for p in (P2, P3, P4, P5)) and "Here: Kaito" in post.text
    assert [b.label for b in post.buttons] == ["I'm here"] and post.server == G and post.call == n
    assert group_of(core, n)["call"]["here"] == [P1] and status(core, n)[0] == "open"


def test_everyone_answers(core):
    n, _ = called(core, 5)
    assert not starts(here(core, n, P2, P3, P4, P2))
    out = here(core, n, P5)
    assert starts(out) == [n] and status(core, n)[0] == "starting"
    [post] = calls(out)
    assert not post.buttons and "Goro" in post.text and "set out" in post.text
    said = opened(core, out)
    assert core.store.load_session(G, f"❖{n}")["players"] == [P1, P2, P3, P4, P5] and "<@105>" in said[0].text


def test_five_of_eight_go(core, clock):
    n, _ = called(core, 8)
    here(core, n, P2, P3, P4, P5)
    clock.t += rs.CALL_SECONDS - 1
    assert not starts(core.tick([G]))
    clock.t += 1
    out = core.tick([G])
    assert starts(out) == [n] and members(core, n) == [P1, P2, P3, P4, P5]
    [post] = calls(out)
    assert "Kaito" in post.text and all(who in post.text.split("without")[1] for who in ("Mei", "Lin", "Fen"))
    assert [r.server for r in out if r.thread] == [G]
    opened(core, out)
    assert raid_seat(core.store, G, P6) is None and quest_group(core.store, G, P6) is None


def test_four_is_called_off(core, clock):
    n, _ = called(core, 6)
    here(core, n, P2, P3, P4)
    clock.t += rs.CALL_SECONDS
    out = core.tick([G])
    assert not starts(out) and "called off" in calls(out)[0].text and "4 of the 5" in calls(out)[0].text
    assert members(core, n) == [P1, P2, P3, P4, P5, P6] and status(core, n)[0] == "open"
    assert not calls(core.tick([G]))
    assert "over" in texts(here(core, n, P5))


def test_a_busy_raider(core, clock):
    n = seated(core, 7)
    opened(core, join(core, P2, post(core, "solo")))
    campaign(core, P3, P4)
    session(core, "Lanterns", (P3, P4))
    assert "Lanterns" in texts(press(core, P3, n, "call"))
    press(core, P1, n, "call")
    assert "Mira is on a quest" in texts(here(core, n, P2)) and "in a session" in texts(here(core, n, P3))
    assert group_of(core, n)["call"]["here"] == [P1]
    core.store.delete_session(G, "Lanterns")
    here(core, n, P3, P4, P5, P6)
    session(core, "Lanterns", (P3, P4))                # free when they answered, but not when it starts
    clock.t += rs.CALL_SECONDS
    out = core.tick([G])
    assert not starts(out) and "called off" in calls(out)[0].text
    assert core.store.load_session(G, "Lanterns") and quest_group(core.store, G, P2)["quest"] != n
    assert len(members(core, n)) == 7


def test_a_raider_in_a_fight_to_the_death(core, monkeypatch):
    from isekai_dm.bot import fights
    n, _ = called(core, 5)
    monkeypatch.setattr(fights, "to_the_death", lambda s, g, p: p == P2)
    assert "fight to the death" in texts(here(core, n, P2)) and group_of(core, n)["call"]["here"] == [P1]


def test_presses_that_cross(core, clock):
    n = seated(core, 5)
    with ThreadPoolExecutor() as pool:
        outs = list(pool.map(lambda p: press(core, p, n, "call"), (P1, P2, P3)))
    assert sum(len(calls(out)) for out in outs) == 1
    first = group_of(core, n)["call"]["by"]
    here(core, n, *[p for p in (P1, P2, P3, P4) if p != first])
    clock.t += rs.CALL_SECONDS
    with ThreadPoolExecutor() as pool:
        a, b = pool.submit(here, core, n, P5), pool.submit(core.tick, [G])
        out = a.result() + b.result()
    assert starts(out) in ([n], []) and status(core, n)[0] in ("starting", "open")
    assert len(calls(out)) >= 1 and group_of(core, n)["call"] is None
    assert (status(core, n)[0] == "starting") == (starts(out) == [n])


def test_an_hour_between_calls(core, clock):
    n, _ = called(core, 5)
    assert "already" in texts(press(core, P2, n, "call"))
    clock.t += rs.CALL_SECONDS
    core.tick([G])
    assert "in 45 minutes" in texts(press(core, P2, n, "call"))
    clock.t += rs.CALL_AGAIN - rs.CALL_SECONDS
    assert calls(press(core, P2, n, "call"))


def test_no_joining_during_a_call(core, clock):
    n, _ = called(core, 5)
    assert "being called" in texts(press(core, P6, n)) and P6 not in members(core, n)
    clock.t += rs.CALL_SECONDS
    core.tick([G])
    press(core, P6, n)
    assert P6 in members(core, n)


def test_leaving_during_a_call(core):
    n, _ = called(core, 6)
    here(core, n, P2, P3, P4, P5)
    out = press(core, P6, n, "leave")                  # they were the last one missing
    assert starts(out) == [n] and members(core, n) == [P1, P2, P3, P4, P5]


def test_too_few_left_to_wait_for(core):
    n, _ = called(core, 5)
    here(core, n, P2, P3, P4)
    out = press(core, P5, n, "leave")
    assert not starts(out) and "called off" in calls(out)[0].text and members(core, n) == [P1, P2, P3, P4]


def test_an_outsider(core):
    n, _ = called(core, 5)
    assert "joined" in texts(here(core, n, P6)) and "joined" in texts(press(core, P6, n, "call"))
    assert group_of(core, n)["call"]["here"] == [P1]


def test_a_restart_during_a_call(core, srd, clock):
    n, _ = called(core, 6)
    here(core, n, P2, P3, P4, P5)
    clock.t += rs.CALL_SECONDS + 9000
    again = BotCore(core.store, srd, core.settings, clock=clock, primer="Aetheris.", client=core.dm.client)
    assert starts(again.tick([G])) == [n]


def test_the_raid_thread_fails(core, clock):
    n, _ = called(core, 7)
    here(core, n, P2, P3, P4, P5)
    clock.t += rs.CALL_SECONDS
    core.tick([G])
    out = core.quest_abandoned(G, n)
    assert "couldn't open a thread" in texts(calls(out))
    assert status(core, n)[0] == "open" and sorted(members(core, n)) == [P1, P2, P3, P4, P5, P6, P7]
    assert calls(press(core, P1, n, "call"))           # no hour to wait: it wasn't theirs


def test_waiting_elsewhere(core):
    n = seated(core, 5)
    both = post(core)
    join(core, P2, both)
    join(core, P6, both)
    press(core, P1, n, "call")
    out = here(core, n, P2, P3, P4, P5)
    assert starts(out) == [n] and members(core, both) == [P6]
    assert any(r.board == both and "Mira" not in r.text for r in out)


def test_no_call_without_the_dm(core):
    n = seated(core, 5)
    core.dm.client = OfflineClient()
    assert "isn't connected" in texts(press(core, P1, n, "call")) and not group_of(core, n).get("call")


def test_start_calls_the_raid(core):
    n = seated(core, 5)
    assert calls(core.command(G, P2, "quest_start"))[0].call == n


def test_a_raid_taken_down_during_a_call(core):
    n, _ = called(core, 5)
    core.call_posted(G, n, "555")
    out = core.command(G, "9", "admin_quest_remove", name="The Quarry King", is_admin=True)
    [post] = calls(out)
    assert post.message_id == "555" and not post.buttons and "taken down" in post.text


# --- a round that keeps moving ---------------------------------------------------------------------------------
def fighting(core, clock, start=raidkit.boss_fight, count=5):
    """A raid in a fight whose first round has been announced."""
    n = raidkit.under_way(core, count)
    start(core, n)
    return n, core._round_prompt(G, f"❖{n}", "t1")[-1]


def fight_of(core, n):
    return load_fight(core.store, G, f"❖{n}", core.clock())


def dodge(core, *players):
    for p in players:
        core.command(G, p, "do", action="dodge")


def keep_up(core, n):
    """No one falls, so that everyone can plan."""
    f = fight_of(core, n)
    for name in f.fighters.values():
        f.enc.combatants[name].hp = f.enc.combatants[name].max_hp = 500
    save_fight(core.store, G, f)


def pass_time(core, clock, seconds):
    clock.t += seconds
    return core.tick([G])


@pytest.mark.parametrize("start", [raidkit.boss_fight, raidkit.guards])
def test_no_more_time(core, clock, start):
    n, prompt = fighting(core, clock, start)
    assert fight_of(core, n).firm and [b.label for b in prompt.buttons] == ["What can I do?"]
    [r] = core.button(G, P1, f"isekai:fight:{G}:❖{n}:more")
    assert r.ephemeral and r.text == "A raid's rounds don't wait."
    assert not fight_of(core, n).extended


def test_the_reminder(core, clock):
    n, _ = fighting(core, clock)
    dodge(core, P1, P2, P3)
    assert not texts(pass_time(core, clock, 89))
    [r] = pass_time(core, clock, 1)
    assert r.channel == "t1" and f"<@{P4}>" in r.text and f"<@{P5}>" in r.text and f"<@{P1}>" not in r.text
    assert not pass_time(core, clock, 10)                    # once a round
    keep_up(core, n)
    pass_time(core, clock, 20)                               # the next round
    assert fight_of(core, n).round == 2
    assert f"<@{P1}>" in texts(pass_time(core, clock, 95))


def test_no_reminder_when_everyone_has_planned(core, clock):
    n, _ = fighting(core, clock)
    core.command_grace = 60.0                                # they may still add steps, so the round waits
    clock.t += 85
    dodge(core, P1, P2, P3, P4, P5)
    assert not pass_time(core, clock, 10) and fight_of(core, n).round == 1


def test_a_missed_round(core, clock):
    fighting(core, clock)
    dodge(core, P1)
    assert "Mira hesitates and takes the Dodge action" in texts(pass_time(core, clock, 120))


def test_away(core, clock):
    n, _ = fighting(core, clock)
    keep_up(core, n)
    for _ in range(2):
        assert fight_of(core, n).missed.get("Goro") == (None if _ == 0 else 1)
        dodge(core, P1, P2, P3, P4)
        assert not pass_time(core, clock, 10)                # Goro is waited for
        out = pass_time(core, clock, 110)
    assert "waiting for Goro" in texts(out)
    dodge(core, P1, P2, P3)
    assert not pass_time(core, clock, 1)
    dodge(core, P4)
    assert "Goro hesitates" in texts(pass_time(core, clock, 1))
    dodge(core, P5)                                          # back at once
    dodge(core, P1, P2, P3)
    assert not pass_time(core, clock, 1) and fight_of(core, n).missed.get("Goro", 0) == 0
    dodge(core, P4)
    assert "Goro hesitates" not in texts(pass_time(core, clock, 1)) and fight_of(core, n).round == 5


def test_everyone_away(core, clock):
    n, _ = fighting(core, clock)
    keep_up(core, n)
    for r in (2, 3):
        pass_time(core, clock, 120)
        assert fight_of(core, n).round == r
    pass_time(core, clock, 60)
    assert fight_of(core, n).round == 3                      # they still get the whole round
    pass_time(core, clock, 60)
    assert fight_of(core, n) is None                         # then the raid breaks off


def test_other_fights(core, clock):
    n = play.on(core, P1, P2)
    one = [{"monster": "Goblin Warrior", "count": 1, "squares": ["A9"]}]
    start_fight(core.srd, core.store, G, f"❖{n}", {**raidkit.GUARDS, "enemies": one},
                random.Random(3), clock(), players={P1, P2})
    f = fight_of(core, n)
    assert not f.firm and to_remind(f, f.deadline - 5) == []
    assert core._round_prompt(G, f"❖{n}", "t1")[-1].buttons
    old = f.to_doc()
    for key in ("firm", "missed", "reminded"):
        del old[key]
    f = Fight.from_doc(old)
    assert (f.firm, f.missed, f.reminded) == (False, {}, False)


# --- the DM's part ---------------------------------------------------------------------------------------------
BOSS_CALL = raidkit.SPEC


def asks(core):
    """The user turn of the DM's latest request."""
    return core.dm.client.requests[-1].messages[0]["content"]


def spend(core, n, part):
    core.store.update_session(G, f"❖{n}", lambda s: s.update(tokens=int(part * core.settings.raid_token_budget)))


def beat(core, n):
    """The raid wins the fight that is on."""
    f = fight_of(core, n)
    for c in f.enc.combatants.values():
        if c.side == "enemy":
            c.hp, c.dead = 0, True
    save_fight(core.store, G, f)
    return core._fight_over(G, f, "party")


def test_the_raid_is_in_the_prompt(core):
    n = raidkit.under_way(core, 6)
    campaign(core, P7, P8)
    session(core, "Lanterns", (P7, P8))
    core.dm.client = play.Talker([])
    play.say(core, P1, "I look at the gate.")
    core.dm.turn(G, "Lanterns", ["Lin: Hello."])
    raid_turn, ours = core.dm.client.requests
    text = raid_turn.messages[0]["content"].split("## The quest")[1].split("##")[0]
    for part in ("Old Grist", "Bring down Old Grist.", "Wen's brother", "2 more fights", "two groups", "Goblin Warrior",
                 "start_boss_fight", "whole raid falls"):
        assert part in text, part
    assert len(text.split()) < 260 and "25 to 45" not in text and "Ogre" in text
    assert ours.system == raid_turn.system
    assert "start_boss_fight" in play.names(raid_turn) and "start_boss_fight" not in play.names(ours)
    assert status(core, n)[0] == "on"


def test_the_prompt_asks_for_the_squares_the_engine_wants(core, srd):
    import re

    from isekai_dm.rules.raids import followers
    n = raidkit.under_way(core, 8)
    play.say(core, P1, "Ready.")
    [said] = re.findall(r"(\d+) × Goblin Warrior", asks(core))
    f = raidkit.boss_fight(core, n)
    assert int(said) == sum(c.monster_index == "goblin-warrior" for c in f.enc.combatants.values())
    assert followers(srd, "giant", 1, 8) == 1


def test_the_boss_tool(core):
    n = raidkit.under_way(core, 5)
    bad = play.tool_result("", ("a", {**BOSS_CALL, "boss_square": "Z99"}, "start_boss_fight"), usage=play.SMALL)
    good = play.tool_result("", ("b", BOSS_CALL, "start_boss_fight"), usage=play.SMALL)
    core.dm.client = play.Talker([bad, good, play.text_result("The ground shakes.", play.SMALL)])
    out = play.say(core, P1, "We go in.")
    said = core.dm.client.requests[-1].messages              # the question, then each call and its answer
    [refused], [started] = said[2]["content"], said[4]["content"]
    assert refused["is_error"], refused
    assert "Z99" in refused["content"] and "start_boss_fight" in refused["content"]
    assert not started["is_error"]
    assert "Old Grist" in texts(out) and fight_of(core, n).enc.boss is not None
    core.dm.client = play.Talker([])
    core.dm.turn(G, f"❖{n}", ["Kaito: Hm."])
    assert "start_boss_fight" not in play.names(core.dm.client.requests[-1])       # it's on
    beat(core, n)
    core.tick([G])
    assert "start_boss_fight" not in play.names(core.dm.client.requests[-1])       # and beaten
    assert "Old Grist is beaten" in asks(core)


def test_no_boss_outside_a_raid(core):
    play.on(core, P1, P2)
    core.dm.client = play.Talker([play.tool_result("", ("a", BOSS_CALL, "start_boss_fight"), usage=play.SMALL)])
    play.say(core, P1, "On.")
    first, answer = core.dm.client.requests[:2]
    assert "start_boss_fight" not in play.names(first) and "Only a raid" in answer.messages[-1]["content"][0]["content"]


def test_no_success_without_the_boss(core):
    n = raidkit.under_way(core, 5)
    core.store.update_session(G, f"❖{n}", lambda s: s.update(messages=60))
    assert "Old Grist" in play.refusal(core, "success") and status(core, n) == ("on", None)
    raidkit.boss_fight(core, n)
    core.store.delete_fight(G, f"❖{n}")                      # lost with an update: it can begin again
    assert "Old Grist" in play.refusal(core, "success")
    raidkit.boss_fight(core, n)
    core.store.delete_fight(G, f"❖{n}")
    assert play.refusal(core, "failure") is None and status(core, n) == ("ended", "failure")


def test_no_early_failure(core):
    raidkit.under_way(core, 5)
    assert "at least 6" in play.refusal(core, "failure")


def test_success_after_the_boss(core):
    n = raidkit.under_way(core, 5)
    raidkit.boss_fight(core, n)
    core.dm.client = play.Talker(play.finish())
    beat(core, n)
    core.tick([G])
    assert core.store.load_quest(G, n)["boss_fight"] == "won" and status(core, n) == ("ended", "success")


def test_towards_the_boss(core):
    n = raidkit.under_way(core, 5)
    play.say(core, P1, "On.")
    assert "Bring them to Old Grist now" not in asks(core)
    spend(core, n, 0.6)
    play.say(core, P1, "On.")
    assert "Bring them to Old Grist now" in asks(core) and len(play.names(core.dm.client.requests[-1])) > 1
    spend(core, n, 0.85)
    play.say(core, P1, "On.")
    assert play.names(core.dm.client.requests[-1]) == {"start_boss_fight"}
    spend(core, n, 1.0)
    play.say(core, P1, "On.")
    assert not play.names(core.dm.client.requests[-1]) and "out of time" in asks(core)
    assert status(core, n) == ("ended", "unfinished")


def test_out_of_time_after_the_boss(core):
    n = raidkit.under_way(core, 5)
    raidkit.boss_fight(core, n)
    spend(core, n, 1.0)
    beat(core, n)
    core.dm.client = play.Talker([])
    core.tick([G])
    assert play.names(core.dm.client.requests[0]) == {"finish_quest"} and status(core, n) == ("ended", "success")


def test_no_more_guards_after_the_boss(core):
    n = raidkit.under_way(core, 5)
    raidkit.boss_fight(core, n)
    core.store.delete_fight(G, f"❖{n}")
    core.store.save_quest(G, {**core.store.load_quest(G, n), "boss_fight": "won"})
    for start in (raidkit.guards, raidkit.boss_fight):
        with pytest.raises(BotError, match="no more fights|already met"):
            start(core, n)


def test_no_levels(core):
    raidkit.under_way(core, 5)
    before = [core.store.character_of(G, p).level for p in RAIDERS[:5]]
    core.dm.client = play.Talker([play.tool_result("", ("a", {"reason": "x"}, "milestone"),
                                                   ("b", {"name": "Cup", "place": "x"}, "start_tournament"),
                                                   usage=play.SMALL)])
    play.say(core, P1, "Do we level?")
    first, answer = core.dm.client.requests[:2]
    assert not {"milestone", "start_tournament"} & play.names(first)
    assert all(a["is_error"] for a in answer.messages[-1]["content"])
    assert [core.store.character_of(G, p).level for p in RAIDERS[:5]] == before


def test_eight_voices(core, clock):
    raidkit.under_way(core, 8)
    for i, p in enumerate(RAIDERS):
        core.message(G, p, "t1", f"I take corner {i}.")
    clock.t += 30
    core.tick([G])
    new = asks(core).split("## New messages")[1]
    assert all(f"{who}: I take corner {i}." in new for i, who in enumerate(raidkit.WHO))


def test_a_raids_budget():
    assert Settings.from_env({}).raid_token_budget == 1_000_000
    assert Settings.from_env({"RAID_TOKEN_BUDGET": "7"}).raid_token_budget == 7


# --- what it wins, costs and leaves behind ---------------------------------------------------------------------
def down(core, n, *names):
    """These raiders fall."""
    f = fight_of(core, n)
    for name in names or f.fighters.values():
        apply_damage(f.enc.combatants[name], f.enc.combatants[name].hp, "slashing")
    save_fight(core.store, G, f)
    return f


def won(core, n, what="The quarry is quiet again."):
    """The boss falls and the DM ends the raid."""
    raidkit.boss_fight(core, n)
    beat(core, n)
    core.dm.client = play.Talker([play.tool_result("", ("t1", {"outcome": "success", "what": what}, "finish_quest"),
                                                   usage=play.SMALL), play.text_result("It ends.", play.SMALL)])
    return core.tick([G])


def events(core):
    return [e for e in core.store.entries(G) if e["kind"] == "event" and not e["name"].startswith("The Fall")]


def test_a_rest_before_the_boss(core):
    """Going in worn out from the guards loses about half of the boss fights, and a lost raid can kill them all."""
    n = raidkit.under_way(core, 5)
    core.store.update_character(G, P1, lambda ch: replace(ch, current_hp=2))
    core.dm.client = play.Talker([play.tool_result("", ("a", BOSS_CALL, "start_boss_fight"), usage=play.SMALL)])
    out = texts(play.say(core, P1, "We go in."))
    assert out.index("Short Rest: Kaito +") < out.index("A fight!")
    assert fight_of(core, n).enc.combatants["Kaito"].hp > 2
    assert core.store.load_session(G, f"❖{n}")["rests"] == {"short": 1}
    assert "Short Rest just before" in core.dm.client.requests[0].messages[0]["content"]


def test_no_rest_when_it_would_not_help(core):
    n = raidkit.under_way(core, 5)
    assert breather(core.srd, core.store, G, f"❖{n}", core.rng) == []                    # nobody is hurt
    core.store.update_character(G, P1, lambda ch: replace(ch, current_hp=2, hit_dice_spent=ch.level))
    assert breather(core.srd, core.store, G, f"❖{n}", core.rng) == []                    # no Hit Point Dice left
    core.store.update_character(G, P1, lambda ch: replace(ch, hit_dice_spent=0))
    core.store.update_session(G, f"❖{n}", lambda s: s.update(rests={"short": 2}))
    assert breather(core.srd, core.store, G, f"❖{n}", core.rng) == []                    # they've had both


def test_who_is_paid(core):
    n = raidkit.under_way(core, 6)
    core.command(G, P6, "quest_leave")
    start = {p: play.purse(core, p) for p in RAIDERS}
    out = won(core, n)
    assert "Reward for The Quarry King" in texts(out) and status(core, n) == ("ended", "success")
    assert [play.purse(core, p) > start[p] for p in RAIDERS] == [True] * 5 + [False] * 3
    core.tick([G])
    now = {p: play.purse(core, p) for p in RAIDERS}
    core.tick([G])
    assert now == {p: play.purse(core, p) for p in RAIDERS} and core.store.load_quest(G, n)["owed"] == {}


def test_nobody_dies_in_a_win(core):
    n = raidkit.under_way(core, 5)
    raidkit.boss_fight(core, n)
    f = down(core, n, "Kaito", "Mira")
    for _ in range(5):
        apply_damage(f.enc.combatants["Kaito"], 500, "slashing", critical=True)
    save_fight(core.store, G, f)
    out = beat(core, n)
    assert "died" not in texts(out)
    assert [core.store.character_of(G, p).current_hp for p in (P1, P2)] == [1, 1]


def test_healed_back_up(core, clock):
    n, _ = fighting(core, clock)
    keep_up(core, n)
    f = down(core, n, "Kaito")
    heal(f.enc.combatants["Kaito"], 100)
    save_fight(core.store, G, f)
    for p in RAIDERS[:5]:
        core.command(G, p, "do", action="dodge")
    assert "Kaito takes the Dodge action" in texts(pass_time(core, clock, 1))


def test_all_fall(core, clock):
    n, _ = fighting(core, clock)
    down(core, n)
    out = texts(pass_time(core, clock, 1))
    assert "whole raid has fallen" in out and out.count("death saving throw") >= 10
    for p, who in zip(RAIDERS[:5], raidkit.WHO, strict=False):
        ch = core.store.character_of(G, p)
        assert (ch is None) == (f"✝ {who} has died." in out)
        assert ch is None or ch.current_hp >= 1
        assert (core.store.load_entry(G, f"The Fall of {who}") is not None) == (ch is None)
    assert "✝" in out and any(core.store.character_of(G, p) for p in RAIDERS[:5])     # with this seed, some of each
    assert "At the start of each of your turns" not in out                            # it's over: no one can help them
    assert core.store.load_quest(G, n)["outcome"] == "failure"
    core.tick([G])
    assert status(core, n) == ("ended", "failure")


def test_the_last_one_leaves(core, clock):
    n, _ = fighting(core, clock)
    down(core, n, "Kaito", "Mira", "Sora", "Rin")
    assert "Stay until the fight is over" in texts(core.command(G, P1, "quest_leave"))
    core.command(G, P5, "quest_leave")
    out = texts(pass_time(core, clock, 1))
    assert "whole raid has fallen" in out and "Kaito's death saving throw" in out and "Goro's" not in out
    assert core.store.load_quest(G, n)["outcome"] == "failure" and core.store.character_of(G, P5).current_hp > 1


def test_someone_leaves_a_fight_that_goes_on(core, clock):
    n, _ = fighting(core, clock)
    keep_up(core, n)
    core.command(G, P5, "quest_leave")
    dodge(core, P1, P2, P3, P4)
    out = texts(pass_time(core, clock, 1))                   # nobody waits for Goro
    assert "Goro hesitates" not in out and fight_of(core, n).round == 2
    assert P5 not in fight_of(core, n).fighters


def test_silence_kills_no_one(core, clock):
    n, _ = fighting(core, clock)
    f = down(core, n, "Kaito")
    f.deadline = clock.t + 99_999
    save_fight(core.store, G, f)
    out = pass_time(core, clock, core.settings.pause_minutes * 60 + 1)
    assert status(core, n) == ("ended", "unfinished") and "death saving" not in texts(out)
    assert core.store.character_of(G, P1).current_hp == 1 and not events(core)


@pytest.mark.parametrize("seed", range(4))
def test_a_silent_raid_breaks_off(core, clock, seed):
    """Everyone has wandered off: the boss mustn't kill them all for good while nobody is looking."""
    core.rng = random.Random(seed)
    n, _ = fighting(core, clock)
    said = texts(pass_time(core, clock, 121)) + texts(pass_time(core, clock, 121))
    assert "breaks off" not in said and fight_of(core, n) is not None
    said = texts(pass_time(core, clock, 121)) + texts(core.tick([G]))
    assert "breaks off" in said and "death saving" not in said and fight_of(core, n) is None
    assert status(core, n) == ("ended", "unfinished") and not events(core)
    assert all(core.store.character_of(G, p).current_hp >= 1 for p in RAIDERS[:5])


def test_one_who_still_plays_keeps_it_going(core, clock):
    n, _ = fighting(core, clock)
    keep_up(core, n)
    for _ in range(4):
        dodge(core, P1)
        pass_time(core, clock, 121)
        assert status(core, n)[0] == "on" and fight_of(core, n) is not None


def test_a_lost_raid_rolls_once(core, clock, srd):
    """The bot stops after the death saves, before it could end the fight."""
    n, _ = fighting(core, clock)
    down(core, n)

    def stop(*_a, **_kw):
        raise RuntimeError("the bot stops")
    core.dm.narrate_round = stop
    with contextlib.suppress(RuntimeError):
        pass_time(core, clock, 1)
    before = {c.name: (c.hp, c.dead) for c in fight_of(core, n).enc.combatants.values() if c.character}
    assert any(dead for _, dead in before.values()) and not all(dead for _, dead in before.values())
    again = BotCore(core.store, srd, Settings(), clock=clock, rng=random.Random(9), primer="x", client=play.Talker([]))
    clock.t += 200
    out = texts(again.tick([G]))
    assert "whole raid has fallen" in out and "death saving throw" not in out and " attacks " not in out
    for p, who in zip(RAIDERS[:5], raidkit.WHO, strict=False):
        assert (core.store.character_of(G, p) is None) == before[who][1]
    assert core.store.load_quest(G, n)["outcome"] == "failure" and fight_of(core, n) is None


def test_the_call_says_it_did_not_start(core, clock):
    n, _ = called(core, 6)
    core.call_posted(G, n, "555")
    here(core, n, *RAIDERS[1:6])
    clock.t += qs.THREAD_WAIT + 1                                  # the thread never came
    [post_] = [r for r in core.tick([G]) if r.call]
    assert "couldn't start" in post_.text and post_.message_id == "555"


def test_the_call_when_someone_is_no_longer_free(core, clock, monkeypatch):
    n, _ = called(core, 5)
    core.call_posted(G, n, "555")
    here(core, n, *RAIDERS[1:5])
    monkeypatch.setattr(qs, "why_not_free", lambda *_a: "busy")
    [post_] = [r for r in core.quest_thread_created(G, n, "t1") if r.call]
    assert "couldn't start" in post_.text


def test_house_rules_are_labelled(core):
    n = raid(core)
    assert "house rule" in core.quest_post(G, n).text
    [ask] = core.button(G, P1, f"isekai:quest:{G}:{n}:join")
    assert "house rule" in ask.text


def test_a_boss_is_introduced(core):
    n = raidkit.under_way(core, 5)
    core.dm.client = play.Talker([play.tool_result("", ("a", BOSS_CALL, "start_boss_fight"), usage=play.SMALL)])
    out = texts(play.say(core, P1, "We go in."))
    assert "House rules" in out and "between your turns" in out and "Resolve" in out and "Hit Points" in out
    assert fight_of(core, n).enc.boss


def test_silence_after_the_boss(core, clock):
    n = raidkit.under_way(core, 5)
    raidkit.boss_fight(core, n)
    beat(core, n)
    core._plans.clear()                                      # a restart, before the DM could end it
    before = play.purse(core, P1)
    pass_time(core, clock, core.settings.pause_minutes * 60 + 1)
    assert status(core, n) == ("ended", "success") and play.purse(core, P1) > before and events(core)


def test_the_event(core):
    n = raidkit.under_way(core, 8)
    won(core, n)
    [e] = events(core)
    assert e["name"] == "The Quarry King" and e["source"] == f"raid:{n}"
    assert e["text"] == ("Kaito, Mira and six others brought down Old Grist at Saltmere. The quarry is quiet again.")
    for _ in range(3):
        core.tick([G])                                       # the wrap-up fails
    assert core.store.wrapups(G) == [] and len(events(core)) == 1


def test_the_event_of_a_defeat(core, clock):
    n, _ = fighting(core, clock)
    down(core, n)
    pass_time(core, clock, 1)
    [e] = events(core)
    assert e["text"] == "Old Grist threw back a raid on Saltmere by Kaito, Mira and three others."


def test_the_event_is_written_once(core, srd):
    n = raidkit.under_way(core, 5)
    core.store.save_quest(G, {**core.store.load_quest(G, n), "boss_fight": "won"})
    before = core.store.load_quest(G, n)
    for _ in range(2):                                       # as if a crash came before the outcome was saved
        core.store.save_quest(G, before)
        qs.end_quest(srd, core.store, G, n, "success", core.clock(), random.Random(1))
    assert not qs.end_quest(srd, core.store, G, n, "success", core.clock(), random.Random(1))
    assert len(events(core)) == 1


def test_the_events_name_is_taken(core):
    from isekai_dm.bot.bible import admin_add
    title = "The Long and Terrible Night of the King Beneath the Quarry"          # 58 letters
    admin_add(core.store, G, "1", "place", title, "An inn.", 1.0)
    n = raidkit.under_way(core, 5, title=title)
    won(core, n)
    [e] = events(core)
    assert e["name"].endswith(f" (raid {n})") and len(e["name"]) <= 60 and e["name"].startswith("The Long")
    assert core.store.load_entry(G, title)["text"] == "An inn."


def test_long_names():
    names = [f"Aramantha the {i} Seventh Daughter of the Old Salt Road" for i in range(8)]
    quest = {"boss_name": "The King of All That Creeps Under a Hill",
             "place": "The Mill at the End of the Old North Road"}
    for outcome in ("success", "failure"):
        text = rs.event_text(quest, names, "word " * 80, outcome)
        assert len(text.split()) <= 60 and "Hill" in text and "Road" in text
    short = rs.event_text(quest, ["Kaito", "Mira", "Sora"], "", "success")
    assert short.startswith("Kaito, Mira and one other brought down The King")
    assert rs.event_text(quest, ["Kaito", "Mira"], None, "success").startswith("Kaito and Mira brought")
    assert rs.event_text(quest, ["Kaito"], "", "success").startswith("Kaito brought")


def test_the_campaigns_hear(core):
    campaign(core, P1, P6)
    campaign(core, P2, P7, name="Foxes")
    n = raidkit.under_way(core, 5)
    play.say(core, P1, "I climb.", "I listen.", "I go in.")
    won(core, n)
    leads = [{"character": "Kaito", "kind": "rival", "text": "Grist has a son."},
             {"character": "Mira", "kind": "lead", "text": "Wen owes her."}]
    play.write_up(core, play.json_result(play.account(leads=leads), play.SMALL))
    assert "Grist has a son." in core.store.read_log(G, "Lanterns")[-1].text
    assert "Wen owes her." in core.store.read_log(G, "Foxes")[-1].text
    session(core, "Lanterns", (P1, P6))
    core.dm.client = play.Talker([])
    core.dm.turn(G, "Lanterns", ["Kaito: I'm back."])
    assert "brought down Old Grist at Saltmere" in str(core.dm.client.requests[-1].system)


def test_no_levels_ever(core):
    n = raidkit.under_way(core, 5)
    before = [core.store.character_of(G, p).level for p in RAIDERS]
    won(core, n)
    for _ in range(4):
        core.tick([G])
    assert [core.store.character_of(G, p).level for p in RAIDERS] == before


# --- small things the review found ---------------------------------------------------------------------------------
def test_no_reminder_for_one_who_left(core, clock):
    n, _ = fighting(core, clock)
    keep_up(core, n)
    core.command(G, P5, "quest_leave")
    dodge(core, P1, P2, P3)
    clock.t = fight_of(core, n).deadline - 20
    out = texts(core.tick([G]))
    assert "⏰ <@104> The round is about to end" in out and "<@105>" not in out


def test_a_death_during_the_call_settles_it(core, clock):
    n, _ = called(core, 6)
    here(core, n, P2, P3, P4, P5)                              # only the sixth hasn't answered
    assert not [r for r in core.tick([G]) if r.call]
    leave_the_world(core.store, G, P6, "Mei", clock(), "She walked on.")
    out = core.tick([G])
    assert "set out" in texts(out) and status(core, n)[0] == "starting"
    assert not [r for r in core.tick([G]) if r.call]           # once


@pytest.mark.parametrize("way", ["thread", "lapse", "busy"])
def test_a_raid_that_fails_gives_adventure_seats_back(core, clock, monkeypatch, way):
    n, _ = called(core, 5)
    shared, own = post(core), post(core, title="The Cart")
    join(core, P2, shared)
    join(core, P7, shared)
    join(core, P3, own)
    out = here(core, n, P2, P3, P4, P5)
    assert members(core, shared) == [P7] and members(core, own) == []
    if way == "thread":
        out = core.quest_abandoned(G, n)
    elif way == "lapse":
        clock.t += qs.THREAD_WAIT + 1
        out = core.tick([G])
    else:
        monkeypatch.setattr(qs, "why_not_free", lambda *_a: "busy")
        out = core.quest_thread_created(G, n, "t1")
    assert sorted(members(core, shared)) == [P2, P7] and members(core, own) == [P3]
    assert {shared, own, n} <= {r.board for r in out}          # their posts say so
    assert len(members(core, n)) == 5


def test_no_seat_back_in_an_adventure_that_is_gone(core, clock):
    n, _ = called(core, 5)
    full, over = post(core), post(core, title="The Cart")
    join(core, P2, full)
    join(core, P3, over)
    here(core, n, P2, P3, P4, P5)
    group = {"name": f"❖{full}", "quest": full, "title": "The Bell", "leader": "x", "members": ["w", "x", "y", "z"],
             "invites": [], "thread": None}
    core.store.save_party(G, group)
    core.store.save_quest(G, {**core.store.load_quest(G, over), "status": "ended", "outcome": "removed"})
    core.quest_abandoned(G, n)
    assert members(core, full) == ["w", "x", "y", "z"] and members(core, over) == []
    assert quest_group(core.store, G, P2) is None and len(members(core, n)) == 5
