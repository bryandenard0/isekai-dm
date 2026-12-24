# Welcome, FAQ, commands and tickets (Phase 2, Plan 17b) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task, inline (Native). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** someone who has just joined the server can see what the game is like, start playing, find an answer and get help, without asking the owner.

**Asked for by the owner (Dec 23):** a Welcome to Aetheris channel that walks people through what they may experience, an FAQ channel, a command channel and a ticket system. The quest board goes in the Adventurers' Guild channel, which is Plan 17's work.

**What's missing today:** `/admin setup` makes `#adventures`, the White Void's channel, `#party-finder` and `#isekai-admin`. Nothing greets a new player. Players can't post in `#adventures` or the White Void's channel itself, only in threads, so someone without a thread has only `#party-finder` to type a command in.

**To approve (my recommendations):**
1. **Four channels:** `#welcome-to-aetheris`, `#faq`, `#commands` and `#tickets`. Only the bot posts in the first two and in `#tickets`. Anyone can type in `#commands`.
2. **You own the words.** The welcome and the FAQ are files, `lore/welcome.md` and `lore/faq.md`. My drafts are below. Change a file and run `/admin setup` again, and the bot edits its posts instead of adding new ones.
3. **The welcome has a button,** "Wake in the White Void", which does what `/reincarnate` does.
4. **`#commands` starts with a list of every player command,** made from the bot's own commands so it's never out of date. Commands still work everywhere else.
5. **A ticket is a private thread** between the player and the admins. There are four kinds: something's broken, a rules question, my character or story, and something else (private). A player can have 3 open at once.
6. **No AI in any of it,** so it costs nothing and works when the month's limit is spent.

**Alternatives set aside:** Discord's own welcome screen and onboarding (only for servers with Community switched on, and it can't start a character); a message to each new member (it needs another privileged permission from Discord, and many people block messages from bots); an AI that answers questions (it costs money each time and could get a rule wrong); a ticket channel for each ticket (it fills the channel list); limiting commands to `#commands` (fights and shops are played in the party's thread).

**Architecture:**
- `bot/notices.py` turns the two files and the command list into posts. A new table, `notices`, remembers each post's message, so it can be edited.
- `bot/tickets.py` holds the tickets, in a new table, `tickets`. It follows the White Void's private threads, and its buttons survive a restart like the others.
- `setup_server` makes the channels and `publish_notices` fills them.

**Tech Stack:** Python 3.12, discord.py, pytest, ruff. No new dependencies and no Terraform.

**Spec:** the owner's request above, and "Rules for every Phase 2 plan" in [the roadmap](../roadmap-phase-2.md).

**Next plan:** 18, Raids.

## Portfolio screenshot checklist (capture during the build)

- [ ] `#welcome-to-aetheris` with its button (Task 2)
- [ ] `#faq` and `#commands` (Task 2)
- [ ] A ticket from both sides: the player's thread and the admins' notice (Task 4)
- [ ] `pytest -q` all green and `ruff check .` clean (end of Task 5)

## Global Constraints

- **Branch:** `feat/welcome`, from `main` once Plan 17 has merged, since the texts describe quests.
- **Security:** no secrets in code. Stage `src tests docs lore` plus named files. `spells.txt`, `tournament.txt`, `screenshots/`, `572234506-Iaijutsu-Practioner.txt` and `1022388365-The-Pugilist-Class-2024.txt` are never committed.
- **The texts promise only what the bot does today,** and invent nothing about Aetheris. What the owner hasn't written (the regions, the goddess's name, the guild) isn't mentioned as if it were known.
- **Tickets are private.** What a player writes stays in Discord. The database keeps only who, what kind, when and whether it's open. No ticket text goes in a log, a backup or an AI prompt.
- **Running `/admin setup` again** never makes a second channel or a second post, and never changes a channel the owner made or moved.
- **Old data loads as before,** with a test: a backup without the two new tables.
- **Line length** is 120.

## Review Focus

- **Someone deletes a bot post, or a whole channel:** the next `/admin setup` puts back only what's missing (Task 2).
- **A file is missing, empty or very long:** setup still finishes, and says which file (Task 1).
- **A ticket button is pressed twice, or after a restart,** or the thread can't be opened: one ticket or none, never a ticket without a thread (Task 3).
- **A player who isn't an admin** presses Close on another's ticket, or finds its thread: refused, and hidden (Tasks 3 and 4).
- **Someone with a living character** presses "Wake in the White Void": the same answer as `/reincarnate` (Task 2).

---

## The words (drafts for the owner)

**`lore/welcome.md`**

