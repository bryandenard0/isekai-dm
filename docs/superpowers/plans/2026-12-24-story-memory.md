# Story Memory: Session Summaries, "Previously On…", Journals and the World Bible (Phase 1, Plan 6b) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task, inline (Native). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The DM remembers:
- **a session wrap-up** when a session ends or pauses: Haiku reads the session's party log and returns a summary, an updated journal for each character who played, and the world facts the session established;
- **"Previously on…"**: the next `/session start` posts the last summary before the DM's opening scene, and the DM opens from it;
- **`/journal`**: each character's story so far in a few paragraphs, so a player who missed sessions can catch up in a minute;
- **the world bible**: one per Discord server, holding the places, people (with how they feel about each character), factions, events and items that play has established. Every DM prompt reads it, and every wrap-up adds to it;
- **`/admin lore`**: admins add, edit, remove and list world-bible entries from Discord.

As in Plan 6a, everything is built and tested against the scripted fake client; real calls wait for the API key on January 23.

**A decision to note:** the world primer (`lore/aetheris.md`) stays the owner's canon. It is a file the DM reads whole with every prompt. It is **not** copied into the world bible: that would send the same lore twice per prompt. The world bible holds what play establishes and what admins add from Discord. To change the canon itself, edit the primer.

**Architecture:**
- `ai/client.py`: `DMRequest` gains `output_schema` (sent as `output_config.format`, a strict JSON schema), so a helper call returns JSON the code validates.
- `ai/wrapup.py` (new): the wrap-up prompt, its schema, and validation of what comes back. Pure.
- `bot/bible.py` (new): the world bible over the store: entries, names, kinds, the first-sets-the-record rule, and the text block the DM reads. Pure.
- `bot/store.py`: tables `world_bible` and `journals`.
- `bot/dm.py`: the bible as a third system block; the opening reads the last summary; `DM.wrapup()`.
- `bot/core.py`: session end and pause queue a wrap-up turn; `/journal`; `/admin lore add|edit|remove|list|show`.
- `bot/discord_app.py`: the new commands.
- `cli_bot.py`: `isekai-dm bot --dry-run story` (two sessions, scripted).

**Tech Stack:** Python 3.12, pytest, ruff, the `ai` extra from 6a. No new dependencies.

**Spec:** Design doc "Discord D&D Isekai Bot — Design": Parties and sessions ("/session start: checks the quorum, then the DM opens with a short 'Previously on…' recap from the party log"; "/session end, or an automatic pause after 30 minutes of silence: the bot writes a session summary to the party log, updates each /journal, and writes world-changing facts to the world bible"; "If two parties change the same NPC or place around the same time, the first to finish sets the record, and the DM works the other party's version into the story"); Story ("Relationships that last: named NPCs, allies, grudges and tournament rivals are kept in the shared world bible, with how they feel about each character"; "/journal: each character's story so far in a few paragraphs"); "One shared world per Discord server … The world bible holds everything established: places, named NPCs and how they feel about characters, factions, major events and the Hall of Champions"; Models ("Haiku 5.5 writes … recaps, journal entries").

**Next plans:** 6c Teaching (tips on rolls, the lesson tracker, spotlight rotation and character threads) · 7 Reincarnation flow · 8 Tournament · 9 AWS.

## Portfolio screenshot checklist (capture during the build)

- [ ] `isekai-dm bot --dry-run story`: the first session ends; the thread gets "📖 Session summary" and the party log shows the summary entry (Task 8)
- [ ] `isekai-dm bot --dry-run story`: `/journal` for Kaito shows the story so far (Task 8)
- [ ] `isekai-dm bot --dry-run story`: the next `/session start` posts "📜 Previously on…" and the DM's opening picks up the thread (Task 8)
- [ ] `isekai-dm bot --dry-run story`: `/admin lore list` shows the entries the wrap-up added; an admin edits one; a second party's clashing fact is kept out of the record (Task 8)
- [ ] After January 23, with a key: `isekai-dm bot --live-check` also runs one real wrap-up and prints its JSON and cost (Task 8, needs the API key)
- [ ] `pytest -q` all green and `ruff check .` clean (end of Task 8)

