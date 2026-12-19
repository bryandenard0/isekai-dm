"""The discord.py adapter, with fakes: no network, no token."""
import asyncio
import random
from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord")

from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.discord_app import (
    IsekaiBot,
    make_intents,
    post_replies,
    run_command,
    send_replies,
)
from isekai_dm.bot.store import SqliteStore


class FakeResponse:
    def __init__(self, sent):
        self.sent, self._done = sent, False

    def is_done(self):
        return self._done

    async def send_message(self, content, ephemeral=False):
        self._done = True
        self.sent.append(("response", content, ephemeral))


class FakeFollowup:
    def __init__(self, sent):
        self.sent = sent

    async def send(self, content, ephemeral=False):
        self.sent.append(("followup", content, ephemeral))


class FakeChannel:
    def __init__(self, cid, name="adventures"):
        self.id, self.name, self.sent, self.threads = cid, name, [], []

    async def send(self, content):
        self.sent.append(content)

    async def create_thread(self, name, type=None, auto_archive_duration=None):
        thread = FakeChannel(1000 + len(self.threads), name)
        self.threads.append((name, type))
        return thread


def interaction(user=1, guild=7, channels=()):
    sent = []
    guild_obj = SimpleNamespace(id=guild, text_channels=list(channels))
    return SimpleNamespace(guild_id=guild, guild=guild_obj, user=SimpleNamespace(id=user),
                           response=FakeResponse(sent), followup=FakeFollowup(sent), sent=sent)


@pytest.fixture
def core(srd):
    return BotCore(SqliteStore(), srd, Settings(), clock=lambda: 0.0, rng=random.Random(1))


def test_asks_for_the_message_content_intent():
    intents = make_intents()
    assert intents.message_content and intents.guilds and intents.guild_messages


def test_the_command_tree_holds_the_5a_commands(core):
    bot = IsekaiBot(core, Settings())
    names = set()
    for cmd in bot.tree.get_commands():
        if isinstance(cmd, discord.app_commands.Group):
            names |= {f"{cmd.name} {sub.name}" for sub in cmd.commands}
        else:
            names.add(cmd.name)
    assert names == {"character pregen", "status", "party create", "party invite", "party join", "party leave",
                     "party roster", "session start", "session end", "here", "credits"}


def test_replies_map_to_response_then_followups():
    i = interaction()
    asyncio.run(send_replies(i, [Reply("one", ephemeral=True), Reply("two")]))
    assert i.sent == [("response", "one", True), ("followup", "two", False)]


def test_party_create_makes_a_public_thread_under_adventures(core):
    adventures = FakeChannel(5)
    asyncio.run(run_command(core, interaction(user=1, channels=[]), "pregen", name="Kaito"))
    i = interaction(user=1, channels=[FakeChannel(4, "general"), adventures])
    asyncio.run(run_command(core, i, "party_create", name="Lanterns"))
    assert adventures.threads == [("Lanterns", discord.ChannelType.public_thread)]
    assert core.store.load_party("7", "Lanterns")["thread"] == "1000"
    assert "Party Lanterns created" in i.sent[0][1]


def test_party_create_without_the_channel_says_so(core):
    asyncio.run(run_command(core, interaction(user=1), "pregen", name="Kaito"))
    i = interaction(user=1, channels=[FakeChannel(4, "general")])
    asyncio.run(run_command(core, i, "party_create", name="Lanterns"))
    assert "#adventures" in i.sent[-1][1] and i.sent[-1][2]


def test_unprompted_replies_post_into_their_thread():
    t9, t3 = FakeChannel(9), FakeChannel(3)
    client = SimpleNamespace(get_channel=lambda cid: {9: t9, 3: t3}.get(cid))
    asyncio.run(post_replies(client, [Reply("🎲 batch", channel="9"), Reply("🌙 paused", channel="3")]))
    assert t9.sent == ["🎲 batch"] and t3.sent == ["🌙 paused"]
