"""Playing a quest (Plan 17): joining, starting and leaving it, the DM's part, how it ends, and what it leaves behind."""
import random
from concurrent.futures import ThreadPoolExecutor

import pytest
from test_bot_quests import P1, P2, P3, Clock, G, campaign, graduate, session, texts

from isekai_dm.ai.client import ScriptedClient, Usage, json_result, text_result, tool_result
from isekai_dm.ai.quest_ai import FINISH_TOOL
from isekai_dm.bot import quests as qs
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.fights import load_fight, save_fight, start_fight
from isekai_dm.bot.parties import party_of, quest_group
from isekai_dm.bot.profiles import add_lead, change_profile, lead_lines, load_profile
from isekai_dm.bot.store import SqliteStore
from isekai_dm.rules.gear import items_of

P4, P5 = "104", "105"
SMALL = Usage(100, 50)


class Talker(ScriptedClient):
    """Plays its script, then says the same line for ever."""

    def respond(self, request):
        if self._left:
            return super().respond(request)
        self.requests.append(request)
        return text_result("The tide turns.", SMALL)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def core(srd, clock):
    core = BotCore(SqliteStore(), srd, Settings(), clock=clock, rng=random.Random(7), primer="Aetheris.", client=Talker([]))
    for p, who in ((P1, "Kaito"), (P2, "Mira"), (P3, "Sora"), (P4, "Rin"), (P5, "Goro")):
        core.command(G, p, "pregen", name=who)
        graduate(core, p)
    return core


def post(core, kind="adventure", difficulty="normal", title="The Bell"):
    return qs.add_quest(core.store, G, {
        "title": title, "kind": kind, "difficulty": difficulty, "giver": "Old Wen", "place": "Saltmere",
        "hook": "A bell rings under the water.", "goal": "Silence the bell.", "secret": "Wen's brother rings it."},
        "board", core.clock())["id"]


def join(core, player, n, choice="join"):
    return core.button(G, player, f"isekai:quest:{G}:{n}:{choice}")


def opened(core, replies):
    """What the adapter does with a quest's thread."""
    [r] = [r for r in replies if r.thread]
    return core.quest_thread_created(G, r.quest, "t1")


def on(core, *players, kind=None, difficulty="normal"):
    n = post(core, kind or ("solo" if len(players) == 1 else "adventure"), difficulty)
    for p in players:
        out = join(core, p, n, f"sure:{p}" if difficulty == "deadly" else "join")
    if len(players) in (2, 3):
        out = join(core, players[0], n, "start")
    opened(core, out)
    core.tick([G])
    return n


def say(core, player, *messages, times=1):
    out = []
    for text in messages * times:
        core.message(G, player, "t1", text)
        core.clock.t += 30
        out += core.tick([G])
    return out


def finish(outcome="success", text="It ends."):
    return [tool_result("", ("t1", {"outcome": outcome, "what": "It ended."}, "finish_quest"), usage=SMALL),
            text_result(text, SMALL)]


def fight(core, monster="goblin-minion", name="❖1"):
    spec = {"reason": "A test.", "enemies": [{"monster": monster, "count": 1, "squares": ["A1"]}], "size": [10, 10],
            "party_start": ["A9", "B9", "C9", "D9"], "light": "bright", "surprise": "none"}
    return start_fight(core.srd, core.store, G, name, spec, random.Random(1), core.clock(),
                       players=set(core.store.load_party(G, name)["members"]))


def lose(core, name="❖1", dead=()):
    f = load_fight(core.store, G, name, core.clock())
    for p, who in f.fighters.items():
        f.enc.combatants[who].hp = 0
        f.enc.combatants[who].dead = p in dead
    save_fight(core.store, G, f)
    return core._fight_over(G, f, "enemy")


def status(core, n):
    q = core.store.load_quest(G, n)
    return q["status"], q["outcome"]


