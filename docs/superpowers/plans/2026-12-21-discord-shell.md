# Discord Shell, Parties, Sessions and Storage (Phase 1, Plan 5a) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task, inline (Native). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The rules engine gets a home in Discord:
- a bot that connects with the Message Content intent, registers slash commands, and speaks only in party threads during an active session (plus replies to slash commands);
- **parties** of 1 to 8 players, each playing in its own thread under one `#adventures` channel;
- **sessions** with a 60% quorum, `/session start` and `/session end`, an automatic pause after 30 minutes of silence, and a party log;
- **message batching**: everyone in a thread can post at once, and the bot answers each burst once;
- **storage**: characters, parties, sessions, the party log and the Gift pool, saved after every message, in Postgres in production and SQLite for tests and Docker-less local runs.

No AI yet (Plan 6): where the DM will speak, the bot gives a short placeholder line. Character creation is Plan 7; here a player takes a ready-made character.

**Architecture:**
- `src/isekai_dm/bot/` (new):
  - `config.py`: settings from environment variables (`DISCORD_TOKEN`, `DATABASE_URL`, `ADVENTURES_CHANNEL`, batching window, pause timeout). SSM Parameter Store is Plan 9.
  - `store.py`: the `Store` interface and two implementations sharing one schema: `SqliteStore` (tests, local) and `PostgresStore` (production). Records are JSON documents in typed tables.
  - `parties.py`, `sessions.py`, `batching.py`: pure logic over a `Store` and an injected clock. No Discord imports.
  - `core.py`: `BotCore`, the command and message handlers. Each takes plain inputs (server id, user id, thread id, text) and returns `Reply` objects (text, code block, ephemeral, thread to create). No Discord imports.
  - `discord_app.py`: the thin discord.py adapter: intents, the slash command tree, threads, and routing events into `BotCore`.
- `cli.py`: `isekai-dm bot` (runs it) and `isekai-dm bot --dry-run` (plays a scripted session against SQLite through `BotCore`, for the demo and screenshots).
- `docker-compose.yml` with the bot and Postgres, for when Docker is installed (the design runs early development locally in Docker).

**Tech Stack:** Python 3.12, pytest, ruff. New optional extra `bot`: `discord.py>=2.4`, `psycopg[binary]>=3.2`. The rules core keeps no dependencies.

