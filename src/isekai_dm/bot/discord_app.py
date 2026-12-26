"""The discord.py adapter. It only translates: Discord events and slash commands go into BotCore, and Replies come
back out as messages. Every decision stays in BotCore."""
from __future__ import annotations

import asyncio
import hashlib
import io
import logging
from concurrent.futures import ThreadPoolExecutor
from weakref import WeakKeyDictionary

import aiohttp
import discord
from discord import app_commands

from isekai_dm.bot import newcomers
from isekai_dm.bot.bible import KINDS
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import WAKING, BotCore, Button, Reply
from isekai_dm.bot.notices import TICKET_DESK, command_posts, notice_posts, read_notice, with_links
from isekai_dm.bot.profiles import GENDERS
from isekai_dm.bot.quests import BOARD, BOSS_KINDS
from isekai_dm.bot.server_roles import (
    OPEN_NOW,
    arrive,
    channel_ids,
    close_door,
    door_closed,
    door_preview,
    make_roles,
    open_door,
    post_patch_notes,
    wake,
    welcome_back,
)
from isekai_dm.bot.tickets import KINDS as TICKET_KINDS
from isekai_dm.rules.quests import DIFFICULTIES

log = logging.getLogger("isekai_dm.bot")
TICK_SECONDS = 1.0
TROUBLE = (discord.HTTPException, aiohttp.ClientError, OSError)     # Discord said no, or couldn't be reached
# One painting at a time, in a thread of its own: friends waiting for portraits never take the threads DM turns need.
ARTIST = ThreadPoolExecutor(max_workers=1, thread_name_prefix="artist")
PAINTINGS: set[asyncio.Task] = set()        # scenes a DM turn asked for, held on to until they're posted
POSTED = "✅ Posted in the thread."
DO_ACTIONS = ("dodge", "dash", "disengage", "hide", "search", "help", "grapple", "shove", "knock down", "escape", "let go")


def make_intents() -> discord.Intents:
    intents = discord.Intents.default()      # guilds and guild messages
    intents.message_content = True           # free-flowing chat in party threads
    return intents


def has_admin_role(member, settings: Settings) -> bool:
    """Admin rights belong to a Discord role, so co-admins can be added later."""
    return any(role.name == settings.admin_role for role in getattr(member, "roles", ()))


SETUP_CATEGORY = "Isekai"
SETUP_REASON = "Isekai-DM /admin setup"
NEEDS_PERMISSIONS = ("I'm missing permissions: give my role Manage Channels, Manage Roles and Manage Threads (Server "
                     "Settings → Roles), then run /admin setup again. You can take Manage Channels away afterwards. If it still fails, "
                     "move my role above the others.")


def can_run_setup(guild, member, settings: Settings) -> bool:
    """The server owner, anyone with Manage Server, or the admin role: before setup the role may not exist yet."""
    perms = getattr(member, "guild_permissions", None)
    return (member.id == guild.owner_id or bool(perms and (perms.manage_guild or perms.administrator))
            or has_admin_role(member, settings))


HUSH_SECONDS = 600                      # how long before someone is told again why their messages go
HUSHED = ("Only the players in {thread} can type there, so I removed your message. You're welcome to read along{tavern}.")


async def hush(message, settings: Settings, tell: bool) -> bool:
    """Remove an outsider's message from an adventure's thread, and (if `tell`) say why: privately, with their words
    given back, or in a note that soon goes. Returns whether it's gone."""
    try:
        await message.delete()
    except discord.NotFound:                 # someone else was quicker
        pass
    except TROUBLE as e:
        log.warning("Couldn't remove an outsider's message (error %s). Does my role have Manage Messages?", _code(e))
        return False
    if not tell:
        return True
    tavern = discord.utils.get(message.guild.text_channels, name=settings.tavern_channel)
    why = HUSHED.format(thread=message.channel.mention, tavern=f", and to talk in {tavern.mention}" if tavern else "")
    words = f"\n\nYou wrote:\n{message.content[:1500]}" if message.content else ""
    try:
        try:
            await message.author.send(why + words)
        except discord.Forbidden:            # they take no private messages
            await message.channel.send(f"{message.author.mention} {why}", delete_after=10)
    except TROUBLE as e:
        log.warning("Couldn't tell an outsider why their message went (error %s).", _code(e))
    return True


_setting_up: WeakKeyDictionary = WeakKeyDictionary()       # a lock for each store


async def setup_server(guild, member, settings: Settings, store, tree) -> str:
    """Create what the bot needs and is missing: the admin role (given to whoever ran setup), an Isekai category, the
    channels that greet a new player, the thread channels (players talk only in their threads), the party finder and a
    hidden admin channel. Any channel already there by name is left as it is; then the greeting posts are brought up to
    date. Running it twice changes nothing."""
    async with _setting_up.setdefault(store, asyncio.Lock()):       # two at once would make everything twice
        return await _set_up(guild, member, settings, store, tree)


async def _place_first(channel, category, above: list) -> None:
    """Move a new channel up under `above`, at the top of a category that was there before. Its place is worked out from
    discord.py's cache, so wait until that has heard of the move before the next one."""
    try:
        await channel.move(beginning=True, offset=len(above), reason=SETUP_REASON)
    except (discord.HTTPException, ValueError) as e:       # only its place in the list
        log.warning("Couldn't move #%s up: %s", channel.name, e)
        return
    for _ in range(20):
        if category.text_channels[:len(above) + 1] == [*above, channel]:
            return
        await asyncio.sleep(0.1)


async def _set_up(guild, member, settings: Settings, store, tree) -> str:
    made, kept = [], []
    try:
        role = discord.utils.get(guild.roles, name=settings.admin_role)
        if role is None:
            role = await guild.create_role(name=settings.admin_role, reason=SETUP_REASON)
            made.append(f"role {role.name}")
        else:
            kept.append(f"role {role.name}")
        if role not in member.roles:
            await member.add_roles(role, reason=SETUP_REASON)
        new_roles, too_strong = await make_roles(guild, settings)
        made += [f"role {name}" for name in new_roles]
        threads_only = {guild.default_role: discord.PermissionOverwrite(send_messages=False,
                                                                        send_messages_in_threads=True),
                        guild.me: discord.PermissionOverwrite(send_messages=True, send_messages_in_threads=True,
                                                              create_public_threads=True,
                                                              create_private_threads=True)}
        hidden = {guild.default_role: discord.PermissionOverwrite(view_channel=False),
                  role: discord.PermissionOverwrite(view_channel=True, send_messages=True),
                  guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True)}
        no_threads = {"create_public_threads": False, "create_private_threads": False}
        read_only = {guild.default_role: discord.PermissionOverwrite(send_messages=False, send_messages_in_threads=False,
                                                                     **no_threads),
                     guild.me: discord.PermissionOverwrite(send_messages=True)}
        greeting = {**read_only, guild.default_role: discord.PermissionOverwrite(      # newcomers see it, door or no door
            view_channel=True, read_message_history=True, send_messages=False, send_messages_in_threads=False, **no_threads)}
        desk = {guild.default_role: discord.PermissionOverwrite(send_messages=False, send_messages_in_threads=True,
                                                                **no_threads),
                role: discord.PermissionOverwrite(manage_threads=True),          # so admins see every ticket
                guild.me: discord.PermissionOverwrite(send_messages=True, send_messages_in_threads=True,
                                                      create_private_threads=True, manage_threads=True)}
        greeters = [(settings.welcome_channel, "Start here: what this is, and how to begin.", greeting),
                    (settings.faq_channel, "Questions and answers.", read_only),
                    (settings.commands_channel, "Type any command here. The first messages list them all.", {}),
                    (settings.tickets_channel, ("Something wrong, or a question? Tickets are private: only you and the "
                                                "admins see yours."), desk),
                    (settings.patch_notes_channel, "What's new in the game.", read_only),
                    (settings.tavern_channel, "Pull up a chair and talk. No commands here, and the DM isn't listening.",
                     {guild.default_role: discord.PermissionOverwrite(use_application_commands=False, **no_threads)})]
        first = [name for name, _topic, _overwrites in greeters]
        wanted = [*greeters, (settings.adventures_channel, "Party threads: sessions are played here, one thread per party.",
                   threads_only),
                  (settings.quest_channel, "The Adventurers' Guild: short quests for graduates, each played in a thread.",
                   threads_only)]
        if settings.void_channel and settings.void_channel != settings.adventures_channel:
            wanted.append((settings.void_channel, "The White Void: each new character is made in a private thread.",
                           threads_only))
        finder = "Looking for a party? Post here. Leaders invite with /party invite; start your own with /party create."
        wanted += [(settings.party_finder_channel, finder, {}),
                   (settings.admin_channel, "Sibling claims and admin tools. Admins only.", hidden)]
        category, older = None, False                # the category it's making channels in; was that there before?
        for name, topic, overwrites in wanted:
            if discord.utils.get(guild.text_channels, name=name) is not None:
                kept.append(f"#{name}")
                continue
            if category is None:
                category = discord.utils.get(guild.categories, name=SETUP_CATEGORY)
                older = category is not None
                category = category or await guild.create_category(SETUP_CATEGORY, reason=SETUP_REASON)
            channel = await guild.create_text_channel(name, category=category, topic=topic, overwrites=overwrites,
                                                      reason=SETUP_REASON)
            made.append(f"#{name}")
            if older and name in first:
                above = [discord.utils.get(category.text_channels, name=n) for n in first[:first.index(name)]]
                await _place_first(channel, category, [c for c in above if c is not None])
        settled = await welcome_back(guild, settings, store)
    except discord.Forbidden:
        return NEEDS_PERMISSIONS
    lines = []
    if made:
        lines.append("Created: " + ", ".join(made) + (f" (in the {SETUP_CATEGORY} category)." if category else "."))
    if kept:
        lines.append("Already there: " + ", ".join(kept) + ".")
    lines.append(f"You have the {settings.admin_role} role.")
    tickets = discord.utils.get(guild.text_channels, name=settings.tickets_channel)
    if not all(tickets.permissions_for(who).manage_threads for who in (role, guild.me)):
        lines.append(f"⚠️ In #{settings.tickets_channel}, give the {settings.admin_role} role and mine Manage Threads. Without "
                     "it the admins can't see tickets, or I can't lock them.")
    stories = [c for name in dict.fromkeys((settings.adventures_channel, settings.quest_channel))
               if (c := discord.utils.get(guild.text_channels, name=name)) is not None]
    if untidy := [f"#{c.name}" for c in stories if not c.permissions_for(guild.me).manage_messages]:
        lines.append(f"⚠️ Give my role Manage Messages, for {' and '.join(untidy)}. Without it I can't remove what people outside "
                     "an adventure type in its thread.")
    if too_strong:
        lines.append(f"⚠️ I won't give out {', '.join(too_strong)}: there's a role by that name with permissions that not everyone "
                     "has. Rename it, or take them away, then run /admin setup again.")
    if settled:
        lines.append(f"Gave {settled} player{'s' if settled > 1 else ''} their roles.")
    lines += await publish_notices(guild, store, settings, tree)
    if await post_patch_notes(guild, store, settings):
        lines.append(f"Posted in #{settings.patch_notes_channel}.")
    return "\n".join([*lines, "🚪 The door is closed to newcomers." if door_closed(guild) else OPEN_NOW])