# --- joining and starting --------------------------------------------------------------------------------
def test_a_solo_starts_at_once(core):
    n = post(core, "solo")
    out = join(core, P1, n)
    assert [r.quest for r in out if r.thread] == [n] and status(core, n)[0] == "starting"
    said = opened(core, out)
    assert "<@101>" in said[0].text and "You can't die here" in said[0].text and "brother" not in texts(said)
    assert core.store.load_session(G, "❖1")["players"] == [P1] and status(core, n)[0] == "on"
    assert [r.text for r in core.tick([G])] == ["The tide turns."]          # the opening scene
    assert "Taken by Kaito" in said[-1].text and not said[-1].buttons


def test_four_start_by_themselves(core):
    n = post(core)
    outs = [join(core, p, n) for p in (P1, P2, P3, P4)]
    assert [any(r.thread for r in out) for out in outs] == [False, False, False, True]
    assert "has left the board" in texts(join(core, P5, n))


def test_two_press_start(core):
    n = post(core)
    first = join(core, P1, n)
    assert [b.label for b in first[-1].buttons] == ["Join"]
    assert [b.label for b in join(core, P2, n)[-1].buttons] == ["Join", "Start"]
    out = join(core, P2, n, "start")
    opened(core, out)
    assert core.store.load_session(G, "❖1")["players"] == [P1, P2]
    assert "already started" in texts(join(core, P1, n, "start"))


def test_one_cannot_start_an_adventure(core):
    n = post(core)
    join(core, P1, n)
    assert "needs 2 players" in texts(core.command(G, P1, "quest_start")) and status(core, n)[0] == "open"


def test_an_outsider_cannot_press_start(core):
    n = post(core)
    join(core, P1, n)
    join(core, P2, n)
    assert "has joined" in texts(join(core, P3, n, "start")) and status(core, n)[0] == "open"


def test_strangers(core):
    campaign(core, P1, P2)
    campaign(core, P3, P4, name="Foxes")
    on(core, P1, P3, P5)
    assert core.store.load_party(G, "❖1")["members"] == [P1, P3, P5]
    assert party_of(core.store, G, P1)["name"] == "Lanterns"


def test_the_last_seat(core):
    n = post(core, "solo")
    with ThreadPoolExecutor(2) as pool:
        outs = list(pool.map(lambda p: join(core, p, n), (P1, P2)))
    assert sum(any(r.thread for r in out) for out in outs) == 1
    assert len(core.store.load_party(G, "❖1")["members"]) == 1


def test_join_and_start_together(core):
    n = post(core)
    join(core, P1, n)
    join(core, P2, n)
    with ThreadPoolExecutor(2) as pool:
        outs = list(pool.map(lambda x: join(core, x[0], n, x[1]), ((P1, "start"), (P3, "join"))))
    assert sum(any(r.thread for r in out) for out in outs) == 1
    assert (P3 in core.store.load_party(G, "❖1")["members"]) != ("has left the board" in texts(outs[1]))


def test_one_at_a_time(core):
    a, b = post(core), post(core, "solo", title="The Cart")
    join(core, P1, a)
    assert "You already have a quest, The Bell" in texts(join(core, P1, b)) and "/quest leave" in texts(join(core, P1, b))
    core.command(G, P1, "quest_leave")
    assert core.store.load_party(G, "❖1") is None
    assert any(r.thread for r in join(core, P1, b))


def test_deadly_asks_first(core):
    n = post(core, "solo", "deadly")
    [ask] = join(core, P1, n)
    assert ask.ephemeral and "for good" in ask.text and quest_group(core.store, G, P1) is None
    assert "isn't your choice" in texts(core.button(G, P2, ask.buttons[0].custom_id))
    assert core.button(G, P1, ask.buttons[1].custom_id)[0].edit
    out = core.button(G, P1, ask.buttons[0].custom_id)
    assert out[0].edit and out[0].thread
    assert status(core, n)[0] == "starting"
    post(core, "solo", "deadly", title="The Well")
    assert "for good" in texts(core.command(G, P2, "quest_take", name="the well"))