**Spec:** Design doc "Discord D&D Isekai Bot — Design": Constraints (Message Content intent, 2,000-character replies, attribution and /credits, no keys in the repo); Parties and sessions (threads under #adventures, quorum, /session start and end, 30-minute auto-pause, parallel parties); Play ("The bot gathers messages over a few seconds before replying"); Architecture (discord.py, Postgres, secrets out of the repo); Calls made by Claude ("The bot only speaks in party threads during an active session, plus replies to slash commands"; "/party create (the creator leads) and /party invite; the leader starts sessions; a player who leaves is removed from the roster and the quorum"); Progression ("One character per player per server").

**Next plans:** 5b Admin: the admin role, sibling-claim and lethal PvP approval buttons in a private admin channel, switching Gifts off, the month's spend · 6 AI DM · 7 Reincarnation flow · 8 Tournament · 9 AWS.

## Portfolio screenshot checklist (capture during the build)

- [ ] `isekai-dm bot --dry-run`: a party is created, a second player is invited, `/session start` passes quorum, three messages in one burst get one reply, and `/session end` writes the log (Task 9)
- [ ] `isekai-dm bot --dry-run`: the quorum refusal ("2 of 4 here; a session needs 3") and the 30-minute auto-pause (Task 9)
- [ ] Discord, with a test server and token: the party thread under #adventures, and `/status` showing the Status screen (Task 9, needs a bot token)
- [ ] `pytest -q` all green and `ruff check .` clean (end of Task 9)

## Global Constraints

- **Ids.** Discord ids are stored as strings. A server (guild) id scopes everything: characters, parties and the Gift pool are per server.
- **One character per player per server.** `/character pregen <name>` gives a player one of the ready-made characters from the demos (Kaito, Mira, Rin, Sora, Mei, Goro), with three Gift offers rolled from the server's pool and the highest rank taken (the real offer scene is Plan 7). A player who already has a living character is refused.
- **Parties.**
  - `/party create <name>`: the creator leads. A character belongs to at most one party.
  - `/party invite @player`: the invitee gets a pending invite; `/party join <name>` accepts it. At most 8 members, counting pending invites.
  - `/party leave`: the player leaves the roster and the quorum. A leader who leaves hands the lead to the longest-standing member; the last member leaving disbands the party.
  - Each party has one thread under the configured `#adventures` channel, created with the party and named after it.
- **Sessions.**
  - Quorum: at least 60% of the party, rounded up (`ceil(0.6 * n)`): 1 of 1, 2 of 2, 2 of 3, 3 of 4, 3 of 5, 4 of 6, 5 of 7, 5 of 8. "Present" means members who said they are here with `/session start` or `/here` in the last 10 minutes. Refusal copy: "2 of 4 here; a session needs 3. Others can type /here."
  - Only the leader starts a session. One active session per party.
  - `/session end` or 30 minutes of silence ends the session: the bot writes a summary entry to the party log (in 5a, the list of who played and how many messages; the AI summary is Plan 6).
  - While no session is active the bot never posts in the thread unprompted; messages in it are ignored.
- **Batching.** In an active session, messages from the thread are collected; the bot answers once after `BATCH_SECONDS` (default 4) with no new message, or after `BATCH_MAX_SECONDS` (default 12) since the first. In 5a the answer is a placeholder: "🎲 The DM takes in what Kaito and Mira said… (the AI DM arrives in Plan 6)".
- **Saved after every message.** Every handled message appends to the party log and updates the session's last-activity time in the store, so a restart loses nothing.
- **Replies.** `Reply(text, ephemeral=False, code=False, thread=None)`. Code blocks (the Status screen) are fenced. Any reply over 2,000 characters is split on line breaks into several messages.
- **Slash commands** in 5a: `/character pregen`, `/status`, `/party create|invite|join|leave|roster`, `/session start|end`, `/here`, `/credits`.
  - `/status` is ephemeral (only the player sees it).
  - `/credits` shows the Wizards of the Coast SRD 5.2.1 attribution line from the README, the 5e-database credit, and the game-icons.net CC BY 3.0 credit.
- **Storage.**
  - Tables: `characters (server, player, name, data JSON, alive)`, `parties (server, name, data JSON)`, `sessions (server, party, data JSON)`, `party_log (server, party, at, kind, author, text)`, `gift_pools (server, data JSON)`.
  - The same contract tests run against `SqliteStore` always, and against `PostgresStore` when `ISEKAI_TEST_DATABASE_URL` is set (skipped otherwise).
  - Character JSON is `Character.to_dict()`; the pool is `GiftPool.to_dict()`.
- **Secrets.** `DISCORD_TOKEN` and `DATABASE_URL` come from the environment (a local `.env` file, git-ignored). `.env.example` is committed with blanks. Without `DISCORD_TOKEN`, `isekai-dm bot` exits with "Set DISCORD_TOKEN (see .env.example)."
- **Clock.** Everything time-based takes an injected clock, so tests never sleep.

## File Map

- `src/isekai_dm/bot/{__init__,config,store,parties,sessions,batching,core,discord_app,pregens}.py` (new).
- `src/isekai_dm/cli.py` (`bot`), `pyproject.toml` (`bot` extra), `.env.example`, `.gitignore`, `docker-compose.yml`, `Dockerfile`, `README.md` (run the bot locally).
- Tests: `tests/test_bot_store.py`, `test_bot_parties.py`, `test_bot_sessions.py`, `test_bot_batching.py`, `test_bot_core.py`, `test_bot_discord.py`, `test_cli.py`.

---

### Task 1: Settings and the `bot` extra

**Files:** `pyproject.toml`, create `bot/__init__.py`, `bot/config.py`, `.env.example`, `.gitignore`; `tests/test_bot_core.py`.

- [ ] **Step 1: Write failing tests:** `test_settings_from_env` (defaults: 4 s batch, 12 s max, 30 min pause, SQLite at `isekai.db`); `test_missing_token_message`; `test_env_example_has_no_values` (every line in `.env.example` is `KEY=` or a comment).
- [ ] **Steps 2–4.** Install the extra (`pip install -e ".[dev,bot]"`); implement; run the suite and ruff.
- [ ] **Step 5: Commit** — `feat: bot settings and dependencies`

### Task 2: The store, in SQLite and Postgres

**Files:** create `bot/store.py`, `tests/test_bot_store.py`.

- [ ] **Step 1: Write failing contract tests**, parametrized over the stores available: characters (save, load, one living per player, mark dead), parties, sessions, the party log (append, read in order, read since a time), the Gift pool (load empty, save, load back), and that two servers never see each other's data.
- [ ] **Steps 2–4.** One schema in portable SQL; `?` vs `%s` placeholders handled in one place.
- [ ] **Step 5: Commit** — `feat: storage for characters, parties, sessions and the gift pool`

### Task 3: Ready-made characters

**Files:** create `bot/pregens.py`; `tests/test_bot_core.py`.

- [ ] **Step 1: Write failing tests:** `test_pregen_builds_each` (the six demo characters, valid sheets); `test_pregen_takes_a_gift_from_the_pool` (three offers, the highest rank taken, the pool saved); `test_one_character_per_player`; `test_pregen_name_taken_on_server`.
- [ ] **Steps 2–5.** Commit — `feat: ready-made characters with gifts from the server pool`

### Task 4: Parties

**Files:** create `bot/parties.py`, `tests/test_bot_parties.py`.

- [ ] **Step 1: Write failing tests:** create (the creator leads, needs a character, one party per character, names unique per server); invite and join (pending invites, a join without an invite refused, the cap of 8 counting invites); leave (the lead passes to the longest-standing member, the last one disbands); roster text.
- [ ] **Steps 2–5.** Commit — `feat: parties of one to eight`

### Task 5: Sessions and quorum

**Files:** create `bot/sessions.py`, `tests/test_bot_sessions.py`.

- [ ] **Step 1: Write failing tests:** the quorum table for 1–8; `/here` within 10 minutes counts; only the leader starts; one active session; refusal copy; `end` writes the summary entry; 30 minutes of silence pauses (fake clock), 29 doesn't; a leaver drops out of the quorum.
- [ ] **Steps 2–5.** Commit — `feat: sessions with quorum and auto-pause`

### Task 6: Message batching

**Files:** create `bot/batching.py`, `tests/test_bot_batching.py`.

- [ ] **Step 1: Write failing tests** with a fake clock: three messages within 4 s flush once with all three, in order, naming every author; a message every 3 s flushes at 12 s; two threads batch apart; nothing flushes with no session.
- [ ] **Steps 2–5.** Commit — `feat: batch party chat into one reply`

### Task 7: The bot core

**Files:** create `bot/core.py`, `tests/test_bot_core.py`.

- [ ] **Step 1: Write failing tests** through `BotCore` with `SqliteStore(":memory:")` and a fake clock:
  - `/party create` returns a reply that asks for a thread named after the party;
  - `/status` is ephemeral and fenced, with the 🌀 Gift lines;
  - messages outside a party thread, or with no active session, get no reply;
  - in a session, a burst gets one placeholder reply, and every message lands in the party log;
  - `/credits` has the SRD 5.2.1 attribution line;
  - a 2,600-character reply is split into two messages on a line break.
- [ ] **Steps 2–5.** Commit — `feat: bot core handlers for parties, sessions and status`

### Task 8: The discord.py adapter

**Files:** create `bot/discord_app.py`, `tests/test_bot_discord.py`.

- [ ] **Step 1: Write failing tests** (no network): the client asks for the Message Content intent; the command tree holds exactly the 5a commands; replies map to `send` / ephemeral `response` calls on fakes; a batch flush task posts into the right thread.
- [ ] **Steps 2–4.** The adapter only translates: every decision stays in `BotCore`.
- [ ] **Step 5: Commit** — `feat: discord adapter`

### Task 9: Running it: `isekai-dm bot`, the dry run, Docker files and the README

**Files:** `cli.py`, create `cli_bot.py`, `Dockerfile`, `docker-compose.yml`; `README.md`, `tests/test_cli.py`.

- [ ] **Step 1: Write failing tests:** `test_bot_dry_run_is_reproducible` (contains "Party Lanterns created", "2 of 4 here; a session needs 3", "🎲 The DM takes in what", "Session ended", "paused after 30 minutes"); `test_bot_without_token` (exit code 2 and the message).
- [ ] **Steps 2–4.** README: create a Discord application, turn on the Message Content intent, invite the bot, fill `.env`, run `isekai-dm bot`. Run `isekai-dm bot --dry-run > bot.txt` (the pipe check).
- [ ] **Step 5: Commit** — `feat: run the bot, and a dry-run demo`

## Review Focus

1. **The bot stays quiet:** nothing posted outside party threads, or in a thread with no active session, except slash command replies. (Tasks 7–8.)
2. **Quorum math:** `ceil(0.6 * n)` for 1–8, leavers out, `/here` expiry. (Task 5.)
3. **Nothing lost on restart:** every handled message is in the store before the reply goes out. (Tasks 2, 7.)
4. **Servers are isolated:** no query without a server id. (Task 2.)
5. **No secrets in the repo:** `.env` ignored, `.env.example` blank. (Task 1.)
6. **The rules core has no new dependencies:** `discord.py` and `psycopg` only in the `bot` extra, imported only under `bot/`.

## Not in this plan (ledger if touched)

- Admin (5b): the admin role, the private admin channel, sibling-claim and lethal PvP approval buttons, switching Gifts off, the spend view.
- The AI DM, "Previously on…" recaps, AI session summaries, /journal and the world bible (Plan 6).
- The reincarnation scene and real Gift offers (Plan 7); `/character pregen` is a stand-in.
- Fights in Discord: posting actions, the 2-minute round timer, Need more time, the board image (a later plan).
- SSM Parameter Store, the EC2 host, CloudWatch, backups (Plan 9).
- Teaching-tip toggles per player, retiring a character.
