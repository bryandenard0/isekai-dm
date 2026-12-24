"""Who sees what on the server: the Adventurer and class roles, the door that hides everything but the welcome from
newcomers, and the patch notes. Discord's side only: BotCore never knows about roles."""
from __future__ import annotations

import asyncio
import logging
from weakref import WeakKeyDictionary

import aiohttp
import discord

from isekai_dm.bot.config import Settings
from isekai_dm.bot.notices import patch_notes, read_notice, with_links

log = logging.getLogger("isekai_dm.bot")
TROUBLE = (discord.HTTPException, aiohttp.ClientError, OSError)     # Discord said no, or couldn't be reached
REASON = "Isekai-DM roles"
CLASS_ROLES = {"barbarian": "Barbarian", "bard": "Bard", "cleric": "Cleric", "druid": "Druid", "fighter": "Fighter",
               "monk": "Monk", "paladin": "Paladin", "ranger": "Ranger", "rogue": "Rogue", "sorcerer": "Sorcerer",
               "warlock": "Warlock", "wizard": "Wizard", "pugilist": "Pugilist",
               "iaijutsu-practitioner": "Iaijutsu Practitioner"}
COLOURS = {"barbarian": 0xE0593E, "bard": 0xE87FB8, "cleric": 0xF2D16B, "druid": 0x7DA83F, "fighter": 0xB08D6A,
           "monk": 0x4FC1B0, "paladin": 0xF0A94A, "ranger": 0x3FA66B, "rogue": 0x8A93A6, "sorcerer": 0xD6455F,
           "warlock": 0x9B6BD6, "wizard": 0x5B8DEF, "pugilist": 0xC97B4A, "iaijutsu-practitioner": 0x9FD3E8}
SEE = discord.Permissions(view_channel=True)


def harmless(guild, role) -> bool:
    """Whether the bot may hand the role out: it grants nothing that everyone on the server doesn't have already."""
    allowed = guild.default_role.permissions.value | SEE.value
    return not role.managed and not role.permissions.value & ~allowed


def role_to_give(guild, name: str):
    role = discord.utils.get(guild.roles, name=name)
    return role if role is not None and harmless(guild, role) else None


def door_closed(guild) -> bool:
    return not guild.default_role.permissions.view_channel


def channel_ids(guild, settings: Settings) -> dict[str, int]:
    """The bot's channels, by their own name and their usual one: a text may use either."""
    defaults, ids = Settings(), {}
    for field in ("adventures_channel", "quest_channel", "party_finder_channel", "welcome_channel", "faq_channel",
                  "commands_channel", "tickets_channel", "tavern_channel", "patch_notes_channel"):
        found = discord.utils.get(guild.text_channels, name=getattr(settings, field))
        if found is not None:
            ids |= {getattr(defaults, field): found.id, getattr(settings, field): found.id}
    return ids


# --- setup ----------------------------------------------------------------------------------------
async def make_roles(guild, settings: Settings) -> tuple[list[str], list[str]]:
    """Make the roles that are missing. Returns (the names made, the names of roles too powerful to give out)."""
    made, refused = [], []
    wanted = [(settings.adventurer_role, SEE, None), *((name, discord.Permissions(), discord.Colour(COLOURS[index]))
                                                      for index, name in CLASS_ROLES.items())]
    for name, permissions, colour in wanted:
        role = discord.utils.get(guild.roles, name=name)
        if role is None:
            extra = {"colour": colour} if colour else {}
            await guild.create_role(name=name, permissions=permissions, reason=REASON, **extra)
            made.append(name)
        elif not harmless(guild, role):
            refused.append(name)
    return made, refused


async def welcome_back(guild, settings: Settings, store) -> int:
    """Give everyone who already plays their roles. Returns how many gained one."""
    given = 0
    for player, class_index in store.adventurers(str(guild.id)).items():
        try:
            member = await guild.fetch_member(int(player))
        except (discord.NotFound, ValueError):           # they've left the server
            continue
        given += await give(guild, member, settings, class_index, adventurer=True)
    return given