## Global Constraints

- **The wrap-up call.**
  - Model `HELPER_MODEL` (default `claude-haiku-5-5`), effort `low`, `max_tokens` 3,000, with a strict JSON schema through `output_config.format`. No tools.
  - Input: the session's party log (chat, DM lines and rolls since the session started), the names of the characters who played, each one's current journal, and the names of existing world-bible entries (so the model reuses a name instead of inventing a near-duplicate).
  - Output: `{"summary": str, "journals": [{"character": str, "journal": str}], "facts": [{"kind": str, "name": str, "text": str}]}`. `kind` is one of `place`, `person`, `faction`, `event`, `item`.
  - Limits, enforced by the code after the call: summary at most 120 words; each journal at most 250 words; at most 8 facts, each text at most 60 words; names at most 60 characters. Anything over a limit is trimmed at a sentence; a journal for a character who did not play, or a fact of an unknown kind, is dropped.
  - A session with fewer than 3 chat messages gets no wrap-up call: the party log just records that nothing was summarized.
  - The call is priced and recorded with `record_spend(..., kind="ai", note="wrap-up <party>")`, and it respects the monthly cap: over the cap, the wrap-up is skipped with a log note.
- **Where it runs.** `/session end` and the 30-minute pause reply at once, as today, and queue a wrap-up turn. The next tick runs it in the worker thread, like the DM's turns. The summary is posted in the party thread as "📖 Session summary: …" and written to the party log as kind `summary`.
- **Failure.** If the call fails, or returns JSON that does not validate, the party thread gets "📖 The chronicler lost the page; this session's summary will be retried." The wrap-up is stored as pending on the party and retried on the next tick, at most 3 times; after that the party log records it as skipped. A pending wrap-up never blocks starting a new session.
- **The world bible.**
  - Table `world_bible (server, name_key, kind, name, text, source, at)`. `name_key` is the case-folded name with spaces collapsed; one entry per name per server.
  - **The first to finish sets the record:** a wrap-up fact whose name already exists is not written over. It is recorded in that party's log as kind `note` ("Another party's account of the Ferryman was kept"). The DM reads the bible next session and works it in.
  - Admins can overwrite anything with `/admin lore edit`.
  - `source` is `party:<name>` or `admin:<player>`.
  - The DM reads it as a third system block, after the primer, with its own cache breakpoint. Entries are grouped by kind and sorted by name, so the block only changes when the bible does. Over `BIBLE_MAX_CHARS` (default 12,000), the most recently changed entries are kept and the block ends with "(N older entries not shown)".
- **`/admin lore`** (admin only, replies private):
  - `add <kind> <name> <text>` (refused if the name exists: "Kaela already exists; use /admin lore edit.");
  - `edit <name> <text>`;
  - `remove <name>`;
  - `list [kind]`, split under Discord's 2,000-character limit;
  - `show <name>`.
  - Text limits as in the wrap-up. Every change is saved before the reply.
- **"Previously on…".** On `/session start`, the opening turn first posts "📜 Previously on… <the last summary>" (from the party log; no extra call). The opening prompt then carries the last two summaries in "## The story so far" in place of older log lines. A party's first session has no recap.
- **`/journal [name]`.** With no name: your own character's journal. With a name: any character on this server (the world is shared). It is private to the asker, and fenced with the character's name and the session count. With no journal yet: "Kaito's story hasn't been written yet. It begins when a session ends."
- **Content.** The wrap-up prompt carries the same content rules as the DM (adults, romance implied never explicit, original names). World-bible text is shared with every party on the server and reaches their prompts, so `/admin lore remove` is the fix for anything an admin doesn't want there.
- Everything stays per server, through the store; servers never read each other's bible or journals.

## File Map

