"""The door, the Adventurer and class roles, the tavern and the patch notes (Discord faked; no network)."""
import asyncio
import random
from dataclasses import replace
from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord")

from test_server_setup import ERROR, SETTINGS, FakeGuild, FakeMember, FakeRole, FakeText, _run, channel

from isekai_dm.bot import server_roles as roles
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.discord_app import CoreButton, IsekaiBot, apply_replies, press_door
from isekai_dm.bot.notices import patch_notes
from isekai_dm.bot.store import SqliteStore

P = discord.Permissions


@pytest.fixture
def store():
    return SqliteStore()


@pytest.fixture
def core(srd, store):
    return BotCore(store, srd, SETTINGS, clock=lambda: 0.0, rng=random.Random(1))


def role(guild, name):
    return next(r for r in guild.roles if r.name == name)


def names(member):
    return sorted(r.name for r in member.roles)


def press(guild, member):
    """An interaction that records what is said."""
    said = []

    async def say(content, ephemeral=False, view=None, **_):
        response.done = True
        said.append((content, ephemeral, view))
    response = SimpleNamespace(done=False, send_message=say, is_done=lambda: response.done, edit_message=say)
    return SimpleNamespace(guild=guild, guild_id=guild.id, user=member, response=response, said=said, message=None,
                           followup=SimpleNamespace(send=say), client=SimpleNamespace(get_channel=lambda cid: None))


# --- setup --------------------------------------------------------------------------------------
def test_setup_makes_the_roles_and_channels(store):
    guild = FakeGuild()
    report = _run(guild, FakeMember(1), store=store)
    assert role(guild, "Adventurer").permissions == P(view_channel=True)
    assert role(guild, "Fighter").permissions.value == 0 and role(guild, "Fighter").colour.value
    assert len([r for r in guild.roles if r.name in roles.CLASS_ROLES.values()]) == 14
    tavern = channel(guild, "the-tavern").overwrites[guild.default_role]
    assert tavern.use_application_commands is False and tavern.create_public_threads is False
    assert tavern.send_messages is None                                    # everyone may talk
    notes = channel(guild, "patch-notes").overwrites
    assert notes[guild.default_role].send_messages is False and notes[guild.me].send_messages is True
    assert guild.default_role.permissions.view_channel                      # setup never closes the door
    assert "door" in report


def test_every_class_has_a_role(srd):
    assert set(roles.CLASS_ROLES) == {c["index"] for c in srd.classes()} == set(roles.COLOURS)


def test_setup_gives_roles_to_those_who_have_played(core, store):
    core.command("7", "2", "pregen", name="Kaito")
    core.command("7", "3", "pregen", name="Mira")
    core.command("7", "4", "reincarnate")                                  # still in the White Void
    guild = FakeGuild(members=[FakeMember(2), FakeMember(4), FakeMember(5)])     # 3 has left the server
    _run(guild, FakeMember(1), store=store)
    kaito = roles.CLASS_ROLES[store.character_of("7", "2").class_index]
    assert [names(m) for m in guild.members] == [sorted(["Adventurer", kaito]), ["Adventurer"], []]


def test_a_role_with_powers_is_never_given_out(core, store):
    mods = FakeRole("Adventurer", P(view_channel=True, ban_members=True))
    guild = FakeGuild(roles=[mods], members=[FakeMember(2)])
    core.command("7", "2", "pregen", name="Kaito")
    report = _run(guild, FakeMember(1), store=store)
    assert mods not in guild.members[0].roles and "Adventurer" in report and "permissions" in report
    i = press(guild, FakeMember(9))
    asyncio.run(roles.wake(i, SETTINGS))
    assert i.user.roles == []


# --- waking and arriving ------------------------------------------------------------------------
def test_waking_marks_the_reply_even_when_it_refuses(core):
    for _ in range(2):                                                     # the second time a Void is already open
        assert core.button("7", "2", "isekai:welcome:7:begin")[0].wakes
    assert core.command("7", "3", "reincarnate")[0].wakes
    [r] = core.command("7", "4", "pregen", name="Kaito")
    assert r.wakes and r.class_index == core.store.character_of("7", "4").class_index
    [back] = core.command("7", "4", "reincarnate")                         # they have a character: a returning player
    assert back.ephemeral and back.wakes and back.class_index == r.class_index
    assert not core.command("7", "4", "status")[0].wakes


