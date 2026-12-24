"""The quest board in Discord (Plan 17): its posts, its buttons and its threads. No network, no token."""
import asyncio
from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord")

import test_quest_play as play
from test_bot_discord import FakeChannel, FakeClient, FakeMessage, interaction
from test_quest_play import P1, P2, P3, G, join, post, status, texts

from isekai_dm.bot.config import Settings
from isekai_dm.bot.discord_app import CoreButton, IsekaiBot, post_replies, run_command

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
