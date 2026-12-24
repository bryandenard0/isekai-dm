# Places and maps (Phase 2, Plan 16b) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task, inline (Native). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** when players ask what's around them, they get a pixel-art scene of the place and a map of where they've been, and the DM keeps the world's geography straight.

**Decided (Dec 23):**
- **A scene is painted once for each place,** then reused free, by every party that goes there.
- **At most 3 new scenes a session,** inside the same $5 monthly limit as portraits.
- **`/map` is drawn by code** from the places the DM has recorded. It costs nothing.
- **Places can change through the story:** a city burns down, a village is built up. The records, the map and the picture follow.
- **The same style as all other art:** 128 × 128 pixels, 64 colors.

**What's missing today:** the bot doesn't know where a party is. Places reach the world bible only when a session ends, as a name and up to 60 words, with no directions. So this plan first gives the DM a tool to record places during play.

**Decisions to note (approved, with changing places added):**
- **The DM records a place on arrival** with a new tool, `set_scene`: its name, its kind, what it looks like, and which way it lies from a known place. It can also name up to 3 places the party can see or has just heard of.
- **A place stays as recorded until the story changes it.** A later visit gets the saved look back, and the DM describes that. When an event or a quest changes a place, the DM calls a second tool, `change_place`, with what happened and what it looks like now. That works for any place the party knows, near or far.
- **A change hides the old picture.** The next scene shows the new look and counts as a new painting. The old look and picture are kept as history, so an admin can undo a change.
- **What stands inside a changed place** (an inn in a town that burned) keeps its own record, and the DM is reminded to say what became of it when a party goes there.
- **Everyone hears of it.** A line is posted in the party's thread. The world bible gets one event entry for each changed place, "What became of <place>", so other parties' DMs know; admins' and wrap-ups' own entries are never touched. A party that returns is told what changed since its last visit.
- **Places belong to the server, knowledge to the party.** Two parties can visit the same town, but `/map` shows only what yours has seen or heard of.
- **Pictures come in two ways.** The DM can show a place when the party arrives or asks what's around. Any party member can use `/look`.
- **Scenes show the place, never the characters,** since a reused picture would show the wrong people. No weather, hour or event either.
- **Scenes are kept until an admin removes them.** The 90-day rule is for portraits.
- **Pictures are square,** at the price already confirmed. A wide format would need a new price check.
- **The map has two levels:** the wider world, and the inside of one place (a town's inn and temple, a dungeon's rooms).

**Alternatives set aside:** painting every place on arrival (pays for places nobody looks at); painted maps (image models misplace things and misspell names); reading places out of the DM's prose with a second model (costs more, guesses); putting the current place in the world bible (each move would break its prompt cache).

**Architecture:**
- `bot/places.py` holds the records and the rules. Two new tables: `places` (one row for each place on a server) and `travels` (one for each party: where it is and what it knows).
- `ai/place_tool.py` has the tool. The party's place goes in the DM's user turn, after the cached blocks.
- `present/map_layout.py` turns directions into positions, with no drawing. `present/map_image.py` and `present/map_text.py` show them.
- `bot/scenes.py` paints, using Plan 16's painter, limit check and gallery.

**Tech Stack:** Python 3.12, Pillow, pytest, ruff. No new dependencies and no Terraform: scenes are stored beside the portraits, where the server may already save and delete.

**Spec:** [the Phase 2 roadmap](../roadmap-phase-2.md), Plan 16b and "Rules for every Phase 2 plan", as changed by the decisions above.

**Next plan:** 17, The quest board.

## Portfolio screenshot checklist (capture during the build)

- [ ] A scene posted when a player asks what's around (Task 5; needs the OpenAI key)
- [ ] `/look` with the picture and what lies nearby (Task 5; the same)
- [ ] `/map` after a few sessions (Task 3; the dry run has one)
- [ ] `/map` of the inside of a town (Task 3; the same)
- [ ] `pytest -q` all green and `ruff check .` clean (end of Task 6)

## Global Constraints

- **Branch:** a new one from `main`, since Plan 16 has merged.
- **Security:** `OPENAI_API_KEY` lives in SSM only. Stage `src tests docs lore` plus named files. `spells.txt`, `tournament.txt`, `screenshots/`, `572234506-Iaijutsu-Practioner.txt` and `1022388365-The-Pugilist-Class-2024.txt` are never committed. No real API calls before Jan 23: tests and dry runs use fakes.
- **No key, no limit left, no Pillow, or slow storage:** `/look` and `/map` answer in words, and the story goes on.
- **Every painting is checked against the monthly limit before the call and recorded after it,** as portraits are, with the note `scene of <place>`.
- **Nothing about Aetheris is invented here.** Examples in code, tests and prompts use Saltmere, which the dry runs already use. The lore file isn't touched.
- **Secrets stay secret:** the tool's words are shown to players, so the rules tell the DM to record only what the party can see or has been told.
- **Old data loads as before,** with a test: a backup without the new tables, and a party with no recorded place.
- **Line length** is 120. Places never draw from the bot's `rng`, so seeded games keep their dice.