- New: `src/isekai_dm/ai/wrapup.py`, `src/isekai_dm/ai/prompts/wrapup_rules.md`, `src/isekai_dm/bot/bible.py`.
- Changed: `ai/client.py`, `ai/prompt.py`, `bot/{store,dm,core,sessions,discord_app,config}.py`, `cli_bot.py`, `cli.py`, `.env.example`, `README.md`.
- Tests: `tests/test_ai_wrapup.py`, `tests/test_bot_bible.py`, plus additions to `test_ai_client.py`, `test_ai_prompt.py`, `test_bot_store.py`, `test_bot_dm.py`, `test_bot_core.py`, `test_bot_discord.py`, `test_cli.py`.

---

### Task 1: Structured output in the client

**Files:** `ai/client.py`, `bot/config.py`, `.env.example`; `tests/test_ai_client.py`.

- [ ] **Step 1: Write failing tests:**
  - `DMRequest(output_schema=...)` makes `AnthropicClient` send `output_config={"effort": ..., "format": {"type": "json_schema", "schema": ...}}` and no tools;
  - `DMResult.json()` parses the text block and raises `DMClientError` on bad JSON;
  - `ScriptedClient` and a `json_result(obj, usage)` helper for scripts;
  - new setting `BIBLE_MAX_CHARS` (default 12,000).
- [ ] **Steps 2–5.** Commit — `feat: structured output for helper calls`

### Task 2: The world bible store and rules

**Files:** `bot/store.py`, `bot/bible.py`; `tests/test_bot_store.py`, `tests/test_bot_bible.py`.

- [ ] **Step 1: Write failing tests:**
  - store contract tests for `save_entry`, `load_entry`, `entries`, `delete_entry` (both drivers) and `save_journal`, `load_journal`;
  - `name_key` folds case and spaces;
  - `record_fact` keeps the first entry for a name and reports the clash;
  - `admin_add` refuses an existing name; `admin_edit` and `admin_remove` refuse an unknown one, suggesting close names;
  - kinds and text limits are validated;
  - servers are isolated.
- [ ] **Steps 2–5.** Commit — `feat: the world bible`

### Task 3: The bible in the DM's prompt

**Files:** `ai/prompt.py`, `bot/bible.py`, `bot/dm.py`; `tests/test_ai_prompt.py`, `tests/test_bot_dm.py`.

- [ ] **Step 1: Write failing tests:**
  - `bible_text(entries, max_chars)` groups by kind, sorts by name, and keeps the newest entries when it is over the limit, with the "older entries" line;
  - the request has three system blocks, with cache breakpoints on the primer and the bible;
  - with an empty bible the third block is left out;
  - the bible block is byte-identical across turns until an entry changes;
  - the DM rules gain one line about honoring the world bible.
- [ ] **Steps 2–5.** Commit — `feat: the dm reads the world bible`

### Task 4: The wrap-up call

**Files:** `ai/wrapup.py`, `ai/prompts/wrapup_rules.md`; `tests/test_ai_wrapup.py`.

- [ ] **Step 1: Write failing tests:**
  - `WRAPUP_SCHEMA` is strict (`additionalProperties: false` everywhere, every field required, `kind` an enum);
  - `wrapup_request(...)` uses the helper model at low effort, carries the log, the players, their journals and the existing names, and has no tools;
  - `validate(raw, players)` trims long fields at a sentence, drops journals for non-players and facts of unknown kinds, caps the facts at 8, and raises `WrapupError` on a missing field or a wrong type;
  - the rules file carries the content line.
- [ ] **Steps 2–5.** Commit — `feat: the wrap-up call and its schema`

### Task 5: Wrap-up when a session ends

**Files:** `bot/dm.py`, `bot/core.py`, `bot/sessions.py`; `tests/test_bot_dm.py`, `tests/test_bot_core.py`.