> # Welcome to Aetheris
> You had a life in our world. It ended. Now you wake somewhere white and quiet, and someone is waiting to offer you another.
>
> Aetheris is a world reborn from the ashes of an ancient conflict, at peace, but only just. You'll live there as a character of your own, in a story told by an AI Dungeon Master and played with your friends, right here in Discord.
>
> ## What to expect
> **1. The White Void.** Make your character in a private thread. You're offered three Gifts, powers no one else here has, and keep one. In a hurry? `/character pregen` gives you someone ready-made.
> **2. Find your party.** A campaign needs 2 or more players. Look in #party-finder, or start your own with `/party create`.
> **3. Learn as you go.** Write what your character does in your own words. A Senpai looks after new parties, and the game explains each rule when it comes up. You can't die yet.
> **4. The tournament.** At level 3 you fight to graduate.
> **5. The wider world.** Your campaign goes on, up to level 5. From here on, death is real.
> **6. The Adventurers' Guild.** Graduates can take quests in #adventurers-guild, alone or with up to three others, for gold, items and rivals.
>
> **Good to know:** this is a game for adults, and stories can get dark. Questions? Try #faq. Stuck? Open a ticket in #tickets.

**`lore/faq.md`** (each answer is one to three sentences, checked against the README when it's written)

> **Starting:** Do I need to know D&D? · How do I make a character? · Can I play alone? · Can I have more than one character?
> **Playing:** How do I say what I do? · Who rolls the dice? · How long is a session? · What if I miss one? · What's the difference between a quest and a campaign?
> **Danger:** Can my character die? · What happens then? · Can players fight each other?
> **Growing:** How do I level up? · What is a Gift, and can I change it? · How do I get gold and items? · How do portraits work?
> **The game itself:** Is the DM a real person? · Why has the DM stopped answering? · What does the bot do with what I write? · Something's wrong. Who do I tell?

---

### Task 1: The texts and the command list

**Files:** create `lore/welcome.md`, `lore/faq.md`, `src/isekai_dm/bot/notices.py`, `tests/test_notices.py`; modify `bot/{config,store}.py`, `.env.example`.

**Interfaces:**
- Produces the settings `WELCOME_CHANNEL` (`welcome-to-aetheris`), `FAQ_CHANNEL` (`faq`), `COMMANDS_CHANNEL` (`commands`), `TICKETS_CHANNEL` (`tickets`), `WELCOME_FILE` (`lore/welcome.md`) and `FAQ_FILE` (`lore/faq.md`).
- Produces: `notice_posts(text: str) -> list[str]` (split at headings, each under 2,000 characters); `command_posts(tree) -> list[str]`; `with_links(text, channels: dict[str, int]) -> str`, which turns `#faq` into a real link when that channel exists.
- Produces the table `notices (server, key, data)`, where `key` is `welcome:0`, `faq:1`, `commands:0` or `tickets:0` and data is `{"channel", "message", "hash"}`.

- [ ] **Step 1: Write failing tests.**
  - `test_posts_fit`: the owner's files and one 10,000 characters long. No heading is left at the end of a post.
  - `test_no_file`, `test_an_empty_file`: no posts, and a note that names the file.
  - `test_links`: a known channel becomes a link; an unknown one stays as text.
  - `test_every_command_is_listed`: every command in the tree is in exactly one group, with its description. A new one that nobody grouped fails the test. `/admin` commands aren't listed.
  - `test_the_texts_are_true`: every `/command` named in the two files exists, and so does every `#channel`.
  - `test_every_question_is_answered`: the FAQ holds each question above, with an answer of at most 60 words.
  - `test_old_backup`: a backup without `notices` and `tickets` loads.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement,** and write the FAQ's answers from the README and the code.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: a welcome, an faq and a list of commands`.

### Task 2: The channels

**Files:** modify `bot/{discord_app,core}.py`; test `tests/test_server_setup.py`, `tests/test_bot_discord.py`.

**Interfaces:**
- Produces: `publish_notices(guild, store, settings, tree) -> list[str]`, called at the end of `setup_server`: it posts what's missing, edits what changed and leaves the rest.
- Produces the button `isekai:welcome:<server>:begin`, which runs `reincarnate` for whoever presses it.
- The new channels take their places in the Isekai category: the welcome first, then `#faq`, `#commands` and `#tickets`. Channels that already exist don't move.

- [ ] **Step 1: Write failing tests.**
  - `test_setup_makes_them`: names, topics and permissions. In the welcome and the FAQ only the bot can post.
  - `test_setup_twice`: no new channels and no new posts. `test_a_changed_file`: the same message is edited. `test_a_shorter_file`: a post no longer needed is deleted.
  - `test_a_deleted_post`, `test_a_deleted_channel`: put back once.
  - `test_an_older_server`: only the new channels are added.
  - `test_begin`: the button opens the White Void; someone with a living character gets `/reincarnate`'s own refusal; it works after a restart.
  - `test_missing_permissions`: the message that says what to give the bot. Running setup again afterwards finishes the job.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: channels that greet a new player`.

### Task 3: Opening and closing a ticket

**Files:** create `src/isekai_dm/bot/tickets.py`, `tests/test_tickets.py`; modify `bot/{store,core}.py`.

**Interfaces:**
- Produces the table `tickets (server, ticket_id, data)`: `{"id": "7", "player", "kind": "broken" | "rules" | "story" | "private", "status": "opening" | "open" | "closed", "thread", "notice", "opened", "closed", "closed_by"}`.
- Produces: `open_ticket(store, server, player, kind, now) -> dict`; `ticket_thread_created(...)`; `ticket_abandoned(...)`; `close_ticket(store, server, ticket_id, by, is_admin, now) -> dict`; `open_tickets(store, server) -> list[dict]`; `MOST_OPEN = 3`.
- Produces: `/ticket open`, `/ticket close` (in the ticket's thread) and `/admin tickets` (what's open, oldest first, with links).

- [ ] **Step 1: Write failing tests.**
  - `test_open`, `test_each_kind`, `test_three_at_most` (the refusal links to the ones already open).
  - `test_who_can_close`: the player who opened it, or an admin. Nobody else.
  - `test_close_twice`: the second does nothing.
  - `test_the_thread_fails`: no ticket is left behind. `test_a_restart_while_opening`: after 60 seconds it's cleared.
  - `test_the_dm_never_reads_it`: a message in a ticket's thread starts no DM turn and joins no log.
  - `test_nothing_is_kept`: the row and the backup hold no text the player wrote.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** A closed ticket's row is deleted after 90 days, by the daily clean-up portraits already use.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: tickets`.

### Task 4: Tickets in Discord

**Files:** modify `bot/{discord_app,core}.py`; test `tests/test_bot_discord.py`, `tests/test_server_setup.py`.

**How it goes:** the player presses one of four buttons in `#tickets`, and a small form asks "What happened?" (up to 1,000 characters). The bot opens a private thread, adds the player, posts what they wrote, and puts a line in `#isekai-admin`: who, what kind, and a link. The thread has a **Close** button. Closing says who closed it, locks the thread and marks the admins' line done.

**Who can see it:** the player, and anyone with the admin role, through Manage Threads on `#tickets`. The bot needs **Manage Threads** itself, to give that and to lock threads, so the README's list of permissions gains it.

- [ ] **Step 1: Write failing tests.**
  - `test_the_form`: each button opens it; an empty form is refused.
  - `test_the_private_thread`: only the player is added, and they can't invite others.
  - `test_admins_can_see`: the channel's permissions give the admin role Manage Threads, and nobody else.
  - `test_the_notice`: it has the kind and a link, and not what the player wrote. A "something else (private)" ticket gets the same line.
  - `test_close_in_discord`: the thread is locked and archived, and the notice is edited.
  - `test_buttons_after_a_restart`, `test_no_channel` (`/ticket open` says to ask an admin to run `/admin setup`).
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: a ticket desk in discord`.

### Task 5: Dry run, README and review

**Files:** create `src/isekai_dm/cli_welcome.py`; modify `cli.py`, `README.md`, `docs/runbook.md`, `docs/superpowers/roadmap-phase-2.md`, `tests/test_cli.py`.

- [ ] **Step 1: Write a failing test,** `test_welcome_dry_run`: `isekai-dm bot --dry-run welcome` prints the welcome, the FAQ and the command list as they'd be posted, then a ticket opened, a fourth refused, and one closed. Reproducible and offline.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: README, runbook and roadmap.** The README gains "Welcome and help", with the new permission. The runbook says how to change the words. The roadmap lists 17b as built.
- [ ] **Step 4: Run** the full suite in four parts, and ruff. Read the dry run's output. Commit: `feat: the welcome dry run and readme`.
- [ ] **Step 5: One fresh review of the whole branch,** then fix what it finds, each fix with a test seen failing first.
- [ ] **Step 6: Push and open one PR, with the owner's go-ahead.**

## With the owner

1. Read `lore/welcome.md` and `lore/faq.md`, and change what doesn't sound like you.
2. Give the bot Manage Channels, Manage Roles and Manage Threads, then run `/admin setup`. Take the first two away afterwards.
3. Ask a friend who hasn't seen the bot to join and follow the welcome without help. Whatever they ask you belongs in the FAQ.

## Not in this plan (ledger if touched)

- **A guided tour with a sample scene** before making a character.
- **Assigning tickets, priorities or saved transcripts.**
- **Roles people pick for themselves,** and news or rules channels.
- **Updating the FAQ from inside Discord.**