def test_leaving_a_deadly_fight(core):
    on(core, P1, difficulty="deadly")
    f = fight(core)
    f.enc.combatants["Kaito"].hp = 0
    save_fight(core.store, G, f)
    assert "dying" in texts(core.command(G, P1, "quest_leave"))
    f.enc.combatants["Kaito"].hp = 5
    save_fight(core.store, G, f)
    core.command(G, P1, "quest_leave")
    core.tick([G])
    assert core.store.character_of(G, P1).current_hp == 5 and core.store.load_fight(G, "❖1") is None
    assert status(core, "1") == ("ended", "unfinished") and quest_group(core.store, G, P1) is None


@pytest.mark.real_party
def test_a_campaign_needs_two(core):
    core.command(G, P1, "party_create", name="Lanterns")
    party = core.store.load_party(G, "Lanterns")
    core.store.save_party(G, {**party, "thread": "p", "senpai": {"name": "Aoi"}})
    assert "2 or more" in texts(core.command(G, P1, "session_start"))
    core.command(G, P1, "party_invite", invitee=P2)
    core.command(G, P2, "party_join", name="Lanterns")
    core.command(G, P2, "here")
    assert "Session started" in texts(core.command(G, P1, "session_start"))


def test_newcomers(core):
    change_profile(core.store, G, "Kaito", lambda p: p.update(graduated=False))
    n = post(core, "solo")
    assert "graduates at the tournament" in texts(join(core, P1, n)) and status(core, n)[0] == "open"
    assert "You need a character" in texts(join(core, "999", n))


def test_not_free(core):
    n = post(core, "solo")
    campaign(core, P1, P2)
    session(core, "Lanterns", (P1, P2))
    out = join(core, P1, n)
    assert "Kaito's party, is in a session" in texts(out) and core.store.load_party(G, "❖1") is None
    fight(core, name="Lanterns")
    core.store.delete_session(G, "Lanterns")
    assert "still in a fight" in texts(join(core, P1, n)) and status(core, n)[0] == "open"


def test_a_busy_friend_holds_the_start(core):
    campaign(core, P2, P5)
    n = post(core)
    join(core, P1, n)
    join(core, P2, n)
    session(core, "Lanterns", (P2, P5))
    assert "Mira's party" in texts(join(core, P1, n, "start")) and status(core, n)[0] == "open"
    assert core.store.load_party(G, "❖1")["members"] == [P1, P2]


def test_the_campaign_waits(core):
    campaign(core, P1, P2)
    on(core, P2)
    assert "Mira is on a quest" in texts(core.command(G, P1, "session_start"))
    core.command(G, P2, "quest_leave")
    core.tick([G])
    core.command(G, P2, "here")
    assert "Session started" in texts(core.command(G, P1, "session_start"))


def test_joining_a_party_in_session_from_a_quest(core):
    campaign(core, P1, P2)
    core.command(G, P1, "party_invite", invitee=P3)
    on(core, P3)
    session(core, "Lanterns", (P1, P2))
    assert "You're on a quest" in texts(core.command(G, P3, "party_join", name="Lanterns"))


def test_leaving(core):
    n = post(core)
    join(core, P1, n)
    join(core, P2, n)
    core.command(G, P2, "quest_leave")
    assert core.store.load_party(G, "❖1")["members"] == [P1]
    assert "2 of 4 here" in join(core, P5, n)[-1].text
    opened(core, join(core, P1, n, "start"))
    core.tick([G])
    out = core.command(G, P1, "quest_leave")
    assert [r.channel for r in out if r.channel] == ["t1"]
    core.tick([G])
    assert status(core, n)[0] == "on" and "has left the board" in texts(join(core, P1, n))
    core.command(G, P5, "quest_leave")
    core.tick([G])
    assert status(core, n) == ("ended", "unfinished")
    core.tick([G])
    core.tick([G])
    assert core.store.load_party(G, "❖1") is None and core.store.load_session(G, "❖1") is None


