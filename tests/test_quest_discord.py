"""The quest board in Discord (Plan 17): its posts, its buttons and its threads. No network, no token."""
import asyncio
from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord")

import raidkit
import test_quest_play as play
from raidkit import RAIDERS
from test_bot_discord import FakeChannel, FakeClient, FakeMessage, interaction
from test_quest_play import P1, P2, P3, G, join, post, status, texts

from isekai_dm.bot.config import Settings
from isekai_dm.bot.discord_app import CoreButton, IsekaiBot, post_replies, run_command, tick_once

core, clock = play.core, play.clock              # its fixtures


class Guild(FakeChannel):
    """The guild's channel, where a deleted message can't be found."""

    async def fetch_message(self, mid):
        if mid not in self.messages:
            raise discord.NotFound(SimpleNamespace(status=404, reason="gone"), "Unknown Message")
        return self.messages[mid]


class Client(FakeClient):
    def __init__(self, core, *channels):
        super().__init__(core, channels)
        self.guild = SimpleNamespace(id=G, text_channels=list(channels))

    def get_guild(self, _id):
        return self.guild

    def get_channel(self, cid):
        made = [t for c in self.channels.values() for t in getattr(c, "made", [])]
        return self.channels.get(cid) or next((t for t in made if t.id == cid), None)


@pytest.fixture
def board():
    return Guild(3, "adventurers-guild")


def run(core, user, command, *channels, client=None, roles=(), **args):
    i = interaction(user=int(user), guild=int(G), channels=channels, roles=roles, client=client or Client(core, *channels))
    asyncio.run(run_command(core, i, command, **args))
    return i


def press(core, user, custom_id, *channels, message=None):
    i = interaction(user=int(user), guild=int(G), channels=channels, client=Client(core, *channels), message=message)
    i.client.core = core
    asyncio.run(CoreButton(discord.ui.Button(custom_id=custom_id)).callback(i))
    return i


def labels(message):
    return [b.label for b in message.view.children] if message.view else []


def put_up(core, client, *ids):
    asyncio.run(post_replies(client, [core.quest_post(G, n) for n in ids]))


def test_a_post(core, board):
    hard, safe, deadly = post(core, difficulty="hard"), post(core, "solo", title="B"), post(core, "solo", "deadly", title="C")
    put_up(core, Client(core, board), hard, safe, deadly)
    one, two, three = board.sent
    assert "Adventure · Hard · 0 of 4 here · 2 can start" in one and "You can die here" in one
    assert "Old Wen, Saltmere: A bell rings" in one and "brother" not in one + two + three and "Silence" not in one
    assert "You can't die here" in two and "Solo · Normal · 1 player" in two
    assert "☠ Solo · Deadly" in three and "You can die here" in three
    assert all(len(t) < 2000 for t in board.sent) and labels(board.messages[500]) == ["Join"]
    assert core.store.load_quest(G, hard)["message"] == "500"


def test_the_longest_post_fits(core, board):
    from isekai_dm.bot.quests import add_quest
    q = add_quest(core.store, G, {"kind": "adventure", "difficulty": "hard", **{k: "Wwwwwwwwwwwwwwwwwwwwwwww " * 60 for k in
                                  ("title", "giver", "place", "hook", "goal", "secret")}}, "admin:1", 1.0)
    assert len(core.quest_post(G, q["id"]).text) < 2000


def test_join_and_start_by_button(core, board):
    n = post(core)
    put_up(core, Client(core, board), n)
    message = board.messages[500]
    i = press(core, P1, f"isekai:quest:{G}:{n}:join", board)
    assert i.sent[0][0] == "response" and "You're in" in i.sent[0][1] and i.sent[0][2]
    assert "Here: Kaito" in message.content and labels(message) == ["Join"]
    press(core, P2, f"isekai:quest:{G}:{n}:join", board)
    assert labels(message) == ["Join", "Start"]
    run(core, P2, "quest_leave", board)
    assert labels(message) == ["Join"]
    run(core, P2, "quest_take", board, name="the bell")
    press(core, P2, f"isekai:quest:{G}:{n}:start", board)
    [(name, kind)] = board.threads
    assert name == "The Bell" and kind == discord.ChannelType.public_thread and status(core, n)[0] == "on"
    assert "<@101> <@102>" in board.made[0].sent[0]
    assert "Taken by Kaito, Mira" in message.content and message.view is None and len(board.sent) == 1


