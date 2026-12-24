# The quest board (Phase 2, Plan 17) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task, inline (Native). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** graduates can play a short adventure any time, alone or with one to three others, for gold, items and story, without their campaign party.

**Decided (Dec 20, in the roadmap):**
- A quest is played in one sitting in its own thread, and has no attendance check.
- Quests give gold, items and story elements. **They never give a level.**
- A quest group is separate from the campaign party.

**Decided by the owner (Dec 23):**
- **Quests build character depth; campaigns build story depth.** A quest's scenes are about the characters in it. It never settles the campaign's main plot.
- **One shared board of eight quests: 4 solo, and 4 adventures for 2 to 4 players.** This replaces the roadmap's separate duo, trio and party sizes. An adventure is still a quest: one sitting, and no levels.
- **The board lives in the Adventurers' Guild channel** (`#adventurers-guild`), in place of the roadmap's `#quest-board`. The guild is only a name here: its ranks and history are the owner's to write.
- **One quest at a time** for each player.
- **A solo quest lasts at least an hour.** A campaign adventure takes two or three sessions of about two hours.
- **A campaign is for 2 or more players.** Today one person can start a session alone; Task 4 stops that.

**To approve (my recommendations):**
1. **Graduates only.** Characters still in the tutorial can read the board but not join. Their campaign is where they learn, and practice quests would need their own rewards and lessons. Someone who dies and reincarnates graduates again before questing.
2. **Solo quests are safe, unless you pick a Deadly one.** In an easy, normal or hard solo quest, someone who falls wakes at 1 HP and the quest has failed. **Deadly** is a fourth difficulty, for solo quests only: the same fights as Hard with the safety off, for the best rewards. The Join button asks "are you sure?" first, and leaving a fight while still standing saves the character but loses the reward. Adventures are lethal at every difficulty, as the roadmap says of group quests.
3. **One solo quest of each difficulty** (easy, normal, hard, Deadly), and one easy, two normal and one hard adventure. **An adventure starts by itself with 4 players,** or as soon as anyone in it presses Start with 2 or 3. Its fights and treasure fit however many went. Empty places are refilled at most once a day, and only when someone looks at the board, so an unused board costs nothing. A quest nobody takes leaves after 14 days.
4. **Anyone who has graduated can join,** with or without a campaign party.
5. **One adventure at a time.** A quest can't start while a member's campaign party is in a session or a fight, and a campaign session can't start while a member is on a quest. Fights to the death already work this way. Without it, a level gained in one could be lost when a fight in the other ends.
6. **New quests stop at 80% of the month's AI limit,** so the campaign keeps the rest.
7. **A campaign session's token limit goes from 400,000 to 1,000,000.** One DM call counts about 8,500 tokens, so today's limit is about 45 calls: too few for two hours. A full session would then cost roughly $1 to $2.

**What the simulation says.** The fight-balance test's four ready-made characters played a beginner's plain turns (walk up and swing) against random monsters. This is how often they won, by how much of today's XP budget the enemies used:

| Group | Level | 25% | 35% | 50% | 65% | 100% |
| --- | --- | --- | --- | --- | --- | --- |
| Solo | 3 / 4 / 5 | 80 / 92 / 50 | 80 / 55 / 48 | 52 / 50 / 48 | 52 / 47 / 45 | 32 / 33 / 37 |
| Duo | 3 / 4 / 5 | 93 / 88 / 83 | 90 / 80 / 80 | 70 / 77 / 75 | 62 / 57 / 65 | 8 / 10 / 25 |
| Trio | 3 / 4 / 5 | 100 / 100 / 100 | 100 / 98 / 98 | 83 / 83 / 88 | 57 / 60 / 70 | 15 / 35 / 57 |
| Party | 3 / 4 / 5 | 100 / 100 / 100 | 100 / 100 / 100 | 88 / 97 / 100 | 70 / 78 / 98 | 52 / 68 / 93 |

At most 60 fights each, so read them as about ±13 points. Real players use spells, Gifts and tactics, and do better. Still, today's full budget is far too much for small groups, so quests get their own (Task 3).

