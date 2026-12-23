# Player Against Player (Phase 2, Plan 14) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task, inline (Native). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** players can fight each other: friendly duels at any time, fights to the death with an admin's approval, and a tournament bracket where party members can meet.

**A hole to close first.** In a normal party fight, nothing stops a player from attacking an ally. In an adventure fight, that can kill a graduate with no admin involved. Task 2 closes it before anything else here is offered.

**Decisions to note:**
- **A friendly duel is practice, and costs nothing.** It's fought with fresh copies of the characters: full HP, every slot and use back, no Exhaustion. The real characters never change. Items used in it are still in the pack afterwards. This is a house rule.
- **Friendly duels are for 2 to 4 players,** each on their own side; the last one standing wins. They don't need to share a party or be in a session. Tutorial characters can join.
- **A fight to the death is for exactly two graduates.** It uses the real characters. An admin approves it, and then **both players must press Ready**. Without that, someone who is asleep would Dodge every round until they died. It also means nobody can be forced into one.
- **The admin decides knowing what the target thinks.** The target gets a private message, and `/duel answer` adds their words to the request.
- **The winner chooses.** When the loser is dying, the winner can spare them or finish them. If the winner doesn't answer in 5 minutes, the engine rolls the remaining death saves. A blow that kills outright still kills.
- **Yielding saves your life.** `/duel yield` ends either kind of duel as a loss. In a fight to the death it works until you're dying.
- **Going quiet ends it too.** Missing two rounds in a row counts as yielding. Nobody dies because their connection dropped.
- **The killer gains nothing.** The dead keep their coins and items, out of the story, so there's no reason to kill for gear.
- **Plans are secret.** The thread sees "📝 Kaito has a plan"; the plan itself goes only to its player. A message typed in a duel is only talk, because everyone could read it. `/plan` takes a plan in plain words, privately.
- **Each duel has its own thread,** so a party's story isn't interrupted.
- **The story comes first.** If your party's fight starts during a friendly duel, the duel is called off with no result. A fight to the death can't start while either player's party has a session running, and no session can start for them until it's over.
- **Friendly duels get no AI narration,** so they can't run up the bill. Fights to the death do. Reading a `/plan` uses the cheaper helper model in both.
- **The new tournament format, "Against each other",** puts the whole party in one bracket of 16, spread out so they meet as late as possible. Their matches against each other use the friendly rules. There's one champion and so at most one prize. Everyone still graduates.

**Architecture:**
- The engine already compares sides almost everywhere (`a.side != b.side`). Task 1 fixes the few places that assume exactly two. In a duel, a fighter's side is their character's name.
- `bot/duels.py` holds a duel's life: challenge, answers, approval, Ready, result. The fight itself is an ordinary `Fight`, stored under the duel's key (`⚔1`) where a party's fight uses the party's name.
- One function, `fight_of`, answers "which fight is this player in?". Every command asks it, so `/move`, `/attack`, `/cast` and the rest work in duels unchanged.

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies.

**Spec:**
- [The Phase 2 roadmap](../roadmap-phase-2.md), Plan 14 and "Rules for every Phase 2 plan".
- SRD 5.2.1: Initiative, Knocking Out a Creature, Death Saving Throws.

**Next plan:** 15, Senpai: graduates and newcomers.

## Portfolio screenshot checklist (capture during the build)

- [ ] A challenge with its buttons, accepted (Task 4)
- [ ] A four-player duel on the board, each fighter in their own color (Tasks 1 and 4)
- [ ] A secret plan: what the thread sees, and what the player sees (Task 3)
- [ ] A fight to the death in the admin channel, with the target's answer (Task 5)
- [ ] The winner's choice: spare or finish (Task 6)
- [ ] The "Against each other" bracket, with two party members meeting (Task 7)
- [ ] `pytest -q` all green and `ruff check .` clean (end of Task 8)

## Global Constraints