def test_the_button_after_a_restart(core, board):
    n = post(core, "solo")
    bot = IsekaiBot(core, Settings())
    assert CoreButton.__discord_ui_compiled_template__.fullmatch(core.quest_post(G, n).buttons[0].custom_id)
    assert "quest" in {c.name for c in bot.tree.get_commands()}


def test_deadly_in_discord(core, board):
    n = post(core, "solo", "deadly")
    i = press(core, P1, f"isekai:quest:{G}:{n}:join", board)
    assert "for good" in i.sent[0][1] and board.threads == []
    ask = FakeMessage(9, i.sent[0][1], None)
    i = press(core, P1, f"isekai:quest:{G}:{n}:sure:{P1}", board, message=ask)
    assert i.sent[0][0] == "edit" and len(board.threads) == 1 and status(core, n)[0] == "on"


def test_no_channel(core):
    adventures = FakeChannel(1, "adventures")
    n = post(core, "solo")
    run(core, P1, "quest_take", adventures, name="The Bell")
    assert [t[0] for t in adventures.threads] == ["The Bell"] and status(core, n)[0] == "on"


def test_no_thread(core, board):
    n = post(core, "solo")

    async def refuse(**_kw):
        raise discord.Forbidden(SimpleNamespace(status=403, reason="no"), "Missing Permissions")
    board.create_thread = refuse
    i = run(core, P1, "quest_take", board, name="The Bell")
    assert "couldn't open a thread" in i.sent[-1][1] and status(core, n)[0] == "open"
    i = run(core, P2, "quest_take", name="The Bell")                 # no channel at all
    assert "couldn't open a thread" in i.sent[-1][1] and status(core, n)[0] == "open"


def test_a_deleted_post(core, board):
    n = post(core)
    client = Client(core, board)
    put_up(core, client, n)
    board.messages.clear()
    run(core, P1, "quest_take", board, name="The Bell")
    assert len(board.sent) == 2 and "Here: Kaito" in board.sent[1]
    board.messages.clear()
    core.command(G, P1, "admin_quest_remove", is_admin=True, name="The Bell")
    put_up(core, client, n)
    assert len(board.sent) == 2                                      # an ended quest isn't posted again


def test_trouble_with_a_post_stops_nothing(core, board):
    async def refuse(*_a, **_kw):
        raise discord.Forbidden(SimpleNamespace(status=403, reason="no"), "Missing Access")
    board.send = refuse
    n = post(core)
    i = run(core, P1, "quest_take", board, name="The Bell")
    assert "You're in" in i.sent[0][1] and status(core, n)[0] == "open"


def test_admin_quests(core, board):
    from isekai_dm.bot.quests import wanted
    text = {"title": "The Lamp", "kind": "adventure", "difficulty": "easy", "giver": "Old Wen", "place": "Saltmere",
            "hook": "A lamp goes out.", "goal": "Light it.", "secret": "Moths."}
    assert "admin" in run(core, P1, "admin_quest_add", board, **text).sent[0][1].lower() and board.sent == []
    before = len(wanted(core.store, G, core.clock()))
    run(core, P1, "admin_quest_add", board, roles=["isekai-admin"], **text)
    assert "The Lamp" in board.sent[0] and core.dm.client.requests == []
    assert len(wanted(core.store, G, core.clock())) == before == 9
    refused = run(core, P1, "admin_quest_add", board, roles=["isekai-admin"], **{**text, "title": "X", "difficulty": "deadly"})
    assert "easy, normal, hard" in refused.sent[0][1]
    assert core.quest_choices(G, "lam") == ["The Lamp"]
    join(core, P1, "1")
    join(core, P2, "1")
    core.command(G, P1, "quest_start")
    assert "being played" in texts(core.command(G, P1, "admin_quest_remove", is_admin=True, name="the lamp"))