**Solo, looked at again with one or two enemies** (160 fights each):

| Level | Budget | One enemy | Two enemies |
| --- | --- | --- | --- |
| 3 / 4 / 5 | 25% | 78 / 88 / 82 | 78 / 88 / 55 |
| 3 / 4 / 5 | 35% | 78 / 76 / 71 | 78 / 54 / 51 |
| 3 / 4 / 5 | 50% | 66 / 76 / 71 | 51 / 52 / 51 |

The averages hide a split: two of the four characters won every fight, and the other two won 32% to 80% against one enemy and as few as 0% against two. So **a solo fight has one enemy.** Alone and dying, a character has about a 60% chance to stabilize by death saves, so losing a Deadly fight kills about 4 times in 10.

**Alternatives set aside:** putting quests in the campaign party's own thread (friends without that party couldn't join, and milestones would mix in); a separate copy of the session, fight and DM code for quests (two of everything to keep right); quests written by hand (they'd run out, and would invent canon for Aetheris); one long message for the whole board (every change would redraw it, with 8 rows of buttons).

**Architecture:**
- **A quest group is stored as a party record** under a name no party can have, `❖12`, as a duel's fight already is with `⚔`. Its session, fight, log, travels, scenes and wrap-up then work through the code that exists. `party_of` keeps meaning the campaign party; a new `playing_with` means "whoever I'm adventuring with now".
- `bot/quests.py` holds the board, the groups and the endings. One new table, `quests`.
- `ai/quest_ai.py` has the board writer (the helper model) and the DM's `finish_quest` tool.
- `rules/quests.py` holds the numbers: budgets, fights and rewards.
- **The quest reaches the DM in the user turn,** after the cached blocks, so `dm_rules.md` (1,186 of its 1,200 words) and the cache don't change.

**Tech Stack:** Python 3.12, discord.py, pytest, ruff. No new dependencies and no Terraform.

**Spec:** [the Phase 2 roadmap](../roadmap-phase-2.md), "Campaigns and quests", Plan 17 and "Rules for every Phase 2 plan", as settled above.

**Next plan:** [17b, Welcome, FAQ, commands and tickets](2027-01-14-welcome-and-tickets.md). Then 18, Raids, which uses the same board and groups.

## Portfolio screenshot checklist (capture during the build)

- [ ] `#adventurers-guild` with its eight quests and their Join buttons (Task 7; needs the Anthropic key, or `/admin quest add`)
- [ ] A quest's thread as it opens (Task 5; needs the key)
- [ ] The rewards at a quest's end (Task 6; the dry run has one)
- [ ] `/character story` with a new lead (Task 6; the dry run has one)
- [ ] `/admin spend` with its quest line (Task 8)
- [ ] `pytest -q` all green and `ruff check .` clean (end of Task 8)

## Global Constraints

- **Branch:** `feat/quests`, from `main` once Plan 16b (bryandenard0/isekai-dm#52) has merged.
- **Security:** `ANTHROPIC_API_KEY` lives in SSM only. Stage `src tests docs lore` plus named files. `spells.txt`, `tournament.txt`, `screenshots/`, `572234506-Iaijutsu-Practioner.txt` and `1022388365-The-Pugilist-Class-2024.txt` are never committed. No real API calls before Jan 23: tests and dry runs use fakes.
- **No levels from quests,** by any path, with a test that proves it.
- **Nobody who hasn't graduated** can be in a quest's fight.
- **Rules are code, story is AI:** budgets, treasure, shares and who is paid come from the engine. The DM decides only when the story is finished, and whether it went well.
- **Nothing about Aetheris is invented here.** The writer is told to use what the primer and the world bible hold, and to keep the rest small and local: no regions, gods, rulers or history. Examples in code, tests and prompts use Saltmere.
- **Original names only,** nothing from anime or from D&D beyond the SRD.
- **The DM's secrets stay secret:** a quest's `secret` never appears in a post, a command, a refusal or an autocomplete.
- **Without a key, or over the limit:** the board says no new quests are being written. Quests already on it stay, admins can add their own, and none can start until the DM is back.
- **Old data loads as before,** with a test: a backup without the new table, a profile without `leads`.
- **The bot's `rng` isn't used for the board,** so seeded games keep their dice.
- **Checks run in parallel parts:** the full suite in four, and the balance test in under a minute.
- **Line length** is 120.

## Review Focus

- **A campaign command used during a quest, or the reverse** (`/shop`, `/map`, `/item give`, `/party leave`, `/session end`): it acts on the right group, never the other (Tasks 1 and 4).
- **Two players press Join for the last seat together, or Join and Start together:** the quest starts once, and nobody is half in it (Task 4).
- **Someone leaves, retires or dies in the middle:** the others play on, and the last one out ends the quest without an orphaned fight, session or thread (Tasks 4 and 6).
- **The DM never calls `finish_quest`,** or calls it in the first reply: the quest still ends, once, and is paid once (Tasks 5 and 6).
- **A restart** while the thread is opening, between the ending and the payment, or before the wrap-up: nobody is stuck, unpaid or paid twice (Tasks 4 and 6).
- **The board's channel or a post is deleted:** `/quest board` and `/quest take` still work (Task 7).

---

### Task 1: Quests, groups, and whose adventure this is

**Files:** create `src/isekai_dm/bot/quests.py`, `tests/test_bot_quests.py`; modify `bot/{store,parties,shops,inventory,hound,death,duels,core}.py`.

**Interfaces:**
- Produces the table `quests (server, quest_id, data)`, in `TABLES`, with `store.save_quest / load_quest / quests / delete_quest / next_quest_id`.
- Produces a quest: `{"id": "12", "title", "kind": "solo" | "adventure", "difficulty": "easy" | "normal" | "hard" | "deadly", "giver", "place", "hook", "goal", "secret", "status": "open" | "starting" | "on" | "ended", "by": "board" | "admin:<id>", "at", "message": id | None, "fights": 0, "outcome": None | "success" | "failure" | "unfinished", "owed": {}}`.
- Produces a group, saved with `save_party` when the first player joins: `{"name": "❖12", "quest": "12", "title", "leader", "members", "invites": [], "thread": None}`.
- Produces in `store.py`: `QUEST_MARK = "❖"`. `create_party` refuses a name with it anywhere.
- Produces in `parties.py`: `party_of` skips quest groups; `quest_group(store, server, player) -> dict | None` (a group whose quest hasn't ended); `playing_with(store, server, player) -> dict | None` (the quest group once its quest is on, else the campaign party); `title_of(party) -> str` (a quest's title, a party's name).

**Who uses which:** `playing_with` for shops, giving and paying items, `/look`, `/map`, sharing a portrait and the hound's name check. `party_of` for `/party`, `/here`, `/session`, `/senpai` and `/bracket`. `leave_the_world` takes the character out of both. A friendly duel is also called off by a quest's fight.

- [ ] **Step 1: Write failing tests.**
  - `test_two_groups`: a player in a campaign party and on a quest: `party_of` gives the party, `playing_with` the quest. Before it starts and after it ends, `playing_with` gives the party.
  - `test_no_party_needed`: a graduate without a party has a quest group and no campaign party.
  - `test_the_right_shop`, `test_the_right_map`, `test_the_right_friends` (`/item give` reaches someone on the quest, and not the campaign friend who isn't).
  - `test_campaign_commands`: `/party roster`, `/here` and `/session end` never touch the quest group.
  - `test_the_mark`: a party can't be named `❖12` or `The ❖`.
  - `test_death_and_retiring`: the character leaves both groups.
  - `test_names_shown`: no post or log line for players shows `❖12`; they show the title.
  - `test_old_backup`: a backup without `quests` loads; one with it comes back the same.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Go through every use of `party_of`, `store.parties` and `fight.party` in `src`, and settle each one. `check_pauses` skips quest groups (Task 6 ends them its own way).
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: quests, and whose adventure this is`.

### Task 2: Writing the board

**Files:** create `src/isekai_dm/ai/quest_ai.py`, `src/isekai_dm/ai/prompts/quest_rules.md`, `tests/test_ai_quests.py`; modify `bot/quests.py`.

**Interfaces:**
- Produces: `BOARD = {"solo": ("easy", "normal", "hard", "deadly"), "adventure": ("easy", "normal", "normal", "hard")}`, `SEATS = {"solo": (1, 1), "adventure": (2, 4)}` (fewest and most players), `RESTOCK = 86400`, `EXPIRES = 14 * 86400`, both in seconds.
- Produces: `board_request(*, model, primer, bible, wanted: list[tuple[str, str]], titles: list[str]) -> DMRequest`, with a strict output schema; `read_board(raw, wanted, titles) -> list[dict]`.
- Produces: `needs_restock(store, server, now) -> bool`; `restock(store, server, written, now) -> list[dict]`; `add_quest(...) -> dict`, which checks a quest whoever wrote it.
- Consumes: `DM.helper`, which checks the monthly limit and records the spend.

**What a quest holds:** `title` up to 60 letters, `giver` and `place` up to 60, `hook` up to 50 words (what the board shows), `goal` up to 25 words (how it's won), `secret` up to 50 words (for the DM only: a twist, or who is really behind it). Code picks each quest's kind and difficulty; the writer only fills them in. `add_quest` refuses `deadly` for an adventure.

**What the writer is told (about 150 words):** use places, people and factions from the bible when there are any; otherwise small local troubles; each playable in one sitting of about an hour, with four or five scenes; each putting whoever takes it to a personal choice, with something to lose besides HP; at least one of the set solvable without a fight; an adventure works for 2 players or for 4; nothing that needs one particular character's past, since anyone may take it (the DM ties it to them in play).

- [ ] **Step 1: Write failing tests.**
  - `test_the_request`: the primer, the bible, what's wanted and the titles already up; no player's name or id.
  - `test_read_board`: too long is cut at a sentence; a missing field, a repeated title or a blank drops that quest and keeps the others.
  - `test_only_when_looked_at`: a tick writes nothing. Opening the board with a free place does, once a day, however many people look.
  - `test_the_mix`: eight quests with exactly `BOARD`'s kinds and difficulties, and the same again after some are taken: a taken Deadly solo is replaced by a Deadly solo.
  - `test_expired`: an open quest goes after 14 days; one with someone waiting in it stays until they leave.
  - `test_no_dm`: offline, over the limit or a failed call: the board shows what it has, says why there's nothing new, and tries again the next day (after a failed call, in an hour).
  - `test_nothing_leaks`: no text a player can see holds a quest's `secret`.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** The call runs on the worker thread as a `Turn`, never while Discord waits for an answer.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: quests written from the world so far`.

### Task 3: Fair fights and rewards

**Files:** create `src/isekai_dm/rules/quests.py`, `tests/test_quest_rules.py`, `tests/test_quest_balance.py`; modify `rules/treasure.py`, `bot/fights.py`.

**Interfaces:**
- Produces: `SHARE = {1: (.25, .35, .50), 2: (.25, .40, .50), 3: (.35, .50, .60), 4: (.40, .55, .70)}`, by how many are playing, for easy, normal and hard (Deadly uses hard's): starting values for the part of today's budget a quest's fight may use.
- Produces: `MOST_FIGHTS = {"easy": 1, "normal": 2, "hard": 3}`, with at most 2 in any solo quest, and `SOLO_ENEMIES = 1`: one enemy in a solo fight.
- Produces: `quest_budget(levels: list[int], difficulty) -> int`. A group that has lost someone is measured by who is left.
- Produces: `quest_reward(srd, fighters, difficulty, rng) -> Treasure`, shared out with `share`. Coins are what enemies worth the group's full budget would leave, times ½, 1 or 1½. There is one item for the group: easy, a Common one half the time; normal, a Common one; hard, an Uncommon one. Solo is the exception, since nobody shares: a safe Hard gives a Common one, and **Deadly gives 3 times normal's coins and an Uncommon item.**
- `_start_fight` reads the quest from the group: its budget, its count of fights, and `protected=True` for a solo quest that isn't Deadly.

**What the balance test holds the numbers to,** with the simulation's plain play, at levels 3, 4 and 5:

| Won at least | Easy | Normal | Hard | Deadly |
| --- | --- | --- | --- | --- |
| Adventure with 2, 3 or 4 | 85% | 70% | 55% | – |
| Solo, average of the four | 70% | 65% | 55% | 55% |

If the starting values miss a target, lower `SHARE`, not the target. These are for each fight, with no spells or Gifts used.

- [ ] **Step 1: Write failing tests.**
  - `test_the_budget`: 1 to 4 players at each level and difficulty, and mixed levels.
  - `test_refused`: over the budget, a second enemy against one, or one fight too many. Each answer tells the DM what is allowed.
  - `test_solo_falls`: at 0 HP in a solo quest they fall stable and wake at 1 HP. In a Deadly solo or an adventure they are dying, and can die.
  - `test_the_campaign_is_unchanged`: a campaign fight's budget and danger are what they were.
  - `test_deadly_pays_best`: at every level, a Deadly solo's reward is worth more than a safe solo's and more than one share of a hard adventure's with 2 players.
  - `test_the_reward`: the coins by level and difficulty, the item's rarity, and someone in the group can use it.
  - `test_quests_are_fair`: the table above.
  - `test_treasure_stays_in_bounds`: ten quests at each level, fights included, give each player at most twice what ten campaign fights do.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement,** then tune against the targets. Share the fighting code of `test_caster_balance.py` instead of copying it, and run the sizes side by side.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: fights and rewards sized to a quest's group`.

### Task 4: Joining, starting and leaving

**Files:** modify `bot/{quests,parties,sessions,core}.py`; test `tests/test_bot_quests.py`.

**Interfaces:**
- Produces: `join_quest(store, server, player, quest_id, now) -> tuple[dict, bool]` (the group, and whether that filled it); `leave_quest(store, server, player, now) -> dict`; `start_group(store, server, player, now) -> dict` (the Start button); `why_not_free(store, server, player) -> str | None`; `begin_quest(store, server, quest_id, thread, now) -> list[str]`; `quest_abandoned(store, server, quest_id)`, for a thread that couldn't be opened.
- Produces: `Reply.quest: str | None`, beside `Reply.duel`: with `thread`, it's this quest's, so the adapter calls `BotCore.quest_thread_created`.
- Consumes: `rest_between_sessions`, `active_session`, `fighting`, `step_out`.

**Rules the tests pin:**
- Joining needs a living, graduated character, not already waiting for or on another quest. Waiting for one blocks nothing else.
- A quest starts by itself when its last seat is taken. An adventure with 2 or 3 also starts when a member presses **Start**; someone who hasn't joined can't press it.
- Either way, everyone must be free. If someone isn't, that press is refused, and names who and why. The group stays as it was.
- Starting saves a session with every member as its players, gives everyone the Long Rest a campaign session starts with, and queues the opening scene.
- A quest `starting` for more than 60 seconds without a thread goes back to `open`. An adventure's group stays together and can press Start again; a solo's player is let go.
- `/session start` is refused while a member is on a quest, and says who. So is `/party join` into a party whose session is running.
- **One quest at a time:** waiting for one counts. The refusal names it and offers `/quest leave`.
- **Deadly** needs a second press: the first shows, privately, that this character can die for good, and what happens if they leave. `/quest take` asks the same way.
- **`/session start` needs a party of at least 2 members.** Someone alone is told to invite a friend with `/party invite`, or to try the board once they've graduated. A Senpai doesn't count as a member. A session already running isn't touched.
- After the start nobody joins, and whoever leaves can't come back. Leaving during a fight follows `/party leave`: yes while standing, not while dying.

- [ ] **Step 1: Write failing tests.**
  - `test_a_solo_starts_at_once`, `test_four_start_by_themselves`, `test_two_press_start`, `test_one_cannot_start_an_adventure`, `test_an_outsider_cannot_press_start`, `test_strangers` (from two campaign parties and from none).
  - `test_the_last_seat`: two players press together; one gets it, and one thread is asked for. `test_join_and_start_together`: whoever joined in time is in, anyone later is told it has left, and it starts once.
  - `test_one_at_a_time`: someone waiting for an adventure can't take a solo until they leave it.
  - `test_deadly_asks_first`: one press joins nothing; the second starts it. Someone else can't press the first one's button.
  - `test_leaving_a_deadly_fight`: standing, they live and get nothing. Dying, they can't leave.
  - `test_a_campaign_needs_two`: one member is refused; two can start; a lone member with a Senpai is refused.
  - `test_newcomers`: refused, with a line that says what graduation needs.
  - `test_not_free`: a session running, an unfinished campaign fight, a fight to the death.
  - `test_the_campaign_waits`: `/session start` names the member on a quest, and works once they're done.
  - `test_leaving`: before the start the seat reopens; after it the others play on; the last one out ends it as `unfinished`.
  - `test_the_thread_fails`, `test_a_restart_while_starting`.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Checking and claiming a seat is one step under `store.locked()`.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: joining a quest, and one adventure at a time`.

### Task 5: The DM runs a quest

**Files:** modify `ai/{quest_ai,prompt}.py`, `bot/{config,dm}.py`, `.env.example`; test `tests/test_bot_dm.py`, `tests/test_bot_quests.py`.

**Interfaces:**
- Produces `FINISH_TOOL`, named `finish_quest`, strict: `outcome` (`success` or `failure`) and `what` (how it ended, up to 25 words). Offered only on a quest.
- Produces: `quest_text(quest, group_size, budget, fights_left, used: float) -> str`, and `turn_text(..., quest: str | None = None)` adds "## The quest" after "## Where they are".
- Produces the setting `QUEST_TOKEN_BUDGET`, default 700,000 (about 80 calls), used on quests in place of `SESSION_TOKEN_BUDGET`, whose default becomes 1,000,000.
- On a quest `milestone` and `start_tournament` are never offered, and a call to either is refused all the same.

**What "The quest" tells the DM (about 170 words):** the title, giver, place, hook, goal and secret; that it's one sitting of an hour or more, in four or five scenes; that a quest is about who these characters are, so at least one scene turns on a character's own goal, backstory or unfinished business, and one asks them for a hard choice; not to settle the campaign's main plot; how many replies have gone by; how many fights are left, and the most XP each may hold; to call `finish_quest` once the goal is met or lost, then narrate the ending; and never to promise a reward, a level or a sequel.

**At least an hour:** a clock would only reward waiting, so the length is counted in play. `finish_quest` with `success` is refused until the players have posted `QUEST_POSTS = 25` messages, about an hour at two to three minutes each. A `failure` can come sooner, after 6.

**Bringing it to an end:** from 70% of `QUEST_TOKEN_BUDGET` the text says to head for the ending. At 100% the DM gets one last turn, whose only tool is `finish_quest`. If it doesn't call it, code ends the quest as a success: running out of budget isn't the players' failure.

- [ ] **Step 1: Write failing tests.**
  - `test_the_quest_is_in_the_prompt`: every turn has it, and the cached blocks are the same bytes as a campaign's.
  - `test_no_levels`: neither tool is offered; a scripted DM that calls `milestone` is refused, and no character changes.
  - `test_not_yet`: a `success` is refused before 25 messages from the players, a `failure` before 6, and both during a fight. The answer says why.
  - `test_once`: a second call changes nothing.
  - `test_not_in_a_campaign`: the tool isn't offered, and a call is refused.
  - `test_running_long`: the nudge at 70%, the last turn at 100%, and the ending when the DM ignores it.
  - `test_the_limits`: a quest uses its own budget and a campaign keeps `SESSION_TOKEN_BUDGET`; both can be set in the environment.
  - `test_places`: a quest group can visit a town the campaign knows and sees the same picture. Its own map starts empty.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the dm runs a quest to its end`.

### Task 6: Endings, rewards and leads

**Files:** modify `bot/{quests,dm,core,profiles}.py`, `ai/{wrapup,prompt}.py`, `ai/prompts/wrapup_rules.md`; test `tests/test_bot_quests.py`, `tests/test_ai_wrapup.py`.

**Interfaces:**
- Produces: `end_quest(store, server, quest_id, outcome, now) -> list[str]`; `pay_quest(srd, store, server, quest_id, now) -> list[str]`.
- The wrap-up's schema gains `leads: [{"character", "kind", "text"}]`: `kind` is `lead`, `contact`, `rumour` or `rival`, and `text` is up to 25 words. It's asked for on quests only: one for each player.
- The profile gains `leads: [{"kind", "text", "quest", "at"}]`, the newest 5. `/character story` shows them all, and the campaign DM reads the newest 3 with that character's threads.

**How a quest ends:**

| What happens | Outcome | Reward |
| --- | --- | --- |
| The DM calls `finish_quest` | its answer | for success |
| A fight is lost with nobody left standing | failure (a Deadly solo can end in death) | none |
| Everyone has died or left | unfinished | none |
| 30 minutes of silence | unfinished | none |

Whatever happens, they keep what they found in fights. The board never offers an ended quest again. Silence during a fight loses the fight first, through the ordinary ending, so the dying still roll their death saves.

- [ ] **Step 1: Write failing tests.**
  - `test_success`: the shares are posted and saved, the DM narrates the ending, the session closes, and everyone is free at once.
  - `test_failure`: nothing is paid, and the story goes on to its ending.
  - `test_who_is_paid`: the living who are still in the group. Not the dead, nor anyone who left.
  - `test_paid_once`: a restart after the outcome is saved pays what is still owed, and nothing twice.
  - `test_silence`, `test_silence_in_a_fight`, `test_all_dead`.
  - `test_leads`: one each, newest first, at most 5; bad ones are dropped, and the rest of the wrap-up is kept.
  - `test_the_campaign_hears`: a note goes in the log of each player's campaign party, with the quest's title and that player's lead, so the DM can pay it off.
  - `test_journals_and_facts`: written as after a session. An existing bible entry is never overwritten.
  - `test_no_levels_ever`: a level 3 graduate plays 5 quests to success and is still level 3.
  - `test_the_wrapup_fails`: the reward stands, and the group is cleared away after its last try.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** The outcome and what each player is owed are saved in one step. Each share is struck off just before it's handed over, so a crash can never pay twice. The group's record stays until the wrap-up has posted, so its thread is still known, but `quest_group` no longer counts it.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: a quest's end, its rewards and its leads`.

### Task 7: The board in Discord

**Files:** modify `bot/{config,discord_app,core}.py`, `.env.example`; test `tests/test_bot_discord.py`, `tests/test_server_setup.py`, `tests/test_config_ssm.py`.

**Interfaces:**
- Produces: the setting `QUEST_CHANNEL`, default `adventurers-guild`. `/admin setup` makes the channel with threads-only permissions, and adds it when run again on an older server.
- Produces: `/quest board` (private: what's open, who is waiting, and your own quest first), `/quest take <name>`, `/quest leave`; `/admin quest add` (title, kind, difficulty with Deadly for solo only, hook, goal, secret), `/admin quest remove`. Names are suggested as you type.
- Produces: one post for each quest, with a **Join** button (`isekai:quest:<server>:<id>:join`), edited as people join. From 2 players an adventure also has a **Start** button (`…:start`), and `/quest start` does the same. When it starts, the post says who went and loses its buttons. Quest threads open under `#adventurers-guild`.

- [ ] **Step 1: Write failing tests.**
  - `test_setup`: the channel is made once, with the right permissions, and added to an older server.
  - `test_a_post`: kind, difficulty, giver, place, hook and seats: "Adventure · Hard · 2 of 4 here · 2 can start". A safe solo says "you can't die here". The others say "you can die here", and a Deadly solo starts with ☠. Under 2,000 characters.
  - `test_start_by_button`: it appears with the second player and goes when only one is left. `test_join_by_button`, `test_join_by_command`: the same rules and the same words.
  - `test_the_button_after_a_restart`.
  - `test_no_channel`: commands work, and the thread opens in `#adventures`. `test_a_deleted_post`: it's posted again.
  - `test_admin_quests`: admins only; an added quest skips the writer and isn't counted in the eight; one being played can't be removed.
  - `test_first_look_answers_in_time`: `/quest board` answers at once, and new quests are posted when they're written.
  - `test_the_command_tree` gains `quest`.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the quest board in discord`.

### Task 8: Spending, dry run and README

**Files:** create `src/isekai_dm/cli_quests.py`; modify `bot/{admin,quests}.py`, `cli.py`, `README.md`, `docs/runbook.md`, `docs/superpowers/roadmap-phase-2.md`, `tests/test_cli.py`, `tests/test_bot_admin.py`.

**Interfaces:**
- Produces: `/admin spend` adds "of which quests: $1.20 (31 calls)", counted from notes that end in a quest's name (`❖12`; the board writer's end in `❖0`).
- Produces: `QUEST_STOP = 0.8`: past it no quest starts and none are written. One that is running plays on, up to the full limit.
- Produces: `isekai-dm bot --dry-run quests`.

- [ ] **Step 1: Write failing tests.**
  - `test_the_quest_line`: board writing, turns, fight rounds and the wrap-up count; a campaign's don't. The total is unchanged.
  - `test_the_stop`: at 80% a solo's Join and an adventure's start are refused with a reason, and a running quest goes on.
  - `test_quests_dry_run`: reproducible, free, and shows in order: the board, a newcomer refused, a safe solo won with its reward and lead, a Deadly solo's warning, an adventure started by 2 with a lethal fight, `/session start` refused meanwhile, a quest left in silence, the campaign DM hearing of a lead, and the spend line.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: README, runbook and roadmap.** The README gains a Quests section, including who can die, and says a campaign needs 2 players. The runbook says to run `/admin setup` again for the new channel. The roadmap marks 17 built and 18 next, and settles its open questions for quests, replaces the four sizes with solo and adventure, with the owner's lengths for a quest and a campaign adventure.
- [ ] **Step 4: Run** the full suite and ruff. Read the dry run's output. Commit: `feat: quest spending, the dry run and readme`.
- [ ] **Step 5: One fresh review of the whole branch,** then fix what it finds, each fix with a test seen failing first.
- [ ] **Step 6: Push and open one PR, with the owner's go-ahead.**

## What it costs

- **A quest** is one DM session. For an hour or more, my estimate is 50 cents to $1: 40 to 60 calls at a counted 1 to 2 cents each. The quest's token budget keeps it to roughly $1.50 at the most. It's measured after Jan 23.
- **At the $20 limit,** quests stop at $16, whoever spent it. That is about 16 to 32 quests in a month with no campaign.
- **Writing the board** is one call to the helper model, about a cent, at most once a day and only when someone looks.
- **Scenes** follow Plan 16b: at most 3 new ones a quest, inside the $5 for pictures.
- **A two-hour campaign session** is roughly $1 to $2, so a three-session adventure is $3 to $6.

## After Jan 23, with the owner

1. Run `/admin setup` for the new channel, then `/quest board`. Read the eight quests: do they fit Aetheris, and is anything invented that shouldn't be?
2. Play one safe solo and one adventure for two. Check that each takes about an hour or more, tells you something about your character, and that the DM calls `finish_quest` by itself.
3. Compare `/admin spend` with the estimate above.

## Not in this plan (ledger if touched)

- **Pacing a campaign adventure over two or three sessions.** The DM isn't told how long an adventure should run, and its rules file is full. It needs its own small plan.
- **Raids,** and anything for 5 or more players (Plan 18).
- **Practice quests for the tutorial.**
- **Quests written for one character.** Any quest can touch a character's own goal; none is reserved for them.
- **Quest chains,** reputation, guild ranks or a leaderboard. The owner hasn't written the guild yet.
- **Bringing a quest's map home** to the campaign party.
- **Marking a lead as resolved.** Older ones make way for new ones.
- **Senpai on quests.** Everyone there has graduated.