async def publish_notices(guild, store, settings: Settings, tree) -> list[str]:
    """Put up the welcome, the FAQ, the command list and the ticket desk, or bring them up to date: what's missing is posted, what changed
    is edited, what's no longer needed is deleted, and the rest is left alone. Returns what to tell the admin."""
    server, ids = str(guild.id), channel_ids(guild, settings)
    begin = (Button("Wake in the White Void", f"isekai:welcome:{server}:begin", "success"),)
    welcome, no_welcome = read_notice(settings.welcome_file)
    faq, no_faq = read_notice(settings.faq_file)
    lines = [f"⚠️ {trouble}, so #{name} wasn't changed." for trouble, name in
             ((no_welcome, settings.welcome_channel), (no_faq, settings.faq_channel)) if trouble]
    changed = []
    for kind, name, posts, buttons in (
            ("welcome", settings.welcome_channel, notice_posts(with_links(welcome, ids)), begin),
            ("faq", settings.faq_channel, notice_posts(with_links(faq, ids)), ()),
            ("commands", settings.commands_channel, command_posts(tree), ()),
            ("tickets", settings.tickets_channel, [TICKET_DESK],
             tuple(Button(label, f"isekai:ticket:{server}:open:{key}", "secondary") for key, label in TICKET_KINDS.items()))):
        channel = discord.utils.get(guild.text_channels, name=name)
        if channel is None or not posts:
            continue
        try:
            if await _publish(store, server, kind, channel, posts, buttons):
                changed.append(f"#{name}")
        except discord.HTTPException as e:
            log.warning("Couldn't post the %s: %s", kind, e)
            lines.append(f"⚠️ I couldn't post in #{name}. Check that I can see it, read its history and send messages there, "
                         "then run /admin setup again.")
    return ([f"Brought up to date: {', '.join(changed)}."] if changed else []) + lines


async def _publish(store, server: str, kind: str, channel, posts: list[str], buttons) -> bool:
    """One channel's posts, with the buttons under the last. True if anything changed."""
    saved = store.notices(server)
    rows = {int(key.rpartition(":")[2]): row for key, row in saved.items() if key.startswith(f"{kind}:")}
    messages = {}
    for i, row in rows.items():
        if row["channel"] == str(channel.id):
            try:
                messages[i] = await channel.fetch_message(int(row["message"]))
            except discord.NotFound:
                pass
    # Discord adds posts only at the end, so when one is gone those after it are posted again, to keep the order.
    good = next((i for i in range(len(posts)) if i not in messages), len(posts))
    changed = False
    for i in sorted(rows):
        if i >= good:
            if i in messages:
                await messages[i].delete()
            store.delete_notice(server, f"{kind}:{i}")
            changed = True
    for i, text in enumerate(posts):
        view = make_view(buttons) if i == len(posts) - 1 else None
        mark = hashlib.sha256(repr((text, buttons if view else ())).encode()).hexdigest()
        if i < good:
            if rows[i]["hash"] == mark:
                continue
            message = messages[i]
            await message.edit(content=text, view=view)
        else:
            message = await channel.send(text, view=view)
        store.save_notice(server, f"{kind}:{i}", {"channel": str(channel.id), "message": str(message.id), "hash": mark})
        changed = True
    return changed


STYLES = {"success": discord.ButtonStyle.success, "danger": discord.ButtonStyle.danger,
          "secondary": discord.ButtonStyle.secondary}


def make_view(buttons) -> discord.ui.View | None:
    if not buttons:
        return None
    view = discord.ui.View(timeout=None)      # persistent: presses are routed by ClaimButton's template
    for b in buttons:
        view.add_item(discord.ui.Button(label=b.label, custom_id=b.custom_id, style=STYLES[b.style],
                                        disabled=b.disabled))
    return view


ALT_MAX = 1024                               # Discord's limit for a picture's description


def attach(r: Reply) -> dict:
    """The image as a file attachment (a fresh discord.File each send: one can only be sent once)."""
    if not r.image:
        return {}
    alt = r.alt if len(r.alt) <= ALT_MAX else f"{r.alt[:ALT_MAX - 3]}..."
    return {"file": discord.File(io.BytesIO(r.image), filename=r.image_name, description=alt or None)}


async def send_replies(interaction, replies: list[Reply]) -> None:
    """The first reply answers the slash command; the rest follow up."""
    for r in replies:
        extra = {"view": make_view(r.buttons)} if r.buttons else {}
        extra |= attach(r)
        if not interaction.response.is_done():
            await interaction.response.send_message(r.text or None, ephemeral=r.ephemeral, **extra)
        else:
            await interaction.followup.send(r.text or None, ephemeral=r.ephemeral, **extra)


async def post_replies(client, replies: list[Reply]) -> None:
    """Unprompted posts, then any painting they ask for, which nobody waits for. It's made even if sending failed: it's
    been counted."""
    try:
        await _post(client, replies)
    finally:
        for r in replies:
            if r.job:
                task = asyncio.create_task(_paint_and_post(client, r.job))
                PAINTINGS.add(task)
                task.add_done_callback(PAINTINGS.discard)


async def _paint_and_post(client, job) -> None:
    try:
        await _post(client, await asyncio.get_running_loop().run_in_executor(ARTIST, client.core.paint, job))
    except Exception:  # nobody waits for this task, so its trouble is only logged
        log.exception("A scene couldn't be painted or shown")