def test_the_thread_fails(core):
    solo, both = post(core, "solo"), post(core, title="The Cart")
    join(core, P1, solo)
    assert "couldn't open a thread" in texts(core.quest_abandoned(G, solo))
    assert status(core, solo)[0] == "open" and quest_group(core.store, G, P1) is None
    join(core, P2, both)
    join(core, P3, both)
    join(core, P2, both, "start")
    core.quest_abandoned(G, both)
    assert core.store.load_party(G, "❖2")["members"] == [P2, P3]
    assert any(r.thread for r in join(core, P3, both, "start"))


def test_a_restart_while_starting(core, clock):
    n = post(core, "solo")
    join(core, P1, n)
    clock.t += 30
    core.tick([G])
    assert status(core, n)[0] == "starting"
    clock.t += 31
    core.tick([G])
    assert status(core, n)[0] == "open"
    assert core.quest_thread_created(G, n, "late")[0].archive


def test_nothing_starts_without_the_dm(core):
    from isekai_dm.ai.client import OfflineClient
    n = post(core, "solo")
    core.dm.client = OfflineClient()
    assert "isn't connected" in texts(join(core, P1, n)) and status(core, n)[0] == "open"


def test_the_stop(core, clock):
    from isekai_dm.bot.admin import record_spend
    on(core, P1)
    solo, both = post(core, "solo", title="The Cart"), post(core, title="The Well")
    join(core, P3, both)
    join(core, P4, both)
    record_spend(core.store, G, "ai", 1600, "dm turn Lanterns", clock())
    assert "AI limit" in texts(join(core, P2, solo)) and "AI limit" in texts(join(core, P3, both, "start"))
    assert say(core, P1, "I go on.")[-1].text == "The tide turns."


# --- the DM's part ---------------------------------------------------------------------------------------
def names(request):
    return {t["name"] for t in request.tools}


def test_the_quest_is_in_the_prompt(core):
    campaign(core, P2, P3)
    session(core, "Lanterns", (P2, P3))
    on(core, P1)
    say(core, P1, "I listen.")
    core.dm.turn(G, "Lanterns", ["Mira: Hello."])
    opening, turn, ours = core.dm.client.requests
    for r in (opening, turn):
        text = r.messages[0]["content"]
        assert "## The quest" in text and "Silence the bell." in text and "Wen's brother" in text
        assert "finish_quest" in names(r) and len(text.split("## The quest")[1].split("##")[0].split()) < 200
    assert "with one enemy" in turn.messages[0]["content"]
    assert ours.system == turn.system and "## The quest" not in ours.messages[0]["content"]
    assert FINISH_TOOL["name"] not in names(ours)


def test_places(core):
    from isekai_dm.bot.places import arrive
    spot = {"kind": "settlement", "inside": "", "from": "", "direction": "", "distance": "", "nearby": [], "show": False}
    campaign(core, P2, P3)
    arrive(core.store, G, "Lanterns", {**spot, "name": "Saltmere", "look": "Grey stone."}, 1.0)
    on(core, P1)
    assert "Saltmere" not in texts(core.command(G, P1, "map", view="text"))
    there = arrive(core.store, G, "❖1", {**spot, "name": "Saltmere", "look": "Pink marble."}, 2.0)
    assert there.place["look"] == "Grey stone." and not there.new
    assert "Saltmere" in texts(core.command(G, P1, "map", view="text"))


def test_no_levels(core):
    core.dm.client = Talker([])
    on(core, P1)
    before = core.store.character_of(G, P1).level
    core.dm.client = Talker([tool_result("", ("a", {"reason": "x"}, "milestone"), ("b", {"name": "Cup", "place": "x"},
                                         "start_tournament"), usage=SMALL)])
    say(core, P1, "Do I level?")
    first, answer = core.dm.client.requests[:2]
    assert not {"milestone", "start_tournament"} & names(first)
    assert all(a["is_error"] for a in answer.messages[-1]["content"])
    assert core.store.character_of(G, P1).level == before


