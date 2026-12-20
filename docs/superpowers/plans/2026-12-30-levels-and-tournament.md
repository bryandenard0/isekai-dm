# Levels 2–3 and the Tournament (Phase 1, Plan 8c) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task, inline (Native). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the tutorial arc gets its ending:
- **milestone level-ups:** the DM marks a story milestone and the whole party goes up a level, to 2 and then 3. Absent members level up too;
- **a Status Update for each level-up:** sent privately to each player. It explains every new feature, every pick made for them and where it shows on the sheet. At level 3 it introduces the class's subclass;
- **the tournament:** entered at level 3. It is a bracket of NPC challengers, each chosen to teach something. A party votes on the format: as a team, or each member alone. Losing knocks a character out of the bracket, never kills them, and the DM gives them a story consequence. Winners go into the Hall of Champions in the world bible. Finishing the tournament graduates the character;
- **monsters die again:** tutorial fights protect the characters (they fall and wake after the fight) but kill monsters. This fixes Plan 8a's known issue. Only tournament matches knock everyone out.

Nothing here calls the API during the build: the DM's new tools are tested with the scripted client.

**Decisions to note:**
- **The level-up picks are suggested and applied, then explained.** Levels 2 and 3 bring choices: expertise, metamagic, invocations, Wild Shape forms, new prepared spells, a Wizard's spellbook, Hunter's Prey, a Circle of the Land's land, Lore skills and Evoker's Savant. Like the White Void's starting kits, each class gets a suggested pick for each choice, based on the character's own sheet. The bot applies it and the Status Update explains why. Swapping a pick by command is in the ledger. The subclass is not a real choice: the SRD has one subclass per class, so the Status Update introduces it rather than asking.
- **The DM decides when a milestone happens; the code decides what it does.** A new `milestone` tool levels everyone in the party. The code allows at most one level per session, caps the tutorial at level 3, and refuses a milestone during a fight.
- **Tournament challengers are SRD stat blocks with original names.** The design's armored fighter is a Guard (AC 16); the archer who shoots from range is a Scout; the one who hides is a Spy. A spellcaster who forces saving throws needs the enemy AI to cast spells, so it's in the ledger. Every challenger on the roster is checked by a test: the engine's enemy AI must be able to play it.
- **No player-vs-player yet.** The design lets party members fight each other in the tournament. PvP needs fights with more than two sides, so this plan offers two formats: **as a team** (the party against NPC teams) and **each alone** (each member duels their own challengers, one match after another). PvP is in the ledger.
- **The bracket is 8 entrants, 3 rounds.** Matches that don't involve the party are settled by a seeded roll and posted as results, so the bracket feels full.
- **Graduation is a flag for now.** Finishing the tournament marks the character as graduated and the DM celebrates it. What graduation changes (death saves and permanent death, levels 4–5) is Phase 2.

