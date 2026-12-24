"""/admin setup: the bot builds its own category, channels and admin role, with fakes (no network)."""
import asyncio
import itertools
import random
from dataclasses import replace
from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord")

from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.discord_app import IsekaiBot, can_run_setup, setup_server
from isekai_dm.bot.server_roles import CLASS_ROLES
from isekai_dm.bot.store import SqliteStore

IDS = itertools.count(100)
ERROR = SimpleNamespace(status=403, reason="No")


class FakeRole:
    def __init__(self, name, permissions=None, colour=None, guild=None):
        self.name, self.permissions, self.colour = name, permissions or discord.Permissions(), colour
        self.id, self.guild, self.managed = next(IDS), guild, False

    async def edit(self, permissions, reason=None):
        self.guild._check()
        self.permissions = permissions
        self.guild.edited.append(self.name)


class FakeCategory:
    def __init__(self, name, guild=None):
        self.name, self.guild = name, guild

    @property
    def text_channels(self):
        return [c for c in self.guild.text_channels if c.category is self]


class FakePost:
    def __init__(self, channel, content, view):
        self.id, self.channel, self.content, self.view, self.edits = next(IDS), channel, content, view, 0

    async def edit(self, content=None, view=None):
        self.content, self.view, self.edits = content, view, self.edits + 1

    async def delete(self):
        self.channel.posts.remove(self)


class FakeText:
    def __init__(self, name, category=None, topic=None, overwrites=None, guild=None, mute=False):
        self.name, self.category, self.topic, self.overwrites = name, category, topic, overwrites or {}
        self.id, self.posts, self.guild, self.mute = next(IDS), [], guild, mute

    async def send(self, content, view=None, allowed_mentions=None):
        if self.mute:
            raise discord.Forbidden(ERROR, "Missing Access")
        self.posts.append(FakePost(self, content, view))
        return self.posts[-1]

    async def fetch_message(self, mid):
        for p in self.posts:
            if p.id == mid:
                return p
        raise discord.NotFound(ERROR, "Unknown Message")

    def permissions_for(self, who):
        return SimpleNamespace(manage_threads=bool(self.overwrites.get(who) and self.overwrites[who].manage_threads),
                               manage_messages=self.guild.tidies)

    def overwrites_for(self, who):
        return self.overwrites.get(who) or discord.PermissionOverwrite()

    async def set_permissions(self, who, overwrite, reason=None):
        self.guild._check()
        self.overwrites[who] = overwrite

    async def move(self, beginning, offset, reason=None):
        """As discord.py does it: from what's cached, which hears of a move a moment later."""
        cached = list(self.guild.text_channels)
        cached.remove(self)
        cached.insert(offset, self)
        asyncio.get_running_loop().call_later(0.01, setattr, self.guild, "text_channels", cached)


class FakeMember:
    def __init__(self, uid, roles=(), manage_guild=False, refuses=False):
        self.id, self.roles, self.added, self.refuses = uid, list(roles), [], refuses
        self.guild_permissions = SimpleNamespace(manage_guild=manage_guild, administrator=False)

    async def add_roles(self, *roles, reason=None):
        if self.refuses:
            raise discord.Forbidden(ERROR, "Missing Permissions")
        for role in roles:
            self.roles.append(role)
            self.added.append(role.name)

    async def remove_roles(self, *roles, reason=None):
        self.roles = [r for r in self.roles if r not in roles]


class FakeGuild:
    def __init__(self, owner_id=1, channels=(), roles=(), forbid=False, members=()):
        self.id, self.owner_id, self.text_channels, self.roles = 7, owner_id, list(channels), list(roles)
        everyone = discord.Permissions(view_channel=True, send_messages=True)
        self.categories, self.default_role, self.forbid = [], FakeRole("@everyone", everyone, guild=self), forbid
        self.members, self.edited, self.tidies = list(members), [], True       # tidies: the bot has Manage Messages
        for thing in (*self.text_channels, *self.roles):
            thing.guild = self
        self.me = FakeMember(99, roles=[self.default_role, FakeRole("Isekai-DM", everyone)])

    @property
    def channels(self):
        return self.text_channels

    async def fetch_member(self, uid):
        for m in self.members:
            if m.id == uid:
                return m
        raise discord.NotFound(ERROR, "Unknown Member")

    def _check(self):
        if self.forbid:
            raise discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Missing Permissions")

    async def create_role(self, name, permissions=None, colour=None, reason=None):
        self._check()
        role = FakeRole(name, permissions, colour, self)
        self.roles.append(role)
        return role

    async def create_category(self, name, reason=None):
        self._check()
        cat = FakeCategory(name, self)
        self.categories.append(cat)
        return cat

    async def create_text_channel(self, name, category=None, topic=None, overwrites=None, reason=None):
        self._check()
        ch = FakeText(name, category, topic, overwrites, self)
        self.text_channels.append(ch)
        return ch