def refusal(core, outcome, text="Done?"):
    core.dm.client = Talker(finish(outcome))
    say(core, P1, text)
    [a] = core.dm.client.requests[1].messages[-1]["content"]
    return a["content"] if a["is_error"] else None


def test_not_yet(core):
    on(core, P1)
    assert "at least 6" in refusal(core, "failure") and "at least 25" in refusal(core, "success")
    core.store.update_session(G, "❖1", lambda s: s.update(messages=23))
    assert "at least 25" in refusal(core, "success") and status(core, "1") == ("on", None)
    fight(core)
    assert "fight" in qs.finish_refusal(core.store, G, "❖1", "failure")
    core.store.delete_fight(G, "❖1")
    assert refusal(core, "success") is None and status(core, "1") == ("ended", "success")


def test_not_in_a_campaign(core):
    campaign(core, P1, P2)
    session(core, "Lanterns", (P1, P2))
    core.dm.client = Talker(finish())
    core.dm.turn(G, "Lanterns", ["Kaito: We're done."])
    assert "not a quest" in core.dm.client.requests[1].messages[-1]["content"][0]["content"]


def test_once(core):
    on(core, P1)
    core.store.update_session(G, "❖1", lambda s: s.update(messages=30))
    twice = tool_result("", ("a", {"outcome": "success", "what": "x"}, "finish_quest"),
                        ("b", {"outcome": "success", "what": "x"}, "finish_quest"), usage=SMALL)
    core.dm.client = Talker([twice, text_result("The end.", SMALL)])
    out = say(core, P1, "Done!")
    assert sum("Reward for" in r.text for r in out) == 1
    assert [a["is_error"] for a in core.dm.client.requests[1].messages[-1]["content"]] == [False, True]


@pytest.mark.parametrize("calls", [True, False])
def test_running_long(core, calls):
    on(core, P1)
    core.store.update_session(G, "❖1", lambda s: s.update(tokens=500_000))
    say(core, P1, "On we go.")
    assert "head for the ending" in core.dm.client.requests[-1].messages[0]["content"]
    core.store.update_session(G, "❖1", lambda s: s.update(tokens=700_000))
    core.dm.client = Talker(finish("failure") if calls else [])
    say(core, P1, "And on.")
    assert names(core.dm.client.requests[0]) == {"finish_quest"}
    assert status(core, "1") == ("ended", "failure" if calls else "success")


def test_the_limits():
    d = Settings.from_env({})
    assert (d.quest_token_budget, d.session_token_budget) == (700_000, 1_000_000)
    s = Settings.from_env({"QUEST_TOKEN_BUDGET": "5", "SESSION_TOKEN_BUDGET": "6", "QUEST_CHANNEL": "guild"})
    assert (s.quest_token_budget, s.session_token_budget, s.quest_channel) == (5, 6, "guild")


# --- endings -----------------------------------------------------------------------------------------------
def win(core):
    core.dm.client = Talker([])
    say(core, P1, "I dive.", "I follow the sound.")
    core.store.update_session(G, "❖1", lambda s: s.update(messages=30))
    core.dm.client = Talker(finish(text="The bell is still."))
    return say(core, P1, "We did it.")


def purse(core, p):
    return core.store.character_of(G, p).copper


def test_success(core):
    on(core, P1, P2)
    before = purse(core, P1), purse(core, P2)
    out = win(core)
    said = [r.text for r in out if r.channel == "t1"]
    assert "Reward for The Bell" in said[0] and said[1] == "The bell is still." and "✅ Done" in said[2]
    assert purse(core, P1) > before[0] and purse(core, P2) > before[1]
    assert status(core, "1") == ("ended", "success") and core.store.load_session(G, "❖1") is None
    assert quest_group(core.store, G, P1) is None and out[-1].board == "1"
    assert core.store.load_quest(G, "1")["owed"] == {}


