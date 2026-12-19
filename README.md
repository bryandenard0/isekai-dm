# Isekai DM

A Discord bot that acts as an AI Dungeon Master and teaches new players D&D 5e (2024 rules) by playing it with them, in an anime isekai world the whole server shares. This repository starts with the rules core: every die roll, modifier and saving throw is computed by code, and the AI only tells the story.

## Run the rules demo

```bash
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
.venv/bin/isekai-dm demo
```

## Run the Discord bot

Try it offline first: `isekai-dm bot --dry-run` plays a scripted session (a party, quorum, batched chat, a pause) and prints what Discord would show.

To run it on your own test server:

1. Create an application at https://discord.com/developers/applications. On its **Bot** tab, copy the token and turn on the **Message Content** intent.
2. Invite the bot with the OAuth2 URL generator: scopes `bot` and `applications.commands`; permissions Send Messages, Send Messages in Threads, Create Public Threads and Read Message History.
3. Make a text channel named `adventures` (party threads go there).
4. Copy `.env.example` to `.env` and fill in `DISCORD_TOKEN`. Leave `DATABASE_URL` empty to use a local SQLite file, or set a `postgresql://` address.
5. Install the bot extra and run it:

```bash
.venv/bin/pip install -e ".[dev,bot]"
.venv/bin/isekai-dm bot
```

With Docker installed, `docker compose up --build` runs the bot with Postgres instead. The Postgres store tests run when `ISEKAI_TEST_DATABASE_URL` points at an empty test database.

Commands: `/character pregen|sibling|withdraw`, `/status`, `/party create|invite|join|leave|roster`, `/here`, `/session start|end`, `/credits`, and for admins `/admin gift off|on`, `/admin gifts`, `/admin claims`, `/admin spend`.

### Admins

1. Create a role named `isekai-admin` (or set `ADMIN_ROLE`) and give it to yourself and any co-admins.
2. Create a private text channel named `isekai-admin` (or set `ADMIN_CHANNEL`): visible to the admin role and the bot, hidden from everyone else.
3. Sibling claims arrive there with Approve and Deny buttons, which keep working after the bot restarts. Players hear the outcome by DM.

`isekai-dm bot --dry-run admin` plays an evening at the admin desk offline. `MONTHLY_AI_CAP_USD` and `MONTHLY_IMAGE_CAP_USD` set the caps `/admin spend` reports against.

### The AI DM

In party threads, the DM narrates with Claude (Sonnet 5.5 by default). The rules engine does every roll: the DM asks for a check or a saving throw, the engine rolls it with the character's real modifiers and posts the roll, and the DM narrates the result.

- **The world.** The DM reads the world primer, `lore/aetheris.md`, with every prompt. Edit it to shape the world; the "Still to write" section at the end is a to-do list and is left out. Keep the primer under 20,000 characters. `WORLD_PRIMER` points at a different file. The bot reads it at startup, so restart after editing.
- **The key.** Put `ANTHROPIC_API_KEY` in `.env` (or the environment), and install the extra: `pip install -e ".[ai]"`. Without a key the bot still runs, and the DM says it isn't connected.
- **Try it offline.** `isekai-dm bot --dry-run dm` plays an evening with a scripted DM: an opening scene, a save the engine rolls, the spend, and the pause when a month's AI budget runs out.
- **Check the key.** `isekai-dm bot --live-check` makes two real opening-scene calls and prints the tokens, the prompt-cache reads and the cost of each (a few cents).
- **Cost.** Every call is priced and recorded; `/admin spend` shows the month. The DM stops for the month at `MONTHLY_AI_CAP_USD`, and a session stops at `SESSION_TOKEN_BUDGET` tokens. `DM_MODEL`, `DM_EFFORT`, `DM_MAX_TOKENS` and `DM_LOG_LINES` tune the rest (see `.env.example`).

## Attribution

This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1") by Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0 International License, available at https://creativecommons.org/licenses/by/4.0/legalcode.

Rules data in machine-readable form comes from [5e-bits/5e-database](https://github.com/5e-bits/5e-database) (MIT License). See `src/isekai_dm/srd/data/SOURCE.md`.

Item icons will come from [game-icons.net](https://game-icons.net), licensed under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). The bot shows these credits with `/credits`.