async def give(guild, member, settings: Settings, class_index: str | None = None, *, adventurer: bool = False) -> bool:
    """Give the member the Adventurer role, a class's role in place of any other class's, or both. A role that isn't on
    the server, or isn't harmless, is left out. True if the member gained any."""
    wanted = [role_to_give(guild, settings.adventurer_role)] if adventurer else []
    own = role_to_give(guild, CLASS_ROLES.get(class_index, "")) if class_index else None
    new = [r for r in (*wanted, own) if r is not None and r not in member.roles]
    old = [r for r in member.roles if own is not None and r is not own and r.name in CLASS_ROLES.values()
           and harmless(guild, r)]
    if new:
        await member.add_roles(*new, reason=REASON)
    if old:
        await member.remove_roles(*old, reason=REASON)
    return bool(new)


# --- waking and arriving ----------------------------------------------------------------------------
STUCK = ("I couldn't open the rest of the server to you. Tell its owner: my role needs Manage Roles, and must stand above "
         "the {role} role in Server Settings → Roles. Then press the button again.")

STUCK_ADMIN = ("⚠️ I couldn't give them the {role} role, so nothing was decided. My role needs Manage Roles, and must stand above "
               "{role} in Server Settings → Roles. If the role is missing, run /admin setup. Then press again.")


async def wake(interaction, settings: Settings) -> None:
    """They become an Adventurer. If that fails while the door is closed, they're told: they see only the welcome."""
    guild = interaction.guild
    try:
        await give(guild, interaction.user, settings, adventurer=True)
        role = role_to_give(guild, settings.adventurer_role)
        stuck = role is None
    except TROUBLE as e:
        log.warning("Couldn't make a player an %s: %s", settings.adventurer_role, e)
        stuck = True
    if stuck and door_closed(guild):
        await interaction.followup.send(STUCK.format(role=settings.adventurer_role), ephemeral=True)


async def arrive(interaction, settings: Settings, class_index: str) -> None:
    """Their new character's class. It's only a colour, so a failure is only logged."""
    try:
        await give(interaction.guild, interaction.user, settings, class_index)
    except TROUBLE as e:
        log.warning("Couldn't give a player their class's role: %s", e)


# --- the door -----------------------------------------------------------------------------------------
NOT_NOW = "⚠️ I left the door open, because newcomers would be stuck: "
OPEN_NOW = "🚪 The door is open: everyone sees the channels. /admin door close hides all but the welcome from newcomers."
NO_POWER = ("⚠️ Discord wouldn't let me. Give my role Manage Roles and Manage Channels, and move it above the {role} and {admin} "
            "roles in Server Settings → Roles. The door is still open.")


def door_preview(guild, settings: Settings) -> str:
    """What closing the door will do, for whoever is about to press the button."""
    still = [f"#{c.name}" for c in guild.channels if c.name != settings.welcome_channel
             and c.overwrites_for(guild.default_role).view_channel]
    return "\n".join([
        (f"🚪 **Close the door?** Anyone without a role will see only #{settings.welcome_channel}, on this whole server and "
         f"not just in my channels. The button there asks you to let them in, which makes them an {settings.adventurer_role}."),
        f"Everyone who already has a character is an {settings.adventurer_role}. Friends without one will have to ask too.",
        "Private channels stay private. Other bots need View Channels on a role of their own.",
        *([f"⚠️ These stay open to newcomers, because their own settings show them to everyone: {', '.join(still)}."]
          if still else []),
        "/admin door open undoes it."])