def test_the_role_comes_before_the_white_void(core, store):
    guild = FakeGuild()
    _run(guild, FakeMember(1), store=store)
    seen = []

    async def create_thread(**_):
        seen.append(names(i.user))
        raise discord.Forbidden(ERROR, "no")
    channel(guild, "white-void").create_thread = create_thread
    i = press(guild, FakeMember(2))
    asyncio.run(apply_replies(core, i, core.button("7", "2", "isekai:welcome:7:begin")))
    assert seen == [["Adventurer"]] and i.said[0][0] == "✨ The White Void opens for you."


def test_a_new_class_takes_the_old_ones_place(core, store):
    guild = FakeGuild()
    _run(guild, FakeMember(1), store=store)
    vip = FakeRole("VIP")
    i = press(guild, FakeMember(2, roles=[vip, role(guild, "Wizard"), role(guild, "Adventurer")]))
    asyncio.run(apply_replies(core, i, [Reply("You arrive.", class_index="fighter")]))
    assert names(i.user) == ["Adventurer", "Fighter", "VIP"]


def test_before_setup_is_run_again_nothing_breaks(core):
    guild = FakeGuild()
    i = press(guild, FakeMember(2))
    asyncio.run(apply_replies(core, i, [Reply("Hi.", wakes=True, class_index="fighter")]))
    assert i.user.roles == [] and len(i.said) == 1


def test_a_refusal_is_told_only_when_the_door_is_closed(core, store):
    guild = FakeGuild()
    _run(guild, FakeMember(1), store=store)
    for closed in (False, True):
        guild.default_role.permissions = P(view_channel=not closed)
        i = press(guild, FakeMember(2, refuses=True))
        asyncio.run(roles.wake(i, SETTINGS))
        assert [("Manage Roles" in text, private) for text, private, _ in i.said] == ([(True, True)] if closed else [])


# --- the door -----------------------------------------------------------------------------------
def test_closing_and_opening(store):
    guild = FakeGuild()
    owner = FakeMember(1)
    _run(guild, owner, store=store)
    said = asyncio.run(roles.close_door(guild, SETTINGS, store))
    assert not guild.default_role.permissions.view_channel and "closed" in said
    assert guild.default_role.permissions.send_messages                    # nothing else changes
    assert role(guild, "Adventurer").permissions.view_channel and role(guild, "isekai-admin").permissions.view_channel
    hello = channel(guild, "welcome-to-aetheris").overwrites[guild.default_role]
    assert hello.view_channel is True and hello.read_message_history is True and hello.send_messages is False
    assert guild.edited[-1] == "@everyone"                                 # last of all
    assert "open" in asyncio.run(roles.open_door(guild)) and guild.default_role.permissions.view_channel


@pytest.mark.parametrize("broken", ["welcome", "role", "post", "me", "void", "desk"])
def test_it_stays_open_if_someone_would_be_stuck(store, broken):
    guild = FakeGuild()
    _run(guild, FakeMember(1), store=store)
    if broken == "welcome":
        guild.text_channels.remove(channel(guild, "welcome-to-aetheris"))
    elif broken == "role":
        guild.roles.remove(role(guild, "Adventurer"))
    elif broken == "post":
        for key in [k for k in store.notices("7") if k.startswith("welcome")]:
            store.delete_notice("7", key)
    elif broken == "desk":
        guild.text_channels.remove(channel(guild, "isekai-admin"))
    elif broken == "void":
        guild.text_channels.remove(channel(guild, "white-void"))
    else:
        guild.me.roles[1].permissions = P()                                # it sees channels only as everyone does
    said = asyncio.run(roles.close_door(guild, SETTINGS, store))
    assert said.startswith("⚠️") and guild.default_role.permissions.view_channel and guild.edited == []


def test_a_failure_half_way_leaves_it_open(store):
    guild = FakeGuild()
    _run(guild, FakeMember(1), store=store)
    guild.forbid = True
    said = asyncio.run(roles.close_door(guild, SETTINGS, store))
    assert "Manage Roles" in said and guild.default_role.permissions.view_channel