- **Security:** API keys live in AWS, never in the code or the repo; `.env` is git-ignored and `.env.example` stays blank. Stage with `git add -A src tests docs` plus named files. `spells.txt`, `tournament.txt`, `screenshots/`, `572234506-Iaijutsu-Practioner.txt` and `1022388365-The-Pugilist-Class-2024.txt` are never committed. No real API calls before Jan 23.
- **Tutorial characters stay safe:** no path here can kill or rob a character who hasn't graduated.
- **Only the approved route is lethal.** A player's character can die at another player's hand only in an approved duel.
- **Rules are code, story is AI.** The DM never starts, decides or ends a fight between players.
- **Old data loads as before,** with a test for each: a saved fight with `party` and `enemy` sides, a tournament in either old format, a profile without `duels`, and a database without the `duels` table.
- **Line length** is 120. Dice come from the encounter's or the bot's seeded `rng`.
- **Every button** is checked again when pressed: the server, the player, and the duel's state.
- **Numbers:**

  | What | Value |
  | --- | --- |
  | Friendly challenge, time to accept | 10 minutes |
  | Approved fight to the death, time for both to press Ready | 7 days; the two presses within 10 minutes of each other |
  | Rounds | the usual 2 minutes, with one "Need more time" |
  | Missed rounds in a row that count as yielding | 2 |
  | Longest duel | 20 rounds, then a draw |
  | The winner's choice | 5 minutes |
  | Open duels for each player | 1 |

## Review Focus

- **A player whose fight to the death is on gets something elsewhere:** a level, an item, a rest, a changed pick, a retirement. The duel's end would overwrite it, so each is refused until then (Task 5).
- **Two presses at once** (Accept, Approve, Ready, Spare and Finish): one fight, one result (Tasks 4 to 6).
- **A plan leaking:** no public post, button or refusal names a duelist's square, spell or target before the round plays out (Task 3).
- **Both sides fall in the same moment** (your own Fireball): a draw, no error, no prize, nobody finished off (Tasks 1 and 6).
- **A restart in the middle** of a challenge, a duel or the winner's choice: it carries on or lapses on time (Tasks 4 and 6).

---

### Task 1: More than two sides

**Files:** modify `combat/{encounter,stealth}.py`, `present/{board_text,board_image}.py`; create `tests/test_sides.py`.

**Interfaces:**
- Changes: `Encounter.is_over() -> str | None` returns the only side still in the fight, or `DRAW = "draw"` if none is. With `party` and `enemy` sides it answers exactly as before.
- Changes: `Encounter.known` has a key for every side. `other_side` goes; `_note_hidden` tells every other side.
- Produces: `side_color(enc, side) -> tuple[str, str]` (ring, fill) in `board_image.py`. `party` and `enemy` keep their colors. Up to four duelists get four colors that differ in brightness as well as hue.

- [ ] **Step 1: Write failing tests.**
  - `test_last_side_standing`: four characters, four sides. It isn't over with two up, and it names the last one. A side with only a hound left is out.
  - `test_everyone_falls_at_once`: `draw`. With `party` and `enemy` both down, still `party`.
  - `test_everyone_is_a_foe`: opportunity attacks, Sneak Attack's ally rule, Bless, Help, Cutting Words and Spirit Guardians treat the other three as enemies.
  - `test_hiding_from_three`: each side remembers where the hider was. One of them spotting the hider ends the hiding.
  - `test_the_board_for_each`: a viewer's board shows what their own side knows. The public board shows a `?` only where every other side agrees.
  - `test_ties_in_initiative`: equal totals and bonuses between duelists are settled by a d20 from the encounter's `rng`, not by name. Party against monsters keeps today's order, so seeded fights don't change.
  - `test_an_old_fight_loads`: a pickled two-side encounter saved before this plan plays on.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Search for every `"party"`, `"enemy"` and `SIDES` in `combat/`, `gifts/` and `present/`, and give each a reason to stay or change it.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: fights with more than two sides`.

### Task 2: Allies are not targets

**Files:** modify `bot/fights.py`, `ai/prompts/dm_rules.md`; create `tests/test_friendly_fire.py`.

**Interfaces:**
- Produces: `spare_allies(fight, srd, me, step) -> None`, called for each step in `check_steps`. It raises `FightError`: "Mira is your ally. To fight a friend, use /duel."

- [ ] **Step 1: Write failing tests.**
  - `test_no_attacks_on_allies`: attack, grapple, a harmful single-target spell, a harmful ability, Gift or item are refused against an ally or an ally's hound. Nothing is spent.
  - `test_an_area_needs_an_enemy`: a harmful area that would catch an ally and no enemy is refused. One that catches both is allowed, as today.
  - `test_helping_still_works`: healing, Bless, Help, a potion, and shoving an ally out of danger.
  - `test_not_the_monsters`: enemies' areas still never aim at their own, and still hit any of you.
  - `test_a_duel_has_no_allies`: with each fighter on their own side, everything is allowed.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** "Harmful" is a spell profile of kind `attack`, `save` or `auto_damage`, and an ability whose target is a foe. Check the area again when the turn is played, because people move. The DM's rules gain a line: players who want to fight each other use `/duel`; never start that fight with `start_fight`.
- [ ] **Step 4: Run pytest and ruff.** Commit: `fix: no attacking allies in a party's fight`.