def _obstacle(guild, settings: Settings, store) -> str | None:
    """Why a newcomer would be stuck behind a closed door, if they would."""
    role = role_to_give(guild, settings.adventurer_role)
    if discord.utils.get(guild.text_channels, name=settings.welcome_channel) is None or not any(
            key.startswith("welcome:") for key in store.notices(str(guild.id))):
        return f"#{settings.welcome_channel} or its button is missing. Run /admin setup first."
    if role is None:
        return (f"there's no {settings.adventurer_role} role I can give, or it has permissions that not everyone has. Fix or "
                "delete it, then run /admin setup.")
    if discord.utils.get(guild.text_channels, name=settings.void_home) is None:
        return f"#{settings.void_home}, where the White Void opens, is missing. Run /admin setup first."
    if discord.utils.get(guild.text_channels, name=settings.admin_channel) is None:
        return f"#{settings.admin_channel}, where they ask to be let in, is missing. Run /admin setup first."
    if not any(r.permissions.view_channel or r.permissions.administrator for r in guild.me.roles
               if r is not guild.default_role):
        return "I'd lose sight of the channels too. Turn on View Channels for my own role in Server Settings → Roles."
    return None


async def _let_see(role, see: bool = True) -> None:
    if role.permissions.view_channel is not see:
        permissions = discord.Permissions(role.permissions.value)
        permissions.update(view_channel=see)
        await role.edit(permissions=permissions, reason="Isekai-DM /admin door")


async def close_door(guild, settings: Settings, store) -> str:
    """Hide everything but the welcome from people without a role. @everyone changes last, so a failure on the way
    leaves the door open."""
    if why := _obstacle(guild, settings, store):
        return NOT_NOW + why
    try:
        await _let_see(role_to_give(guild, settings.adventurer_role))
        admins = discord.utils.get(guild.roles, name=settings.admin_role)
        if admins is not None:
            await _let_see(admins)
        welcome = discord.utils.get(guild.text_channels, name=settings.welcome_channel)
        seen = welcome.overwrites_for(guild.default_role)
        seen.update(view_channel=True, read_message_history=True)
        await welcome.set_permissions(guild.default_role, overwrite=seen, reason="Isekai-DM /admin door")
        await _let_see(guild.default_role, False)
    except TROUBLE as e:
        log.warning("Couldn't close the door: %s", e)
        return NO_POWER.format(role=settings.adventurer_role, admin=settings.admin_role)
    return (f"🚪 The door is closed: newcomers see only #{settings.welcome_channel} until they're let in. "
            "/admin door open undoes it.")


async def open_door(guild) -> str:
    try:
        await _let_see(guild.default_role)
    except TROUBLE as e:
        log.warning("Couldn't open the door: %s", e)
        return ("⚠️ Discord wouldn't let me. In Server Settings → Roles, turn on View Channels for @everyone, or give my role "
                "Manage Roles and try again.")
    return OPEN_NOW


# --- patch notes ----------------------------------------------------------------------------------------
_posting: WeakKeyDictionary = WeakKeyDictionary()          # a lock for each store: a reconnect mustn't post twice


async def post_patch_notes(guild, store, settings: Settings) -> bool:
    """Post the notes this server hasn't had, oldest first; its first time, only the newest. True if any was posted."""
    async with _posting.setdefault(store, asyncio.Lock()):
        channel = discord.utils.get(guild.text_channels, name=settings.patch_notes_channel)
        text, trouble = read_notice(settings.patch_notes_file)
        if channel is None or trouble:
            return False
        server, notes = str(guild.id), patch_notes(text)
        had = {key for key in store.notices(server) if key.startswith("patch:")}
        new = [(title, body) for title, body in notes if f"patch:{title}" not in had]
        if not had:
            new, before = new[:1], new[1:]
        else:
            before = []
        for title, body in reversed(new):
            try:
                message = await channel.send(with_links(body, channel_ids(guild, settings)))
            except TROUBLE as e:                 # tried again when the bot next starts, or at /admin setup
                log.warning("Couldn't post the patch notes: %s", e)
                return False
            store.save_notice(server, f"patch:{title}", {"channel": str(channel.id), "message": str(message.id)})
        for title, _body in before:
            store.save_notice(server, f"patch:{title}", {"channel": str(channel.id), "message": ""})
        return bool(new)