def test_the_preview_names_channels_that_stay_open(store):
    lobby = FakeText("lobby")
    guild = FakeGuild(channels=[lobby])
    lobby.overwrites = {guild.default_role: discord.PermissionOverwrite(view_channel=True)}
    _run(guild, FakeMember(1), store=store)
    text = roles.door_preview(guild, SETTINGS)
    assert "#lobby" in text and "#faq" not in text


def test_only_those_who_run_setup_can_close_it(core, store):
    guild = FakeGuild()
    _run(guild, FakeMember(1), store=store)
    i = press(guild, FakeMember(2))
    asyncio.run(press_door(core, i, "isekai:door:7:close"))
    assert guild.default_role.permissions.view_channel and i.said[0][1]
    i = press(guild, FakeMember(1))
    i.response.defer = lambda **_: asyncio.sleep(0)
    asyncio.run(press_door(core, i, "isekai:door:7:close"))
    assert not guild.default_role.permissions.view_channel
    assert CoreButton.__discord_ui_compiled_template__.fullmatch("isekai:door:7:close")


# --- the tavern --------------------------------------------------------------------------------
@pytest.mark.parametrize("where,allowed", [("the-tavern", False), ("commands", True)])
def test_no_commands_in_the_tavern(core, where, allowed):
    tree = IsekaiBot(core, SETTINGS).tree
    i = press(FakeGuild(), FakeMember(1))
    i.channel, i.type = SimpleNamespace(name=where), discord.InteractionType.application_command
    assert asyncio.run(tree.interaction_check(i)) is allowed
    assert bool(i.said) is not allowed and all(private for _, private, _ in i.said)


def test_talk_in_the_tavern_goes_nowhere(core):
    assert core.message("7", "2", "555", "A round for everyone!") == []


# --- patch notes --------------------------------------------------------------------------------
@pytest.fixture
def notes(tmp_path):
    path = tmp_path / "p.md"
    path.write_text("# Patch notes\nAbout this file.\n\n## Two\nNew: #the-tavern.\n\n## One\nOld.\n", encoding="utf-8")
    return replace(SETTINGS, patch_notes_file=str(path)), path


def test_a_first_time_posts_only_the_newest_then_each_once(store, notes):
    settings, path = notes
    guild = FakeGuild()
    _run(guild, FakeMember(1), settings, store)
    there = channel(guild, "patch-notes")
    assert [p.content for p in there.posts] == [f"## Two\nNew: <#{channel(guild, 'the-tavern').id}>."]
    path.write_text("## Four\nd\n## Three\nc\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
    for _ in range(2):
        asyncio.run(roles.post_patch_notes(guild, store, settings))
    assert [p.content[:7] for p in there.posts] == ["## Two\n", "## Thre", "## Four"]


def test_patch_notes_without_a_channel_or_file(store, notes):
    settings, path = notes
    assert asyncio.run(roles.post_patch_notes(FakeGuild(), store, settings)) is False
    path.unlink()
    assert asyncio.run(roles.post_patch_notes(FakeGuild(channels=[FakeText("patch-notes")]), store, settings)) is False
    assert store.notices("7") == {}


def test_a_note_that_couldnt_be_posted_is_tried_again(store, notes):
    settings, _ = notes
    guild = FakeGuild(channels=[FakeText("patch-notes", mute=True)])
    assert asyncio.run(roles.post_patch_notes(guild, store, settings)) is False
    channel(guild, "patch-notes").mute = False
    assert asyncio.run(roles.post_patch_notes(guild, store, settings)) is True


def test_the_real_notes():
    from pathlib import Path
    found = patch_notes(Path(SETTINGS.patch_notes_file).read_text(encoding="utf-8"))
    assert found and len({title for title, _ in found}) == len(found) and all(len(text) < 1900 for _, text in found)


def test_a_welcome_made_again_behind_a_closed_door_can_be_seen(store):
    guild = FakeGuild()
    _run(guild, FakeMember(1), store=store)
    asyncio.run(roles.close_door(guild, SETTINGS, store))
    guild.text_channels.remove(channel(guild, "welcome-to-aetheris"))
    report = _run(guild, FakeMember(1), store=store)
    hello = channel(guild, "welcome-to-aetheris").overwrites[guild.default_role]
    assert hello.view_channel is True and hello.read_message_history is True and hello.send_messages is False
    assert channel(guild, "faq").overwrites[guild.default_role].view_channel is None
    assert not guild.default_role.permissions.view_channel and "closed" in report
