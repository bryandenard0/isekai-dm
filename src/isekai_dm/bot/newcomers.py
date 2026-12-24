"""Someone new waits at the welcome until an admin lets them in. Their request is a record in the store's notices,
`newcomer:<player>`, and a message in the admin channel with Approve and Decline. Discord's side only."""
from __future__ import annotations

import logging

import discord

from isekai_dm.bot.config import Settings
from isekai_dm.bot.server_roles import STUCK_ADMIN, TROUBLE, channel_ids, door_closed, give, role_to_give

log = logging.getLogger("isekai_dm.bot")
KEY = "newcomer:"
NEW_ACCOUNT = 30 * 86400.0        # an account this young is pointed out
POSTING = 60.0                    # seconds a request may take to reach the admins
MOST_LISTED = 10

SENT = ("✉️ An admin has been asked to let you in. You'll get a message here on Discord when they do; then press **Wake in "
        "the White Void** again.")
WAITING = "⏳ Your request is still waiting for an admin. Once you're let in, press **Wake in the White Void** again."
REFUSED = "Your request to join wasn't approved. If you think that's a mistake, talk to the server's owner."
UNREACHED = "I couldn't reach the admins just now. Try again in a moment, or tell the server's owner."
WELCOME = "✨ You've been let in to **{server}**! Press **Wake in the White Void** in {where} to begin."
GONE = "That request no longer exists."
ALREADY = "They were already let in. To take that back, remove their role, or ban them."


def asked(store, server: str, player: str) -> dict | None:
    return store.notices(server).get(KEY + player)


def may_enter(store, guild, member, settings: Settings) -> bool:
    """Whether they needn't ask: they hold the role, have or had a character (or a White Void), or were approved."""
    server, player = str(guild.id), str(member.id)
    if any(r.name == settings.adventurer_role for r in member.roles):
        return True
    row = asked(store, server, player)
    return bool(row and row["status"] == "approved") or player in store.adventurers(server)


def words(row: dict) -> str:
    """The request, and what came of it."""
    young = row["asked"] - row["born"] < NEW_ACCOUNT
    out = (f"🚪 **{row['name']}** (<@{row['player']}>) would like to join.\n"
           f"{'⚠️ A new account: ' if young else ''}{'made' if young else 'Their account was made'} <t:{int(row['born'])}:R>.")
    if row["status"] == "approved":
        out += f"\n✅ Approved by <@{row['by']}>."
    elif row["status"] == "declined":
        out += f"\n❌ Declined by <@{row['by']}>. They still see only the welcome."
    return out


def buttons(server: str, row: dict) -> discord.ui.View | None:
    """What can still be decided: someone declined can be let in after all."""
    left = {"waiting": ("approve", "decline"), "declined": ("approve",)}.get(row["status"], ())
    if not left:
        return None
    view = discord.ui.View(timeout=None)              # presses are routed by CoreButton's template
    for what in left:
        style = discord.ButtonStyle.success if what == "approve" else discord.ButtonStyle.danger
        view.add_item(discord.ui.Button(label=what.capitalize(), style=style,
                                        custom_id=f"isekai:newcomer:{server}:{row['player']}:{what}"))
    return view


async def knock(interaction, settings: Settings, store, now: float) -> None:
    """Ask the admins, once, and tell the newcomer where they stand."""
    await interaction.response.defer(ephemeral=True, thinking=True)
    guild, member = interaction.guild, interaction.user
    server, player = str(guild.id), str(member.id)
    with store.locked():                              # two presses at once are one request
        row = asked(store, server, player)
        if row and row["status"] == "declined":
            told = REFUSED
        elif row and (row["message"] or now - row["asked"] < POSTING):
            told = WAITING
        else:
            name = discord.utils.escape_markdown(discord.utils.escape_mentions(member.display_name))
            row = {"player": player, "name": name, "born": discord.utils.snowflake_time(member.id).timestamp(),
                   "asked": now, "status": "waiting", "message": None, "by": None}
            store.save_notice(server, KEY + player, row)
            told = None
    if told is None:
        told = SENT if await _post(guild, settings, store, row) else UNREACHED
    await interaction.followup.send(told, ephemeral=True)


