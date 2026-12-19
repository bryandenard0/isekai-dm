"""The discord.py adapter. It only translates: Discord events and slash commands go into BotCore, and Replies come
back out as messages. Every decision stays in BotCore."""
from __future__ import annotations

import asyncio
import logging

import discord
from discord import app_commands

from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore, Reply

log = logging.getLogger("isekai_dm.bot")
TICK_SECONDS = 1.0


def make_intents() -> discord.Intents:
    intents = discord.Intents.default()      # guilds and guild messages
    intents.message_content = True           # free-flowing chat in party threads
    return intents


async def send_replies(interaction, replies: list[Reply]) -> None:
    """The first reply answers the slash command; the rest follow up."""
    for r in replies:
        if not interaction.response.is_done():
            await interaction.response.send_message(r.text, ephemeral=r.ephemeral)
        else:
            await interaction.followup.send(r.text, ephemeral=r.ephemeral)


async def post_replies(client, replies: list[Reply]) -> None:
    """Unprompted posts (batch replies, pauses) into their party threads."""
    for r in replies:
        channel = client.get_channel(int(r.channel))
        if channel is None:
            channel = await client.fetch_channel(int(r.channel))
        await channel.send(r.text)


async def run_command(core: BotCore, interaction, command: str, settings: Settings | None = None, **args) -> None:
    settings = settings or core.settings
    server, player = str(interaction.guild_id), str(interaction.user.id)
    replies = core.command(server, player, command, **args)
    await send_replies(interaction, replies)
    for r in replies:
        if r.thread:
            channel = discord.utils.get(interaction.guild.text_channels, name=settings.adventures_channel)
            if channel is None:
                await interaction.followup.send(
                    f"I couldn't find a #{settings.adventures_channel} channel, so {r.thread} has no thread yet. "
                    "Ask an admin to create it.", ephemeral=True)
                continue
            thread = await channel.create_thread(name=r.thread, type=discord.ChannelType.public_thread,
                                                 auto_archive_duration=10080)
            core.thread_created(server, r.thread, str(thread.id))


def _build_tree(bot: IsekaiBot) -> app_commands.CommandTree:
    tree = app_commands.CommandTree(bot)
    core = bot.core

    async def run(interaction: discord.Interaction, command: str, **args) -> None:
        await run_command(core, interaction, command, bot.settings, **args)

    character = app_commands.Group(name="character", description="Your character")

    @character.command(name="pregen", description="Take a ready-made character: Goro, Kaito, Mei, Mira, Rin or Sora")
    async def pregen(interaction: discord.Interaction, name: str) -> None:
        await run(interaction, "pregen", name=name)

    party = app_commands.Group(name="party", description="Parties of 1 to 8 players")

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

    @app_commands.command(name="here", description="Say you're here, so a session can start")
    async def here(interaction: discord.Interaction) -> None:
        await run(interaction, "here")

    @app_commands.command(name="status", description="Your Status screen (only you see it)")
    async def status(interaction: discord.Interaction) -> None:
        await run(interaction, "status")

    @app_commands.command(name="credits", description="Rules and art credits")
    async def credits(interaction: discord.Interaction) -> None:
        await run(interaction, "credits")

    for cmd in (character, party, session, here, status, credits):
        tree.add_command(cmd)
    return tree


class IsekaiBot(discord.Client):
    def __init__(self, core: BotCore, settings: Settings) -> None:
        super().__init__(intents=make_intents())
        self.core, self.settings = core, settings
        self.tree = _build_tree(self)
        self._ticker: asyncio.Task | None = None

    async def setup_hook(self) -> None:
        await self.tree.sync()
        self._ticker = asyncio.create_task(self._tick_forever())

    async def on_ready(self) -> None:
        log.info("Connected as %s to %d server(s).", self.user, len(self.guilds))

    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.guild is None:
            return
        replies = self.core.message(str(message.guild.id), str(message.author.id), str(message.channel.id),
                                    message.content)
        await post_replies(self, replies)

    async def _tick_forever(self) -> None:
        await self.wait_until_ready()
        while not self.is_closed():
            try:
                await post_replies(self, self.core.tick([str(g.id) for g in self.guilds]))
            except Exception:  # keep the loop alive; the error is logged
                log.exception("tick failed")
            await asyncio.sleep(TICK_SECONDS)