SETTINGS = Settings(void_channel="white-void")
GREETERS = ["welcome-to-aetheris", "faq", "commands", "tickets", "patch-notes", "the-tavern"]
NEW_ROLES = ["Adventurer", *CLASS_ROLES.values()]


def _run(guild, member, settings=SETTINGS, store=None):
    from isekai_dm.srd.loader import load_srd
    store = store or SqliteStore()
    tree = IsekaiBot(BotCore(store, load_srd(), settings, clock=lambda: 0.0, rng=random.Random(1)), settings).tree
    return asyncio.run(setup_server(guild, member, settings, store, tree))


def channel(guild, name):
    return next(c for c in guild.text_channels if c.name == name)


def posts(guild):
    return [(c.name, p.id, p.content, p.edits) for c in guild.text_channels for p in c.posts]


def test_setup_builds_the_category_channels_and_role():
    guild, owner = FakeGuild(), FakeMember(1)
    report = _run(guild, owner)
    [cat] = guild.categories
    assert cat.name == "Isekai"
    assert [(c.name, c.category) for c in guild.text_channels] == [
        *((name, cat) for name in GREETERS), ("adventures", cat), ("adventurers-guild", cat), ("white-void", cat), ("party-finder", cat), ("isekai-admin", cat)]
    assert [r.name for r in guild.roles] == ["isekai-admin", *NEW_ROLES] and owner.added == ["isekai-admin"]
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
    assert len(guild.roles) == 1 + len(NEW_ROLES) and owner.added == []
    assert "#adventurers-guild" in report.split("Already there")[0]           # an older server gains the new one
    assert "Already there: role isekai-admin, #adventures." in report
    again = _run(guild, owner)
    assert "Created" not in again                                       # running it twice changes nothing


def test_without_a_void_channel_setting_it_makes_no_white_void():
    guild = FakeGuild()
    _run(guild, FakeMember(1), Settings())
    assert [c.name for c in guild.text_channels] == [*GREETERS, "adventures", "adventurers-guild", "party-finder", "isekai-admin"]


def test_missing_permissions_are_named():
    report = _run(FakeGuild(forbid=True), FakeMember(1))
    assert "Manage Channels" in report and "Manage Roles" in report and "Manage Threads" in report


def test_who_can_run_setup():
    guild = FakeGuild(owner_id=1)
    assert can_run_setup(guild, FakeMember(1), SETTINGS)                       # the owner
    assert can_run_setup(guild, FakeMember(2, manage_guild=True), SETTINGS)    # Manage Server
    assert can_run_setup(guild, FakeMember(3, roles=[FakeRole("isekai-admin")]), SETTINGS)
    assert not can_run_setup(guild, FakeMember(4), SETTINGS)


def test_the_party_finder_channel_setting():
    assert Settings().party_finder_channel == "party-finder"
    assert Settings.from_env({"PARTY_FINDER_CHANNEL": "lfg"}).party_finder_channel == "lfg"


# --- what greets a new player (Plan 17b) --------------------------------------------------------
@pytest.fixture
def words(tmp_path):
    """Settings whose welcome and FAQ are small files a test can change."""
    (tmp_path / "w.md").write_text("# Hello\nRead #faq or ask in #tickets.", encoding="utf-8")
    (tmp_path / "f.md").write_text("\n".join(f"## Part {i}\n{'x' * 1200}" for i in range(3)), encoding="utf-8")
    return replace(SETTINGS, welcome_file=str(tmp_path / "w.md"), faq_file=str(tmp_path / "f.md"))


