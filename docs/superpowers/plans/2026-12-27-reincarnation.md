# Reincarnation: the White Void and Guided Character Creation (Phase 1, Plan 7) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task, inline (Native). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A new player is reborn into Aetheris instead of picking a ready-made character:
- **`/reincarnate`** opens a private thread, "✨ The White Void", where the goddess guides the player through creation in the 2024 rules' order: class, background, species, ability scores, skills, then the class's starting kit;
- **every choice is explained** in plain words, with where it lands on the Status screen, and picked with buttons. The player can type a question in the thread at any step, and the goddess answers before they commit;
- **the Gift:** the goddess offers three Gifts, each rank rolled separately, and the player picks one;
- **name, appearance and backstory:** the player names the character, describes how they look, and answers three questions (Who were you in your old life? How did you die? What do you miss, or still want?). The bot drafts the backstory, personal goal and unfinished thing from the answers. The player keeps the draft, asks for one redraft, or writes their own;
- **a first look at the Status screen,** with a guided tour of what each number means and the saving throws marked;
- **`/character retire`:** a player may retire a living character and reincarnate as someone new.

As before, everything is built and tested against the scripted fake client; real calls wait for the API key on January 23.

**Decisions to note:**
- **The portrait waits.** The design has the image model draw a portrait from the appearance description. The bot has no image model yet, so this plan stores the description on the profile, where the portrait plan will read it. Every later image is built from it, as the design says.
- **Kits, not free picks, for class options and spells.** Each class gets one suggested starting kit: armor, weapons, level-1 class options (Fighting Style, Expertise, Divine Order and so on) and spells for casters. The goddess explains each item. Free picks for options and spells come later. Skills and ability scores are the player's own choice now.
- **Ready-made characters stay.** `/character pregen` remains the quick start, and the void's first message mentions it.
- **Sibling claims stay where they are.** A player who wants to be someone's sibling still uses `/character sibling` with a ready-made character. Claims from inside the void are in the ledger.

**Architecture:**
- `bot/kits.py` (new): the suggested ability arrangement and starting kit for each of the 12 classes. Pure data plus `build_from_choices`.
- `bot/void.py` (new): the creation state machine: the steps, the choices each step accepts, validation, and finishing (it builds the `Character`, takes the Gift and saves everything). Pure, over the store.
- `bot/void_text.py` (new): the goddess's words for each step. Class pitches are written out; species and background summaries are built from the SRD records; then the Status tour. Pure.
- `ai/void_ai.py` (new): two Haiku helper calls. One answers a question at the current step. The other drafts the backstory as strict JSON.
- `bot/store.py`: table `creations` (one in-progress creation per player per server).
- `bot/core.py`: `/reincarnate`, `/character retire`, void buttons, messages in a void thread, and void AI turns run on the worker like DM turns.
- `bot/discord_app.py`: private threads, and a generic button handler for `isekai:void:…` and `isekai:retire:…`.
- `bot/profiles.py`: `appearance` joins the profile.
- `cli_bot.py`: `isekai-dm bot --dry-run void`.

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies.