## Review Focus

- **The DM records the same place under a slightly different name** ("Saltmere", "the town of Saltmere"): one place, one picture (Task 1).
- **Directions contradict each other** (A is north of B, and B is north of A): the map is still drawn, with every place on it once (Task 2).
- **A painting takes a minute while the party plays on:** no DM turn or fight round waits for it (Task 5).
- **The party moves on before the picture is ready:** it's posted with the place's name, so nobody takes it for the new one (Task 5).
- **A city burns down while another party is in it, or while it's being painted:** the DM's next prompt has the new look, and the old look's picture isn't shown (Tasks 1, 4 and 5).
- **Two players press `/look` together, or two parties are in the same new place:** one painting, counted once (Task 4).

---

### Task 1: Places, and where a party is

**Files:** create `src/isekai_dm/bot/places.py`, `tests/test_bot_places.py`; modify `bot/store.py`.

**Interfaces:**
- Produces the tables `places (server, name_key, data)` and `travels (server, party, data)`, in `TABLES`, with `store.load_place / save_place / delete_place / places` and `store.load_travels / update_travels`. `delete_party` also deletes the party's travels.
- Produces a place: `{"name", "kind", "look", "inside": key | None, "links": [{"to": key, "direction", "steps"}], "picture": id | None, "painting": id | None, "at", "changes": [{"at", "party", "what", "kind", "look", "picture"}]}`. A change keeps the kind, look and picture from before it. A link is stored once, on the place recorded second.
- Produces travels: `{"here": key | None, "known": {key: "been" | "heard"}, "seen": {key: when they last knew how it stood}}`.
- Produces: `KINDS = ("settlement", "building", "room", "road", "forest", "field", "hills", "mountain", "water", "cave", "ruin", "other")`; `DIRECTIONS`, the eight compass points; `DISTANCES = {"near": 1, "far": 2, "very far": 3}`.
- Produces: `arrive(store, server, party, call: dict, now) -> Arrived(place: dict, new: bool, news: list[str], error: str)`; `change(store, server, party, call: dict, now) -> Changed(place: dict, line: str, error: str)`; `undo_change(store, server, name, now) -> dict`; `find_place(store, server, text) -> dict | None`; `around(store, server, party) -> str`.
- Consumes: `bible.name_key`.