### Task 3: Fights outside a party, and secret plans

**Files:** create `bot/duels.py`, `tests/test_bot_duels.py`; modify `bot/{store,fights,core,discord_app,inventory,picks,parties}.py`.

**Interfaces:**
- Produces: the table `duels (server, duel_id, data)`, in `TABLES` so backups include it, with `store.save_duel`, `load_duel`, `duels(server)`, `delete_duel` and `next_duel_id(server) -> str` (`⚔1`, `⚔2`, …, never reused). Party names may no longer start with `⚔`.
- Produces: the duel document: `id`, `lethal`, `status` (`asked`, `waiting`, `approved`, `on`, `choice`, `over`), `players: {player: character name}`, `ready: {player: time}`, `missed: {player: int}`, `asked_by`, `reason`, `answer`, `thread`, `channel`, `at`.
- Changes: `Fight` gains `duel: str | None = None` and `practice: bool = False`, saved and loaded, with defaults for old fights. `kind` gains `"duel"`. `Fight.secret` is true for a duel or a practice fight; it alone decides whether plans are private and typing is only talk.
- Produces: `fight_of(store, server, player, now) -> Fight | None`: the player's duel if it's on, else their party's fight if they're in it. It replaces the party lookup in `_my_fight`, `_in_the_fight`, `_cmd_hound`, `picks` and `inventory`.
- Changes: `fighting(...)` is true for a fight to the death and false for a practice fight. `fights_for(...)` needs no party for a duel.
- Produces: `start_duel(srd, store, server, duel, rng, now) -> Fight`; the command `/plan text`.

- [ ] **Step 1: Write failing tests.**
  - `test_the_commands_work_in_a_duel`: `/move`, `/attack`, `/cast`, `/ability`, `/item use`, `/do`, `/board`, for players in different parties and in none.
  - `test_no_session_needed`: rounds become due, play out and time out for a duel. A party's fight still waits for a session.
  - `test_plans_are_secret`: after every one of those commands the thread gets only "📝 Kaito has a plan." The full plan, its warning and its buttons are ephemeral. A refusal is ephemeral too.
  - `test_plan_in_words`: `/plan` queues a turn for the helper. The echo arrives as a direct message. It works in a party's fight too. Offline, it says which commands to use.
  - `test_typing_is_only_talk`: a message in a duel's thread adds no plan and calls no model.
  - `test_practice_leaves_no_mark`: after a duel with damage, slots, a Gift, a potion and Exhaustion, the saved character is identical.
  - `test_the_copy_is_fresh`: a character at 3 HP with nothing left starts the duel full.
  - `test_the_pack_during_practice`: `/item give` works during a friendly duel, because the real character isn't in it.
  - `test_old_data_loads`: a saved fight without `duel` and `practice`; a database made before this plan; a backup from before it.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** The practice copy is `long_rest` on a copy, with Exhaustion 0 and `focus` cleared. The arena is the tournament's; start squares are `A4`, `J5`, `E8` and `F1`, for as many as there are. Practice fighters are protected and the encounter is nonlethal, as in a tournament match.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: duels as fights of their own, with secret plans`.

### Task 4: Friendly duels

**Files:** modify `bot/{duels,core,discord_app,fights,profiles}.py`, `present/status.py`; test `tests/test_bot_duels.py`.

**Interfaces:**
- Produces: `/duel challenge player player2 player3` (the last two optional) and `/duel yield`; the buttons `isekai:duel:<server>:<id>:accept` and `:decline`.
- Changes: `Reply` gains `duel: str | None`, the duel a new `thread` belongs to. Creating threads moves from `run_command` into `apply_replies`, because a button can now need one. `BotCore.duel_thread_created(server, duel_id, thread_id) -> list[Reply]` starts the fight and returns its opening posts.
- Produces: `finish_duel(store, server, fight, winner: str) -> list[str]`; the profile key `duels: {"won": 0, "lost": 0}`.