def test_setup_makes_them(words):
    guild = FakeGuild()
    _run(guild, FakeMember(1), words)
    everyone, me = guild.default_role, guild.me
    for name in ("welcome-to-aetheris", "faq"):
        ow = channel(guild, name).overwrites
        assert ow[everyone].send_messages is False and ow[everyone].create_public_threads is False
        assert ow[me].send_messages is True and channel(guild, name).topic
    assert channel(guild, "commands").overwrites == {}                    # anyone can type there
    assert channel(guild, "tickets").overwrites[everyone].send_messages is False
    [hello] = channel(guild, "welcome-to-aetheris").posts
    assert hello.content == f"# Hello\nRead <#{channel(guild, 'faq').id}> or ask in <#{channel(guild, 'tickets').id}>."
    [button] = hello.view.children
    assert (button.label, button.custom_id) == ("Wake in the White Void", "isekai:welcome:7:begin")
    assert [p.content[:9] for p in channel(guild, "faq").posts] == ["## Part 0", "## Part 1", "## Part 2"]
    assert "`/reincarnate`" in channel(guild, "commands").posts[0].content


def test_the_real_words_fit():
    guild = FakeGuild()
    report = _run(guild, FakeMember(1))
    assert "lore/" not in report
    assert all(channel(guild, n).posts for n in GREETERS[:3]) and all(len(p[2]) < 2000 for p in posts(guild))


def test_setup_twice(words):
    guild, store = FakeGuild(), SqliteStore()
    _run(guild, FakeMember(1), words, store)
    before = posts(guild)
    _run(guild, FakeMember(1), words, store)
    assert posts(guild) == before and len(guild.text_channels) == 11


def test_a_changed_file(words, tmp_path):
    guild, store = FakeGuild(), SqliteStore()
    _run(guild, FakeMember(1), words, store)
    [hello] = channel(guild, "welcome-to-aetheris").posts
    (tmp_path / "w.md").write_text("# Hello again", encoding="utf-8")
    report = _run(guild, FakeMember(1), words, store)
    assert channel(guild, "welcome-to-aetheris").posts == [hello] and hello.content == "# Hello again" and hello.edits == 1
    assert hello.view.children and "Brought up to date: #welcome-to-aetheris." in report


def test_a_longer_welcome_keeps_one_button(words, tmp_path):
    guild, store = FakeGuild(), SqliteStore()
    _run(guild, FakeMember(1), words, store)
    (tmp_path / "w.md").write_text("# One\n" + "x" * 1500 + "\n# Two\n" + "y" * 1500, encoding="utf-8")
    _run(guild, FakeMember(1), words, store)
    first, last = channel(guild, "welcome-to-aetheris").posts
    assert first.view is None and last.view.children


def test_a_shorter_file(words, tmp_path):
    guild, store = FakeGuild(), SqliteStore()
    _run(guild, FakeMember(1), words, store)
    first = channel(guild, "faq").posts[0]
    (tmp_path / "f.md").write_text("## Part 0\nshort", encoding="utf-8")
    _run(guild, FakeMember(1), words, store)
    assert channel(guild, "faq").posts == [first]
    assert [k for k in store.notices("7") if k.startswith("faq")] == ["faq:0"]


def test_a_deleted_post(words):
    guild, store = FakeGuild(), SqliteStore()
    _run(guild, FakeMember(1), words, store)
    faq = channel(guild, "faq")
    kept, before = faq.posts[0], [p.content for p in faq.posts]
    del faq.posts[1]
    _run(guild, FakeMember(1), words, store)
    after = posts(guild)
    assert [p.content for p in faq.posts] == before and faq.posts[0] is kept      # in order: the later one moves too
    _run(guild, FakeMember(1), words, store)
    assert posts(guild) == after


def test_a_deleted_channel(words):
    guild, store = FakeGuild(), SqliteStore()
    _run(guild, FakeMember(1), words, store)
    guild.text_channels.remove(channel(guild, "faq"))
    _run(guild, FakeMember(1), words, store)
    assert [c.name for c in guild.text_channels][:6] == GREETERS and len(channel(guild, "faq").posts) == 3
    [hello] = channel(guild, "welcome-to-aetheris").posts
    assert f"<#{channel(guild, 'faq').id}>" in hello.content                    # its link follows


