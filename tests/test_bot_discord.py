"""The discord.py adapter, with fakes: no network, no token."""
import asyncio
import random
import re
from types import SimpleNamespace

import pytest

discord = pytest.importorskip("discord")

from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.discord_app import (
    ClaimButton,
    CoreButton,
    IsekaiBot,
    apply_replies,
    has_admin_role,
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

    async def send_message(self, content, ephemeral=False, view=None, file=None):
        self._done = True
        self.sent.append(("response", content, ephemeral))
        self.files = getattr(self, "files", []) + [file]

    async def edit_message(self, content=None, view=None):
        self._done = True
        self.sent.append(("edit", content, view))


class FakeFollowup:
    def __init__(self, sent):
        self.sent = sent

    async def send(self, content, ephemeral=False, view=None, file=None):
        self.sent.append(("followup", content, ephemeral))


class FakeMessage:
    def __init__(self, mid, content, view):
        self.id, self.content, self.view = mid, content, view

    async def edit(self, content=None, view=None):
        self.content, self.view = content, view


class FakeChannel:
    def __init__(self, cid, name="adventures"):
        self.id, self.name, self.sent, self.threads, self.messages = cid, name, [], [], {}
        self.users, self.archived, self.views = [], False, []

    async def send(self, content, view=None, file=None):
        self.sent.append(content)
        self.views.append(view)
        self.files = getattr(self, "files", []) + [file]
        msg = FakeMessage(500 + len(self.messages), content, view)
        self.messages[msg.id] = msg
        return msg

    async def fetch_message(self, mid):
        return self.messages[mid]

    async def create_thread(self, name, type=None, auto_archive_duration=None, invitable=True):
        thread = FakeChannel(1000 + len(self.threads), name)
        self.threads.append((name, type))
        self.made = getattr(self, "made", []) + [thread]
        thread.invitable = invitable
        return thread

    async def add_user(self, user):
        self.users.append(user.id)

    async def edit(self, archived=False):
        self.archived = archived


class FakeUser:
    def __init__(self, uid):
        self.id, self.dms = uid, []

    async def send(self, content, file=None):
        self.dms.append(content)
        self.files = getattr(self, "files", []) + [file]


class FakeClient:
    def __init__(self, core=None, channels=()):
        self.core, self.users, self.channels = core, {}, {c.id: c for c in channels}

    def get_channel(self, cid):
        return self.channels.get(cid)

    async def fetch_channel(self, cid):
        return self.channels[cid]

    def get_user(self, uid):
        return self.users.setdefault(uid, FakeUser(uid))

    async def fetch_user(self, uid):
        return self.get_user(uid)


class FakeMember(SimpleNamespace):
    """Someone on the server, who may refuse a new name."""
    async def edit(self, nick, reason=None):
        if self.refuses:
            raise self.refuses
        self.nick = nick


def interaction(user=1, guild=7, channels=(), roles=(), client=None, message=None):
    sent = []
    guild_obj = SimpleNamespace(id=guild, owner_id=0, text_channels=list(channels), roles=[],
                                default_role=SimpleNamespace(permissions=discord.Permissions(view_channel=True)))
    member = FakeMember(id=user, roles=[SimpleNamespace(name=r) for r in (*roles, "Adventurer")], nick=None, refuses=None)
    return SimpleNamespace(guild_id=guild, guild=guild_obj, user=member, client=client or FakeClient(),
                           message=message, response=FakeResponse(sent), followup=FakeFollowup(sent), sent=sent)


@pytest.fixture
def core(srd):
    return BotCore(SqliteStore(), srd, Settings(), clock=lambda: 0.0, rng=random.Random(1))


def test_asks_for_the_message_content_intent():
    intents = make_intents()
    assert intents.message_content and intents.guilds and intents.guild_messages


def _names(cmds, prefix=""):
    out = set()
    for cmd in cmds:
        if isinstance(cmd, discord.app_commands.Group):
            out |= _names(cmd.commands, f"{prefix}{cmd.name} ")
        else:
            out.add(prefix + cmd.name)
    return out


def test_the_command_tree(core):
    bot = IsekaiBot(core, Settings())
    assert _names(bot.tree.get_commands()) == {
        "character pregen", "character sibling", "character withdraw", "status", "party create", "party invite",
        "party join", "party leave", "party roster", "session start", "session end", "duel challenge", "duel yield", "duel lethal", "duel answer", "duel withdraw", "here", "credits",
        "admin portrait keep", "admin portrait delete", "admin gift off", "admin gift on", "admin gifts", "admin claims", "admin door", "admin newcomers", "admin spend", "admin tickets", "ticket open", "ticket close", "journal",
        "admin place edit", "admin place repaint", "admin place undo", "admin place remove", "admin lore add", "admin lore edit", "admin lore remove", "admin lore list", "admin lore show",
        "tutorial", "practice", "tips", "lessons", "character story", "character pick", "reincarnate", "character retire", "move", "plan", "attack", "cast", "do",
        "board", "map", "look", "bracket", "senpai", "portrait", "admin setup", "ability", "quest board", "quest take", "quest start", "quest leave", "admin quest add", "admin quest remove", "hound", "inventory", "item wear", "item remove",
        "item attune", "item look", "item use", "item give", "item pay", "shop", "buy", "sell"}
    do = next(c for c in bot.tree.get_commands() if c.name == "do")
    assert [c.value for c in do.parameters[0].choices] == ["dodge", "dash", "disengage", "hide", "search", "help",
                                                         "grapple", "shove", "knock down", "escape", "let go"]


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


def test_the_tutorial_begins_in_its_new_thread(core):
    adventures, thread = FakeChannel(5), FakeChannel(1000)
    asyncio.run(run_command(core, interaction(), "pregen", name="Kaito"))
    i = interaction(channels=[adventures], client=FakeClient(channels=[thread]))
    asyncio.run(run_command(core, i, "tutorial"))
    assert adventures.threads == [("Kaito's Tale", discord.ChannelType.public_thread)]
    assert i.sent[0][2] and "<@1>" in thread.sent[0] and any("Session started" in t for t in thread.sent)


def test_the_button_to_start_alone(core):
    adventures, tale, void = FakeChannel(5), FakeChannel(1000), FakeChannel(9)
    client = FakeClient(core, channels=[tale, void])
    asyncio.run(run_command(core, interaction(), "pregen", name="Kaito"))
    item = discord.ui.Button(label="Start on my own", custom_id="isekai:solo:7:1:alone:9")
    i = interaction(channels=[adventures], client=client)

    async def press():
        match = CoreButton.__discord_ui_compiled_template__.fullmatch(item.custom_id)
        await (await CoreButton.from_custom_id(i, item, match)).callback(i)
    asyncio.run(press())
    assert len(adventures.threads) == 1 and any("Session started" in t for t in tale.sent)
    assert "<#1000>" in void.sent[-1] and void.archived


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


def test_dm_turns_run_off_the_event_loop(core):
    import threading
    import time as _time

    from isekai_dm.ai.client import text_result
    from isekai_dm.bot.discord_app import tick_once

    class SlowClient:
        def __init__(self):
            self.thread = None

        def respond(self, request):
            self.thread = threading.current_thread()
            _time.sleep(0.3)
            return text_result("The fog lifts.")

    core.dm.client = slow = SlowClient()
    core.command("7", "1", "pregen", name="Kaito")
    core.command("7", "1", "party_create", name="Lanterns")
    core.thread_created("7", "Lanterns", "9")
    core.command("7", "1", "session_start")
    t9 = FakeChannel(9)
    client = SimpleNamespace(core=core, get_channel=lambda cid: {9: t9}.get(cid))
    ticks = []

    async def heartbeat():
        for _ in range(5):
            ticks.append(_time.monotonic())
            await asyncio.sleep(0.02)

    async def main():
        await asyncio.gather(tick_once(client, ["7"]), heartbeat())

    asyncio.run(main())
    assert t9.sent == ["The fog lifts."]
    assert slow.thread is not threading.main_thread()
    assert len(ticks) == 5 and ticks[-1] - ticks[0] < 0.25      # the loop kept running during the 0.3 s call


# --- Plan 5b: roles, the admin channel, DMs and buttons ------------------------------------------

def test_admin_comes_from_the_role(core):
    assert has_admin_role(interaction(roles=["isekai-admin"]).user, Settings())
    assert not has_admin_role(interaction(roles=["Member"]).user, Settings())
    assert has_admin_role(interaction(roles=["GM"]).user, Settings(admin_role="GM"))
    i = interaction(user=2, roles=["isekai-admin"])
    asyncio.run(run_command(core, i, "admin_spend"))
    assert i.sent[0][1].startswith("📅 ") and i.sent[0][2]
    i = interaction(user=3, roles=["Member"])
    asyncio.run(run_command(core, i, "admin_spend"))
    assert "isekai-admin role" in i.sent[0][1]


def _claim_in_discord(core):
    desk = FakeChannel(6, "isekai-admin")
    asyncio.run(run_command(core, interaction(user=1), "pregen", name="Kaito"))
    i = interaction(user=2, channels=[FakeChannel(5), desk])
    asyncio.run(run_command(core, i, "sibling", name="Mei", of="Kaito"))
    return desk, i


def test_a_claim_posts_to_the_admin_channel_with_buttons(core):
    desk, i = _claim_in_discord(core)
    assert i.sent == [("response", i.sent[0][1], True)] and "considers the claim" in i.sent[0][1]
    [msg] = desk.messages.values()
    assert msg.content.startswith("🩸 Sibling claim")
    assert [(b.label, b.custom_id) for b in msg.view.children] == [
        ("Approve", "isekai:approve:7:claim-1"), ("Deny", "isekai:deny:7:claim-1")]
    assert msg.view.timeout is None
    assert core.store.load_request("7", "claim-1")["message"] == str(msg.id)


def test_no_admin_channel_means_no_claim(core):
    asyncio.run(run_command(core, interaction(user=1), "pregen", name="Kaito"))
    i = interaction(user=2, channels=[FakeChannel(5)])
    asyncio.run(run_command(core, i, "sibling", name="Mei", of="Kaito"))
    assert i.sent == [("response", "The goddess can't reach the admins: ask the server owner to create #isekai-admin.",
                       True)]
    assert core.store.requests("7") == [] and core.store.load_pool("7").claims == {}


def test_the_button_approves_edits_and_sends_a_dm(core):
    desk, _ = _claim_in_discord(core)
    item = ClaimButton.from_parts("approve", "7", "claim-1")
    client = FakeClient(core)
    press = interaction(user=9, roles=["isekai-admin"], client=client, message=desk.messages[500])
    asyncio.run(item.callback(press))
    assert press.sent[0][0] == "edit" and press.sent[0][1].endswith("✅ Approved by <@9>.") and press.sent[0][2] is None
    assert client.users[2].dms[0].startswith("The goddess agrees: Mei is Kaito's sibling")
    assert core.store.character_of("7", "2").name == "Mei"


def test_the_button_parses_its_custom_id():
    import re
    m = re.fullmatch(ClaimButton.__discord_ui_compiled_template__, "isekai:deny:123:claim-4")
    assert m and m["action"] == "deny" and m["server"] == "123" and m["request"] == "claim-4"


def test_withdraw_edits_the_admin_message(core):
    desk, _ = _claim_in_discord(core)
    i = interaction(user=2, channels=[FakeChannel(5), desk])
    asyncio.run(run_command(core, i, "withdraw"))
    msg = desk.messages[500]
    assert msg.content.endswith("↩️ Withdrawn by the player.") and msg.view is None
    assert "withdrawn" in i.sent[0][1] and i.sent[0][2]


def test_a_stale_press_edits_and_answers_privately(core):
    desk, _ = _claim_in_discord(core)
    first = interaction(user=9, roles=["isekai-admin"], client=FakeClient(core), message=desk.messages[500])
    asyncio.run(ClaimButton.from_parts("approve", "7", "claim-1").callback(first))
    again = interaction(user=8, roles=["isekai-admin"], client=FakeClient(core), message=desk.messages[500])
    asyncio.run(ClaimButton.from_parts("deny", "7", "claim-1").callback(again))
    assert again.sent[0][0] == "edit" and again.sent[0][1].endswith("✅ Approved by <@9>.")
    assert again.sent[1] == ("followup", "That claim was already settled: Approved by <@9>.", True)


def test_lore_kind_is_a_choice_list(core):
    bot = IsekaiBot(core, Settings())
    admin = next(c for c in bot.tree.get_commands() if c.name == "admin")
    lore = next(c for c in admin.commands if c.name == "lore")
    add = next(c for c in lore.commands if c.name == "add")
    kind = next(p for p in add.parameters if p.name == "kind")
    assert [c.value for c in kind.choices] == ["place", "person", "faction", "event", "item"]


def test_tips_is_a_choice_list(core):
    bot = IsekaiBot(core, Settings())
    tips = next(c for c in bot.tree.get_commands() if c.name == "tips")
    assert [c.value for c in tips.parameters[0].choices] == ["on", "off"]


class ThreadsClient(FakeClient):
    """Finds threads the adventures channel made."""

    def __init__(self, core, adventures):
        super().__init__(core)
        self.adventures = adventures

    def get_channel(self, cid):
        return next((t for t in getattr(self.adventures, "made", []) if t.id == cid), None)


def test_reincarnate_opens_a_private_thread_with_the_player(core):
    adventures = FakeChannel(5)
    client = ThreadsClient(core, adventures)
    i = interaction(user=3, channels=[adventures], client=client)
    asyncio.run(run_command(core, i, "reincarnate", display="Haru"))
    assert i.sent[0] == ("response", "✨ The White Void opens for you.", True)
    assert adventures.threads == [("✨ The White Void · Haru", discord.ChannelType.private_thread)]
    [thread] = adventures.made
    assert thread.users == [3] and thread.invitable is False
    assert thread.sent[-1].endswith("Ask me anything about this before you choose.")
    assert len(thread.views[-1].children) == 14
    assert core.store.load_creation("7", "3")["thread"] == "1000"


def test_void_without_the_channel_closes_the_creation(core):
    i = interaction(user=3, channels=[FakeChannel(4, "general")])
    asyncio.run(run_command(core, i, "reincarnate", display="Haru"))
    assert "#adventures" in i.sent[-1][1] and core.store.load_creation("7", "3") is None


def test_a_void_press_edits_and_posts_the_next_step(core):
    adventures = FakeChannel(5)
    client = ThreadsClient(core, adventures)
    asyncio.run(run_command(core, interaction(user=3, channels=[adventures], client=client), "reincarnate",
                            display="Haru"))
    [thread] = adventures.made
    rogue = next(b for b in thread.views[-1].children if b.label == "Rogue")
    press = interaction(user=3, client=client, message=thread.messages[max(thread.messages)])
    asyncio.run(CoreButton(rogue).callback(press))
    assert press.sent[0][0] == "edit" and press.sent[0][1].endswith("✔️ Rogue") and press.sent[0][2] is None
    assert thread.sent[-1].endswith("Ask me anything about this before you choose.")
    assert [b.label for b in thread.views[-1].children] == ["Acolyte", "Criminal", "Sage", "Soldier", "← Back"]


def test_begin(core):
    """The welcome's button does what /reincarnate does. It's routed by its id, so it works after a restart."""
    adventures = FakeChannel(5)
    client = ThreadsClient(core, adventures)
    item = discord.ui.Button(label="Wake in the White Void", custom_id="isekai:welcome:7:begin")

    async def press():
        i = interaction(user=3, channels=[adventures], client=client)
        i.user.display_name = "Haru"
        match = CoreButton.__discord_ui_compiled_template__.fullmatch(item.custom_id)
        await (await CoreButton.from_custom_id(i, item, match)).callback(i)
        return i
    first = asyncio.run(press())
    assert first.sent[0] == ("response", "✨ The White Void opens for you.", True)
    assert adventures.threads == [("✨ The White Void · Haru", discord.ChannelType.private_thread)]
    again = asyncio.run(press())
    assert again.sent[0][2] is True and "still open" in again.sent[0][1] and len(adventures.threads) == 1


def test_begin_with_a_living_character(core):
    core.command("7", "3", "pregen", name="Rin")
    [said] = core.command("7", "3", "reincarnate")
    assert core.button("7", "3", "isekai:welcome:7:begin") == [said] and said.ephemeral
    assert "another server" in core.button("7", "3", "isekai:welcome:8:begin")[0].text


def test_core_button_template_matches_void_and_retire():
    import re
    t = CoreButton.__discord_ui_compiled_template__
    assert re.fullmatch(t, "isekai:void:1:2:skills:toggle:stealth")
    assert re.fullmatch(t, "isekai:retire:1:2:yes") and not re.fullmatch(t, "isekai:approve:1:claim-1")
    assert re.fullmatch(t, "isekai:fight:1:Lanterns:more")
    assert re.fullmatch(t, "isekai:quest:1:12:join") and re.fullmatch(t, "isekai:quest:1:12:sure:101")


def test_private_boards_go_by_dm_and_thread_only_replies_still_answer():
    client = FakeClient()
    dms = []

    async def fake_dm(c, player, reply):
        dms.append((player, reply.text))
    import isekai_dm.bot.discord_app as app
    real, app.send_dm = app.send_dm, fake_dm
    try:
        asyncio.run(post_replies(client, [Reply("```board```", dm="42")]))
        t9 = FakeChannel(9)
        i = interaction(client=SimpleNamespace(get_channel=lambda cid: {9: t9}.get(cid)))
        asyncio.run(app.apply_replies(None, i, [Reply("📝 Kaito: dodge.", channel="9")]))
    finally:
        app.send_dm = real
    assert dms == [("42", "```board```")]
    assert i.sent == [("response", app.POSTED, True)]


def _refusal(kind, status):
    return kind(SimpleNamespace(status=status, reason="no"), "no")


def test_a_new_character_names_its_player(core):
    i = interaction()
    asyncio.run(run_command(core, i, "pregen", Settings(), name="Kaito"))
    assert i.user.nick == "Kaito" and len(i.sent) == 1 and "Kaito wakes in this world" in i.sent[0][1]


def test_long_names_fit_discord():
    import isekai_dm.bot.discord_app as app
    i = interaction()
    asyncio.run(app.apply_replies(None, i, [Reply("Hello.", nick="A" * 40)]))
    assert i.user.nick == "A" * 32


@pytest.mark.parametrize("owner", [True, False])
def test_a_name_discord_wont_let_us_change(core, owner):
    """The owner can't be renamed by any bot; for others the bot's role is too low or lacks the permission."""
    i = interaction()
    i.guild.owner_id = 1 if owner else 2
    i.user.refuses = _refusal(discord.Forbidden, 403)
    asyncio.run(run_command(core, i, "pregen", Settings(), name="Kaito"))
    where, text, private = i.sent[-1]
    assert where == "followup" and private and "Kaito" in text
    assert ("owner" in text) is owner and ("Manage Nicknames" in text) is not owner
    assert core.store.character_of("7", "1").name == "Kaito"


def test_a_name_change_that_fails_is_only_logged(core):
    i = interaction()
    i.user.refuses = _refusal(discord.HTTPException, 500)
    asyncio.run(run_command(core, i, "pregen", Settings(), name="Kaito"))
    assert len(i.sent) == 1


def test_archive_after_posting():
    t9 = FakeChannel(9)
    client = SimpleNamespace(get_channel=lambda cid: {9: t9}.get(cid))
    asyncio.run(post_replies(client, [Reply("The White Void fades.", channel="9", archive=True)]))
    assert t9.sent == ["The White Void fades."] and t9.archived



PNG = b"\x89PNG\r\n\x1a\nfake"


def test_a_board_image_goes_as_a_file_in_a_thread_privately_and_by_dm():
    thread = FakeChannel(42)
    client = FakeClient(channels=[thread])
    asyncio.run(post_replies(client, [Reply("Round 2.", channel="42", image=PNG),
                                      Reply("", dm="9", image=PNG)]))
    [f] = thread.files
    assert thread.sent == ["Round 2."] and f.filename == "board.png" and f.fp.read() == PNG
    user = client.get_user(9)
    assert user.dms == [None] and user.files[0].fp.read() == PNG
    press = interaction()
    asyncio.run(send_replies(press, [Reply("", ephemeral=True, image=PNG)]))
    assert press.sent == [("response", None, True)] and press.response.files[0].fp.read() == PNG


def test_board_has_a_text_choice(core):
    bot = IsekaiBot(core, Settings())
    board = next(c for c in bot.tree.get_commands() if c.name == "board")
    [param] = board.parameters
    assert param.name == "view" and [c.value for c in param.choices] == ["text"] and not param.required


def test_core_button_template_matches_the_warning_buttons():
    t = CoreButton.__discord_ui_compiled_template__
    m = re.fullmatch(t, "isekai:fight:123:The Lanterns:disengage:456:2:a1b2c3")
    assert m and m["kind"] == "fight"


def test_the_button_template_routes_the_format_vote():
    m = re.fullmatch(CoreButton.__discord_ui_compiled_template__, "isekai:tourney:123:The Lanterns:team")
    assert m and m["kind"] == "tourney"


def test_the_white_void_can_have_its_own_channel(srd):
    # VOID_CHANNEL keeps character creation out of the sessions channel; unset, it falls back to #adventures.
    core = BotCore(SqliteStore(), srd, Settings(void_channel="white-void"), clock=lambda: 0.0, rng=random.Random(1))
    adventures, void = FakeChannel(5), FakeChannel(6, "white-void")
    i = interaction(user=3, channels=[adventures, void], client=ThreadsClient(core, void))
    asyncio.run(run_command(core, i, "reincarnate", display="Haru"))
    assert void.threads == [("✨ The White Void · Haru", discord.ChannelType.private_thread)]
    assert getattr(adventures, "threads", []) == []
    missing = interaction(user=4, channels=[adventures], client=ThreadsClient(core, adventures))
    asyncio.run(run_command(core, missing, "reincarnate", display="Mio"))
    assert "#white-void" in missing.sent[-1][1]


def test_the_void_channel_setting():
    assert Settings().void_home == "adventures"
    assert Settings.from_env({"ADVENTURES_CHANNEL": "quests"}).void_home == "quests"
    assert Settings.from_env({"VOID_CHANNEL": "white-void"}).void_home == "white-void"


def test_closed_dms_and_a_failed_turn_dont_stop_the_rest(core, caplog):
    from isekai_dm.bot.discord_app import tick_once
    t9 = FakeChannel(9)

    class Closed:
        async def send(self, *a, **kw):
            raise discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "closed")

    def run(turn):
        if turn == "bad":
            raise RuntimeError("boom")
        return [Reply("a hint", dm="1"), Reply("Round 2", channel="9")]
    client = SimpleNamespace(core=SimpleNamespace(due=lambda ids: (["bad", "good"], []), run=run),
                             get_channel=lambda cid: t9, get_user=lambda uid: Closed())
    asyncio.run(tick_once(client, ["7"]))
    assert t9.sent == ["Round 2"] and "boom" in caplog.text


