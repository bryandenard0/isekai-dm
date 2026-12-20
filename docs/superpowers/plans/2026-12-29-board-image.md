# The Battle Board as an Image (Phase 1, Plan 8b) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task, inline (Native). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** every fight's board is drawn as an image, from the engine's own data:
- **the public board** each round: a grid of 5-foot squares with letters across and numbers down, terrain drawn, tokens with gold rings for the party and red for enemies, an HP bar under each, and a glow on every fighter who still has to post a plan this round;
- **hidden means hidden:** a faded `?` where a hidden character was last seen or heard. The hidden player's own copy shows their true square;
- **your own board, with the teaching overlays:** `/board` sends a private image with the squares you can reach tinted blue with a bright edge, enemy reach striped red, your planned move as a dashed arrow with its distance, and a line saying whether you can hide where you stand;
- **Move anyway and Disengage buttons** on the opportunity-attack warning (from Plan 8a's ledger);
- **`/board text`** keeps the text grid for screen readers and slow connections.

Drawing costs nothing: no AI and no image model. Nothing here calls the API.

**Decisions to note:**
- **Pillow, not cairo.** The design names cairo. Pillow does everything the board needs, ships as a plain wheel on Windows and in the Docker image, and needs no system libraries. It joins the `bot` extra (and `dev`, for the tests).
- **Tokens show initials until portraits exist.** The design wants round crops of each character's portrait. There are no portraits yet (the art plan picks the image model), so a token is a colored disc with the text board's two-letter label (`Ka`, `g1`). The renderer takes an optional portrait image per token, so the art plan only has to supply it.
- **Tiles are drawn by code for now.** The design wants tiles from a public-domain art pack whose license the builder confirms. Choosing and downloading a pack needs your say-so, so this plan draws terrain as flat colors and simple patterns, and the tile pack is in the ledger.
- **The glow marks who still has to act.** Rounds are posted freely, so there's no single "whoever's turn it is". The glow goes on each conscious fighter without a plan yet, which is the question the table is actually asking.
- **No font file.** Labels use Pillow's built-in font at a set size, so nothing has to be licensed or shipped.

**Architecture:**
- `present/board_image.py` (new): `render_board_image(enc, names, *, viewer=None, waiting=(), overlay=None) -> bytes` (PNG). Pure: no Discord, no store.
- `present/board_overlay.py` (new): what the overlays show, as data: reachable squares, enemy-reach squares, the planned path and its cost, and the hide line. Pure engine queries, tested without drawing.
- `bot/core.py`: `Reply.image` (PNG bytes) and `Reply.image_name`; the round prompt carries the board image; `/board` sends the private image; `/board text`; the Move anyway and Disengage buttons.
- `bot/fights.py`: the opening post loses its text board (the prompt's image replaces it); `board_image(fight, viewer)`.
- `bot/discord_app.py`: images go out as `discord.File` attachments in threads, ephemeral replies and direct messages; `/board` takes `text`.
- `cli_bot.py`: `isekai-dm bot --dry-run fight --boards DIR` also saves every board image it posts.

**Tech Stack:** Python 3.12, Pillow, pytest, ruff.

**Spec:** Design doc "Discord D&D Isekai Bot — Design": Play ("The battle board … drawn as an image each round by ordinary code from the rules engine's own data"; size and letters; "Teaching overlays on your turn: squares you can reach are tinted blue with a bright edge; enemy reach is striped red; your planned move shows as a dashed arrow with its distance"; terrain; "Tokens: gold rings for the party, red for enemies, a glow on whoever's turn it is, and an HP bar under each"; "warns before a move provokes an opportunity attack, with Move anyway and Disengage buttons"; "Fallback: /board text"; "Before a player tries, the board says whether hiding is possible"; "The public board shows a faded ? where a hidden character was last seen").

**Next plans:** 8c levels 2–3 and the tournament · 9 AWS. Portraits and the tile pack come with the art plan.

## Portfolio screenshot checklist (capture during the build)

- [ ] The opening board of the dry-run fight: walls, fog and rubble, gold and red tokens with HP bars, and the glow on both fighters (Task 7)
- [ ] A later round's public board, with a knocked-out token and a faded `?` for hidden Kaito (Task 7)
- [ ] Kaito's private board: his true square, the blue reachable squares, the red enemy reach, a dashed planned move with its distance, and "You can hide here." (Task 7)
- [ ] The opportunity-attack warning with Move anyway and Disengage buttons, in the dry run's text (Task 7)
- [ ] `pytest -q` all green and `ruff check .` clean (end of Task 7)

## Global Constraints

- **Security:** API keys live in AWS, never in the code or the repo; `.env` is git-ignored and `.env.example` stays blank. Stage with `git add -A src tests docs` plus named files; `spells.txt` and `screenshots/` are never committed.
- **The image is drawn from the engine only:** positions, terrain, HP, hiding and reach all come from the `Encounter`; the image never shows anything the text board for the same viewer wouldn't.
- **Size and layout:**
  - 64-pixel squares, a 28-pixel margin for the letters (top) and numbers (left), and a legend strip under the grid. A 12×12 board is about 800 × 900 pixels.
  - The same encounter and viewer always give the same PNG bytes (no timestamps, no randomness), so tests can compare images.
- **Terrain:** wall dark stone; rubble brown with dots; water blue with waves; darkness near-black; fog pale grey, semi-transparent over the floor; floor a light warm grey. Spell zones (Fog Cloud, Darkness) draw as their terrain, as on the text board.
- **Tokens:**
  - A disc in the square with a 4-pixel ring: gold for the party, red for enemies. The two-letter label in the middle.
  - An HP bar under the disc (green above half, amber at half or less, red at a quarter or less). Enemies' bars show the fraction only, no numbers.
  - A knocked-out fighter's token is greyed with a `z`; a defeated enemy is greyed with an `x`.
  - The glow (a soft yellow halo) goes on each conscious fighter in `waiting`.
- **Hidden:** a hidden creature isn't drawn where it is; a faded `?` disc is drawn where the other side last saw or heard it (the same squares as the text board). With `viewer` set to that creature, it is drawn at its true square with a dashed ring and "hidden" in the legend.
- **The legend:** one line per token, as on the text board ("Ka Kaito 7/10 HP", "g1 Goblin Warrior 1", "? Kaito (hidden)"), and the terrain key for the kinds on this board.
- **Overlays (only on a player's private board):**
  - Reachable: every square the fighter can end a move in with their speed this round (the engine's path costs, difficult terrain counted, enemies' squares blocked), tinted blue with a bright blue edge.
  - Enemy reach: every square within reach of a conscious enemy the fighter can see, striped red.
  - The planned move: a dashed arrow along the engine's path from the fighter's square to the plan's first move, with its cost ("25 ft") at the arrowhead.
  - The hide line under the legend: the engine's own `can_hide` answer ("Kaito can hide here." or why not).
- **The public posts:**
  - The fight's opening post keeps "⚔️ A fight! …" and the initiative; the board moves into the round prompt, which now carries the image and its button.
  - Each round's post keeps the engine's lines and the narration; the next round's prompt carries the new board.
  - A hidden fighter's direct message is their own board image (true square, no overlays).
- **Private boards:** `/board` replies privately with the player's image and overlays. `/board text` replies with the text board as before.
- **Move anyway and Disengage:**
  - When a plan's echo carries the opportunity-attack warning, it gets two buttons: "Move anyway" and "Disengage first". Only the fighter whose plan it is can press them.
  - Move anyway: "👍 Kaito moves anyway." and the buttons go. Disengage first: a `disengage` step goes before the move, the echo is edited to the new plan, and the buttons go. A plan replaced before the press gets "That plan has changed; post again." (privately).
  - Custom id: `isekai:fight:<server>:<party>:<anyway|disengage>:<player>:<round>`.
- **No Pillow:** if Pillow can't be imported, every post falls back to the text board and nothing else changes (the core and dry run still work without the `bot` extra).

## File Map

- Create: `src/isekai_dm/present/board_image.py`, `src/isekai_dm/present/board_overlay.py`, `tests/test_board_image.py`, `tests/test_board_overlay.py`.
- Modify: `pyproject.toml` (Pillow in `bot` and `dev`), `bot/core.py`, `bot/fights.py`, `bot/discord_app.py`, `cli.py`, `cli_bot.py`, `README.md`.
- Tests touched: `test_bot_core.py`, `test_bot_fights.py`, `test_bot_discord.py`, `test_cli.py`.

### Task 1: The grid and the terrain

**Files:** `pyproject.toml`, create `present/board_image.py` (`render_board_image`: grid, margins, letters and numbers, terrain, legend), `tests/test_board_image.py`.

- [ ] **Step 1: Write failing tests.**
  - The image is a PNG of the expected size for 8×8, 10×8 and 12×12 boards.
  - The pixel at a wall square's center is the wall color; fog is drawn over the floor; rubble and water have their colors.
  - The same encounter gives the same bytes twice.
  - The legend lists the terrain kinds on the board, and only those.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.** Install Pillow into the venv.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the board drawn as an image`.

### Task 2: Tokens, HP bars, the glow and hidden marks

**Files:** `present/board_image.py`, `tests/test_board_image.py`.

- [ ] **Step 1: Write failing tests.**
  - A party token's ring pixel is gold and an enemy's is red.
  - HP bar colors at full, half and a quarter.
  - Knocked-out and defeated tokens are grey.
  - The glow appears only for fighters in `waiting`.
  - A hidden fighter: nothing at their true square and a faded `?` at the last-known square on the public image; their own image shows them at their true square with the dashed ring.
  - The legend matches the text board's lines for the same viewer.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: tokens, hp bars and hidden marks on the board`.

### Task 3: The teaching overlays

**Files:** create `present/board_overlay.py` (`overlay_for(enc, srd, viewer, plan) -> Overlay(reach, threat, path, cost, hide_line)`), `present/board_image.py` (draws an `Overlay`), `tests/test_board_overlay.py`, `tests/test_board_image.py`.

- [ ] **Step 1: Write failing tests.**
  - Reachable squares match the engine's path costs: a wall in the way, rubble costing double and enemies' squares blocked.
  - Enemy reach covers squares within 5 feet of a goblin and 10 feet of a reach monster, and skips enemies the fighter can't see.
  - The planned move's path and cost match `enc` for the plan's first move.
  - The hide line is `can_hide`'s answer.
  - On the image: a reachable square's center is tinted blue, a threatened one has red stripes, and the arrow's label is drawn.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the teaching overlays`.

### Task 4: Images in replies, and the fight's posts

**Files:** `bot/core.py` (`Reply.image`, `Reply.image_name`; the round prompt carries the image; the hidden fighter's direct message is an image; no Pillow means text), `bot/fights.py` (`board_image`; the opening post without the text board), `tests/test_bot_core.py`, `tests/test_bot_fights.py`.

- [ ] **Step 1: Write failing tests.**
  - The opening post has initiative and no code block; the round prompt carries a PNG and its button.
  - Each round's prompt carries a fresh image with the glow on both fighters.
  - The hidden fighter's direct message is their own image.
  - With Pillow hidden from the import, the prompt carries the text board instead.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: fights post the board image`.

### Task 5: Your own board, and /board text

**Files:** `bot/core.py` (`_cmd_board(view=None)`: private image with overlays for the player's plan; `view="text"` gives the text board), `tests/test_bot_core.py`.

- [ ] **Step 1: Write failing tests.**
  - `/board` is private, carries an image, and its overlay follows the player's current plan.
  - A hidden player's `/board` shows their true square.
  - `/board text` is the text board.
  - Outside a fight: "You're not in a fight."
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: your own board with the overlays`.

### Task 6: Move anyway and Disengage first

**Files:** `bot/core.py` (the warning's buttons and their presses), `bot/fights.py` (`disengage_first`), `tests/test_bot_core.py`.

- [ ] **Step 1: Write failing tests.**
  - An echo with the warning has both buttons; an echo without one has none.
  - Move anyway drops the buttons and keeps the plan.
  - Disengage first puts `disengage` before the move, edits the echo and drops the warning.
  - Another player's press is refused; a press after the plan changed or after the round played out gets its copy.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: move anyway and disengage first`.

### Task 7: Discord, the dry run's boards, README and PR

**Files:** `bot/discord_app.py` (attachments for thread posts, edits, ephemeral replies and direct messages; `/board` gets a `view: text` choice; the fight button template takes the new actions), `cli.py` and `cli_bot.py` (`--boards DIR` saves each image the fight dry run posts, named by round and viewer, and prints where), `README.md` (the Fights section gains the image, the overlays, `/board text` and the buttons), `tests/test_bot_discord.py`, `tests/test_cli.py`.

- [ ] **Step 1: Write failing tests.**
  - A reply with an image is sent as a `discord.File` in a thread, as an ephemeral reply and as a direct message.
  - `/board` has the `text` choice.
  - The template matches the anyway and disengage ids.
  - The dry run's text is unchanged in order and now names the saved boards, and `--boards` writes reproducible PNGs.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Run pytest and ruff.** Run `isekai-dm bot --dry-run fight --boards boards` from PowerShell, save the text output to a file, and look at the images. Commit: `feat: board images in discord and the dry run`.
- [ ] **Step 4: Push, and open one PR, ready for review, with the screenshot checklist at the top.**

## Review Focus

1. **The image never knows more than the text board:** hidden squares, enemy HP numbers and the overlays follow the same viewer rules.
2. **Overlays come from the engine's own path, reach and sight code,** not a second copy of the rules.
3. **Deterministic drawing:** same fight, same bytes.
4. **The fallback:** without Pillow, every post still works with the text board.
5. **The buttons** only change the presser's own current plan, once.

## Not in this plan (ledger if touched)

- Portrait crops as tokens (the art plan, once an image model is chosen).
- Tiles from a public-domain art pack (needs a pack chosen and its license confirmed).
- Spell areas (a Fireball's radius) and cover markers drawn on the board.
- Animated or step-by-step move replays.
- `/map` of discovered places outside combat.
- Enemies dying rather than being knocked out in tutorial fights (Plan 8a's known issue; with Plan 8c).