async def _post(client, replies: list[Reply]) -> None:
    """Batch replies, pauses, the White Void's steps and fight rounds into their threads, and private boards to hidden
    fighters."""
    for r in replies:
        if r.dm:
            await send_dm(client, r.dm, r)
            continue
        if r.admin:
            await post_admin(client.core, client.get_guild(int(r.server)), r)
            continue
        if r.board:
            await post_quest(client.core, client.get_guild(int(r.server)), r)
            continue
        if r.call:
            await post_call(client.core, client.get_guild(int(r.server)), r)
            continue
        if r.quest:                          # a raid whose call has run out: nobody pressed anything
            await open_quest_thread(client.core, client, client.get_guild(int(r.server)), r)
            continue
        channel = client.get_channel(int(r.channel))
        if channel is None:
            channel = await client.fetch_channel(int(r.channel))
        extra = {"view": make_view(r.buttons)} if r.buttons else {}
        await channel.send(r.text or None, **extra, **attach(r))
        if r.archive:
            await channel.edit(archived=True)


async def tick_once(client, server_ids: list[str]) -> None:
    """One timer tick: post pause notices, then run each due DM turn in a worker thread (a model call takes seconds
    and must not block Discord's event loop) and post its replies."""
    turns, notices = client.core.due(server_ids)
    for notice in notices:
        try:
            await post_replies(client, [notice])
        except Exception:  # a deleted thread must not drop the turns: their fights would wait for ever
            log.exception("A notice couldn't be posted in %s", notice.channel)
    for turn in turns:
        try:
            await post_replies(client, await asyncio.to_thread(client.core.run, turn))
        except Exception:  # one party's trouble must not drop the other parties' turns
            log.exception("A turn failed for %s", getattr(turn, "party", turn))


def admin_channel(guild, settings: Settings):
    return discord.utils.get(guild.text_channels, name=settings.admin_channel)


async def post_admin(core: BotCore, guild, r: Reply) -> None:
    """Post a request into the admin channel (and remember its message), or edit one posted before, if it's still there."""
    channel = admin_channel(guild, core.settings)
    if channel is None:
        log.warning("No #%s channel on server %s; an admin message was dropped.", core.settings.admin_channel, guild.id)
        return
    if r.message_id:
        try:
            message = await channel.fetch_message(int(r.message_id))
        except discord.NotFound:
            log.info("An admin message to edit was deleted.")
            return
        await message.edit(content=r.text, view=make_view(r.buttons))
        return
    message = await channel.send(r.text, view=make_view(r.buttons))
    if r.ticket:
        core.ticket_noticed(str(guild.id), r.ticket, str(message.id))
    elif r.warned:
        core.portrait_warned(str(guild.id), r.warned)
    elif r.buttons:
        core.request_posted(str(guild.id), r.buttons[0].custom_id.split(":")[3], str(message.id))


_posting: WeakKeyDictionary = WeakKeyDictionary()          # a lock for each core


async def post_quest(core: BotCore, guild, r: Reply) -> None:
    """Put a quest's post up in the guild's channel, or bring it up to date. One that was deleted is posted again while the
    quest is open. Without the channel, /quest does everything the posts do."""
    channel = discord.utils.get(guild.text_channels, name=core.settings.quest_channel) if guild else None
    if channel is not None:
        async with _posting.setdefault(core, asyncio.Lock()):        # two at once would post a new quest twice
            await _put_up(core, channel, r)


def quest_home(core: BotCore, guild):
    """Where quests' threads and a raid's call go: the guild's channel or, without one, the adventures channel."""
    channels = guild.text_channels if guild else ()
    return (discord.utils.get(channels, name=core.settings.quest_channel)
            or discord.utils.get(channels, name=core.settings.adventures_channel))


async def post_call(core: BotCore, guild, r: Reply) -> None:
    """Put up a raid's call, which pings its raiders, or bring it up to date. One that was deleted is posted again,
    without pings, while the call is on."""
    channel = quest_home(core, guild)
    if channel is None:
        log.warning("No channel for a raid's call on server %s.", r.server)
        return
    async with _posting.setdefault(core, asyncio.Lock()):
        post = core.call_post(r.server, r.call) or r             # without a group left, the reply has the last word
        view, pings = make_view(post.buttons), discord.AllowedMentions(everyone=False, roles=False, users=True)
        try:
            if post.message_id:
                try:
                    message = await channel.fetch_message(int(post.message_id))
                    if message.content != post.text:
                        await message.edit(content=post.text, view=view)
                    return
                except discord.NotFound:
                    pings = discord.AllowedMentions.none()
            if post.buttons:
                message = await channel.send(post.text, view=view, allowed_mentions=pings)
                core.call_posted(r.server, r.call, str(message.id))
        except discord.HTTPException as e:   # the raiders can still press Leave or wait; the press behind it goes on
            log.warning("Couldn't post a raid's call: %s", e)


async def _put_up(core: BotCore, channel, r: Reply) -> None:
    post = core.quest_post(r.server, r.board)
    if post is None:
        return
    view = make_view(post.buttons)
    try:
        if post.message_id:
            try:
                message = await channel.fetch_message(int(post.message_id))
                if message.content != post.text:         # the text says who's in, and so which buttons it has
                    await message.edit(content=post.text, view=view)
                return
            except discord.NotFound:
                pass
        if post.buttons:
            message = await channel.send(post.text, view=view)
            core.quest_posted(r.server, r.board, str(message.id))
    except discord.HTTPException as e:       # the post is only a notice: the press or the turn behind it goes on
        log.warning("Couldn't post a quest in #%s: %s", core.settings.quest_channel, e)


async def send_dm(client, player: str, reply: Reply | str) -> None:
    """A direct message. A player who doesn't take them (DMs closed) misses it; nothing else is held up."""
    try:
        user = client.get_user(int(player)) or await client.fetch_user(int(player))
        if isinstance(reply, str):
            await user.send(reply)
        else:
            await user.send(reply.text or None, **attach(reply))
    except discord.HTTPException as e:
        log.warning("Couldn't send a direct message: %s", e)


async def apply_replies(core: BotCore, interaction, replies: list[Reply]) -> None:
    """Send the replies, then make any painting they ask for. It's made even if sending failed: it's been counted."""
    try:
        await route_replies(core, interaction, replies)
    finally:
        for r in replies:
            if r.job:
                await run_job(core, interaction, r.job)


async def run_job(core: BotCore, interaction, job) -> None:
    replies = await asyncio.get_running_loop().run_in_executor(ARTIST, core.paint, job)
    try:
        await route_replies(core, interaction, replies)
    except discord.HTTPException as e:       # after 15 minutes Discord takes no more answers; /portrait shows it
        log.warning("A portrait couldn't be shown: %s", e)


async def route_replies(core: BotCore, interaction, replies: list[Reply]) -> None:
    if any(r.lock for r in replies):
        await finish_ticket(core, interaction, replies)
        return
    await _route(core, interaction, replies)


async def finish_ticket(core: BotCore, interaction, replies: list[Reply]) -> None:
    """The ticket is already closed in the store, so each step is taken whatever becomes of the others."""
    for r in replies:
        try:
            if r.lock:
                await lock_thread(interaction, r)
            else:
                await _route(core, interaction, [r])
        except TROUBLE as e:
            log.warning("A step of closing a ticket failed (error %s).", _code(e))


def _code(e: Exception):
    return getattr(e, "code", None) or type(e).__name__


async def _route(core: BotCore, interaction, replies: list[Reply]) -> None:
    """Route each Reply: a DM, the admin channel, an edit of the pressed message, a party thread, or the answer."""
    answer, posts = [], []
    for r in replies:
        if r.form:
            await ask_form(core, interaction, r.form)
        elif r.ask:
            await interaction.response.send_modal(SquareForm(core, r.ask))
        elif r.dm:
            await send_dm(interaction.client, r.dm, r)
        elif r.admin:
            await post_admin(core, interaction.guild, r)
        elif r.board or r.call:
            posts.append(r)
        elif r.edit:
            view = make_view(r.buttons)
            if not interaction.response.is_done():
                await interaction.response.edit_message(content=r.text, view=view)
            else:
                await interaction.message.edit(content=r.text, view=view)
        elif r.channel:
            await post_replies(interaction.client, [r])
        else:
            answer.append(r)
    if not answer and not interaction.response.is_done():   # everything went elsewhere: still answer Discord
        answer = [Reply(POSTED, ephemeral=True)]
    await send_replies(interaction, answer)
    if any(r.wakes for r in replies):        # before their White Void: they may not see its channel yet
        await wake(interaction, core.settings)
    for r in posts:                          # after the answer: Discord waits only three seconds for that
        await (post_call if r.call else post_quest)(core, interaction.guild, r)
    for r in replies:
        if r.quest:
            await open_quest_thread(core, interaction.client, interaction.guild, r, interaction)
        elif r.thread:
            await open_thread(core, interaction, r)
        if r.private_thread:
            await open_void_thread(core, interaction, r, core.settings)
    if nick := next((r.nick for r in replies if r.nick), None):
        await rename(interaction, nick)
    if class_index := next((r.class_index for r in replies if r.class_index), None):
        await arrive(interaction, core.settings, class_index)


