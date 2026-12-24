"""Tickets in Discord (Plan 17b): the form, the private thread, the admins' notice and closing, with fakes."""
import asyncio
import random
from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord")

import test_bot_discord as desk

from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.discord_app import CoreButton, IsekaiBot, TicketForm, run_command
from isekai_dm.bot.store import SqliteStore

WORDS = "The goblin king ate my sword. @everyone <@99>"
ERROR = SimpleNamespace(status=403, reason="No")


class Thread(desk.FakeChannel):
    def __init__(self, cid, name):
        super().__init__(cid, name)
        self.mentions, self.edits, self.deleted, self.broken = [], [], False, None

    async def send(self, content, view=None, allowed_mentions=None):
        if self.broken == "send":
            raise discord.Forbidden(ERROR, "no")
        if self.broken == "network":
            raise ConnectionResetError("gone")
        self.mentions.append(allowed_mentions)
        return await super().send(content, view=view)

    async def edit(self, **changes):
        if self.broken == "edit":
            raise discord.Forbidden(ERROR, "no")
        self.edits.append(changes)

    async def delete(self):
        self.deleted = True


class Tickets(desk.FakeChannel):
    """#tickets: its threads are known to the client."""
    def __init__(self, client, broken=None):
        super().__init__(20, "tickets")
        self.client, self.broken, self.made = client, broken, []

    async def create_thread(self, name, type=None, auto_archive_duration=None, invitable=True):
        if self.broken == "create":
            raise discord.Forbidden(ERROR, "no")
        t = Thread(3000 + len(self.made), name)
        t.type, t.invitable, t.broken = type, invitable, self.broken
        self.made.append(t)
        self.client.channels[t.id] = t
        return t


class World:
    def __init__(self, srd, broken=None, admins=True, tickets=True):
        self.core = BotCore(SqliteStore(), srd, Settings(), clock=lambda: 5000.0, rng=random.Random(1))
        self.client = desk.FakeClient(self.core)
        self.tickets, self.admins = Tickets(self.client, broken), desk.FakeChannel(30, "isekai-admin")
        self.channels = [c for c, there in ((self.tickets, tickets), (self.admins, admins)) if there]

    def interaction(self, user=3, channel=20, roles=()):
        i = desk.interaction(user=user, channels=self.channels, client=self.client, roles=roles)
        i.channel_id, i.forms = channel, []

        async def send_modal(form):
            i.response._done = True
            i.forms.append(form)

        async def defer(ephemeral=False, thinking=False):
            i.response._done = True
            i.sent.append(("defer", None, ephemeral))
        i.response.send_modal, i.response.defer = send_modal, defer
        return i

    def press(self, custom_id, **kw):
        async def go():
            i = self.interaction(**kw)
            match = CoreButton.__discord_ui_compiled_template__.fullmatch(custom_id)
            await (await CoreButton.from_custom_id(i, discord.ui.Button(custom_id=custom_id), match)).callback(i)
            return i
        return asyncio.run(go())

    def send(self, text=WORDS, kind="broken", **kw):
        async def go():
            i = self.interaction(**kw)
            form = TicketForm(self.core, kind)
            form.words._value = text
            await form.on_submit(i)
            return i
        return asyncio.run(go())


@pytest.fixture
def world(srd):
    return World(srd)


@pytest.mark.parametrize("kind", ["broken", "rules", "story", "private"])
def test_the_form(world, kind):
    i = world.press(f"isekai:ticket:7:open:{kind}")               # by its id alone, so it works after a restart
    [form] = i.forms
    assert form.kind == kind and form.words.max_length == 1000 and form.words.required and i.sent == []
    i = world.send("  \n ", kind)
    assert i.sent[0][2] is True and "few words" in i.sent[0][1] and world.core.store.tickets("7") == []


def test_the_private_thread(world):
    i = world.send()
    [t] = world.tickets.made
    assert t.type is discord.ChannelType.private_thread and t.invitable is False and t.users == [3]
    assert t.name == "🎫 Ticket 1 · Something's broken"
    assert t.sent[0] == WORDS and t.sent[1].startswith("🎫 Ticket 1") and t.views[1].children[0].label == "Close"
    assert t.mentions[0].everyone is False and t.mentions[0].users is False       # a mention would add its owner
    assert i.sent[0] == ("defer", None, True) and i.sent[-1] == ("followup", f"Your ticket is open: <#{t.id}>", True)


@pytest.mark.parametrize("kind", ["broken", "private"])
def test_the_notice(world, kind):
    world.send(kind=kind)
    [notice] = world.admins.sent
    assert "goblin" not in notice and "<#3000>" in notice and "<@3>" in notice
    assert world.core.store.load_ticket("7", "1")["notice"] == "500"


