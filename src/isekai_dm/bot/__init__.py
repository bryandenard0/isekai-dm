"""The Discord bot (Plan 5): pure logic over a store, plus a thin discord.py adapter in discord_app.py."""


class BotError(ValueError):
    """A request the bot refuses; the message says why, in the player's words."""