**Rules the tests pin:**
- A name matches a known place if they're equal once case, a leading "the", and "town / city / village of" are ignored. Anything looser makes a new place: a wrong merge can't be undone.
- Names are at most 40 characters, so they fit the map. Looks are cut to 40 words, at a sentence end.
- `inside` never changes, and a visit alone never changes a place's kind or look, unless it was recorded without a look: then the first arrival fills them in. A missing link is added; an existing one between the same two places stands.
- A place can't be inside itself, directly or through others. Such an `inside` is dropped, and the rest is kept.
- An `inside` nobody has recorded becomes a place too, known to the party, of kind `other` and without a look. So a party can arrive straight in an inn of a new town.
- **Added in review:** a name that belongs to a place somewhere else is refused ("The Temple" in Riverton isn't the one in Saltmere), and the DM is asked for a name of its own. A nearby place may say what it's inside, so a dungeon heard of in a tavern lies outside the town.
- A direction from inside one place to somewhere outside it counts from the outer place: leaving the inn for the mill north of town links the town to the mill.
- A `from` nobody has recorded is refused, and the answer lists up to 8 known names.

- [x] **Step 1: Write failing tests.**
  - `test_arrive`: a new place is saved, the party is there and has been there.
  - `test_again`: a second visit returns the first look and changes nothing but `here`.
  - `test_one_place_two_names`: "Saltmere", "the town of Saltmere" and "SALTMERE" are one; "Saltmere Docks" is another.
  - `test_nearby`: named places are saved as `heard`, with their links, and become `been` on arrival. A heard place never downgrades one the party has been to. One recorded without a look gets it at the first arrival.
  - `test_two_parties`: they share the place, and neither knows what only the other has found.
  - `test_straight_into_an_inn`: the town is recorded with it, and gets its kind and look on the first visit to the town itself.
  - `test_leaving_the_inn`: the link joins the town and the mill, so both are on the wider map.
  - `test_inside_itself`, `test_unknown_from`, `test_bad_input` (missing keys, unknown kinds, a 200-letter name: an error the DM can act on, and nothing saved).
  - `test_two_at_once`: two parties recording the same new place together leave one record.
  - `test_old_backup`: a backup without the tables loads; one with them comes back the same.
  - `test_change`: a new kind and look, the old ones and the picture in `changes`, no current picture, and the bible's event entry. A second change replaces that entry's text.
  - `test_change_far_away`: a place the party has only heard of can change; one it doesn't know is refused.
  - `test_news`: a party that returns hears what changed since its last visit, once. The party that caused it doesn't.
  - `test_undo`: the last change goes, with its look, kind and picture back, and the bible entry goes or returns to the change before.
  - `test_the_bible_is_safe`: an admin's own entry with that name is never overwritten.
  - `test_party_disbands`: its travels go, the places stay.
- [x] **Step 2: Run them.** Expected: FAIL.
- [x] **Step 3: Implement.** `arrive` checks everything first and then writes, all under `store.locked()`. Travels have their own table because `/here` saves the whole party record, and could undo a move made at the same moment.
- [x] **Step 4: Run pytest and ruff.** Commit: `feat: places, and where a party is`.

### Task 2: From directions to positions

**Files:** create `src/isekai_dm/present/map_layout.py`, `tests/test_map_layout.py`.

**Interfaces:**
- Consumes: Task 1's place records.
- Produces: `Spot(key, name, kind, x: int, y: int, heard: bool, here: bool)`; `Layout(title: str, spots: list[Spot], paths: list[tuple[str, str]], hidden: int)`.
- Produces: `layout(places: dict[str, dict], known: dict[str, str], here: str | None, within: str | None = None, most: int = 25) -> Layout`.

**The algorithm:**
1. Take the known places whose `inside` is `within`. A party inside a building is shown at the place that holds it.
2. Start at the party's place, or without one at the place recorded first. Walk the links breadth first, oldest first. Each place goes `steps` cells in its direction; a link read backwards uses the opposite direction.
3. If the cell is taken, use the nearest free one, trying clockwise from north.
4. Places with no path to the start are laid out the same way, and put to the right of the rest with one empty column between.
5. Past `most`, the places fewest links away are kept, and `hidden` counts the others.

- [x] **Step 1: Write failing tests.**
  - `test_directions`: all eight, at each distance, and backwards.
  - `test_contradiction`: a loop that can't be drawn still gives every place one cell of its own.
  - `test_taken`: two places north of one get different cells, and the same ones every time.
  - `test_islands`: groups with no path between them don't overlap.
  - `test_inside`: a town's buildings aren't on the world map; `within` shows them alone; a party in the inn is marked at the town.
  - `test_only_what_they_know`: a path through an unknown place doesn't show that place or give away that it exists.
  - `test_forty_places`: 25 are shown, the party's own among them, and `hidden == 15`.
  - `test_nothing_yet`: an empty layout.
- [x] **Step 2: Run them.** Expected: FAIL.
- [x] **Step 3: Implement.** Positions are worked out each time and never saved, so a link added later joins two groups by itself.
- [x] **Step 4: Run pytest and ruff.** Commit: `feat: from directions to a map`.

### Task 3: `/map`

**Files:** create `src/isekai_dm/present/map_image.py`, `src/isekai_dm/present/map_text.py`, `tests/test_map_image.py`; modify `bot/{core,discord_app}.py`.

**Interfaces:**
- Consumes: Task 2's `Layout`; `fit` from `present/bracket_image.py`.
- Produces: `map_image(layout: Layout) -> bytes`; `map_text(layout: Layout) -> str`.
- Produces: `/map [place] [view:text]`, private. `place` completes to known places with something inside them.

**What it looks like:** parchment, with north up and a small compass. Each kind has a simple icon drawn by code on a 16 × 16 pixel grid. The party's place has a gold ring. A place only heard of is faded, with a dashed path. Names go under the icons, through `fit`.

- [x] **Step 1: Write failing tests.**
  - `test_every_kind_has_an_icon`; `test_the_same_bytes_twice`.
  - `test_names_fit`: 25 places with 40-letter names: none overlaps another or leaves the picture, which stays under 2,000 pixels a side and 8 MB.
  - `test_here_and_heard`: the ring, and the faded icon.
  - `test_map_text`: one line for each place, such as "Saltmere (you are here): the old mill lies north, near." It fits Discord's limit with 25 places.
  - `test_the_command`: private; works between sessions and in a fight; an unknown `place` names the ones there are; before any place is recorded it says "No places on your map yet. They appear as you travel."
  - `test_without_pillow`: the text map.
- [x] **Step 2: Run them.** Expected: FAIL.
- [x] **Step 3: Implement.** Make one world map and one town, look at both, and fix what's hard to read before committing.
- [x] **Step 4: Run pytest and ruff.** Commit: `feat: /map`.

### Task 4: Painting a place

**Files:** create `src/isekai_dm/bot/scenes.py`, `tests/test_bot_scenes.py`; modify `ai/painter.py`, `bot/portraits.py`.

**Interfaces:**
- Consumes: Plan 16's `Painter`, `can_paint`, `most_cents`, `Gallery` and `pixelate`; Task 1's places.
- Produces: `scene_prompt(kind: str, look: str) -> str` in `ai/painter.py`.
- Produces: `buy(store, gallery, painter, settings, server, prompt, who, note, now) -> bytes` in `bot/portraits.py`: the storage check, limit check, call, price record and pixelation, taken out of `portraits.paint` so both use one path.
- Produces: `SCENES = 3`; `SceneJob(id, server, party, place: str, prompt, thread)`; `scenes_left(session) -> int`; `ask_scene(store, server, party, key, settings, now) -> SceneJob | None`; `paint_scene(store, gallery, painter, settings, job, now) -> bytes`; `forget_unfinished_scenes(store, server, running: set[str])`.
- The session record gains `scenes` (how many were painted) and `shown` (the places whose picture the DM has posted).

- [x] **Step 1: Write failing tests.**
  - `test_the_prompt`: `STYLE`, the kind, the look between marks as a description and not instructions, no people and no text. The place's and characters' names aren't sent.
  - `test_once`: a painted place gives no job.
  - `test_three_a_session`: the fourth is refused; a new session has 3 again.
  - `test_changed`: a changed place can be painted again; one that changes while it's being painted doesn't get the old look's picture.
  - `test_together`: two `ask_scene`s for one place, from two parties, give one job and count once.
  - `test_a_failure_gives_it_back`: refused, failed, storage down or over the limit: the session's count returns and the place can be asked for again.
  - `test_the_session_ends_meanwhile`: the picture is kept, and nothing fails.
  - `test_the_place_is_removed_meanwhile`: the picture is deleted, not left behind.
  - `test_after_a_restart`: an unfinished painting is cleared and its count given back.
  - `test_the_limit_is_shared`: scenes and portraits together stop at the monthly limit.
  - Plan 16's portrait tests pass unchanged after `buy` is taken out.
- [x] **Step 2: Run them.** Expected: FAIL.
- [x] **Step 3: Implement.** `ask_scene` checks and counts in one step under the store's lock; the model is never called under it.
- [x] **Step 4: Run pytest and ruff.** Commit: `feat: a painted scene for a place`.

### Task 5: The DM's tool, and `/look`

**Files:** create `src/isekai_dm/ai/place_tool.py`; modify `ai/prompt.py`, `ai/prompts/dm_rules.md`, `bot/{dm,core,discord_app}.py`; test `tests/test_bot_places.py`, `tests/test_ai_primer.py`, `tests/test_bot_discord.py`.

**Interfaces:**
- Produces `PLACE_TOOL`, named `set_scene`, strict, all fields required ("" where there's nothing to say): `name`, `kind`, `look`, `inside`, `from`, `direction`, `distance`, `nearby` (up to 3 of `{name, kind, direction, distance}`, seen from the new place) and `show` (true or false).
- Produces `CHANGE_TOOL`, named `change_place`, strict: `name`, `what` (what happened, up to 25 words), `kind` and `look` (as it is now), and `show`.
- Changes: `turn_text(..., where: str | None = None)` adds "## Where they are" after the party: the place and its look, then what's nearby. With no place yet, it says to call `set_scene` in this reply.
- Produces: `/look`, private: the picture if there is one, the look, and what lies nearby. If the place is unpainted, a session is on and scenes are left, it also starts the painting, which is posted in the party's thread.
- Produces: `BotCore.paint` accepts a `SceneJob`; `Reply.job` may be set on a DM turn's replies.

**The rule for the DM (about 110 words):**

> ## Places
>
> When the party arrives somewhere new, call set_scene, then narrate it. If the answer gives a look, the place is already known: describe that one. Record only what they can see or have been told: players read it on their map. The look is the place itself, without people, weather, time or events. Set show to true when they arrive somewhere worth seeing or ask what is around them. Moving within a room is not a new place.
>
> When the story changes a place for good (it burns, falls, is rebuilt or grows), call change_place with what happened and its new look. Only for lasting change, and only what the players' story has earned.

- [x] **Step 1: Write failing tests.**
  - `test_the_tool`: a scripted DM call records the place, and the next turn's prompt says where they are. The cached blocks are the same bytes before and after.
  - `test_refused`: a bad call gets an answer the DM can fix, and the turn goes on.
  - `test_a_change`: the thread gets "🗺️ Saltmere has changed: …", and the next prompt has the new look.
  - `test_not_in_a_fight`: neither tool is offered.
  - `test_show`: a painted place is posted at once, and only once a session by the DM. An unpainted one is painted, then posted as "🖼️ **Saltmere**".
  - `test_the_story_goes_on`: while a painting blocks, another DM turn and a fight round finish. A scene asked for by a DM turn runs on the artist's thread, and the tick doesn't wait.
  - `test_they_moved_on`: the late picture carries its own place's name.
  - `test_a_failed_scene_is_quiet`: asked for by the DM, nothing is posted; asked for by `/look`, the player is told privately.
  - `test_look`: with a picture, without one, without a key, with no scenes left ("The artist has painted 3 places this session. Ask again next time."), between sessions, with no place yet, and without a party.
  - `test_the_word_cap`: the DM rules stay under 1,200 words, up from 1,075. `test_the_command_tree` gains `look` and `map`.
- [x] **Step 2: Run them.** Expected: FAIL.
- [x] **Step 3: Implement.** Today only button presses run a `Reply.job`. The timer's replies need the same: start it as a task the client holds on to, so the tick returns at once.
- [x] **Step 4: Run pytest and ruff.** Commit: `feat: the dm knows where the party is, and /look`.

### Task 6: Admin tools, dry run and README

**Files:** create `src/isekai_dm/cli_places.py`; modify `bot/{core,discord_app}.py`, `cli.py`, `README.md`, `docs/superpowers/roadmap-phase-2.md`, `tests/test_cli.py`, `tests/test_bot_places.py`.

**Interfaces:**
- Produces: `/admin place edit <name> <look>`, `/admin place repaint <name>`, `/admin place undo <name>` (the last change), `/admin place remove <name>`.
- Produces: `isekai-dm bot --dry-run places`, with `--boards DIR` to save the pictures.

- [x] **Step 1: Write failing tests.**
  - `test_edit`: the DM reads the new look at once; the picture stays until it's repainted.
  - `test_repaint`: counts toward the month, not a session. The old picture stays until the new one is saved, then is deleted.
  - `test_remove`: the place, its links and its pictures go, those in its history too. What was inside it moves out to the wider map. A party that was there has no place until the DM records one.
  - `test_admins_only`, `test_close_names` (a mistyped name suggests the right one).
  - `test_places_dry_run`: reproducible, free, and shows in order: an arrival recorded, the first scene, a place heard of, `/look` nearby, a return with no new painting, a fourth scene refused, a second party reusing the first picture, both maps, a town that burns down with its new picture, and the other party hearing of it.
- [x] **Step 2: Implement.**
- [x] **Step 3: README and roadmap.** The README's Pictures section gains places and maps, and says that the DM's description of a place goes to OpenAI. The roadmap marks 16b built and 17 next.
- [x] **Step 4: Run** `python -m pytest -q` and ruff. Read the dry run's output. Commit: `feat: admin places, the dry run and readme`.
- [x] **Step 5: One fresh review of the whole branch,** then fix what it finds, each fix with a test seen failing first.
- [ ] **Step 6: Push and open one PR, with the owner's go-ahead.**

## What it costs

- **Scenes:** about 1.3 cents each, counted as 2. Twelve sessions a month at the full 3 scenes would count 72 cents. Portraits share the $5.
- **The DM:** recording a place adds one more step to that reply, and "Where they are" adds a few lines to each prompt. Both count toward the AI limit (`MONTHLY_AI_CAP_USD`). The real cost is measured after Jan 23.
- **Maps, `/look` at a painted place, and return visits:** nothing.

## After Jan 23, with the owner

1. Play one short session with the real DM. Check that it calls `set_scene` on arrival, not for every step, and gives directions that fit.
2. Paint 3 scenes (about 4 cents) and compare them with the portraits. Adjust `scene_prompt` if they don't match.
3. Read `/admin spend` before and after, to see what the tool adds.

## Not in this plan (ledger if touched)

- **Battle boards made from the current place.** Fights keep the DM's own layout.
- **Travel time, random encounters and distances in miles.**
- **A map of all Aetheris,** or its eleven regions: the owner hasn't written them yet.
- **Filling the map from old world-bible places.** They have no directions, so each joins the map when a party next goes there.
- **Different pictures by night, weather or season.**
- **Players' own notes on the map.**