NICK_MAX = 32                                # Discord's limit
OWNERS_NAME = ("Discord doesn't let a bot rename the server's owner. To go by {name} here, change your nickname "
               "yourself: right-click your name (or hold it on a phone), then Edit Server Profile.")
NO_RENAME = ("I couldn't change your name here to {name}. An admin can fix that for next time: give my role Manage "
             "Nicknames, and move it above yours in Server Settings → Roles. You can also change it yourself.")


async def rename(interaction, name: str) -> None:
    """The player goes by their new character's name on this server. If Discord refuses, only they are told."""
    try:
        try:
            await interaction.user.edit(nick=name[:NICK_MAX], reason="Their new character's name")
        except discord.Forbidden:
            owner = interaction.user.id == getattr(interaction.guild, "owner_id", None)
            await interaction.followup.send((OWNERS_NAME if owner else NO_RENAME).format(name=name), ephemeral=True)
    except TROUBLE as e:
        log.warning("Couldn't change a player's name on the server (error %s).", _code(e))


async def open_quest_thread(core: BotCore, client, guild, r: Reply, interaction=None) -> None:
    """A public thread for a quest that is starting. Without an `interaction` there is no one to tell privately if it
    can't be made."""
    channel, thread = quest_home(core, guild), None
    if channel is not None:
        try:
            thread = await channel.create_thread(name=r.thread, type=discord.ChannelType.public_thread,
                                                 auto_archive_duration=10080)
        except discord.HTTPException as e:
            log.warning("Couldn't open a quest's thread: %s", e)
    if thread is None:
        said = core.quest_abandoned(r.server, r.quest)
        if interaction is not None:
            await route_replies(core, interaction, said)
        else:
            await post_replies(client, [x for x in said if not x.ephemeral])
    else:
        await post_replies(client, core.quest_thread_created(r.server, r.quest, str(thread.id)))


async def open_thread(core: BotCore, interaction, r: Reply) -> None:
    """A public thread under the adventures channel, for a party or a duel. A duel begins in it at once."""
    server, settings = str(interaction.guild_id), core.settings
    channel = discord.utils.get(interaction.guild.text_channels, name=settings.adventures_channel)
    if channel is None and not r.duel:
        await interaction.followup.send(
            f"I couldn't find a #{settings.adventures_channel} channel, so {r.thread} has no thread yet. "
            "Ask an admin to create it.", ephemeral=True)
        return
    thread = None
    if channel is not None:
        try:
            thread = await channel.create_thread(name=r.thread, type=discord.ChannelType.public_thread,
                                                 auto_archive_duration=10080)
        except discord.HTTPException as e:
            if not r.duel:
                raise
            log.warning("Couldn't open a duel's thread: %s", e)
    if not r.duel:
        await post_replies(interaction.client, core.thread_created(server, r.thread, str(thread.id)))
    elif thread is None:
        await send_replies(interaction, core.duel_abandoned(server, r.duel))
    else:
        await post_replies(interaction.client, core.duel_thread_created(server, r.duel, str(thread.id)))


async def held_at_the_door(core: BotCore, interaction) -> bool:
    """Whether they're new here and an admin hasn't let them in. If so they've been answered."""
    guild, member = interaction.guild, interaction.user
    if can_run_setup(guild, member, core.settings) or newcomers.may_enter(core.store, guild, member, core.settings):
        return False
    await newcomers.knock(interaction, core.settings, core.store, core.clock())
    return True


async def press_newcomer(core: BotCore, interaction, custom_id: str) -> None:
    if not can_run_setup(interaction.guild, interaction.user, core.settings):
        await interaction.response.send_message(ONLY_ADMINS, ephemeral=True)
        return
    player = await newcomers.decide(interaction, custom_id, core.settings, core.store)
    if player:
        await send_dm(interaction.client, player, newcomers.welcome_words(interaction.guild, core.settings))