def test_failure(core):
    on(core, P1, P2)
    before = purse(core, P1)
    fight(core)
    lose(core)
    assert status(core, "1") == ("on", "failure")
    core.dm.client = Talker([text_result("The bell rings on.", SMALL)])
    out = core.tick([G])
    assert "The bell rings on." in texts(out) and "ended badly" in texts(out)
    assert "has failed" in core.dm.client.requests[0].messages[0]["content"]
    assert purse(core, P1) == before and status(core, "1") == ("ended", "failure")


def test_who_is_paid(core):
    on(core, P1, P2, P3)
    fight(core)
    f = load_fight(core.store, G, "❖1", core.clock())
    f.enc.combatants["Mira"].hp, f.enc.combatants["Mira"].dead = 0, True
    save_fight(core.store, G, f)
    core._fight_over(G, f, "party")
    core.tick([G])
    core.command(G, P3, "quest_leave")
    before = purse(core, P3)
    out = win(core)
    assert "each" not in texts(out).split("\n")[1] and purse(core, P3) == before
    assert core.store.character_of(G, P2) is None


def test_paid_once(core, srd):
    on(core, P1, P2)
    start = purse(core, P1), purse(core, P2)
    qs.end_quest(srd, core.store, G, "1", "success", core.clock(), random.Random(3))
    q = core.store.load_quest(G, "1")
    owed = {p: o["copper"] for p, o in q["owed"].items()}
    assert (purse(core, P1), purse(core, P2)) == start and set(owed) == {P1, P2}
    core.store.save_quest(G, {**q, "owed": {P2: q["owed"][P2]}})         # a crash once Kaito had been struck off
    again = BotCore(core.store, srd, Settings(), clock=core.clock, rng=random.Random(1), primer="x", client=Talker([]))
    out = again.tick([G])
    assert "pays what it owes" in texts(out) and "Mira" in texts(out)
    again.tick([G])
    assert (purse(core, P1), purse(core, P2)) == (start[0], start[1] + owed[P2])
    assert status(core, "1") == ("ended", "success")


def test_the_things_are_handed_over(core, srd):
    on(core, P1, difficulty="hard")
    had = len(items_of(srd, core.store.character_of(G, P1)))
    win(core)
    assert len(items_of(srd, core.store.character_of(G, P1))) == had + 1


def test_silence(core, clock):
    on(core, P1)
    clock.t += 29 * 60
    assert core.tick([G]) == []
    clock.t += 61
    out = core.tick([G])
    assert "unfinished" in texts(out) and status(core, "1") == ("ended", "unfinished")


def test_silence_in_a_fight(core, clock):
    on(core, P1, difficulty="deadly")
    f = fight(core)
    f.announced, f.deadline = True, clock.t + 9_999
    f.enc.combatants["Kaito"].hp = 0
    save_fight(core.store, G, f)
    calls = len(core.dm.client.requests)
    clock.t += 30 * 60 + 1
    core.tick([G])
    assert core.store.load_fight(G, "❖1") is None and status(core, "1") == ("ended", "unfinished")
    core.tick([G])
    assert len(core.dm.client.requests) == calls             # nobody is there to tell it to


def test_commands_count_as_playing(core, clock):
    on(core, P1)
    f = fight(core)
    f.announced, f.deadline = True, clock.t + 9_999
    save_fight(core.store, G, f)
    clock.t += 20 * 60
    core.command(G, P1, "do", action="dodge")
    assert core.store.load_session(G, "❖1")["last"] == clock.t


def test_all_dead(core):
    on(core, P1, difficulty="deadly")
    fight(core)
    out = lose(core, dead=(P1,))
    assert "No one of The Bell is left" in texts(out) and "❖" not in texts(out)
    for _ in range(3):
        core.tick([G])
    assert core.store.character_of(G, P1) is None and status(core, "1") == ("ended", "failure")
    assert core.store.load_party(G, "❖1") is None and core.store.wrapups(G) == []