- [ ] **Step 1: Write failing tests.**
  - `test_a_challenge`: the post names everyone with their level and class, and says that nothing is at stake. When the last player accepts, the thread opens and the fight starts. One decline ends it.
  - `test_who_can_be_challenged`: refused for yourself, a bot, the same player twice, someone with no living character, and anyone with an open duel or in any fight now. Each refusal says why.
  - `test_a_challenge_lapses`: after 10 minutes, the buttons say so and both players are free again.
  - `test_accepting_twice_at_once`: 20 threads press Accept; one fight starts.
  - `test_the_last_one_standing`: the result post, the lessons learned, and the count: "Kaito: 3 duels won, 1 lost." `/status` shows it once there's one to show.
  - `test_yielding`, `test_two_missed_rounds` (one missed round only Dodges, and a plan resets the count) and `test_twenty_rounds` (a draw, counted for no one).
  - `test_the_party_needs_you`: the DM starts a fight for the party. The friendly duel stops with "The duel is called off: Kaito's party is in a fight." No one wins or loses.
  - `test_a_duelist_retires_or_leaves`: retiring counts as yielding. Leaving a party changes nothing.
  - `test_no_narration`: the model is never called to narrate a friendly duel.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Every change of a duel's state reads and writes it inside `store.locked()`. `due()` checks for lapsed duels. If the thread can't be made, the duel is called off and the players are told.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: friendly duels`.

### Task 5: Asking for a fight to the death

**Files:** modify `bot/{admin,duels,core,discord_app,sessions,void}.py`; create `tests/test_bot_lethal_duels.py`.

**Interfaces:**
- Produces: `/duel lethal player reason`, `/duel answer text` (200 characters at most) and `/duel withdraw`; the request kind `pvp` with the id `pvp-<n>`; the button `isekai:duel:<server>:<id>:ready`.
- Changes: `decide`, `request_text`, `outcome_text` and `/admin claims` handle both request kinds. The admin post is edited when the target answers.

- [ ] **Step 1: Write failing tests.**
  - `test_graduates_only`: both must have graduated. It's checked when asked, when approved and when it starts.
  - `test_the_target_is_told`: a direct message with who, why, what's at stake, how to answer, and that nothing happens unless they press Ready.
  - `test_the_admin_sees_both_sides`: levels, the reason, and "Mira says: …" or "Mira hasn't answered." Only an admin can decide, and only once.
  - `test_ready`: approval opens the thread and mentions both. The fight starts when both have pressed Ready within 10 minutes. One press alone starts nothing. After 7 days it lapses.
  - `test_denied_or_withdrawn`: both players are told. The challenger can ask again.
  - `test_not_during_a_session`: Ready is refused while either player's party has a session or a fight. `/session start` is refused while a member is in a fight to the death, and says who.
  - `test_nothing_else_changes_them`: during it, giving, paying, selling, wearing, `/character pick`, `/hound`, joining a party, retiring and a prize are refused or wait, for both players.
  - `test_things_changed_since`: one of them died, retired or made a new character after approval. It can't start, and the duel closes with the reason.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** The post in the admin channel uses the existing Approve and Deny buttons. `run_command` checks that the admin channel exists for this command too. Player text in a duel (the reason and the answer) goes through a new `plain(text, limit=200) -> str`: one line, cut to the limit, with every `@` broken so `@everyone` and role mentions can't ping. Test that too.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: asking an admin for a fight to the death`.

### Task 6: The fight to the death

**Files:** modify `bot/{duels,fights,core,death,loot}.py`; test `tests/test_bot_lethal_duels.py`.

**Interfaces:**
- Produces: the status `choice`, with the buttons `isekai:duel:<server>:<id>:spare` and `:finish`; `settle(store, srd, server, duel, fight, choice: str | None) -> list[Reply]`, where `None` means nobody chose.