def test_first_look_answers_in_time(core, board):
    from test_ai_quests import full, written

    from isekai_dm.ai.client import ScriptedClient
    core.dm.client = ScriptedClient([written(full())])
    client = Client(core, board)
    i = run(core, P3, "quest_board", board, client=client)
    assert "being written" in i.sent[0][1] and i.sent[0][2] and core.dm.client.requests == [] and board.sent == []
    asyncio.run(post_replies(client, core.tick([G])))
    assert len(board.sent) == 9 and all(q["message"] for q in core.store.quests(G))
    assert "Quest 1" in run(core, P3, "quest_board", board).sent[0][1]


def test_the_channel_comes_later(core, board):
    n, taken = post(core), post(core, "solo", title="The Cart")
    run(core, P1, "quest_board", FakeChannel(1, "adventures"))
    join(core, P2, n)
    run(core, P1, "quest_board", board)
    assert len(board.sent) == 2 and "Here: Mira" in board.sent[0]
    board.messages.clear()                                           # the channel was deleted and made again
    run(core, P1, "quest_board", board)
    assert len(board.sent) == 4 and core.store.load_quest(G, taken)["message"] in {str(m) for m in board.messages}
    edits = []
    for m in board.messages.values():
        m.edit = lambda **kw: edits.append(kw)
    run(core, P1, "quest_board", board)
    assert len(board.sent) == 4 and edits == []                      # nothing has changed, so nothing is sent


def test_two_updates_make_one_post(core, board):
    n, send = post(core), board.send

    async def slow(*a, **kw):
        await asyncio.sleep(0.01)
        return await send(*a, **kw)
    board.send = slow
    client = Client(core, board)

    async def both():
        await asyncio.gather(*(post_replies(client, [core.quest_post(G, n)]) for _ in range(2)))
    asyncio.run(both())
    assert len(board.sent) == 1


# --- raids (Plan 18) ---------------------------------------------------------------------------------------------
ADMIN = ["isekai-admin"]


class Hall(Guild):
    """A channel that remembers whom each new message may ping."""

    def __init__(self, cid, name="adventurers-guild"):
        super().__init__(cid, name)
        self.pings = []

    async def send(self, content, view=None, file=None, allowed_mentions=None):
        self.pings.append(allowed_mentions)
        return await super().send(content, view=view, file=file)


@pytest.fixture
def raiders(srd, clock, lin, fen):
    return raidkit.core.__wrapped__(srd, clock, lin, fen)


@pytest.fixture
def hall():
    return Hall(3)


def on_call(core, hall, count=5):
    """A raid of this many, called by the first of them; its post is message 500 and the call's is 501."""
    n = raidkit.raid(core)
    put_up(core, Client(core, hall), n)
    for p in RAIDERS[:count]:
        press(core, p, f"isekai:quest:{G}:{n}:sure:{p}", hall, message=FakeMessage(9, "?", None))
    press(core, RAIDERS[0], f"isekai:quest:{G}:{n}:call", hall)
    return n


def test_a_raid_post(raiders, hall):
    n = raidkit.raid(raiders)
    put_up(raiders, Client(raiders, hall), n)
    [said] = hall.sent
    assert "⚔️ Raid · 0 of 8 here · 5 can start" in said and "👑 Old Grist" in said
    assert "You can die here only if the whole raid falls (a house rule)." in said and "brother" not in said
    assert labels(hall.messages[500]) == ["Join"]