# --- Plan 14: duels -------------------------------------------------------------------------------------------

def _accepted(core, channels, i=None):
    for uid, name in ((1, "Kaito"), (2, "Mira")):
        asyncio.run(run_command(core, interaction(user=uid), "pregen", name=name))
    asyncio.run(run_command(core, interaction(user=1), "duel_challenge", player="2"))
    client = FakeClient(core, channels)
    i = interaction(user=2, channels=channels, client=client, message=FakeMessage(1, "x", None))
    asyncio.run(apply_replies(core, i, core.button("7", "2", "isekai:duel:7:⚔1:accept")))
    return i, client


def test_accepting_a_duel_opens_its_thread(core):
    adventures = FakeChannel(5)
    thread = FakeChannel(1000)
    _accepted(core, [adventures, thread])
    assert adventures.threads == [("⚔️ Kaito and Mira", discord.ChannelType.public_thread)]
    assert core.store.load_fight("7", "⚔1")["thread"] == "1000"
    assert "<@1>" in str(thread.sent[0])


def test_a_duel_without_the_channel_is_called_off(core):
    i, _ = _accepted(core, [FakeChannel(4, "general")])
    assert "called off" in i.sent[-1][1] and core.store.duels("7") == []


def test_a_duel_whose_thread_fails_is_called_off(core):
    class Locked(FakeChannel):
        async def create_thread(self, **kw):
            raise discord.Forbidden(SimpleNamespace(status=403, reason="no"), "no")
    i, _ = _accepted(core, [Locked(5)])
    assert "called off" in i.sent[-1][1] and core.store.duels("7") == []