**Spec:** Design doc "Discord D&D Isekai Bot — Design": Reincarnation: character creation (the white void, the goddess-like guide, the 2024 rules' order, "Each choice is explained in plain words and points to where it lands on the Status screen. The player can ask questions before committing"; Backstory's three questions, the bot's draft, which the player edits "until it fits", leaving with "one personal goal and one unfinished thing"; class pitches; origin "with what each one grants"; the standard array "with a suggested arrangement for the chosen class. No rolled stats"; "Then the goddess offers three Gifts and the player picks one"; name and appearance; "First look at the Status screen: a guided tour of what each number means, with saving throws marked"); "One character per player per server. After a death, the player reincarnates as a new level-1 character through the full creation scene"; "A player may also retire a living character and reincarnate as a new one"; Models ("Haiku 5.5 writes …").

**Next plans:** 8 Tournament (fights in Discord, the level-3 tournament that ends the tutorial, and the combat lessons) · 9 AWS. A portrait-and-art plan comes when the image model is chosen.

## Portfolio screenshot checklist (capture during the build)

- [ ] `isekai-dm bot --dry-run void`: `/reincarnate` opens the White Void, and the goddess pitches all 12 classes with buttons (Task 8)
- [ ] `isekai-dm bot --dry-run void`: background and species, each with what it grants, built from the SRD (Task 8)
- [ ] `isekai-dm bot --dry-run void`: the standard array with the suggested arrangement for the class, and a question the goddess answers before the player commits (Task 8)
- [ ] `isekai-dm bot --dry-run void`: three Gift offers with ranks and drawbacks, and the pick (Task 8)
- [ ] `isekai-dm bot --dry-run void`: the three backstory answers, the drafted backstory, goal and unfinished thing, and the Keep and Redraft buttons (Task 8)
- [ ] `isekai-dm bot --dry-run void`: the Status screen tour with saving throws marked, and the character arriving in the world (Task 8)
- [ ] After January 23, with a key: `isekai-dm bot --live-check` also drafts one real backstory and answers one real question (Task 8, needs the API key)
- [ ] `pytest -q` all green and `ruff check .` clean (end of Task 8)

## Global Constraints

- **One creation at a time.** A player can open the void only when they have no living character and no open sibling claim. The refusals:
  - "You already play Kaito. One character per player per server. To start over, use /character retire."
  - "Your sibling claim is still with the admins. Withdraw it with /character withdraw first."
  - A second `/reincarnate` while a creation is open replies "Your White Void is still open: <#thread>." and opens nothing new.
- **The creation document:**
  `{"player", "thread", "step", "class", "background", "species", "scores": {ability: score}, "increase": {ability: n}, "skills": [], "offers": [gift ids], "gift", "name", "appearance", "answers": [], "draft": {backstory, goal, unfinished} | None, "redrafted": bool, "started": float}`.
  - It is stored in `creations` until it finishes or is abandoned.
  - `/reincarnate cancel` abandons it: the offered Gifts go back to the pool, and the thread is archived.
- **Steps, in order:** `class` → `background` → `species` → `scores` → `skills` → `kit` → `gift` → `name` → `appearance` → `old_life` → `death` → `longing` → `draft` → `status`.
  - Button steps take a button press. `name`, `appearance` and the three questions take the player's next message in the thread.
  - Every step's message ends with "Ask me anything about this before you choose." Exception: the questions and `draft`, which end with their own prompts.
- **What a message in the void means:** at a button step, a message is a question for the goddess. At a typed step, it is the answer. Only the creating player's messages count; others' are ignored.
- **Button ids:** `isekai:void:<server>:<step>:<value>`. A press is checked against the creation's current step and player: "That choice has passed." for a stale step, and "This isn't your White Void." for someone else.
- **Class step:** 12 buttons in SRD class order, each with a one-line pitch (exact copy):
  - Barbarian "Rage, shrug off blows, and hit hardest up close."
  - Bard "Magic through music and words; help your friends shine."
  - Cleric "A god's power to heal, protect and smite."
  - Druid "Nature's magic; heal, entangle, and later take beast shapes."
  - Fighter "The best with weapons and armor; steady in any fight."
  - Monk "Fast, unarmored, with martial arts and focus."
  - Paladin "A holy knight: heavy armor, healing touch, smiting strikes."
  - Ranger "A hunter and tracker with bow, blade and nature magic."
  - Rogue "Sneaky, precise, hits hard when the enemy is not looking."
  - Sorcerer "Born with magic; bends spells to your will."
  - Warlock "Magic from a pact with a mysterious patron."
  - Wizard "Learned magic from a spellbook; the widest choice of spells."
  - After the press: "<Class> it is. Your class sets your hit points, your saving throws and what you're trained in. On your Status screen: the top line, HP, and the ★ beside the two saving throws your class is trained in."
- **Background and species steps:** one button each for the SRD's backgrounds and species. The text for each is built from its SRD record, not written by hand:
  - backgrounds: the three abilities it can raise, its two skills, its tool and its Origin feat;
  - species: size, speed and its trait names.
  - Then: "<Background> it is. Your background raises your ability scores and gives you two skills and a feat." / "<Species> it is. Your species sets your size and speed and gives you its traits."
- **Scores step:**
  - The standard array, 15, 14, 13, 12, 10 and 8, is shown in the class's suggested arrangement (below), with the background increase suggested as +2 to the highest of the background's three abilities and +1 to the next.
  - Buttons: "Use this" and "Swap two". "Swap two" shows six ability buttons; pressing two swaps their scores and shows the result again.
  - The increase can be changed with "Spread it +1/+1/+1".
  - The explanation: "Each score gives a modifier: (score − 10) ÷ 2, rounded down. That modifier is added to every d20 roll that uses the ability. On your Status screen: the six scores at the top."
- **Suggested arrangements (STR, DEX, CON, INT, WIS, CHA):**
  - Barbarian 15,13,14,8,12,10
  - Bard 8,14,13,10,12,15
  - Cleric 13,10,14,8,15,12
  - Druid 8,13,14,12,15,10
  - Fighter 15,13,14,8,12,10
  - Monk 12,15,13,10,14,8
  - Paladin 15,10,13,8,12,14
  - Ranger 12,15,13,10,14,8
  - Rogue 10,15,14,12,13,8
  - Sorcerer 8,13,14,10,12,15
  - Warlock 8,13,14,10,12,15
  - Wizard 8,14,13,15,12,10
- **Skills step:** a toggle button for each of the class's skill options. The background's two skills are shown as already known and are not offered.
  - Each press edits the message to show what is picked. "Done" is enabled only when exactly the class's number is picked.
  - "Skills you're trained in add your proficiency bonus (+2 at level 1) whenever the DM asks for that check. /lessons shows what you've tried so far." (The Status screen marks saves with ★ and has no skill list yet.)
- **Kit step:** the class's suggested kit, explained line by line, with one button, "Take it". Kits live in `bot/kits.py`:
  - the six classes with ready-made characters use those characters' armor, weapons, options and spells;
  - the other six (Druid, Monk, Paladin, Ranger, Sorcerer, Warlock) are written in Task 1.
  - Every kit must build at level 1 with every SRD species and background (the Task 1 test).
- **Gift step:**
  - `GiftPool.roll_offers` gives three offers. Each shows its name, rank, power and drawback, labeled "🌀 A Gift is this world's house rule, not standard D&D."
  - One button per offer. The two not picked go back to the pool when the pick is made.
- **Name step:** 2 to 24 characters: letters, spaces, apostrophes and hyphens. It must not be the name of a living character on the server. The refusals:
  - "Names are 2 to 24 letters (spaces, ' and - are fine)."
  - "Someone on this server already plays <Name>."
- **Appearance step:** at most 80 words, stored on the profile as `appearance`. The reply: "Kept. When portraits arrive, the artist will draw from this."
- **The three questions (exact):**
  - "Who were you in your old life?"
  - "How did you die?"
  - "What do you miss, or still want?"
  - Each answer is at most 120 words; longer gets "Keep it under 120 words; the goddess has a long day."
- **The backstory draft:**
  - A Haiku call (`HELPER_MODEL`, effort low, max_tokens 1000) with strict JSON `{"backstory", "goal", "unfinished"}`, within the thread limits from Plan 6c (80, 25 and 25 words; trimmed to the last full sentence if over).
  - The prompt carries the three answers, the class, background and species, and the content rules: original names, "Romance can be implied, never explicit.", no real people.
  - It runs on the worker thread as a void turn, is priced as a helper call, and respects the monthly cap.
  - Buttons: "Keep it", "Redraft (once)" and "I'll write my own". "I'll write my own" keeps the draft and points to `/character story`.
  - Offline, or over the cap: "The goddess can't put pen to paper right now. I kept your answers as your backstory; rewrite it any time with /character story." The backstory is then the three answers joined, trimmed to 80 words, and the goal and unfinished thing are empty.
  - On failure: one retry on the next tick, then the offline copy.
- **Questions to the goddess:**
  - A Haiku call (effort low, max_tokens 400) with the current step's text as context, the goddess's voice, and the rule "Explain the 2024 rules only as the step text and the SRD say; if you are unsure, say so." The answer is posted in the thread.
  - At most 10 questions per creation; the 11th gets "The goddess smiles. 'You know enough to choose. Trust yourself.'"
  - Offline or over the cap: "The goddess smiles but says nothing. (The DM is not connected yet.)"
- **Finishing (`status` step):**
  - The character is built with `build_character`, `choose_class_options` and `choose_spells` (from the kit), with `gift_id` set, then saved.
  - The pool records the pick; the profile gets the threads and appearance.
  - The thread then gets the Status screen (`render_status`), then the tour (exact copy, filled from the character): "The top line is your name, level and class. STR to CHA: your six scores, each with its modifier. HP: how much harm you can take. AC: what an attack must reach to hit you. Prof: your proficiency bonus, added to what you're trained in. Saves: the ★ marks the two you're trained in, <Ability> and <Ability>; when the DM asks for a save, that's the line you roll. 🌀 marks your Gift, this world's house rule."
  - Then: "<Name> opens their eyes in Aetheris. Find a party with /party create, or ask a leader for an invite." The thread is archived.
- **Retire:** `/character retire` replies privately with a warning and two buttons, "Retire <Name>" (danger) and "Keep playing".
  - The warning: "Retiring is permanent: <Name> leaves the story, and you start over in the White Void. <Name>'s Gift returns to the world."
  - Confirming marks the character dead with `retired: true` in its profile, calls `GiftPool.died`, and removes it from its party (the 5a leave rules). It logs "🕯️ <Name> retired from adventuring." in the party log, if there is one.
  - The reply: "🕯️ <Name> has retired. Use /reincarnate when you're ready."
- **Privacy and permissions:** the void is a private thread in the adventures channel, invitable off, with the player added. The bot needs the Create Private Threads permission; the README says so.

## File Map

- Create: `src/isekai_dm/bot/kits.py`, `src/isekai_dm/bot/void.py`, `src/isekai_dm/bot/void_text.py`, `src/isekai_dm/ai/void_ai.py`, `src/isekai_dm/ai/prompts/goddess_rules.md`, `tests/test_bot_kits.py`, `tests/test_bot_void.py`, `tests/test_bot_void_text.py`, `tests/test_ai_void.py`.
- Modify: `bot/store.py`, `bot/profiles.py`, `bot/core.py`, `bot/discord_app.py`, `cli.py`, `cli_bot.py`, `README.md`, `pyproject.toml` (if the new prompt file needs packaging; `ai/prompts` is already included).
- Tests touched: `test_bot_store.py`, `test_bot_core.py`, `test_bot_discord.py`, `test_cli.py`.

### Task 1: Kits and arrangements for all 12 classes

**Files:** create `bot/kits.py`, `tests/test_bot_kits.py`.

- [ ] **Step 1: Write failing tests.**
  - `ARRANGEMENTS` matches the table and every row is the standard array.
  - `suggested_increase(background, scores)` gives +2 to the highest of the background's abilities and +1 to the next, with ties going to SRD ability order.
  - For every class × SRD species × SRD background, `build_from_choices` with the suggested scores, the suggested increase, the first N class skills not given by the background, and the kit builds a level-1 character without error. That is 12 × 9 × 4 builds, a parametrized test.
  - The six pregen classes' kits match the pregens' gear, options and spells.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement** `ARRANGEMENTS`, `KITS`, `suggested_increase` and `build_from_choices(srd, name, choices) -> Character`. Write the six new kits from the SRD lists; a failing build means the kit is wrong, not the test.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: starting kits and suggested scores for every class`.

### Task 2: The creation state machine

**Files:** `bot/store.py` (table `creations`), create `bot/void.py`, `tests/test_bot_store.py`, `tests/test_bot_void.py`.

- [ ] **Step 1: Write failing tests.**
  - A creation walked from `class` to `status` with valid choices builds and saves the character, with its Gift picked and the other offers returned.
  - Each step rejects input meant for another step.
  - "Swap two" works.
  - The skills toggle enforces the count and skips the background's skills.
  - Name validation gives its two errors.
  - The answer limit holds.
  - The refusals for an existing character, an open claim and an already open void.
  - `cancel` returns the offers.
  - The store keeps creations per server and player.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement** `open_void`, `press(step, value)`, `answer(text)`, `set_draft`, `finish` and `cancel`. Each returns the new state and what to show; the text comes from Task 3.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the white void's creation steps`.

### Task 3: The goddess's words

**Files:** create `bot/void_text.py`, `tests/test_bot_void_text.py`.

- [ ] **Step 1: Write failing tests.**
  - The 12 class pitches, exact.
  - The Soldier background's text names its three abilities, its two skills, its tool and its feat, read from the SRD.
  - The Dwarf's text names its size, speed and traits.
  - The scores text shows the arrangement and the increase.
  - The kit text lists every item.
  - The Gift text carries the 🌀 house-rule label.
  - The Status tour for Kaito names Dexterity and Intelligence as his trained saves.
  - Every button step ends with "Ask me anything about this before you choose."
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement**, with every summary built from SRD data.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the goddess explains every choice`.

### Task 4: `/reincarnate`, private threads and void buttons

**Files:** `bot/core.py` (the `reincarnate` and `reincarnate_cancel` commands; `button` routes `isekai:void:` ids; `Reply` gains `private_thread: str | None`, the thread name, plus `for_player`), `bot/discord_app.py` (create a private thread, add the player, and post the first step there; a generic `DynamicItem` for void and retire buttons; edit in place on toggles), `tests/test_bot_core.py`, `tests/test_bot_discord.py`.

- [ ] **Step 1: Write failing tests.**
  - `/reincarnate` replies privately with "✨ The White Void opens for you." and asks for a private thread named "✨ The White Void · <display name>". After `thread_created`, the first step posts there with 12 buttons.
  - Presses advance the steps; skill toggles edit in place.
  - A stale or foreign press gets its copy.
  - A pregen player gets the refusal.
  - The adapter creates a private thread and adds the user (tested against fakes as in 5a).
  - The tree gains `reincarnate`.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: reincarnate opens the white void`.

### Task 5: Typed answers and questions to the goddess

**Files:** create `ai/void_ai.py`, `ai/prompts/goddess_rules.md`, `bot/core.py` (`message` routes void threads; `due` queues void turns; `run` runs them), `tests/test_ai_void.py`, `tests/test_bot_core.py`.

- [ ] **Step 1: Write failing tests.**
  - A message at the `name` step is the answer; the same message at `class` is a question that queues a void turn.
  - The turn calls Haiku with the step text in the prompt, posts the answer in the thread, and records the spend.
  - The 11th question gets the fixed copy without a call.
  - Offline and over-cap copy.
  - Other players' messages in the thread are ignored.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement** `question_request(step_text, question)` and the turn wiring.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the goddess answers questions`.

### Task 6: The backstory draft

**Files:** `ai/void_ai.py` (`DRAFT_SCHEMA`, `draft_request` and `validate_draft`), `bot/void.py`, `bot/core.py`, `bot/profiles.py` (`appearance`), `tests/test_ai_void.py`, `tests/test_bot_core.py`.

- [ ] **Step 1: Write failing tests.**
  - The schema is strict.
  - The request carries the three answers, the class and origin, and the content line.
  - `validate_draft` trims to the limits.
  - After the third answer, a void turn drafts and posts the three threads with Keep, Redraft and Write-my-own.
  - Redraft works once, then its button is gone.
  - Bad JSON retries once, then falls back to the offline copy.
  - Offline gives the offline copy, with the answers kept as the backstory.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the goddess drafts the backstory`.

### Task 7: Arrival and retirement

**Files:** `bot/void.py` (`finish`), `bot/core.py` (`/character retire` and its buttons), `bot/discord_app.py`, `tests/test_bot_void.py`, `tests/test_bot_core.py`, `tests/test_bot_discord.py`.

- [ ] **Step 1: Write failing tests.**
  - Keep finishes the creation: the character is saved and the profile has the threads and appearance.
  - The thread gets the Status screen, the tour and the arrival line, then is archived (a `Reply` flag).
  - `/reincarnate` now refuses.
  - `/character retire` shows the warning and buttons.
  - Confirming retires the character: dead, profile `retired`, the Gift released through `died`, removed from the party, logged.
  - After that, `/reincarnate` opens again.
  - "Keep playing" changes nothing.
  - The tree gains `character retire`.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: arrival in aetheris and retiring a character`.

### Task 8: Void dry run, live check, README and wrap-up

**Files:** `cli.py` (scene `void`), `cli_bot.py` (`void_dry_run`; `live_check` gains one real question and one real draft), `README.md` (a "### Reincarnation" section, with the Create Private Threads permission), `tests/test_cli.py`.

- [ ] **Step 1: Write a failing test.** The `void` dry run is reproducible and shows, in order:
  - `/reincarnate`;
  - the 12 pitches;
  - Rogue picked;
  - Criminal and Human with what they grant;
  - the scores with a swap;
  - a question and the goddess's scripted answer;
  - skills toggled to Done;
  - the kit;
  - three Gift offers and the pick;
  - the name and appearance;
  - the three answers;
  - the draft, then a redraft, then Keep;
  - the Status screen and tour;
  - the arrival line.
- [ ] **Step 2: Implement** the dry run (scripted client) and the README section.
- [ ] **Step 3: Run pytest and ruff.** Run `isekai-dm bot --dry-run void` from PowerShell and save the output to a file. Commit: `feat: void dry run and readme`.
- [ ] **Step 4: Push, and open one PR, ready for review, with the screenshot checklist at the top.**

## Review Focus

1. **Every character the void builds is legal:** it goes through `build_character`, `choose_class_options` and `choose_spells`, and the 432-build kit test covers every class, species and background.
2. **No AI number on the sheet:** Haiku writes only the backstory, goal, unfinished thing and answers to questions. Scores, skills, kit and Gift come from buttons and the engine.
3. **Gifts are never lost or doubled:** offers return to the pool on a pick, on cancel and on retire.
4. **One player, one void, one character:** every press and message is checked against the creation's player and step.
5. **Helper calls are priced and capped** like the wrap-up, and run on the worker thread.
6. **Privacy:** the void is a private thread, its buttons answer only its player, and the retire prompt is private.

## Not in this plan (ledger if touched)

- Portraits from the appearance description (the art plan, once an image model is chosen).
- Free picks for class options and spells (kits only for now).
- Sibling claims from inside the void (still `/character sibling` with a ready-made character).
- Death in a fight leading to reincarnation (fights in Discord arrive in Plan 8; retire covers starting over for now).
- Graduates' tips defaulting to off for a player's next character (Plan 8, with graduation).