**Architecture:**
- `bot/fights.py`: `Fight.kind` ("tutorial" or "tournament"). Tutorial fights: characters protected, monsters lethal. Tournament fights: everyone nonlethal.
- `bot/levelups.py` (new): `suggested_choices(srd, ch) -> Picks` (the `level_up` keyword arguments, plus a reason for each pick); `milestone(srd, store, server, party, now) -> list[LevelUp]`.
- `present/status_update.py` (new): `status_update(srd, before, after, picks) -> str`.
- `bot/tournament.py` (new): the roster, the arena layout, `Tournament` (format, bracket, round, standings) with `to_doc`/`from_doc`, `open_tournament`, `vote_format`, `next_match -> spec`, `match_over`, `bracket_text`.
- `ai/fight_ai.py` or `ai/dm_tools.py`: the `milestone` and `start_tournament` tools.
- `bot/dm.py`, `bot/core.py`: the tools, the format vote buttons, matches started by code after each other, and the aftermath turns (a loser's consequence, the Hall of Champions, graduation).
- `bot/store.py`: a `tournaments` table.
- `bot/discord_app.py`: `/bracket`; the tournament buttons.
- `cli_bot.py`: `isekai-dm bot --dry-run tournament`.

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies.

**Spec:** Design doc "Discord D&D Isekai Bot — Design":
- Progression: "Characters level up by story milestones, not XP… Each level-up opens a Status Update that walks through what changed and why, together with a story beat". The table rows for level 2 ("New class features and more hit points") and level 3 ("Choosing a subclass, right before the tournament"). "Absent characters… still level up with the party."
- Tournament arc: "Every tutorial ends with a tournament, entered at level 3 right after the characters pick their subclass"; "Solo: a bracket of NPC challengers. Each opponent is chosen to test something new"; "The party decides the format when the arc begins"; "Losing is safe…a story consequence (a nickname, a rival, a debt)"; "Hall of Champions".
- "Tutorial and graduation… levels 1 to 3 ending in the tournament, is the tutorial. Finishing it graduates the character."
- "During the tutorial there are no death saving throws: a character at 0 HP is knocked out and wakes after the fight with a story cost."

**Next plans:** 9 AWS. Then Phase 2: graduation's effects, death saves, levels 4–5, loot.

## Portfolio screenshot checklist (capture during the build)

- [ ] A milestone in the dry run: the DM's story beat, "⬆️ Kaito reaches level 2", and Kaito's private Status Update (Task 3)
- [ ] The level-3 Status Update introducing the subclass (Task 3)
- [ ] The format vote buttons and the bracket reveal (Task 5)
- [ ] A tournament match's board, the result, and a loser's story consequence (Task 6)
- [ ] The Hall of Champions entry in `/admin lore list` and the graduation line (Task 6)
- [ ] `pytest -q` all green and `ruff check .` clean (end of Task 8)

## Global Constraints

- **Security:** API keys live in AWS, never in the code or the repo; `.env` is git-ignored and `.env.example` stays blank. Stage with `git add -A src tests docs` plus named files; `spells.txt` and `screenshots/` are never committed. No real API calls before Jan 23.
- **Names:** challengers get original names from a fixed list in the code. No real anime IP, and nothing from D&D outside the SRD.
- **Fights:**
  - **Tutorial fights:** characters are `protected` (at 0 HP they fall, stable, with no death saves), monsters die at 0 HP, and `nonlethal` is off. `end_fight` wakes fallen characters at 1 HP, as now.
  - **Tournament matches:** `nonlethal` for everyone. A knocked-out challenger is beaten, not killed.
  - A fight saved before this plan (no `kind`) loads as a tutorial fight.
- **Milestones:**
  - The DM's `milestone` tool takes a one-sentence `reason`. It is offered only during a session, with no fight on, when the party's lowest level is below 3 and no milestone has happened this session.
  - Every party member goes up one level, present or not, to at most 3. A member already at 3 is skipped.
  - Each level-up is `level_up` with the suggested picks. If the engine refuses (it shouldn't), that member is skipped, the error is logged, and the others still level up.
  - **Posts:**
    - In the party thread: "⬆️ Kaito reaches level 2." for each member.
    - To each player, privately: the Status Update. An absent player gets it by direct message.
    - The tool's result tells the DM who levelled, so the narration can carry the story beat.
- **Suggested picks** (per class, from the character's own sheet):
  - **Expertise:** the kit's preference order, among the character's proficient skills.
  - **Metamagic:** Quickened Spell and Careful Spell. **Invocations:** a fixed preference list per level, filtered by what the engine allows.
  - **Wild Shape forms:** the first four the engine allows, in a fixed order.
  - **Prepared spells:** keep the current ones and add the next from a per-class preference list, up to the new count. **Cantrips:** the same.
  - **Wizard:** the spellbook gets the first two allowed spells from a preference list; Evoker's Savant takes two more.
  - **Hunter's Prey:** Colossus Slayer. **Circle of the Land:** Temperate. **Primal Knowledge:** the first class skill not yet proficient. **College of Lore:** three skills, by preference.
  - **The subclass:** the class's one SRD subclass.
  - **Each pick has a reason line,** for example: "Expertise in Stealth: you already use it to hide, and Expertise doubles your proficiency bonus."
- **The Status Update** (private), in this order:
  - the heading "⬆️ Level 2 Rogue";
  - the hit points gained and why ("hit die 8 ÷ 2 + 1 + Con +2");
  - each new class feature, with one line from its SRD description;
  - each pick and its reason;
  - at level 3, "Your subclass: Thief", with its features at level 3;
  - the proficiency bonus, if it changed (not before level 5);
  - "See it on your sheet: /status".
  - It stays under Discord's 2,000-character limit (split with the existing `split_message` if not).
- **The tournament:**
  - **Opening it:** the DM's `start_tournament` tool (name of the tournament and where it is held, a sentence each) is offered only when every party member is level 3, no tournament has run for this party, and no fight is on.
  - **The format:** a party of one gets the solo format at once. A larger party gets a vote in the thread: buttons **As a team** and **Each of us alone**. Each present member's vote counts; the first format to reach a majority of the present members wins, and a tie after everyone has voted goes to **As a team**. A member can change their vote until it's decided.
  - **The bracket** has 8 entrants: the party's entry (or each member, in the solo format) and NPC challengers. Each NPC has an original name, a stat block and a teaching line. The bracket reveal posts the pairings as text.
  - **The roster (round 1, 2, final):**
    1. A **Guard** (AC 16, spear): "Armor Class: the number an attack must reach to hit."
    2. A **Scout** (multiattack, longbow): "Range and cover: fighting someone who shoots from far away."
    3. A **Spy** (hides and strikes): "Finding a hidden foe: the Search action and passive Perception."
  - **The team format** scales each round's challengers to the party's size, within the fight XP budget.
  - **A match** is a fight started by code (not the DM): an arena (10×8, two pillars and some rubble), the entrants at opposite ends, bright light, no surprise, and the reason "Round 1 of the <tournament>: Kaito against Brannoc the Gate-Warden." It uses the normal rounds, plans, board images and narration.
  - **After a match:**
    - A win moves the entrant on, and the next match is posted after the aftermath.
    - A loss knocks the entrant out of the bracket. The DM's aftermath gives each loser one consequence (a nickname, a rival, or a debt), recorded as a lore fact about the character.
    - The other bracket matches of that round are settled by a seeded roll and posted ("Ysolde beat Tamsin.").
    - In the solo format, the members' matches go one after another in the thread, and those who lost watch.
  - **The end:**
    - Each member who reaches the end of the bracket, winning it or not, is marked graduated, with the line "🎓 Kaito has finished the tutorial."
    - The winner, if any, gets a Hall of Champions entry in the world bible: an `event` named "Hall of Champions: <tournament>" with the champion and the date in the world.
    - The tournament is stored and shown by `/bracket` (public), at any point.
  - A tournament survives a bot restart; an interrupted match resumes like any fight.
- **Custom ids:** `isekai:tourney:<server>:<party>:<team|alone>`.

## File Map

- Create: `src/isekai_dm/bot/levelups.py`, `src/isekai_dm/present/status_update.py`, `src/isekai_dm/bot/tournament.py`, `tests/test_bot_levelups.py`, `tests/test_status_update.py`, `tests/test_bot_tournament.py`.
- Modify: `bot/fights.py`, `bot/dm.py`, `bot/core.py`, `bot/store.py`, `bot/discord_app.py`, `ai/fight_ai.py` (the tool schemas), `ai/prompts/dm_rules.md`, `cli.py`, `cli_bot.py`, `README.md`.
- Tests touched: `test_bot_fights.py`, `test_bot_core.py`, `test_bot_dm.py`, `test_bot_store.py`, `test_bot_discord.py`, `test_cli.py`.

### Task 1: Monsters die, characters fall

**Files:** `bot/fights.py` (`Fight.kind`; tutorial fights protected and lethal to monsters; tournament fights nonlethal; old saves load as tutorial), `tests/test_bot_fights.py`, `tests/test_bot_core.py`, `tests/test_cli.py`.

- [ ] **Step 1: Write failing tests.**
  - In a tutorial fight, a goblin at 0 HP is dead ("✝" on the text board, "x" on the image), and a character at 0 HP is down and stable with no death saves. The character wakes at 1 HP after the fight.
  - In a tournament fight, both sides are knocked out.
  - A saved fight without `kind` loads as a tutorial fight.
  - The fight dry run's ending now has the goblin killed.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `fix: monsters die in tutorial fights`.

### Task 2: Suggested level-up picks

**Files:** create `bot/levelups.py` (`Picks(kwargs, reasons)`, `suggested_choices`), `tests/test_bot_levelups.py`.

- [ ] **Step 1: Write failing tests.**
  - Every class, built from its White Void kit and from each pregen, levels 1 → 2 → 3 with the suggested picks without an error.
  - The subclass is the class's SRD subclass.
  - Rogue expertise follows the preference order; a Bard's Lore skills are ones it isn't proficient in; a Wizard's spellbook gets two new spells and an Evoker's Savant two more.
  - Prepared spells keep the old ones.
  - Every pick has a reason line.
  - A level-3 character raises "Levels above 3 arrive with a later update."
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: suggested level-up picks for every class`.

### Task 3: The Status Update and the milestone tool

**Files:** create `present/status_update.py`, `bot/levelups.py` (`milestone`), `ai/fight_ai.py` (`MILESTONE_TOOL`), `bot/dm.py` (offer and run it), `bot/core.py` (the thread lines and the private Status Updates), `bot/store.py` (the last milestone's session), `ai/prompts/dm_rules.md` ("## Milestones": level 2 after the party's first real victory and the story moving on; level 3 when the tutorial arc is ready for the tournament; narrate the beat), `tests/test_status_update.py`, `tests/test_bot_levelups.py`, `tests/test_bot_dm.py`, `tests/test_bot_core.py`.

- [ ] **Step 1: Write failing tests.**
  - The Status Update for a Rogue at 2 and 3, and a Wizard at 2 and 3: every section in order, under 2,000 characters.
  - `milestone` levels every member, absent ones included, skips those at 3, and stores the session. A second call in the same session is refused.
  - The tool isn't offered during a fight, at level 3, or after this session's milestone.
  - The core posts "⬆️ … reaches level 2." in the thread and a private Status Update to each player (by direct message for the absent).
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: milestone level-ups with a status update`.

### Task 4: The tournament's bracket and roster

**Files:** create `bot/tournament.py` (the roster with teaching lines and original names, the arena, `Tournament`, `open_tournament`, `bracket_text`, `next_match`, `settle_others`), `bot/store.py` (`tournaments` table), `tests/test_bot_tournament.py`, `tests/test_bot_store.py`.

- [ ] **Step 1: Write failing tests.**
  - The enemy AI can play every challenger on the roster: each one takes a turn in a test fight and attacks or moves.
  - Solo and team brackets have 8 entrants and seeded pairings.
  - A team match's challengers stay within the XP budget for the party's size.
  - `next_match` gives a fight spec the fight checks accept.
  - The other matches of a round are settled the same way for the same seed.
  - `bracket_text` shows each round.
  - A tournament round-trips through both store drivers.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the tournament bracket and its challengers`.

### Task 5: Opening the tournament and the format vote

**Files:** `ai/fight_ai.py` (`TOURNAMENT_TOOL`), `bot/dm.py` (offered only at level 3, once per party), `bot/core.py` (the vote buttons and their presses, the bracket reveal), `bot/tournament.py` (`vote_format`), `ai/prompts/dm_rules.md` ("## The tournament"), `tests/test_bot_tournament.py`, `tests/test_bot_dm.py`, `tests/test_bot_core.py`.

- [ ] **Step 1: Write failing tests.**
  - The tool is offered only when every member is level 3, there's no fight and no earlier tournament.
  - A party of one goes straight to the bracket reveal.
  - Two of three present members voting for **Each of us alone** decides it.
  - A tie after everyone has voted goes to the team format.
  - A vote can change until the format is decided; after that, a press gets "The format is decided."
  - Absent members can't vote.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: opening the tournament and the format vote`.

### Task 6: Matches, results and graduation

**Files:** `bot/core.py` (the first match after the reveal; after each match: results, the other matches settled, the next match or the end), `bot/tournament.py` (`match_over`, `finish`), `bot/lessons.py` or `bot/profiles.py` (the graduated flag), `bot/dm.py` (the aftermath turn: a consequence for each loser, recorded as lore; the champion celebrated), `bot/bible.py` (the Hall of Champions entry), `tests/test_bot_tournament.py`, `tests/test_bot_core.py`.

- [ ] **Step 1: Write failing tests.**
  - A won match posts the result and starts the next one; a lost match knocks the entrant out.
  - In the solo format, members' matches run one after another.
  - The aftermath turn's request asks for one consequence per loser.
  - A champion gets the Hall of Champions entry; everyone who reached the end is graduated with the 🎓 line.
  - A restart in the middle of a match resumes it.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: tournament matches, results and graduation`.

### Task 7: /bracket and the Discord wiring

**Files:** `bot/core.py` (`_cmd_bracket`), `bot/discord_app.py` (`/bracket`; `isekai:tourney:` in the button template), `tests/test_bot_core.py`, `tests/test_bot_discord.py`.

- [ ] **Step 1: Write failing tests.**
  - `/bracket` shows the bracket in a tournament and "There's no tournament on." otherwise.
  - The command tree has `bracket`.
  - The template matches the format vote ids.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: /bracket in discord`.

### Task 8: The dry run, README and PR

**Files:** `cli.py`, `cli_bot.py` (`tournament_dry_run`: two pregens; a milestone to 2 with its Status Update; a second session's milestone to 3 introducing the subclasses; the tournament opens; the vote; three matches with boards (`--boards DIR` as in the fight dry run), one member knocked out with a consequence; the champion, the Hall of Champions and graduation), `README.md` ("### Levels and the tournament"), `tests/test_cli.py`.

- [ ] **Step 1: Write failing tests.** The dry run is reproducible and shows each step above in order.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Run pytest and ruff.** Run `isekai-dm bot --dry-run tournament --boards boards` from PowerShell, save the output to a file, and look at it. Commit: `feat: the tournament dry run and readme`.
- [ ] **Step 4: Push, and open one PR, ready for review, with the screenshot checklist at the top.**

## Review Focus

1. **The tutorial rules:** monsters die; characters never do, and they always wake after a fight.
2. **Milestones are bounded by code:** one level a session, a cap of 3, no milestone during a fight, and absent members included.
3. **Every class levels cleanly with its suggested picks,** and every pick has a reason a beginner can follow.
4. **The engine can play every challenger,** and every challenger has a teaching line.
5. **A loss is safe:** knocked out, a story consequence, never a lost character.

## Not in this plan (ledger if touched)

- Swapping a suggested level-up pick (spells, expertise, metamagic) by command.
- Player-vs-player tournament matches (fights with more than two sides).
- A spellcasting challenger who forces saving throws (the enemy AI casting spells).
- Bracket reveal art and challenger portraits (the art plan).
- Tournament prizes (rare magic items, loot in Phase 2).
- What graduation changes: death saves and permanent death, levels 4–5, Senpai (Phase 2).
- The Gift's level-3 awakening (Gifts grow at 1, 3 and 5).