def test_duel_buttons_are_routed():
    template = CoreButton.__discord_ui_compiled_template__
    assert template.fullmatch("isekai:duel:7:⚔1:accept")


def _asked(core, channels):
    for uid, name in ((1, "Kaito"), (2, "Mira")):
        asyncio.run(run_command(core, interaction(user=uid), "pregen", name=name))
        core.store.update_profile("7", name, lambda p: p.update(graduated=True), default={})
    i = interaction(user=1, channels=channels)
    asyncio.run(run_command(core, i, "duel_lethal", player="2", reason="honor"))
    return i


def test_a_fight_to_the_death_needs_the_admin_channel(core):
    i = _asked(core, [FakeChannel(4, "general")])
    assert "#" in i.sent[0][1] and i.sent[0][2] and core.store.duels("7") == []


def test_the_targets_answer_keeps_the_buttons(core):
    admins = FakeChannel(9, Settings().admin_channel)
    _asked(core, [admins])
    request = core.store.load_request("7", "pvp-1")
    assert request["message"]
    i = interaction(user=2, channels=[admins])
    asyncio.run(run_command(core, i, "duel_answer", text="so be it"))
    message = asyncio.run(admins.fetch_message(int(request["message"])))
    assert "so be it" in message.content and message.view is not None


def test_a_notice_that_fails_doesnt_stop_the_turns(caplog):
    from isekai_dm.bot.discord_app import tick_once
    t9 = FakeChannel(9)

    async def fetch(cid):
        raise discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "gone")
    notices = [Reply("🏁 a duel's result", channel="5"), Reply("🌙 paused", channel="9")]
    client = SimpleNamespace(core=SimpleNamespace(due=lambda ids: (["good"], notices),
                                                  run=lambda turn: [Reply("Round 2", channel="9")]),
                             get_channel=lambda cid: {9: t9}.get(cid), fetch_channel=fetch)
    asyncio.run(tick_once(client, ["7"]))
    assert t9.sent == ["🌙 paused", "Round 2"] and "gone" in caplog.text