def test_an_older_server(words):
    guild, store = FakeGuild(), SqliteStore()
    _run(guild, FakeMember(1), words, store)
    guild.text_channels = [c for c in guild.text_channels if c.name not in GREETERS]
    old = list(guild.text_channels)
    report = _run(guild, FakeMember(1), words, SqliteStore())
    assert [c.name for c in guild.text_channels[:6]] == GREETERS and guild.text_channels[6:] == old
    assert report.startswith("Created: #welcome-to-aetheris, #faq, #commands, #tickets")


def test_a_missing_or_empty_file(words, tmp_path):
    guild, store = FakeGuild(), SqliteStore()
    _run(guild, FakeMember(1), words, store)
    before = posts(guild)
    (tmp_path / "w.md").unlink()
    (tmp_path / "f.md").write_text("\n", encoding="utf-8")
    report = _run(guild, FakeMember(1), words, store)
    assert "w.md is missing" in report and "f.md is empty" in report and posts(guild) == before


def test_a_channel_i_cant_post_in(words):
    guild, store = FakeGuild(channels=[FakeText("faq", mute=True)]), SqliteStore()
    report = _run(guild, FakeMember(1), words, store)
    assert "I couldn't post in #faq" in report and channel(guild, "commands").posts
    channel(guild, "faq").mute = False
    assert "couldn't" not in _run(guild, FakeMember(1), words, store) and len(channel(guild, "faq").posts) == 3


def test_the_ticket_desk(words):
    guild, store = FakeGuild(), SqliteStore()
    _run(guild, FakeMember(1), words, store)
    [desk] = channel(guild, "tickets").posts
    assert [(b.label, b.custom_id) for b in desk.view.children] == [
        ("Something's broken", "isekai:ticket:7:open:broken"), ("A rules question", "isekai:ticket:7:open:rules"),
        ("My character or story", "isekai:ticket:7:open:story"), ("Something else (private)", "isekai:ticket:7:open:private")]
    assert list(store.notices("7")) and store.notices("7")["tickets:0"]["message"] == str(desk.id)


def test_admins_can_see(words):
    """Manage Threads on #tickets shows every private thread there: the admin role and the bot have it, nobody else."""
    guild = FakeGuild()
    _run(guild, FakeMember(1), words)
    ow = channel(guild, "tickets").overwrites
    assert {who.name if isinstance(who, FakeRole) else "bot" for who, o in ow.items() if o.manage_threads} == {"isekai-admin", "bot"}
    assert ow[guild.default_role].create_private_threads is False and ow[guild.default_role].send_messages_in_threads is True


def test_setup_says_when_it_cant_remove_outsiders_messages(words):
    guild = FakeGuild()
    guild.tidies = False
    [warning] = [line for line in _run(guild, FakeMember(1), words).splitlines() if "⚠️" in line]
    assert "Manage Messages" in warning and "#adventures" in warning and "#adventurers-guild" in warning


def test_a_tickets_channel_the_admins_cant_read(words):
    report = _run(FakeGuild(channels=[FakeText("tickets")]), FakeMember(1), words)
    assert "⚠️" in report and "#tickets" in report.split("⚠️")[1] and "Manage Threads" in report
    assert "⚠️" not in _run(FakeGuild(), FakeMember(1), words)


def test_missing_permissions(words):
    guild, store = FakeGuild(forbid=True), SqliteStore()
    _run(guild, FakeMember(1), words, store)
    guild.forbid = False
    _run(guild, FakeMember(1), words, store)
    assert len(guild.text_channels) == 11 and channel(guild, "welcome-to-aetheris").posts


def test_renamed_channels_are_linked(words):
    guild = FakeGuild()
    _run(guild, FakeMember(1), replace(words, faq_channel="help"))
    [hello] = channel(guild, "welcome-to-aetheris").posts
    assert f"<#{channel(guild, 'help').id}>" in hello.content               # the words still say #faq
