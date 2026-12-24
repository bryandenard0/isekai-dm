"""/admin setup: the bot builds its own category, channels and admin role, with fakes (no network)."""
import asyncio
from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord")

from isekai_dm.bot.config import Settings
from isekai_dm.bot.discord_app import can_run_setup, setup_server


class FakeRole:
    def __init__(self, name):
        self.name = name


class FakeCategory:
    def __init__(self, name):
        self.name = name


class FakeText:
    def __init__(self, name, category=None, topic=None, overwrites=None):
        self.name, self.category, self.topic, self.overwrites = name, category, topic, overwrites or {}


class FakeMember:
    def __init__(self, uid, roles=(), manage_guild=False):
        self.id, self.roles, self.added = uid, list(roles), []
        self.guild_permissions = SimpleNamespace(manage_guild=manage_guild, administrator=False)

    async def add_roles(self, role, reason=None):
        self.roles.append(role)
        self.added.append(role.name)


class FakeGuild:
    def __init__(self, owner_id=1, channels=(), roles=(), forbid=False):
        self.owner_id, self.text_channels, self.roles = owner_id, list(channels), list(roles)
        self.categories, self.default_role, self.me, self.forbid = [], FakeRole("@everyone"), FakeMember(99), forbid

    def _check(self):
        if self.forbid:
            raise discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Missing Permissions")

    async def create_role(self, name, reason=None):
        self._check()
        role = FakeRole(name)
        self.roles.append(role)
        return role

    async def create_category(self, name, reason=None):
        self._check()
        cat = FakeCategory(name)
        self.categories.append(cat)
        return cat

    async def create_text_channel(self, name, category=None, topic=None, overwrites=None, reason=None):
        self._check()
        ch = FakeText(name, category, topic, overwrites)
        self.text_channels.append(ch)
        return ch


SETTINGS = Settings(void_channel="white-void")


def _run(guild, member, settings=SETTINGS):
    return asyncio.run(setup_server(guild, member, settings))


def test_setup_builds_the_category_channels_and_role():
    guild, owner = FakeGuild(), FakeMember(1)
    report = _run(guild, owner)
    [cat] = guild.categories
    assert cat.name == "Isekai"
    assert [(c.name, c.category) for c in guild.text_channels] == [
        ("adventures", cat), ("adventurers-guild", cat), ("white-void", cat), ("party-finder", cat), ("isekai-admin", cat)]
    assert [r.name for r in guild.roles] == ["isekai-admin"] and owner.added == ["isekai-admin"]
    assert "Created" in report and "#party-finder" in report and "#white-void" in report


def test_the_admin_channel_is_hidden_and_thread_channels_take_no_loose_messages():
    guild, owner = FakeGuild(), FakeMember(1)
    _run(guild, owner)
    by = {c.name: c for c in guild.text_channels}
    admin_role = guild.roles[0]
    hidden = by["isekai-admin"].overwrites
    assert hidden[guild.default_role].view_channel is False
    assert hidden[admin_role].view_channel is True and hidden[guild.me].view_channel is True
    for name in ("adventures", "adventurers-guild", "white-void"):
        ow = by[name].overwrites[guild.default_role]
        assert ow.send_messages is False and ow.send_messages_in_threads is True
        assert by[name].overwrites[guild.me].send_messages is True
    assert guild.default_role not in by["party-finder"].overwrites     # anyone can post looking for a party
    assert "party" in by["party-finder"].topic.lower()


def test_setup_leaves_what_already_exists():
    guild = FakeGuild(channels=[FakeText("adventures")], roles=[FakeRole("isekai-admin")])
    owner = FakeMember(1, roles=[guild.roles[0]])
    report = _run(guild, owner)
    assert [c.name for c in guild.text_channels].count("adventures") == 1
    assert len(guild.roles) == 1 and owner.added == []
    assert "#adventurers-guild" in report.split("Already there")[0]           # an older server gains the new one
    assert "Already there: role isekai-admin, #adventures." in report
    again = _run(guild, owner)
    assert "Created" not in again                                       # running it twice changes nothing


def test_without_a_void_channel_setting_it_makes_no_white_void():
    guild = FakeGuild()
    _run(guild, FakeMember(1), Settings())
    assert [c.name for c in guild.text_channels] == ["adventures", "adventurers-guild", "party-finder", "isekai-admin"]


def test_missing_permissions_are_named():
    report = _run(FakeGuild(forbid=True), FakeMember(1))
    assert "Manage Channels" in report and "Manage Roles" in report


def test_who_can_run_setup():
    guild = FakeGuild(owner_id=1)
    assert can_run_setup(guild, FakeMember(1), SETTINGS)                       # the owner
    assert can_run_setup(guild, FakeMember(2, manage_guild=True), SETTINGS)    # Manage Server
    assert can_run_setup(guild, FakeMember(3, roles=[FakeRole("isekai-admin")]), SETTINGS)
    assert not can_run_setup(guild, FakeMember(4), SETTINGS)


def test_the_party_finder_channel_setting():
    assert Settings().party_finder_channel == "party-finder"
    assert Settings.from_env({"PARTY_FINDER_CHANNEL": "lfg"}).party_finder_channel == "lfg"