# --- Plan 16: portraits ------------------------------------------------------------------------------

def _artist(srd, tmp_path, painter):
    from isekai_dm.bot.gallery import open_gallery
    from isekai_dm.bot.portraits import set_look
    core = BotCore(SqliteStore(), srd, Settings(), clock=lambda: 0.0, rng=random.Random(1), painter=painter,
                   gallery=open_gallery(str(tmp_path)))
    for player, name in (("1", "Kaito"), ("2", "Mira")):
        core.command("7", player, "pregen", name=name)
        set_look(core.store, "7", name, "Tall, with a scar.")
    return core


async def _press_paint(core, user, **kw):
    [offer] = core.command("7", str(user), "portrait")
    i = interaction(user=user, client=FakeClient(core), **kw)
    item = SimpleNamespace(custom_id=offer.buttons[0].custom_id)
    assert re.fullmatch(CoreButton.__discord_ui_compiled_template__, item.custom_id)
    button = CoreButton.__new__(CoreButton)
    button.item = item
    return i, CoreButton.callback(button, i)


class Slow:
    def __init__(self):
        import threading

        from isekai_dm.ai.painter import FakePainter
        self.fake, self.go, self.now, self.most = FakePainter(), threading.Event(), 0, 0

    def paint(self, prompt, who=""):
        self.now += 1
        self.most = max(self.most, self.now)
        assert self.go.wait(5)
        self.now -= 1
        return self.fake.paint(prompt, who)