- [ ] **Step 1: Write failing tests.**
  - `test_the_winner_chooses`: at 0 HP the rounds stop and the winner alone gets the buttons. **Spare:** the loser is stable and wakes with 1 HP. **Finish:** the loser dies.
  - `test_no_answer`: after 5 minutes, and after a restart, the engine rolls the death saves to the end. There's no Medicine help from the winner.
  - `test_killed_outright`: damage past the maximum kills at once, and no buttons appear.
  - `test_a_death`: the character is laid to rest, their Gift returns to the pool, and the world bible has "The Fall of Mira", naming the killer and the reason. Their player gets the usual private message, and their party's log a line.
  - `test_the_killer_gains_nothing`: no coins, items or treasure block. Both keep the HP, slots and items they have left.
  - `test_yielding_in_time`: allowed at 1 HP, refused while dying. Two missed rounds count as yielding, and a dying character misses none.
  - `test_both_fall`: a draw. Death saves are rolled for both, and nobody chooses.
  - `test_finish_and_the_clock_at_once`: one result.
  - `test_it_is_narrated`: each round, with the spend recorded. Over the monthly cap or offline, the engine's lines stand alone.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Reuse `fall`, `settle_dying` and `end_fight`; write no second way to die. `last_revivify` doesn't apply, because no ally is there.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: fights to the death`.

### Task 7: The bracket where friends meet

**Files:** modify `bot/{tournament,core,prizes}.py`, `ai/prompts/dm_rules.md`; create `tests/test_bot_rivals.py`.

**Interfaces:**
- Changes: `FORMATS` gains `"rivals"`, shown as "Against each other" and offered to parties of two or more. `Division` gains `entries: dict[str, str] = {}`: a seat's number to the player in it. JSON keys are strings.
- Produces: `next_match(t) -> Match(seats: tuple[int, int], players: tuple[str, ...])`, for every format. One player means a challenger; two in `rivals` means each other.
- Produces: `champion_players(t) -> list[str]`, used by `hall_entry`, `award` and `owed_prize`.

- [ ] **Step 1: Write failing tests.**
  - `test_seats`: members sit at 0, 8, 4, 12, 2, 10, 6 and 14, in that order. Nobody meets a friend in round 1, and two friends meet only in the final.
  - `test_every_match_is_played`: for 2 to 8 members, over 200 seeds, each round plays every match with a player in it, then settles the rest. There's exactly one champion.
  - `test_challengers`: the round's challenger, as in the other formats, under the name in the bracket.
  - `test_friends_meet`: a practice duel in the party's thread, with secret plans. Both must be here; if not, it waits and says for whom. A draw is played again once, then settled by a d20 each.
  - `test_losing_to_a_friend`: no rival is written into the world bible, and the DM's note calls it a friend's win.
  - `test_the_prize`: one champion, one Rare item. If a challenger wins the bracket, there's none. Everyone graduates.
  - `test_the_vote`: three choices; no majority once all have voted still means the team. The vote's text says that this format has a single champion.
  - `test_old_tournaments`: both old formats, finished or half played, load and carry on. `owed_prize` still finds past champions.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Move the "seat 0 is the entry" assumption out of `_settle`, `opponent` and `champion` and into `next_match` and `entries`, so there's one bracket walk for all three formats.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: a tournament where friends can meet`.

### Task 8: The dry run, README and PR

**Files:** create `cli_duels.py`; modify `cli.py`, `README.md`, `docs/superpowers/roadmap-phase-2.md`, `tests/test_cli.py`.

- [ ] **Step 1: Write a failing test.** `test_duels_dry_run`: reproducible, and shows in order a challenge and its answers, a four-way duel with a secret plan and its result, the character unchanged afterwards, a request to an admin with the target's answer, both pressing Ready, a loser spared, a second fight to the death that ends in a death, and an "Against each other" bracket whose final is between friends.
- [ ] **Step 2: Implement.** `isekai-dm bot --dry-run duels`.
- [ ] **Step 3: Run** `python -m pytest -q`, plain `pytest -q` and ruff. Run the dry run from PowerShell, save its output to a file, and read it. Commit: `feat: the duels dry run and readme`.
- [ ] **Step 4: One fresh review of the whole branch,** then fix what it finds, each fix with a test seen failing first.
- [ ] **Step 5: Push and open one PR, ready for review, with the screenshot checklist at the top.**

## Not in this plan (ledger if touched)

- **Team duels and party against party.** The engine will allow them after Task 1; the challenge screen doesn't.
- **Wagers.** Gold or items on a duel's result.
- **Fights to the death with more than two people,** or with allies who could step in or cast Revivify.
- **Rankings and seasons.** Only a count of duels won and lost.
- **Balancing levels.** The challenge shows them, and the players decide.
- **An admin stopping a fight to the death that has begun.**
- **Players' reaction spells** (Shield, Counterspell, Hellish Rebuke), still missing from every fight.