def test_close_in_discord(world):
    world.send()
    [t] = world.tickets.made
    no = world.press("isekai:ticket:7:close:1", user=4, channel=t.id)
    assert "Only" in no.sent[0][1] and t.edits == []
    i = world.press("isekai:ticket:7:close:1", user=4, channel=t.id, roles=["isekai-admin"])
    assert i.sent[0][0] == "edit" and i.sent[0][2] is None                              # the button goes
    assert i.sent[1] == ("followup", "🔒 <@4> closed this ticket.", False)
    assert t.edits == [{"locked": True, "archived": True}]
    assert world.admins.messages[500].content.startswith("✅ Ticket 1") and len(world.admins.sent) == 1


def test_close_by_command(world):
    world.send()
    i = world.interaction(channel=3000)
    asyncio.run(run_command(world.core, i, "ticket_close", thread="3000", number=None, admin=False))
    assert i.sent == [("response", "🔒 <@3> closed this ticket.", False)] and world.tickets.made[0].edits


def test_closing_when_the_thread_or_the_notice_is_gone(world):
    world.send()
    del world.client.channels[3000]

    async def gone(_id):
        raise discord.NotFound(ERROR, "gone")
    world.client.fetch_channel = world.admins.fetch_message = gone
    i = world.interaction(roles=["isekai-admin"])
    asyncio.run(run_command(world.core, i, "ticket_close", thread="20", number=1, admin=True))
    assert i.sent == [("response", "Ticket 1 is closed.", True)]
    assert world.core.store.load_ticket("7", "1")["status"] == "closed"


def test_a_notice_that_cant_be_edited_doesnt_stop_the_closing(world):
    world.send()

    async def forbidden(_id):
        raise discord.Forbidden(ERROR, "no")
    world.admins.fetch_message = forbidden
    world.press("isekai:ticket:7:close:1", channel=3000)
    assert world.tickets.made[0].edits == [{"locked": True, "archived": True}]


def test_an_answer_that_fails_doesnt_stop_the_closing(world):
    world.send()

    async def go():
        i = world.interaction(channel=3000)

        async def late(*_a, **_kw):
            raise discord.NotFound(ERROR, "Unknown interaction")
        i.response.edit_message = i.response.send_message = i.followup.send = late
        await run_command(world.core, i, "ticket_close", thread="3000", number=None, admin=False)
    asyncio.run(go())
    assert world.tickets.made[0].edits and world.admins.messages[500].content.startswith("✅")


def test_closing_again_locks_what_wasnt(world):
    world.send()
    [t] = world.tickets.made
    t.broken = "edit"
    world.press("isekai:ticket:7:close:1", channel=3000)
    t.broken = None
    world.press("isekai:ticket:7:close:1", channel=3000)
    assert t.edits == [{"locked": True, "archived": True}]


def test_a_deleted_thread(world):
    world.send()
    bot = IsekaiBot(world.core, Settings())
    bot.get_guild = lambda _id: SimpleNamespace(id=7, text_channels=world.channels)
    asyncio.run(bot.on_raw_thread_delete(SimpleNamespace(guild_id=7, thread_id=3000)))
    assert world.admins.messages[500].content.endswith("Closed: its thread was deleted.")


def test_a_thread_that_cant_be_locked(world):
    world.send()
    world.tickets.made[0].broken = "edit"
    i = world.press("isekai:ticket:7:close:1", channel=3000)
    assert "Manage Threads" in i.sent[-1][1] and i.sent[-1][2] is True


@pytest.mark.parametrize("broken", ["create", "send", "network"])
def test_a_thread_that_fails(srd, broken):
    world = World(srd, broken)
    i = world.send()
    assert world.core.store.tickets("7") == [] and world.admins.sent == [] and all(t.deleted for t in world.tickets.made)
    assert WORDS in i.sent[-1][1] and i.sent[-1][2] is True                    # what they wrote isn't lost


def test_a_fourth_ticket_gives_the_words_back(world):
    for _ in range(3):
        world.send()
    i = world.send()
    assert "3 tickets open" in i.sent[-1][1] and WORDS in i.sent[-1][1] and len(world.tickets.made) == 3


def test_no_channel(srd):
    world = World(srd, tickets=False)
    i = world.interaction()
    asyncio.run(run_command(world.core, i, "ticket_open", kind="broken"))
    assert i.forms == [] and "/admin setup" in i.sent[0][1]


def test_no_admin_channel(srd):
    i = World(srd, admins=False).send()
    assert "Your ticket is open" in i.sent[-1][1] and "couldn't tell the admins" in i.sent[-1][1]


def test_the_commands(world):
    tree = IsekaiBot(world.core, Settings()).tree
    opening = next(c for c in tree.get_command("ticket").commands if c.name == "open")
    assert [c.value for c in opening.parameters[0].choices] == ["broken", "rules", "story", "private"]


def test_the_words_are_not_logged(world, caplog):
    caplog.set_level("DEBUG")
    world.send()
    World(world.core.srd, "send").send()
    assert "goblin" not in caplog.text