def test_the_story_goes_on(srd, tmp_path):
    from isekai_dm.ai.client import text_result
    from isekai_dm.bot.discord_app import tick_once
    painter = Slow()
    core = _artist(srd, tmp_path, painter)
    core.dm.client = SimpleNamespace(respond=lambda request: text_result("The fog lifts."))
    core.command("7", "1", "party_create", name="Lanterns")
    core.thread_created("7", "Lanterns", "9")
    core.command("7", "1", "session_start")
    t9 = FakeChannel(9)

    async def main():
        presses = [await _press_paint(core, u) for u in (1, 2)]
        tasks = [asyncio.create_task(coro) for _, coro in presses]
        while not painter.now:
            await asyncio.sleep(0.01)
        await asyncio.wait_for(tick_once(SimpleNamespace(core=core, get_channel={9: t9}.get), ["7"]), 5)
        assert t9.sent == ["The fog lifts."] and not any(t.done() for t in tasks)
        assert all("at work" in i.sent[0][1] for i, _ in presses)
        painter.go.set()
        await asyncio.wait_for(asyncio.gather(*tasks), 10)
        return [i for i, _ in presses]

    for i in asyncio.run(main()):
        kind, _text, private = i.sent[-1]
        assert kind == "followup" and private
    assert painter.most == 1