def test_im_sure(raiders, hall):
    n = raidkit.raid(raiders)
    i = press(raiders, RAIDERS[0], f"isekai:quest:{G}:{n}:join", hall)
    assert "whole raid falls" in i.sent[0][1] and i.sent[0][2] and raidkit.members(raiders, n) == []
    ask = FakeMessage(9, i.sent[0][1], None)
    i = press(raiders, RAIDERS[0], f"isekai:quest:{G}:{n}:sure:{RAIDERS[0]}", hall, message=ask)
    assert i.sent[0][0] == "edit" and "1 of 8" in i.sent[0][1] and raidkit.members(raiders, n) == [RAIDERS[0]]


def test_the_buttons_come_and_go(raiders, hall):
    n = raidkit.raid(raiders)
    put_up(raiders, Client(raiders, hall), n)
    message, seen = hall.messages[500], []
    for p in RAIDERS[:5]:
        press(raiders, p, f"isekai:quest:{G}:{n}:sure:{p}", hall, message=FakeMessage(9, "?", None))
        seen.append(labels(message))
    assert seen == [["Join", "Leave"]] * 4 + [["Join", "Leave", "Call everyone"]]
    assert message.view.children[2].custom_id == f"isekai:quest:{G}:{n}:call"
    press(raiders, RAIDERS[4], f"isekai:quest:{G}:{n}:leave", hall)
    assert labels(message) == ["Join", "Leave"]
    for p in RAIDERS[:4]:
        press(raiders, p, f"isekai:quest:{G}:{n}:leave", hall)
    assert labels(message) == ["Join"] and len(hall.sent) == 1


def test_the_call_pings(raiders, hall):
    n = on_call(raiders, hall)
    assert len(hall.sent) == 2
    call = hall.messages[501]
    assert all(f"<@{p}>" in hall.sent[1] for p in RAIDERS[1:5]) and f"<@{RAIDERS[5]}>" not in hall.sent[1]
    may = hall.pings[1]
    assert may.users and not may.everyone and not may.roles and labels(call) == ["I'm here"]
    press(raiders, RAIDERS[1], f"isekai:quest:{G}:{n}:here", hall)
    assert len(hall.sent) == 2 and "Here: Kaito and Mira (2 of 5)" in call.content
    for p in RAIDERS[2:5]:
        press(raiders, p, f"isekai:quest:{G}:{n}:here", hall)
    assert "set out" in call.content and labels(call) == [] and len(hall.sent) == 2
    assert [t[0] for t in hall.threads] == ["The Quarry King"] and status(raiders, n)[0] == "on"


def test_the_call_without_a_channel(raiders):
    adventures = Hall(1, "adventures")
    n = on_call(raiders, adventures)
    assert len(adventures.sent) == 1 and "calls the raid" in adventures.sent[0]
    on_call_2 = press(raiders, RAIDERS[1], f"isekai:quest:{G}:{n}:here")         # and with no channel at all
    assert "You're here" in on_call_2.sent[0][1]


def test_the_call_after_a_restart(raiders, hall, srd, clock):
    from isekai_dm.bot.core import BotCore
    n = on_call(raiders, hall, 6)
    again = BotCore(raiders.store, srd, Settings(), clock=clock, rng=raiders.rng, primer="x", client=raiders.dm.client)
    for p in RAIDERS[1:5]:
        press(again, p, f"isekai:quest:{G}:{n}:here", hall)
    assert status(again, n)[0] == "open"
    clock.t += 900
    client = Client(again, hall)
    asyncio.run(tick_once(client, [G]))                              # no one presses: the clock settles it
    assert "without Mei" in hall.messages[501].content and len(hall.sent) == 2
    assert [t[0] for t in hall.threads] == ["The Quarry King"] and status(again, n)[0] == "on"
    assert "<@101>" in hall.made[0].sent[0]