- [ ] **Step 1: Write failing tests** with `ScriptedClient`:
  - `/session end` replies at once; the next tick posts "📖 Session summary: …", logs it as `summary`, saves each journal, and writes new facts to the bible with `source: party:Lanterns`;
  - a clashing fact is kept out and noted in the party log;
  - a pause queues a wrap-up the same way;
  - under 3 chat messages: no call, and a log note;
  - over the monthly cap: no call, and a log note;
  - bad JSON or a client error: the "lost the page" post, a pending record, a retry on the next tick, and after 3 failures a skip note;
  - the call is priced at the helper model's rates and recorded once.
- [ ] **Steps 2–5.** Commit — `feat: sessions end with a summary, journals and world facts`

### Task 6: "Previously on…"

**Files:** `bot/dm.py`, `ai/prompt.py`; `tests/test_bot_dm.py`, `tests/test_ai_prompt.py`.

- [ ] **Step 1: Write failing tests:**
  - an opening after a summarized session posts "📜 Previously on… <summary>" first, then the DM's scene;
  - the opening prompt carries the last two summaries, with the log lines before them left out;
  - a first session has no recap;
  - a later turn in the same session still reads the summaries plus the session's own log.
- [ ] **Steps 2–5.** Commit — `feat: previously on`

### Task 7: `/journal` and `/admin lore`

**Files:** `bot/core.py`, `bot/discord_app.py`; `tests/test_bot_core.py`, `tests/test_bot_discord.py`.

- [ ] **Step 1: Write failing tests:**
  - `/journal` for your own character and for another by name; the "hasn't been written yet" copy; an unknown name;
  - `/admin lore add|edit|remove|list|show` with their copy, admin-only, private, and saved before the reply;
  - a long `list` splits under 2,000 characters;
  - the adapter's command tree gains `journal` and the `admin lore` subgroup, with `kind` as a choice list.
- [ ] **Steps 2–5.** Commit — `feat: journals and admin lore commands`

### Task 8: Story dry run, live check, README and wrap-up

**Files:** `cli_bot.py`, `cli.py`, `README.md`; `tests/test_cli.py`.

- [ ] **Step 1: Write failing test:** `test_story_dry_run_is_reproducible` (contains "📖 Session summary", "📜 Previously on…", "STORY ─ Kaito" for the journal, "/admin lore list", "Another party's account", "✏️").
- [ ] **Step 2: Implement:**
  - the scripted story evening: two sessions for Lanterns, a second party (Embers) whose clashing fact is kept out, and an admin editing an entry;
  - `--live-check` gains one real wrap-up of its own short scene, printing the JSON and the cents.
- [ ] **Step 3: README:** story memory, `/journal`, `/admin lore`, and the primer-versus-bible split.
- [ ] **Step 4:** Run `isekai-dm bot --dry-run story > story.txt` in PowerShell (the pipe check).
- [ ] **Step 5: Commit** — `feat: story dry run`

## Review Focus

1. **Nothing the model returns is trusted unchecked:** the wrap-up JSON is validated, trimmed and filtered before anything is saved.
2. **The first to finish sets the record:** no wrap-up overwrites an existing bible entry; only admins can.
3. **Wrap-ups never block Discord:** they run in the worker thread, and a failure retries without blocking a new session.
4. **The cache stays warm:** the bible block only changes when the bible does, and the primer block is unchanged from 6a.
5. **Per-server isolation** for the bible and journals, and **admin checks in the core** for every `/admin lore` command.
6. **Every helper call is priced once**, at the helper model's rates, and respects the monthly cap.

## Not in this plan (ledger if touched)

- Teaching tips, the lesson tracker, spotlight rotation and character threads on the sheet (Plan 6c).
- Story beats on level-ups (with leveling in Discord).
- The Hall of Champions (Plan 8, the tournament).
- Item illustrations stored in the bible (Phase 2).
- Searching the bible by relevance when it outgrows `BIBLE_MAX_CHARS`: 6b keeps the newest entries; retrieval can come when a server's bible gets that big.