# --- what it leaves behind -----------------------------------------------------------------------------------
def account(**more):
    return {"summary": "Kaito stilled the bell.", "journals": [{"character": "Kaito", "journal": "Kaito stilled a bell."}],
            "facts": [{"kind": "person", "name": "Old Wen", "text": "A ferryman who owes Kaito."}], "spotlight": ["Kaito"],
            "leads": [{"character": "Kaito", "kind": "rival", "text": "Wen's brother swore he'd be back."}], **more}


def write_up(core, *answers):
    core.dm.client = Talker(list(answers))
    out = []
    for _ in answers:
        out += core.tick([G])
    core.tick([G])
    return out


def test_leads(core):
    on(core, P1, P2)
    win(core)
    bad = [{"character": "Nobody", "kind": "rival", "text": "x"}, {"character": "Mira", "kind": "level", "text": "x"}, 7]
    write_up(core, json_result(account(leads=[*bad, *account()["leads"]]), SMALL))
    assert "This session was a quest: The Bell" in core.dm.client.requests[0].messages[0]["content"]
    [lead] = load_profile(core.store, G, "Kaito")["leads"]
    assert (lead["kind"], lead["quest"]) == ("rival", "The Bell") and load_profile(core.store, G, "Mira")["leads"] == []
    assert "Rival, from The Bell: Wen's brother" in texts(core.command(G, P1, "story"))
    for n in range(6):
        add_lead(core.store, G, "Kaito", "lead", f"Number {n}.", "Q", 1.0)
    kept = lead_lines(load_profile(core.store, G, "Kaito"))
    assert len(kept) == 5 and "Number 5" in kept[0]


def test_the_campaign_hears(core):
    campaign(core, P1, P2)
    on(core, P1)
    win(core)
    write_up(core, json_result(account(), SMALL))
    note = core.store.read_log(G, "Lanterns")[-1].text
    assert "The Bell" in note and "swore he'd be back" in note
    session(core, "Lanterns", (P1, P2))
    core.dm.turn(G, "Lanterns", ["Kaito: I'm back."])
    assert "From a quest: Rival, from The Bell" in core.dm.client.requests[-1].messages[0]["content"]


def test_journals_and_facts(core):
    from isekai_dm.bot.bible import admin_add
    admin_add(core.store, G, "1", "person", "Old Wen", "A ferryman.", 1.0)
    on(core, P1)
    win(core)
    out = write_up(core, json_result(account(facts=[*account()["facts"], {"kind": "place", "name": "The Quay",
                                                                          "text": "Wet stone."}]), SMALL))
    assert "Kaito stilled the bell." in texts(out) and out[0].channel == "t1"
    assert core.store.load_journal(G, "Kaito")["text"] == "Kaito stilled a bell."
    assert core.store.load_entry(G, "Old Wen")["text"] == "A ferryman."
    assert core.store.load_entry(G, "The Quay")["source"] == "quest:The Bell"
    assert core.store.load_party(G, "❖1") is None


def test_no_levels_ever(core):
    before = core.store.character_of(G, P1).level
    for _ in range(5):
        n = on(core, P1)
        core.store.update_session(G, f"❖{n}", lambda s: s.update(messages=30))
        core.dm.client = Talker(finish())
        say(core, P1, "Done.")
        assert status(core, n) == ("ended", "success")
        core.tick([G])
        core.store.delete_wrapup(G, f"❖{n}")
        core.tick([G])
    assert core.store.character_of(G, P1).level == before


def test_the_wrapup_fails(core):
    on(core, P1)
    win(core)
    had = purse(core, P1)
    core.dm.client = Talker([])                              # plain text is no wrap-up
    for _ in range(5):
        core.tick([G])
    assert core.store.wrapups(G) == [] and core.store.load_party(G, "❖1") is None and purse(core, P1) == had


