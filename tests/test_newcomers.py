"""Someone new waits at the welcome until an admin lets them in (Discord faked; no network)."""
import asyncio
import random
from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord")

from test_server_setup import ERROR, SETTINGS, FakeGuild, FakeMember, _run, channel

from isekai_dm.bot import newcomers
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.discord_app import CoreButton, list_newcomers, run_command
from isekai_dm.bot.store import SqliteStore

NOW = 1_800_000_000.0
OLD, NEW = 2, discord.utils.time_snowflake(discord.utils.utcnow().fromtimestamp(NOW - 3 * 86400))


class Member(FakeMember):
    def __init__(self, uid, **kw):
        super().__init__(uid, **kw)
        self.name, self.display_name, self.mention = f"user{uid}", f"User_{uid}", f"<@{uid}>"

    async def edit(self, nick, reason=None):
        self.nick = nick


class Client:
    def __init__(self, core):
        self.core, self.dms = core, []

    def get_channel(self, _cid):
        return None

    def get_user(self, uid):
        async def send(text=None, **_):
            self.dms.append((uid, text))
        return SimpleNamespace(send=send)


@pytest.fixture
def world(srd):
    store = SqliteStore()
    core = BotCore(store, srd, SETTINGS, clock=lambda: NOW, rng=random.Random(1))
    guild = FakeGuild()
    guild.owner_id = 1
    owner = Member(1)
    _run(guild, owner, store=store)
    guild.members = [owner, Member(OLD), Member(NEW)]
    desk = channel(guild, "isekai-admin")
    desk.posts.clear()
    return SimpleNamespace(core=core, store=store, guild=guild, desk=desk, client=Client(core))


def interaction(world, uid, message=None):
    said, edits = [], []
    member = next((m for m in world.guild.members if m.id == uid), None) or Member(uid)
    state = SimpleNamespace(done=False)

    async def say(content=None, ephemeral=False, **kw):
        state.done = True
        said.append((content, ephemeral, kw))

    async def defer(**_):
        state.done = True

    async def edit(content=None, view=None, **_):
        edits.append((content, view))
        if message is not None:
            await message.edit(content=content, view=view)
    return SimpleNamespace(guild=world.guild, guild_id=world.guild.id, user=member, message=message, said=said, edits=edits,
                           response=SimpleNamespace(send_message=say, defer=defer, is_done=lambda: state.done),
                           followup=SimpleNamespace(send=say), edit_original_response=edit, client=world.client,
                           channel=SimpleNamespace(name="x"))


def press(world, uid, custom_id, message=None):
    i = interaction(world, uid, message)
    match = CoreButton.__discord_ui_compiled_template__.fullmatch(custom_id)

    async def go():
        item = discord.ui.Button(label="x", custom_id=custom_id)
        await (await CoreButton.from_custom_id(i, item, match)).callback(i)
    asyncio.run(go())
    return i


def knock(world, uid=OLD):
    return press(world, uid, f"isekai:welcome:{world.guild.id}:begin")


def answer(world, what, uid=OLD, by=1):
    return press(world, by, f"isekai:newcomer:{world.guild.id}:{uid}:{what}", world.desk.posts[0])


def held(world, uid=OLD):
    """They have neither the role nor a White Void."""
    member = next(m for m in world.guild.members if m.id == uid)
    return not member.roles and str(uid) not in world.store.adventurers("7")


def test_someone_new_waits(world):
    i = knock(world)
    assert held(world) and i.said[0][1] and "press" in i.said[0][0].lower()
    [post] = world.desk.posts
    assert "<@1>" in post.content and f"<@{OLD}>" in post.content and "⚠️" not in post.content
    assert "User\\_2" in post.content                                       # their name can't format the message


def test_a_new_account_is_marked(world):
    knock(world, NEW)
    assert "⚠️" in world.desk.posts[0].content


def test_pressing_again_asks_only_once(world):
    knock(world)
    assert "waiting" in knock(world).said[0][0].lower() and len(world.desk.posts) == 1 and held(world)


@pytest.mark.parametrize("command,args", [("reincarnate", {}), ("pregen", {"name": "Mira"}),
                                          ("sibling", {"name": "Mei", "of": "Kaito"})])
def test_no_command_goes_round_it(world, command, args):
    i = interaction(world, OLD)
    asyncio.run(run_command(world.core, i, command, **args))
    assert held(world) and len(world.desk.posts) == 1 and world.store.requests("7") == []


