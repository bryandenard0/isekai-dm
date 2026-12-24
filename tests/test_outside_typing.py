"""Only the people in an adventure type in its thread; everyone else reads along."""
import asyncio
import random
from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord")

from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.death import leave_the_world
from isekai_dm.bot.discord_app import IsekaiBot
from isekai_dm.bot.parties import leave
from isekai_dm.bot.store import SqliteStore

THREAD = 50
ERROR = SimpleNamespace(status=403, reason="Forbidden")


class Thread:
    id, mention = THREAD, f"<#{THREAD}>"

    def __init__(self):
        self.sent = []

    async def send(self, content, delete_after=None, **_):
        self.sent.append((content, delete_after))


class Author:
    def __init__(self, uid, closed=False, manager=False, roles=(), bot=False):
        self.id, self.mention, self.bot, self.closed, self.dms = uid, f"<@{uid}>", bot, closed, []
        self.roles = [SimpleNamespace(name=r) for r in roles]
        self.guild_permissions = SimpleNamespace(manage_guild=manager, administrator=False)

    async def send(self, content, **_):
        if self.closed:
            raise discord.Forbidden(ERROR, "Cannot send messages to this user")
        self.dms.append(content)


class Message:
    def __init__(self, author, content="I open the door!", channel=None, system=False, stuck=None):
        self.author, self.content, self.channel, self.deleted = author, content, channel or Thread(), False
        self.guild = SimpleNamespace(id=7, owner_id=1000, text_channels=[SimpleNamespace(name="the-tavern", mention="<#9>")])
        self.system, self.stuck = system, stuck

    def is_system(self):
        return self.system

    async def delete(self):
        if self.stuck:
            raise self.stuck
        self.deleted = True


@pytest.fixture
def clock():
    return SimpleNamespace(now=0.0)


@pytest.fixture
def bot(srd, clock):
    store = SqliteStore()
    store.save_party("7", {"name": "The Lanterns", "leader": "1", "members": ["1", "2"], "invites": ["3"], "thread": str(THREAD)})
    return IsekaiBot(BotCore(store, srd, Settings(), clock=lambda: clock.now, rng=random.Random(1)), Settings())


def say(bot, author, **kw):
    m = Message(author, **kw)
    asyncio.run(bot.on_message(m))
    return m


def test_an_outsiders_message_is_removed_and_they_are_told_privately(bot):
    outsider = Author(3)
    m = say(bot, outsider)
    assert m.deleted and m.channel.sent == []
    [told] = outsider.dms
    assert "<#50>" in told and "<#9>" in told and "I open the door!" in told


def test_a_picture_without_words_goes_too(bot):
    assert say(bot, Author(3), content="").deleted


def test_the_party_types_freely_with_or_without_a_session(bot):
    member = Author(2)
    assert not say(bot, member).deleted and member.dms == []


@pytest.mark.parametrize("who", [Author(4, manager=True), Author(5, roles=["isekai-admin"]), Author(1000), Author(6, bot=True)])
def test_admins_and_bots_are_left_alone(bot, who):
    assert not say(bot, who).deleted


def test_other_channels_and_discords_own_notices_are_left_alone(bot):
    elsewhere = Thread()
    elsewhere.id = 51
    assert not say(bot, Author(3), channel=elsewhere).deleted
    assert not say(bot, Author(3), system=True).deleted


def test_they_are_told_once_in_a_while_but_every_message_goes(bot, clock):
    outsider = Author(3)
    assert say(bot, outsider).deleted and say(bot, outsider).deleted
    assert len(outsider.dms) == 1
    clock.now = 601.0
    say(bot, outsider)
    assert len(outsider.dms) == 2


def test_closed_dms_get_a_short_note_in_the_thread(bot):
    m = say(bot, Author(3, closed=True))
    [(text, gone_after)] = m.channel.sent
    assert m.deleted and "<@3>" in text and "I open the door!" not in text and gone_after == 10


def test_without_the_permission_nobody_is_told_it_was_removed(bot):
    outsider = Author(3)
    m = say(bot, outsider, stuck=discord.Forbidden(ERROR, "Missing Permissions"))
    assert not m.deleted and outsider.dms == [] and m.channel.sent == []


def test_a_message_already_gone_is_no_trouble(bot):
    gone = discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "Unknown Message")
    say(bot, Author(3), stuck=gone)


def test_a_long_message_fits_in_the_dm(bot):
    outsider = Author(3)
    say(bot, outsider, content="x" * 4000)
    assert len(outsider.dms[0]) <= 2000


def test_the_fallen_may_say_goodbye_but_those_who_left_may_not(bot):
    store = bot.core.store
    leave(store, "7", "2")
    assert say(bot, Author(2)).deleted
    party = store.load_party("7", "The Lanterns")
    store.save_party("7", {**party, "members": ["1", "2"]})
    leave_the_world(store, "7", "2", "Mio", 0.0, "Mio fell.")
    assert store.load_party("7", "The Lanterns")["members"] == ["1"]
    assert not say(bot, Author(2)).deleted