# --- found in review -------------------------------------------------------------------------------------------
def test_nothing_else_starts_while_a_thread_opens(core):
    campaign(core, P1, P2)
    core.command(G, P2, "here")
    n = post(core, "solo")
    out = join(core, P1, n)
    assert "Kaito is on a quest" in texts(core.command(G, P1, "session_start"))
    core.command(G, P1, "party_invite", invitee=P3)
    other = post(core, "solo", title="The Cart")
    join(core, P3, other)
    session(core, "Lanterns", (P2,))
    assert "You're on a quest" in texts(core.command(G, P3, "party_join", name="Lanterns"))
    opened(core, out)                       # and one that got in all the same sends the quest back to the board
    assert status(core, n)[0] == "open" and core.store.load_session(G, "❖1") is None
    assert quest_group(core.store, G, P1) is None


def test_no_duel_to_the_death_while_a_thread_opens(core):
    from isekai_dm.bot import BotError, duels
    n = post(core, "solo")
    join(core, P1, n)
    now = core.clock()
    core.store.save_duel(G, {"id": "1", "status": "approved", "players": {P1: "Kaito", P2: "Mira"}, "ready": {}, "at": now,
                             "approved_at": now, "decided": now, "reason": "x", "lethal": True, "thread": "d"})
    with pytest.raises(BotError, match="quest"):
        duels.press_ready(core.store, G, "1", P1, now)


@pytest.mark.real_party
def test_one_left_in_a_fight_can_play_it_out(core, clock):
    campaign(core, P1, P2)
    core.command(G, P2, "here")
    core.command(G, P1, "session_start")
    fight(core, name="Lanterns")
    f = load_fight(core.store, G, "Lanterns", clock())
    f.enc.combatants["Kaito"].hp = 0
    save_fight(core.store, G, f)
    core.store.delete_session(G, "Lanterns")
    core.command(G, P2, "party_leave")
    assert "Session started" in texts(core.command(G, P1, "session_start"))


def test_retiring_while_waiting(core, clock):
    n = post(core)
    join(core, P1, n)
    join(core, P2, n)
    out = core.button(G, P2, f"isekai:retire:{G}:{P2}:yes:Mira")
    assert out[-1].board == n and "Here: Kaito" in out[-1].text and "Mira" not in out[-1].text
    core.button(G, P1, f"isekai:retire:{G}:{P1}:yes:Kaito")
    assert core.store.load_party(G, "❖1") is None
    clock.t += 15 * 86400
    core.command(G, P3, "quest_board")
    assert status(core, n) == ("ended", "expired")


def test_retiring_while_the_thread_opens(core):
    n = post(core, "solo")
    out = join(core, P1, n)
    core.button(G, P1, f"isekai:retire:{G}:{P1}:yes:Kaito")
    opened(core, out)
    assert status(core, n)[0] == "open" and core.store.load_party(G, "❖1") is None


def test_dying_while_waiting(core):
    n = post(core)
    join(core, P1, n)
    campaign(core, P1, P2)
    fight(core, name="Lanterns")
    out = lose(core, "Lanterns", dead=(P1,))
    assert core.store.load_party(G, "❖1") is None and [r.board for r in out if r.board] == [n]


def test_a_new_character_inherits_nothing(core):
    on(core, P1, P2)
    say(core, P2, "I look around.", times=2)
    core.button(G, P2, f"isekai:retire:{G}:{P2}:yes:Mira")
    core.command(G, P2, "pregen", name="Mei")
    win(core)
    got = account(journals=[{"character": "Mei", "journal": "Mei stilled the bell."}, *account()["journals"]],
                  leads=[{"character": "Mei", "kind": "rival", "text": "He hates Mei."}, *account()["leads"]])
    write_up(core, json_result(got, SMALL))
    asked = core.dm.client.requests[0].messages[0]["content"]
    assert "Mei" not in asked and "Mira: I look around." in asked
    assert core.store.load_journal(G, "Mei") is None and load_profile(core.store, G, "Mei")["leads"] == []
    assert core.store.load_journal(G, "Kaito")