def test_the_answer_is_late(srd, tmp_path):
    from isekai_dm.ai.painter import FakePainter
    core = _artist(srd, tmp_path, FakePainter())

    async def main():
        i, coro = await _press_paint(core, 1)

        async def gone(*a, **kw):
            raise discord.NotFound(SimpleNamespace(status=404, reason="Unknown Webhook"), "expired")
        i.followup.send = gone
        await coro
    asyncio.run(main())
    [r] = core.command("7", "1", "portrait")
    assert r.image and r.buttons[0].label == "Reroll (2 left)"


def test_the_painting_happens_even_if_the_answer_fails(srd, tmp_path):
    from isekai_dm.ai.painter import FakePainter
    core = _artist(srd, tmp_path, FakePainter())

    async def main():
        i, coro = await _press_paint(core, 1)

        async def broken(*a, **kw):
            raise discord.HTTPException(SimpleNamespace(status=500, reason="x"), "x")
        i.response.edit_message = broken
        with pytest.raises(discord.HTTPException):
            await coro
    asyncio.run(main())
    assert core.command("7", "1", "portrait")[0].image       # and the player isn't stuck with "already painting"


def test_the_warning_reaches_the_admins(srd, tmp_path):
    from isekai_dm.ai.painter import FakePainter
    from isekai_dm.bot.discord_app import tick_once
    from isekai_dm.bot.portraits import DAY
    core = _artist(srd, tmp_path, FakePainter())
    job = core.button("7", "1", core.command("7", "1", "portrait")[0].buttons[0].custom_id)[0].job
    core.paint(job)
    record = lambda: core.store.load_profile("7", "Kaito")["portrait"]
    core.clock = lambda: 83 * DAY
    client = FakeClient(core)
    client.get_guild = lambda gid: SimpleNamespace(id=gid, text_channels=[])
    asyncio.run(tick_once(client, ["7"]))
    assert record()["warned"] is None                      # no admin channel: nobody was told
    desk = FakeChannel(6, "isekai-admin")
    client.get_guild = lambda gid: SimpleNamespace(id=gid, text_channels=[desk])
    core.clock = lambda: 84 * DAY
    asyncio.run(tick_once(client, ["7"]))
    assert "Kaito" in desk.sent[0] and record()["warned"] == 84 * DAY
    [button] = desk.views[0].children
    boss = interaction(user=3, roles=["isekai-admin"], client=client)
    press = CoreButton.__new__(CoreButton)
    press.item = SimpleNamespace(custom_id=button.custom_id)
    asyncio.run(CoreButton.callback(press, boss))
    assert record()["forever"] and boss.sent[0][0] == "edit"