def test_approved(world):
    knock(world)
    i = answer(world, "approve")
    assert [r.name for r in world.guild.members[1].roles] == ["Adventurer"]
    assert "Approved by <@1>" in i.edits[0][0] and i.edits[0][1] is None
    [(uid, text)] = world.client.dms
    assert uid == OLD and "Wake in the White Void" in text
    opened = []

    async def create_thread(**kw):
        opened.append(kw["name"])
        raise discord.Forbidden(ERROR, "no")
    channel(world.guild, "white-void").create_thread = create_thread
    assert "The White Void opens" in knock(world).said[0][0] and len(opened) == 1 and len(world.desk.posts) == 1


def test_declined_then_let_in_after_all(world):
    knock(world)
    i = answer(world, "decline")
    assert held(world) and "Declined by <@1>" in i.edits[0][0] and world.client.dms == []
    assert [b.label for b in i.edits[0][1].children] == ["Approve"]
    assert "wasn't approved" in knock(world).said[0][0] and len(world.desk.posts) == 1
    answer(world, "approve")
    assert not held(world)
    assert "already" in answer(world, "decline").said[0][0] and not held(world)       # a stale button


def test_only_admins_decide(world):
    knock(world)
    i = answer(world, "approve", by=OLD)
    assert held(world) and i.said[0][1] and i.edits == []


def test_nothing_is_decided_if_the_role_cant_be_given(world):
    knock(world)
    world.guild.members[1].refuses = True
    i = answer(world, "approve")
    assert "Manage Roles" in i.said[0][0] and i.edits == [] and world.client.dms == []
    world.guild.members[1].refuses = False
    answer(world, "approve")
    assert not held(world)


def test_someone_who_left_is_approved_for_their_return(world):
    knock(world)
    gone = world.guild.members.pop(1)
    i = answer(world, "approve")
    assert "left the server" in i.edits[0][0]
    gone.roles = []
    world.guild.members.append(gone)
    assert newcomers.may_enter(world.store, world.guild, gone, SETTINGS)


def test_who_walks_straight_in(world):
    enter = lambda m: newcomers.may_enter(world.store, world.guild, m, SETTINGS)
    role = next(r for r in world.guild.roles if r.name == "Adventurer")
    world.core.command("7", "50", "pregen", name="Mira")
    world.core.command("7", "51", "reincarnate")
    assert enter(Member(50)) and enter(Member(51)) and enter(Member(52, roles=[role])) and not enter(Member(53))
    i = interaction(world, 1)                                                          # the owner
    asyncio.run(run_command(world.core, i, "pregen", name="Rin"))
    assert world.desk.posts == [] and world.store.character_of("7", "1").name == "Rin"


def test_a_request_that_cant_be_posted_is_not_remembered(world):
    world.desk.mute = True
    i = knock(world)
    assert "couldn't" in i.said[0][0] and newcomers.asked(world.store, "7", str(OLD)) is None
    world.desk.mute = False
    knock(world)
    assert len(world.desk.posts) == 1
    world.guild.text_channels.remove(world.desk)
    assert "couldn't" in knock(world, NEW).said[0][0]


def test_a_request_cut_short_by_a_restart_is_sent_again(world):
    knock(world)
    row = newcomers.asked(world.store, "7", str(OLD))
    world.store.save_notice("7", f"newcomer:{OLD}", {**row, "message": None, "asked": NOW - 120})
    world.desk.posts.clear()
    knock(world)
    assert len(world.desk.posts) == 1


def test_the_list(world):
    i = interaction(world, 1)
    asyncio.run(list_newcomers(world.core, i))
    assert "No one" in i.said[0][0]
    knock(world)
    knock(world, NEW)
    answer(world, "decline")
    i = interaction(world, 1)
    asyncio.run(list_newcomers(world.core, i))
    assert [private for _, private, _ in i.said] == [True, True]
    assert str(NEW) in i.said[0][0] and "Declined" in i.said[1][0]                     # who's waiting comes first
    i = interaction(world, OLD)
    asyncio.run(list_newcomers(world.core, i))
    assert "<@" not in i.said[0][0]


def test_an_answer_from_the_list_changes_the_desks_message_too(world):
    knock(world)
    i = press(world, 1, f"isekai:newcomer:7:{OLD}:approve", SimpleNamespace(id=999, edit=lambda **_: asyncio.sleep(0)))
    assert "Approved" in i.edits[0][0] and "Approved" in world.desk.posts[0].content


def test_ids_from_elsewhere(world):
    knock(world)
    for custom in ("isekai:newcomer:8:2:approve", "isekai:newcomer:7:77:approve", "isekai:newcomer:7:2:eat"):
        i = press(world, 1, custom, world.desk.posts[0])
        assert held(world) and i.edits == [] and i.said[0][1]