async def list_newcomers(core: BotCore, interaction) -> None:
    """Who is waiting or was declined, for an admin alone, with their buttons."""
    guild = interaction.guild
    if not can_run_setup(guild, interaction.user, core.settings):
        await interaction.response.send_message(ONLY_ADMINS, ephemeral=True)
        return
    rows = newcomers.undecided(core.store, str(guild.id))
    if not rows:
        await interaction.response.send_message("No one is waiting to be let in.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    for row in rows[:newcomers.MOST_LISTED]:
        await interaction.followup.send(newcomers.words(row), view=newcomers.buttons(str(guild.id), row), ephemeral=True)
    if len(rows) > newcomers.MOST_LISTED:
        await interaction.followup.send(f"And {len(rows) - newcomers.MOST_LISTED} more.", ephemeral=True)


async def run_command(core: BotCore, interaction, command: str, settings: Settings | None = None, **args) -> None:
    settings = settings or core.settings
    server, player = str(interaction.guild_id), str(interaction.user.id)
    if command in WAKING and await held_at_the_door(core, interaction):
        return
    if command in ("sibling", "duel_lethal") and admin_channel(interaction.guild, settings) is None:
        await interaction.response.send_message(
            f"{'The goddess' if command == 'sibling' else 'This'} can't reach the admins: ask the server owner to create #{settings.admin_channel}.",
            ephemeral=True)
        return
    replies = core.command(server, player, command, is_admin=has_admin_role(interaction.user, settings), **args)
    await apply_replies(core, interaction, replies)


async def open_void_thread(core: BotCore, interaction, r: Reply, settings: Settings) -> None:
    """A private thread in the White Void's channel (VOID_CHANNEL, or the adventures channel) with only the player
    added; the first step goes there."""
    server = str(interaction.guild_id)
    channel = discord.utils.get(interaction.guild.text_channels, name=settings.void_home)
    if channel is None:
        core.void_abandoned(server, r.for_player)
        await interaction.followup.send(f"I couldn't find a #{settings.void_home} channel for your White "
                                        "Void. Ask an admin to create it.", ephemeral=True)
        return
    try:
        thread = await channel.create_thread(name=r.private_thread, type=discord.ChannelType.private_thread,
                                             invitable=False, auto_archive_duration=10080)
        await thread.add_user(interaction.user)
    except discord.Forbidden:
        core.void_abandoned(server, r.for_player)
        await interaction.followup.send("I can't open private threads here: an admin needs to give me the Create "
                                        "Private Threads permission.", ephemeral=True)
        return
    await post_replies(interaction.client, core.void_thread_created(server, r.for_player, str(thread.id)))


# --- tickets (Plan 17b) -------------------------------------------------------------------------
class TicketForm(discord.ui.Modal, title="Open a ticket"):
    """What the player writes goes from here into the thread and nowhere else: not to the core, the store or a log."""
    words = discord.ui.TextInput(label="What happened?", style=discord.TextStyle.paragraph, max_length=1000)

    def __init__(self, core: BotCore, kind: str) -> None:
        super().__init__()
        self.core, self.kind = core, kind

    async def on_submit(self, interaction) -> None:
        text = self.words.value.strip()
        if not text:
            await interaction.response.send_message("Write a few words about it first, so the admins know what to look at.",
                                                    ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        [r] = self.core.ticket_sent(str(interaction.guild_id), str(interaction.user.id), self.kind)
        said = (await open_ticket_thread(self.core, interaction, r, text)) if r.ticket else f"{r.text}\n\n{give_back(text)}"
        await interaction.followup.send(said, ephemeral=True)


class SquareForm(discord.ui.Modal, title="Pick a square"):
    """A square for the turn being built with buttons."""
    square = discord.ui.TextInput(label="Its letter and number, like C4", min_length=2, max_length=5)

    def __init__(self, core: BotCore, custom_id: str) -> None:
        super().__init__()
        self.core, self.asked = core, custom_id

    async def on_submit(self, interaction) -> None:
        replies = self.core.typed(str(interaction.guild_id), str(interaction.user.id), self.asked, self.square.value)
        await apply_replies(self.core, interaction, replies)


def give_back(text: str) -> str:
    return f"This is what you wrote, so you can copy it:\n{text}"


def tickets_channel(interaction, settings: Settings):
    return discord.utils.get(interaction.guild.text_channels, name=settings.tickets_channel)


async def ask_form(core: BotCore, interaction, kind: str) -> None:
    if tickets_channel(interaction, core.settings) is None:
        await interaction.response.send_message(f"There's no #{core.settings.tickets_channel} channel for tickets yet. Ask an "
                                                "admin to run /admin setup.", ephemeral=True)
        return
    await interaction.response.send_modal(TicketForm(core, kind))


async def open_ticket_thread(core: BotCore, interaction, r: Reply, text: str) -> str:
    """The ticket's private thread, with only the player added and their words in it; then the admins are told. Returns
    what to tell the player. If anything fails before the words are in, there is no ticket and no thread."""
    server, thread, posts = str(interaction.guild_id), None, []
    channel = tickets_channel(interaction, core.settings)
    try:
        if channel is not None:
            thread = await channel.create_thread(name=r.private_thread, type=discord.ChannelType.private_thread,
                                                 invitable=False, auto_archive_duration=10080)
            await thread.add_user(interaction.user)
            # Without this, anyone the text mentions would be added to the thread.
            await thread.send(text, allowed_mentions=discord.AllowedMentions.none())
            posts = core.ticket_thread_created(server, r.ticket, str(thread.id))
    except TROUBLE as e:
        log.warning("Couldn't open a ticket's thread (error %s).", _code(e))
    if not posts:
        core.ticket_abandoned(server, r.ticket)
        if thread is not None:
            try:
                await thread.delete()
            except TROUBLE as e:
                log.warning("Couldn't delete a ticket's thread (error %s).", _code(e))
        return f"I couldn't open a ticket. Try again, or ask an admin to check my permissions in #{core.settings.tickets_channel}.\n\n" \
               + give_back(text)
    greeting, notice = posts
    told = admin_channel(interaction.guild, core.settings) is not None
    try:
        await thread.send(greeting.text, view=make_view(greeting.buttons))
        await post_admin(core, interaction.guild, notice)
    except TROUBLE as e:
        log.warning("Couldn't announce a ticket (error %s).", _code(e))
        told = False
    return f"Your ticket is open: <#{thread.id}>" + ("" if told else "\nI couldn't tell the admins about it, so send one of "
                                                                     "them a message too.")


async def lock_thread(interaction, r: Reply) -> None:
    """Close a ticket's thread for good. One that was deleted needs nothing."""
    try:
        client = interaction.client
        thread = client.get_channel(int(r.lock)) or await client.fetch_channel(int(r.lock))
        if r.text:
            await thread.send(r.text)
        await thread.edit(locked=True, archived=True)
    except discord.NotFound:
        log.info("A closed ticket's thread was already gone.")
    except TROUBLE as e:
        log.warning("Couldn't lock a ticket's thread (error %s).", _code(e))
        await interaction.followup.send("The ticket is closed, but I couldn't lock its thread. My role needs Manage Threads; then close it again.",
                                        ephemeral=True)


class ClaimButton(discord.ui.DynamicItem[discord.ui.Button],
                  template=r"isekai:(?P<action>approve|deny):(?P<server>[^:]+):(?P<request>[^:]+)"):
    """Approve and Deny in the admin channel. Routed by custom id, so presses work after a restart."""

    def __init__(self, action: str, server: str, request: str) -> None:
        super().__init__(discord.ui.Button(
            label=action.title(), custom_id=f"isekai:{action}:{server}:{request}",
            style=STYLES["success" if action == "approve" else "danger"]))

    @classmethod
    def from_parts(cls, action: str, server: str, request: str) -> ClaimButton:
        return cls(action, server, request)

    @classmethod
    async def from_custom_id(cls, interaction, item, match) -> ClaimButton:
        return cls(match["action"], match["server"], match["request"])

    async def callback(self, interaction) -> None:
        core: BotCore = interaction.client.core
        replies = core.button(str(interaction.guild_id), str(interaction.user.id), self.item.custom_id,
                              is_admin=has_admin_role(interaction.user, core.settings))
        await apply_replies(core, interaction, replies)


class CoreButton(discord.ui.DynamicItem[discord.ui.Button],
                 template=r"isekai:(?P<kind>void|retire|fight|act|tourney|duel|art|solo|quest|welcome|ticket|door|newcomer):(?P<rest>.+)"):
    """White Void choices, the retire confirmation, Need more time and portraits. Routed by custom id, so presses work after a
    restart."""

    def __init__(self, item: discord.ui.Button) -> None:
        super().__init__(item)

    @classmethod
    async def from_custom_id(cls, interaction, item, match) -> CoreButton:
        return cls(item)

    async def callback(self, interaction) -> None:
        core: BotCore = interaction.client.core
        if self.item.custom_id.startswith("isekai:door:"):
            await press_door(core, interaction, self.item.custom_id)
            return
        if self.item.custom_id.startswith("isekai:newcomer:"):
            await press_newcomer(core, interaction, self.item.custom_id)
            return
        if self.item.custom_id.startswith("isekai:welcome:") and await held_at_the_door(core, interaction):
            return
        replies = core.button(str(interaction.guild_id), str(interaction.user.id), self.item.custom_id,
                              is_admin=has_admin_role(interaction.user, core.settings),
                              display=getattr(interaction.user, "display_name", ""))
        await apply_replies(core, interaction, replies)


ONLY_ADMINS = "Only an admin can do that."
ONLY_SETUP = "Only the server owner, or someone with Manage Server, can do that."


async def press_door(core: BotCore, interaction, custom_id: str) -> None:
    """The button under what closing the door will do."""
    if custom_id != f"isekai:door:{interaction.guild_id}:close" or not can_run_setup(interaction.guild, interaction.user,
                                                                                  core.settings):
        await interaction.response.send_message(ONLY_SETUP, ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    await interaction.followup.send(await close_door(interaction.guild, core.settings, core.store), ephemeral=True)


class QuietTavernTree(app_commands.CommandTree):
    """Every command but none in the tavern: Discord hides them there, except from admins."""
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        settings, where = self.client.settings, interaction.channel
        names = (getattr(where, "name", None), getattr(getattr(where, "parent", None), "name", None))
        if settings.tavern_channel not in names:
            return True
        if interaction.type is discord.InteractionType.application_command:
            await interaction.response.send_message(f"🍺 The tavern is only for talk. Commands work everywhere else, such as "
                                                    f"#{settings.commands_channel}.", ephemeral=True)
        return False


def _build_tree(bot: IsekaiBot) -> app_commands.CommandTree:
    tree = QuietTavernTree(bot)
    core = bot.core

    async def run(interaction: discord.Interaction, command: str, **args) -> None:
        await run_command(core, interaction, command, bot.settings, **args)

    character = app_commands.Group(name="character", description="Your character")

    @character.command(name="pregen", description="Take a ready-made character: Goro, Kaito, Mei, Mira, Rin or Sora")
    async def pregen(interaction: discord.Interaction, name: str) -> None:
        await run(interaction, "pregen", name=name)

    @character.command(name="sibling", description="Claim to be the sibling of a Gift holder (an admin decides)")
    async def sibling(interaction: discord.Interaction, name: str, of: str) -> None:
        await run(interaction, "sibling", name=name, of=of)

    @character.command(name="story", description="Your character's old life, goal and unfinished thing; give any "
                                                 "to rewrite it")
    async def story(interaction: discord.Interaction, backstory: str | None = None, goal: str | None = None,
                    unfinished: str | None = None) -> None:
        await run(interaction, "story", backstory=backstory, goal=goal, unfinished=unfinished)

    @character.command(name="pick", description="Your picks from the last level-up: see them, or change one")
    @app_commands.describe(choice="Which pick; leave both out to see them all",
                           value="The new pick; leave it out to see every option")
    async def pick(interaction: discord.Interaction, choice: str | None = None, value: str | None = None) -> None:
        await run(interaction, "pick", choice=choice, value=value)

    @pick.autocomplete("choice")
    async def pick_names(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        found = core.pick_choices(str(interaction.guild_id), str(interaction.user.id), current)
        return [app_commands.Choice(name=n, value=n) for n in found]

    @character.command(name="retire", description="Retire your character for good and start over in the White Void")
    async def retire(interaction: discord.Interaction) -> None:
        await run(interaction, "retire")

    @character.command(name="withdraw", description="Withdraw your sibling claim and take three offers instead")
    async def withdraw(interaction: discord.Interaction) -> None:
        await run(interaction, "withdraw")

    party = app_commands.Group(name="party", description="Parties of 1 to 8 players")

    @app_commands.command(name="tutorial", description="Learn the game on your own, with a Senpai; later, play on")
    async def tutorial(interaction: discord.Interaction) -> None:
        await run(interaction, "tutorial")

    @app_commands.command(name="practice", description="A practice fight on your own: nothing real is at stake")
    @app_commands.choices(action=[app_commands.Choice(name="stop", value="stop")])
    @app_commands.describe(action="Leave this out to start one; stop ends the one you're in")
    async def practice(interaction: discord.Interaction, action: app_commands.Choice[str] | None = None) -> None:
        await run(interaction, "practice_stop" if action is not None else "practice")

    @party.command(name="create", description="Create a party; you lead it")
    async def party_create(interaction: discord.Interaction, name: str) -> None:
        await run(interaction, "party_create", name=name)

    @party.command(name="invite", description="Invite a player to your party")
    async def party_invite(interaction: discord.Interaction, player: discord.Member) -> None:
        await run(interaction, "party_invite", invitee=str(player.id))

    @party.command(name="join", description="Accept an invite")
    async def party_join(interaction: discord.Interaction, name: str) -> None:
        await run(interaction, "party_join", name=name)

    @party.command(name="leave", description="Leave your party")
    async def party_leave(interaction: discord.Interaction) -> None:
        await run(interaction, "party_leave")

    @party.command(name="roster", description="Who is in your party")
    async def party_roster(interaction: discord.Interaction) -> None:
        await run(interaction, "party_roster")

    session = app_commands.Group(name="session", description="Play sessions")

    @session.command(name="start", description="Start a session (leader; needs 60% of the party here)")
    async def session_start(interaction: discord.Interaction) -> None:
        await run(interaction, "session_start")

    @session.command(name="end", description="End the session and write it to the party log (leader)")
    async def session_end(interaction: discord.Interaction) -> None:
        await run(interaction, "session_end")

    async def quest_names(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        return [app_commands.Choice(name=n, value=n) for n in core.quest_choices(str(interaction.guild_id), current)]

    quest = app_commands.Group(name="quest",
                               description="For graduates: short adventures alone or with friends, and raids")

    @quest.command(name="board", description="What's on the guild's board, and your own quest")
    async def quest_board(interaction: discord.Interaction) -> None:
        await run(interaction, "quest_board")

    @quest.command(name="take", description="Join a quest on the board")
    @app_commands.autocomplete(name=quest_names)
    async def quest_take(interaction: discord.Interaction, name: str) -> None:
        await run(interaction, "quest_take", name=name)

    @quest.command(name="start", description="Start the adventure you've joined, or call your raid together")
    async def quest_start(interaction: discord.Interaction) -> None:
        await run(interaction, "quest_start")

    @quest.command(name="leave", description="Give up the quest you're waiting for or on, or your place in a raid")
    async def quest_leave(interaction: discord.Interaction) -> None:
        await run(interaction, "quest_leave")

    duel = app_commands.Group(name="duel", description="Fight another player")

    @duel.command(name="challenge", description="A friendly duel for practice: nothing real is at stake")
    @app_commands.describe(player2="A third duelist: everyone for themselves", player3="A fourth duelist")
    async def duel_challenge(interaction: discord.Interaction, player: discord.Member,
                             player2: discord.Member | None = None, player3: discord.Member | None = None) -> None:
        await run(interaction, "duel_challenge", player=str(player.id), player2=str(player2.id) if player2 else None,
                  player3=str(player3.id) if player3 else None)

    @duel.command(name="lethal", description="Ask the admins for a fight to the death (graduates only)")
    @app_commands.describe(reason="Why: the admins and the other player will read it")
    async def duel_lethal(interaction: discord.Interaction, player: discord.Member,
                          reason: app_commands.Range[str, 1, 200]) -> None:
        await run(interaction, "duel_lethal", player=str(player.id), reason=reason)

    @duel.command(name="answer", description="Tell the admins what you think of a fight to the death you were asked for")
    async def duel_answer(interaction: discord.Interaction, text: app_commands.Range[str, 1, 200]) -> None:
        await run(interaction, "duel_answer", text=text)

    @duel.command(name="withdraw", description="Take back or refuse a duel that hasn't begun")
    async def duel_withdraw(interaction: discord.Interaction) -> None:
        await run(interaction, "duel_withdraw")

    @duel.command(name="yield", description="Give up your duel, or take back a challenge")
    async def duel_yield(interaction: discord.Interaction) -> None:
        await run(interaction, "duel_yield")

    @app_commands.command(name="here", description="Say you're here, so a session can start")
    async def here(interaction: discord.Interaction) -> None:
        await run(interaction, "here")

    @app_commands.command(name="status", description="Your Status screen (only you see it)")
    async def status(interaction: discord.Interaction) -> None:
        await run(interaction, "status")

    @app_commands.command(name="reincarnate", description="Wake in the White Void and make a new character")
    @app_commands.choices(action=[app_commands.Choice(name="cancel", value="cancel")])
    async def reincarnate(interaction: discord.Interaction,
                          action: app_commands.Choice[str] | None = None) -> None:
        if action is not None:
            await run(interaction, "reincarnate_cancel")
        else:
            await run(interaction, "reincarnate", display=interaction.user.display_name)

    @app_commands.command(name="move", description="In a fight: add a move to your plan this round")
    async def move(interaction: discord.Interaction, square: str) -> None:
        await run(interaction, "move", square=square)

    @app_commands.command(name="plan", description="In a fight: say your turn in your own words (only you see it)")
    async def plan(interaction: discord.Interaction, text: app_commands.Range[str, 1, 500]) -> None:
        await run(interaction, "plan", text=text)

    @app_commands.command(name="attack", description="In a fight: add an attack to your plan this round")
    async def attack(interaction: discord.Interaction, target: str, weapon: str | None = None) -> None:
        await run(interaction, "attack", target=target, weapon=weapon)

    @app_commands.command(name="cast", description="In a fight: add a spell to your plan this round")
    async def cast(interaction: discord.Interaction, spell: str, target: str | None = None,
                   square: str | None = None, slot: app_commands.Range[int, 1, 9] | None = None) -> None:
        await run(interaction, "cast", spell=spell, target=target, square=square, slot=slot)

    @app_commands.command(name="ability", description="Your class abilities: the list, or add one to your plan")
    @app_commands.describe(name="Leave it out to see your list", target="Who it is for, if it needs someone",
                           option="A choice it offers, or on/off for a reaction",
                           amount="A number of points, or a spell slot's level")
    async def ability(interaction: discord.Interaction, name: str | None = None, target: str | None = None,
                      option: str | None = None, amount: app_commands.Range[int, 1] | None = None) -> None:
        await run(interaction, "ability", name=name, target=target, option=option, amount=amount)

    @ability.autocomplete("name")
    async def ability_names(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        found = core.ability_choices(str(interaction.guild_id), str(interaction.user.id), current)
        return [app_commands.Choice(name=n, value=n) for n in found]

    @app_commands.command(name="inventory", description="Your gold and everything you carry (only you see it)")
    async def inventory(interaction: discord.Interaction) -> None:
        await run(interaction, "inventory")

    item_group = app_commands.Group(name="item", description="Wear, attune, use, give or pay")

    async def item_names(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        found = core.item_choices(str(interaction.guild_id), str(interaction.user.id), current)
        return [app_commands.Choice(name=n, value=n) for n in found]

    @item_group.command(name="wear", description="Put something on, or take a weapon in hand")
    @app_commands.autocomplete(item=item_names)
    async def item_wear(interaction: discord.Interaction, item: str) -> None:
        await run(interaction, "item_wear", item=item)

    @item_group.command(name="remove", description="Take something off, or put a weapon away")
    @app_commands.autocomplete(item=item_names)
    async def item_remove(interaction: discord.Interaction, item: str) -> None:
        await run(interaction, "item_remove", item=item)

    @item_group.command(name="attune", description="Attune to an item at your next rest; pick an attuned one to let it go")
    @app_commands.autocomplete(item=item_names)
    async def item_attune(interaction: discord.Interaction, item: str) -> None:
        await run(interaction, "item_attune", item=item)

    @item_group.command(name="look", description="Look at something you carry: what it does and what it's worth (only you)")
    @app_commands.autocomplete(item=item_names)
    async def item_look(interaction: discord.Interaction, item: str) -> None:
        await run(interaction, "item_look", item=item)

    @item_group.command(name="use", description="Use a potion, scroll or wand: in a fight it joins your plan")
    @app_commands.describe(target="Who it's for; leave it out for yourself", square="In a fight: where a scroll's area goes",
                           amount="A wand's charges, 1 to 3")
    @app_commands.autocomplete(item=item_names)
    async def item_use(interaction: discord.Interaction, item: str, target: str | None = None, square: str | None = None,
                       amount: app_commands.Range[int, 1, 3] | None = None) -> None:
        await run(interaction, "item_use", item=item, target=target, square=square, amount=amount)

    @item_group.command(name="give", description="Give something to a character in your party")
    @app_commands.describe(to="Their character's name")
    @app_commands.autocomplete(item=item_names)
    async def item_give(interaction: discord.Interaction, item: str, to: str) -> None:
        await run(interaction, "item_give", item=item, to=to)

    @item_group.command(name="pay", description="Give gold to a character in your party")
    @app_commands.describe(amount="Gold pieces, like 5; or 5 sp for silver", to="Their character's name")
    async def item_pay(interaction: discord.Interaction, amount: str, to: str) -> None:
        await run(interaction, "item_pay", amount=amount, to=to)

    async def shop_names(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        found = core.shop_choices(str(interaction.guild_id), str(interaction.user.id), current)
        return [app_commands.Choice(name=n, value=n) for n in found]

    async def map_names(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        found = core.map_choices(str(interaction.guild_id), str(interaction.user.id), current)
        return [app_commands.Choice(name=n, value=n) for n in found]

    @app_commands.command(name="look", description="What's around your party (only you see it)")
    async def look(interaction: discord.Interaction) -> None:
        await run(interaction, "look")

    @app_commands.command(name="map", description="The places your party knows, and how they lie (only you see it)")
    @app_commands.describe(place="See the inside of a place; leave it out for the wide world", view="In words instead")
    @app_commands.choices(view=[app_commands.Choice(name="text", value="text")])
    @app_commands.autocomplete(place=map_names)
    async def map_(interaction: discord.Interaction, place: str | None = None, view: str | None = None) -> None:
        await run(interaction, "map", place=place, view=view)

    @app_commands.command(name="shop", description="What the open shop sells, and what you can afford (only you see it)")
    async def shop(interaction: discord.Interaction) -> None:
        await run(interaction, "shop")

    @app_commands.command(name="buy", description="Buy from the open shop, at its price")
    @app_commands.autocomplete(item=shop_names)
    async def buy(interaction: discord.Interaction, item: str,
                  amount: app_commands.Range[int, 1, 20] = 1) -> None:
        await run(interaction, "buy", item=item, amount=amount)

    @app_commands.command(name="sell", description="Sell to the open shop: half of what it's worth, gems in full")
    @app_commands.autocomplete(item=item_names)
    async def sell(interaction: discord.Interaction, item: str,
                   amount: app_commands.Range[int, 1, 20] = 1) -> None:
        await run(interaction, "sell", item=item, amount=amount)

    @app_commands.command(name="hound", description="Your hound: how it is, a new name, or bring it back")
    @app_commands.describe(name="A new name for it", action="revive: bring it back after a fight, for 2 Moxie Points")
    @app_commands.choices(action=[app_commands.Choice(name="revive", value="revive")])
    async def hound(interaction: discord.Interaction, name: str | None = None,
                    action: app_commands.Choice[str] | None = None) -> None:
        await run(interaction, "hound", name=name, action=action.value if action else None)

    @app_commands.command(name="do", description="In a fight: dodge, dash, disengage, hide, search, help, grapple, shove or escape")
    @app_commands.choices(action=[app_commands.Choice(name=a, value=a) for a in DO_ACTIONS])
    async def do(interaction: discord.Interaction, action: app_commands.Choice[str],
                 target: str | None = None) -> None:
        await run(interaction, "do", action=action.value, target=target)

    @app_commands.command(name="board", description="In a fight: the board as you see it (only you)")
    @app_commands.describe(view="text: the board as a text grid, for screen readers and slow connections")
    @app_commands.choices(view=[app_commands.Choice(name="text", value="text")])
    async def board(interaction: discord.Interaction, view: app_commands.Choice[str] | None = None) -> None:
        await run(interaction, "board", view=view.value if view else None)

    @app_commands.command(name="bracket", description="Your party's tournament bracket")
    async def bracket(interaction: discord.Interaction) -> None:
        await run(interaction, "bracket")

    @app_commands.command(name="senpai", description="Who looks after your party in the tutorial")
    @app_commands.describe(swap="Leader only, once: ask for someone else")
    async def senpai(interaction: discord.Interaction, swap: bool = False) -> None:
        await run(interaction, "senpai", swap=swap)

    @app_commands.command(name="portrait", description="Your character's portrait: see it, be painted, or reroll")
    @app_commands.describe(describe="How you look, in under 80 words", gender="How the artist paints you and the DM "
                           "speaks of you", share="Show it to your party")
    @app_commands.choices(gender=[app_commands.Choice(name=g, value=g) for g in GENDERS])
    async def portrait(interaction: discord.Interaction, describe: str | None = None, gender: str | None = None,
                       share: bool = False) -> None:
        await run(interaction, "portrait", describe=describe, gender=gender, share=share)

    @app_commands.command(name="credits", description="Rules and art credits")
    async def credits(interaction: discord.Interaction) -> None:
        await run(interaction, "credits")

    admin = app_commands.Group(name="admin", description="Admin tools (the admin role only)")
    gift_group = app_commands.Group(name="gift", description="Switch a Gift off or on", parent=admin)

    @gift_group.command(name="off", description="Switch a Gift off: no new offers or sibling claims")
    async def gift_off(interaction: discord.Interaction, name: str) -> None:
        await run(interaction, "admin_gift_off", name=name)

    @gift_group.command(name="on", description="Put a switched-off Gift back in the pool")
    async def gift_on(interaction: discord.Interaction, name: str) -> None:
        await run(interaction, "admin_gift_on", name=name)

    @admin.command(name="gifts", description="List switched-off Gifts")
    async def admin_gifts(interaction: discord.Interaction) -> None:
        await run(interaction, "admin_gifts")

    @admin.command(name="claims", description="Open sibling claims, with their buttons")
    async def admin_claims(interaction: discord.Interaction) -> None:
        await run(interaction, "admin_claims")

    @admin.command(name="setup", description="Create the channels and admin role this bot needs (server owner)")
    async def admin_setup(interaction: discord.Interaction) -> None:
        if not can_run_setup(interaction.guild, interaction.user, bot.settings):
            await interaction.response.send_message("Only the server owner, or someone with Manage Server, can "
                                                    "run setup.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        report = await setup_server(interaction.guild, interaction.user, bot.settings, core.store, tree)
        await interaction.followup.send(report, ephemeral=True)

    @admin.command(name="newcomers", description="Who is waiting to be let in, or was declined, with their buttons")
    async def admin_newcomers(interaction: discord.Interaction) -> None:
        await list_newcomers(bot.core, interaction)

    @admin.command(name="door", description="Hide everything but the welcome from newcomers, or show it (server owner)")
    @app_commands.choices(setting=[app_commands.Choice(name="close", value="close"),
                                   app_commands.Choice(name="open", value="open")])
    async def admin_door(interaction: discord.Interaction, setting: str) -> None:
        guild = interaction.guild
        if not can_run_setup(guild, interaction.user, bot.settings):
            await interaction.response.send_message(ONLY_SETUP, ephemeral=True)
        elif setting == "close":
            button = Button("Close the door", f"isekai:door:{guild.id}:close", "danger")
            await interaction.response.send_message(door_preview(guild, bot.settings), view=make_view((button,)), ephemeral=True)
        else:
            await interaction.response.defer(ephemeral=True, thinking=True)
            await interaction.followup.send(await open_door(guild), ephemeral=True)

    @admin.command(name="spend", description="This month's AI and image spend against the caps")
    async def admin_spend(interaction: discord.Interaction) -> None:
        await run(interaction, "admin_spend")

    @app_commands.command(name="journal", description="A character's story so far (yours, or anyone's by name)")
    async def journal(interaction: discord.Interaction, name: str | None = None) -> None:
        await run(interaction, "journal", name=name)

    @app_commands.command(name="tips", description="Turn your teaching tips on or off")
    @app_commands.choices(setting=[app_commands.Choice(name="on", value="on"),
                                   app_commands.Choice(name="off", value="off")])
    async def tips(interaction: discord.Interaction, setting: app_commands.Choice[str]) -> None:
        await run(interaction, "tips", setting=setting.value)

    @app_commands.command(name="lessons", description="What a character has learned so far (yours, or anyone's)")
    async def lessons(interaction: discord.Interaction, name: str | None = None) -> None:
        await run(interaction, "lessons", name=name)

    ticket = app_commands.Group(name="ticket", description="Get help from the admins, in private")

    @ticket.command(name="open", description="Tell the admins about a problem or ask a question, in a private thread")
    @app_commands.choices(kind=[app_commands.Choice(name=label, value=key) for key, label in TICKET_KINDS.items()])
    async def ticket_open(interaction: discord.Interaction, kind: str) -> None:
        await run(interaction, "ticket_open", kind=kind)

    @ticket.command(name="close", description="Close your ticket, in its thread")
    @app_commands.describe(number="Only if its thread is gone: the ticket's number")
    async def ticket_close(interaction: discord.Interaction, number: app_commands.Range[int, 1] | None = None) -> None:
        await run(interaction, "ticket_close", thread=str(interaction.channel_id), number=number,
                  admin=has_admin_role(interaction.user, bot.settings))

    @admin.command(name="tickets", description="The open tickets, oldest first")
    async def admin_tickets(interaction: discord.Interaction) -> None:
        await run(interaction, "admin_tickets")

    faces = app_commands.Group(name="portrait", description="Keep or delete a character's portrait", parent=admin)

    @faces.command(name="keep", description="Keep a character's portrait forever, used or not")
    async def portrait_keep(interaction: discord.Interaction, name: str) -> None:
        await run(interaction, "admin_portrait_keep", name=name)

    @faces.command(name="delete", description="Delete a character's portrait")
    async def portrait_delete(interaction: discord.Interaction, name: str) -> None:
        await run(interaction, "admin_portrait_delete", name=name)

    sites = app_commands.Group(name="place", description="The places on the players' maps", parent=admin)

    @sites.command(name="edit", description="Rewrite how a place looks")
    async def place_edit(interaction: discord.Interaction, name: str, look: str) -> None:
        await run(interaction, "admin_place_edit", name=name, look=look)

    @sites.command(name="repaint", description="Paint a place again (counts toward the month's limit)")
    async def place_repaint(interaction: discord.Interaction, name: str) -> None:
        await run(interaction, "admin_place_repaint", name=name)

    @sites.command(name="undo", description="Take back the last change the story made to a place")
    async def place_undo(interaction: discord.Interaction, name: str) -> None:
        await run(interaction, "admin_place_undo", name=name)

    @sites.command(name="remove", description="Take a place off every map, and delete its pictures")
    async def place_remove(interaction: discord.Interaction, name: str) -> None:
        await run(interaction, "admin_place_remove", name=name)

    jobs = app_commands.Group(name="quest", description="The quests on the guild's board", parent=admin)

    @jobs.command(name="add", description="Put a quest of your own on the board")
    @app_commands.choices(kind=[app_commands.Choice(name=k, value=k) for k in BOARD],
                          difficulty=[app_commands.Choice(name=d, value=d) for d in DIFFICULTIES],
                          boss=[app_commands.Choice(name=k, value=k) for k in BOSS_KINDS])
    @app_commands.describe(difficulty="Deadly is for solo quests only; a raid is always hard",
                           boss="For a raid: what its boss is", boss_name="For a raid: what its boss is called",
                           giver="Who asks for it", hook="What players read",
                           goal="What finishes it (only the DM sees this)", secret="The twist (only the DM sees this)")
    async def quest_add(interaction: discord.Interaction, title: str, kind: str, difficulty: str, giver: str, place: str,
                        hook: str, goal: str, secret: str, boss: str | None = None,
                        boss_name: str | None = None) -> None:
        await run(interaction, "admin_quest_add", title=title, kind=kind, difficulty=difficulty, giver=giver, place=place,
                  hook=hook, goal=goal, secret=secret, boss=boss, boss_name=boss_name)

    @jobs.command(name="remove", description="Take a quest off the board")
    @app_commands.autocomplete(name=quest_names)
    async def quest_remove(interaction: discord.Interaction, name: str) -> None:
        await run(interaction, "admin_quest_remove", name=name)

    lore = app_commands.Group(name="lore", description="The world bible: what play has established", parent=admin)
    kinds = [app_commands.Choice(name=k, value=k) for k in KINDS]

    @lore.command(name="add", description="Add an entry to the world bible")
    @app_commands.choices(kind=kinds)
    async def lore_add(interaction: discord.Interaction, kind: app_commands.Choice[str], name: str, text: str) -> None:
        await run(interaction, "admin_lore_add", kind=kind.value, name=name, text=text)

    @lore.command(name="edit", description="Rewrite an entry (admins can overwrite any entry)")
    async def lore_edit(interaction: discord.Interaction, name: str, text: str) -> None:
        await run(interaction, "admin_lore_edit", name=name, text=text)

    @lore.command(name="remove", description="Remove an entry")
    async def lore_remove(interaction: discord.Interaction, name: str) -> None:
        await run(interaction, "admin_lore_remove", name=name)

    @lore.command(name="list", description="List the world bible, or one kind of entry")
    @app_commands.choices(kind=kinds)
    async def lore_list(interaction: discord.Interaction, kind: app_commands.Choice[str] | None = None) -> None:
        await run(interaction, "admin_lore_list", kind=kind.value if kind else None)

    @lore.command(name="show", description="Show one entry and where it came from")
    async def lore_show(interaction: discord.Interaction, name: str) -> None:
        await run(interaction, "admin_lore_show", name=name)

    for cmd in (character, party, session, quest, duel, here, status, inventory, item_group, look, map_, shop, buy, sell, hound, credits, journal,
                tips, lessons, reincarnate, admin, move, plan, attack, cast, ability, do, board, bracket,
                senpai, portrait, ticket, tutorial, practice):
        tree.add_command(cmd)
    return tree


class IsekaiBot(discord.Client):
    def __init__(self, core: BotCore, settings: Settings) -> None:
        super().__init__(intents=make_intents())
        self.core, self.settings = core, settings
        self.tree = _build_tree(self)
        self._ticker: asyncio.Task | None = None
        self._hushed: dict[tuple[int, int], float] = {}      # (thread, player) → when they were last told

    async def setup_hook(self) -> None:
        self.add_dynamic_items(ClaimButton, CoreButton)
        await self.tree.sync()
        self._ticker = asyncio.create_task(self._tick_forever())

    async def on_ready(self) -> None:
        log.info("Connected as %s to %d server(s).", self.user, len(self.guilds))
        for guild in self.guilds:
            try:
                await post_patch_notes(guild, self.core.store, self.settings)
            except Exception:  # the game goes on without them
                log.exception("The patch notes couldn't be posted")

    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.guild is None:
            return
        if (self.core.outsider(str(message.guild.id), str(message.author.id), str(message.channel.id))
                and not can_run_setup(message.guild, message.author, self.settings)):
            if not message.is_system():
                await self._hush(message)
            return
        replies = self.core.message(str(message.guild.id), str(message.author.id), str(message.channel.id),
                                    message.content)
        await post_replies(self, replies)

    async def _hush(self, message) -> None:
        now, key = self.core.clock(), (message.channel.id, message.author.id)
        self._hushed = {k: at for k, at in self._hushed.items() if now - at < HUSH_SECONDS}
        tell = key not in self._hushed
        if tell:
            self._hushed[key] = now
        if not await hush(message, self.settings, tell):
            self._hushed.pop(key, None)

    async def on_raw_thread_delete(self, event: discord.RawThreadDeleteEvent) -> None:
        for r in self.core.thread_deleted(str(event.guild_id), str(event.thread_id)):
            await post_admin(self.core, self.get_guild(event.guild_id), r)

    async def _tick_forever(self) -> None:
        await self.wait_until_ready()
        while not self.is_closed():
            try:
                await tick_once(self, [str(g.id) for g in self.guilds])
            except Exception:  # keep the loop alive; the error is logged
                log.exception("tick failed")
            await asyncio.sleep(TICK_SECONDS)