def test_the_clock_settles_it_but_no_thread(raiders, hall, clock):
    n = on_call(raiders, hall, 6)
    for p in RAIDERS[1:5]:
        press(raiders, p, f"isekai:quest:{G}:{n}:here", hall)

    async def refuse(**_kw):
        raise discord.Forbidden(SimpleNamespace(status=403, reason="no"), "Missing Permissions")
    hall.create_thread = refuse
    clock.t += 900
    asyncio.run(tick_once(Client(raiders, hall), [G]))
    assert status(raiders, n)[0] == "open" and "couldn't open a thread" in hall.messages[501].content
    assert len(raidkit.members(raiders, n)) == 6 and labels(hall.messages[500]) == ["Join", "Leave", "Call everyone"]


def test_the_call_was_deleted(raiders, hall):
    n = on_call(raiders, hall)
    del hall.messages[501]
    hall.messages[777] = None                                        # so that the next one has a number of its own
    press(raiders, RAIDERS[1], f"isekai:quest:{G}:{n}:here", hall)
    assert len(hall.sent) == 3 and "(2 of 5)" in hall.sent[2] and not hall.pings[2].users


def test_trouble_with_the_call(raiders, hall):
    async def refuse(*_a, **_kw):
        raise discord.Forbidden(SimpleNamespace(status=403, reason="no"), "Missing Access")
    hall.send = refuse
    n = raidkit.seated(raiders, 5)
    i = press(raiders, RAIDERS[0], f"isekai:quest:{G}:{n}:call", hall)
    assert "called the raid" in i.sent[0][1] and raidkit.group_of(raiders, n)["call"]


def test_quest_board(raiders, hall):
    n = raidkit.seated(raiders, 2)
    said = texts(raiders.command(G, RAIDERS[0], "quest_board"))
    assert "The Quarry King" in said and "You have a seat in the raid **The Quarry King**" in said
    other = post(raiders)
    join(raiders, RAIDERS[0], other)
    said = texts(raiders.command(G, RAIDERS[0], "quest_board"))
    assert "Your quest: **The Bell**" in said and "seat in the raid **The Quarry King**" in said
    assert "seat in the raid" not in texts(raiders.command(G, RAIDERS[3], "quest_board"))
    assert raidkit.members(raiders, n) == list(RAIDERS[:2])


def test_admin_raid(raiders, hall):
    text = {**raidkit.raid_text(), "kind": "raid", "difficulty": "hard", "boss": "giant"}

    def add(**more):
        return run(raiders, RAIDERS[0], "admin_quest_add", hall, roles=ADMIN, **{**text, **more}).sent[0][1]
    assert "boss is one of" in add(boss=None) and "boss is one of" in add(boss="dragon")
    assert "boss's name" in add(boss_name=None) and "raid is hard" in add(difficulty="easy") and hall.sent == []
    assert "is on the board" in add() and "Old Grist" in hall.sent[0]
    assert "one raid at a time" in add(title="Another") and len(hall.sent) == 1


def test_the_admin_command_takes_a_boss(raiders):
    tree = IsekaiBot(raiders, Settings()).tree
    admin = next(c for c in tree.get_commands() if c.name == "admin")
    add = admin.get_command("quest").get_command("add")
    found = {p.name: p for p in add.parameters}
    assert [c.value for c in found["boss"].choices] == ["giant", "beast", "undead", "deep", "outlaw"]
    assert not found["boss"].required and not found["boss_name"].required
    assert "raid" in [c.value for c in found["kind"].choices]


def test_long_rounds(raiders):
    n = raidkit.under_way(raiders, 8)
    f = raidkit.start_fight(raiders.srd, raiders.store, G, f"❖{n}", {**raidkit.GUARDS, "enemies": [
        {"monster": "Bandit", "count": 6, "squares": [f"{c}5" for c in "ABCDEF"]}]}, raiders.rng, raiders.clock(),
        players=set(RAIDERS))
    assert len(f.enc.combatants) == 14
    raiders._round_prompt(G, f"❖{n}", "t1")
    longest = 0
    for _ in range(4):
        raiders.clock.t += 121
        out = raiders.tick([G])
        longest = max(longest, sum(len(r.text) for r in out))
        assert all(len(r.text) <= 2000 for r in out)
    assert longest > 2000                                            # so it had to be split