# --- the buttons that build a turn ---------------------------------------------------------------------

def test_a_turn_is_built_with_buttons_and_a_form(core):
    """The card, then Move, then a typed square: each press is routed by its id, and the form's answer edits the message."""
    from test_bot_fights import SPEC, party

    from isekai_dm.bot.fights import load_fight, start_fight
    core.store = party(core.store, players=(("1", "kaito"), ("2", "mira")))
    core.store.save_party("7", core.store.load_party("g", "Lanterns") | {"thread": "9"})
    for p in ("1", "2"):
        core.store.save_character("7", p, core.store.character_of("g", p))
        core.store.save_session("7", "Lanterns", core.store.load_session("g", "Lanterns"))
    start_fight(core.srd, core.store, "7", "Lanterns", SPEC, random.Random(5), 0.0)
    thread, forms = FakeChannel(9, "Lanterns"), []
    client = FakeClient(core, channels=[thread])

    async def press(custom_id):
        i = interaction(user=1, client=client)

        async def send_modal(form):
            i.response._done = True
            forms.append(form)
        i.response.send_modal = send_modal
        item = discord.ui.Button(custom_id=custom_id)
        match = CoreButton.__discord_ui_compiled_template__.fullmatch(custom_id)
        await (await CoreButton.from_custom_id(i, item, match)).callback(i)
        return i

    def offered(label, *path):
        fight = load_fight(core.store, "7", "Lanterns")
        from isekai_dm.bot import action_buttons as ab
        q = ab.follow(fight, core.srd, "1", path)
        return next(b.custom_id for b in core._act_buttons("7", fight, "1", path, q, 0) if b.label.startswith(label))
    move = offered("Move")
    i = asyncio.run(press(move))
    assert i.sent[0][0] == "edit" and any(b.label == "Pick a square…" for b in i.sent[0][2].children)
    asyncio.run(press(offered("Pick a square", move.rpartition(".")[2])))
    [form] = forms
    form.square._value = "b4"
    answer = interaction(user=1, client=client)

    async def submit():
        await form.on_submit(answer)
    asyncio.run(submit())
    assert answer.sent[0][0] == "edit" and "move to B4" in answer.sent[0][1]
    assert thread.sent == []                                             # the thread hears of a turn when it ends
    fight = load_fight(core.store, "7", "Lanterns")
    end = next(b.custom_id for b in core._act_menu("7", fight, "1") if b.label == "End turn")
    asyncio.run(press(end))
    assert "move to B4" in thread.sent[-1]


def test_a_practice_fight_opens_its_own_thread(core):
    """The real slash command: a private answer, a public thread under #adventures, and the fight begun in it."""
    core.command("7", "1", "pregen", name="Kaito")
    adventures, thread = FakeChannel(9), FakeChannel(1000, "practice")
    client = FakeClient(core, channels=[adventures, thread])
    command = next(c for c in IsekaiBot(core, Settings()).tree.get_commands() if c.name == "practice")
    i = interaction(user=1, client=client, channels=[adventures])
    asyncio.run(command.callback(i))
    assert adventures.threads == [("🎯 Kaito's practice", discord.ChannelType.public_thread)]
    assert "Nothing is at stake" in i.sent[0][1] and len(i.sent) == 1
    assert thread.sent[0].startswith("<@1>") and len(core.store.fights("7")) == 1
    asyncio.run(command.callback(stopped := interaction(user=1, client=client), discord.app_commands.Choice(name="stop", value="stop")))
    assert "ends in a moment" in stopped.sent[0][1]