async def _post(guild, settings: Settings, store, row: dict) -> bool:
    """Put the request in the admin channel, pinging the owner and the admin role. If it can't be, it's forgotten."""
    server, key = str(guild.id), KEY + row["player"]
    channel = discord.utils.get(guild.text_channels, name=settings.admin_channel)
    role = discord.utils.get(guild.roles, name=settings.admin_role)
    who = f"<@{guild.owner_id}>" + (f" <@&{role.id}>" if role else "")
    pings = discord.AllowedMentions(everyone=False, users=[discord.Object(guild.owner_id)], roles=[role] if role else False)
    try:
        if channel is None:
            raise OSError(f"there's no #{settings.admin_channel}")
        message = await channel.send(f"{who}\n{words(row)}", view=buttons(server, row), allowed_mentions=pings)
    except TROUBLE as e:
        log.warning("Couldn't tell the admins about a newcomer: %s", e)
        store.delete_notice(server, key)
        return False
    with store.locked():
        now = asked(store, server, row["player"]) or row          # it may have been answered already
        store.save_notice(server, key, {**now, "message": str(message.id)})
    return True


async def decide(interaction, custom_id: str, settings: Settings, store) -> str | None:
    """An admin's answer. Returns the player to welcome by direct message, if they were let in."""
    guild, server = interaction.guild, str(interaction.guild_id)
    _isekai, _kind, target, player, what = (custom_id.split(":") + [""] * 5)[:5]
    await interaction.response.defer()
    status = {"approve": "approved", "decline": "declined"}.get(what)
    with store.locked():                              # two admins at once: the first answer counts
        before = asked(store, server, player) if target == server and status else None
        trouble = GONE if before is None else ALREADY if before["status"] == "approved" else None
        if not trouble:
            row = {**before, "status": status, "by": str(interaction.user.id)}
            store.save_notice(server, KEY + player, row)
    if trouble:
        await interaction.followup.send(trouble, ephemeral=True)
        return None
    note, here = "", True
    if status == "approved":
        try:
            member = await guild.fetch_member(int(player))
            await give(guild, member, settings, adventurer=True)
            stuck = role_to_give(guild, settings.adventurer_role) is None and door_closed(guild)
        except discord.NotFound:
            note, here, stuck = "\nThey've left the server. If they come back, they can walk in.", False, False
        except TROUBLE as e:
            log.warning("Couldn't make a newcomer an %s: %s", settings.adventurer_role, e)
            stuck = True
        if stuck:
            store.save_notice(server, KEY + player, before)
            await interaction.followup.send(STUCK_ADMIN.format(role=settings.adventurer_role), ephemeral=True)
            return None
    text, view = words(row) + note, buttons(server, row)
    await interaction.edit_original_response(content=text, view=view)
    if row["message"] and str(interaction.message.id) != row["message"]:       # answered from /admin newcomers
        channel = discord.utils.get(guild.text_channels, name=settings.admin_channel)
        try:
            if channel is not None:
                await (await channel.fetch_message(int(row["message"]))).edit(content=text, view=view)
        except TROUBLE as e:
            log.info("A newcomer's request couldn't be brought up to date: %s", e)
    return player if status == "approved" and here else None


def welcome_words(guild, settings: Settings) -> str:
    where = channel_ids(guild, settings).get(settings.welcome_channel)
    return WELCOME.format(server=discord.utils.escape_markdown(getattr(guild, "name", "the server")),
                          where=f"<#{where}>" if where else f"#{settings.welcome_channel}")


def undecided(store, server: str) -> list[dict]:
    """Who is waiting, then who was declined; the latest first."""
    found = [row for key, row in store.notices(server).items() if key.startswith(KEY) and row["status"] != "approved"]
    return sorted(found, key=lambda row: (row["status"] != "waiting", -row["asked"]))
