# Battle Board, Part 2: Sight, Light and Stealth (Phase 1, Plan 3b) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The board decides what each creature can see, by walls, light, fog and darkvision, and how much cover it has. From that:
- hiding and finding work;
- hidden creatures can be heard;
- you can attack a square you guess;
- the board has a public "?" view and a private view for the hidden player.

Every new rule teaches itself with a 💡 tip the first time it comes up in a fight. Demo output also stops crashing on Windows when it goes to a file.

**Architecture:**
- Pure geometry stays in `combat/board.py`: line-of-sight and cover tracing that names what blocks.
- A new `combat/sight.py` covers light (ambient light, darkness squares, carried and dropped torches), senses and `can_see`.
- A new `combat/teaching.py` holds the tip texts and the once-per-fight rule.
- The Encounter mixins in `combat/movement.py` gain stealth, noise and square attacks. `attack()`, `hide()` and `search()` use them when there's a board.
- Board-less fights behave exactly as today.

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies.

**Spec:** Design doc "Discord D&D Isekai Bot — Design", https://claude.ai/artifact/RzzgTL2rVTUfQVR5mcD7hE: Play → "The battle board", "Stealth", "The engine decides visibility", "Hidden means hidden", "When hiding ends". Rules: SRD 5.2.1 (Cover, Vision and Light, Senses, the Hide and Search actions, the Invisible condition, Unseen Attackers and Targets, Torch).

**Battle board plans:**
- 3a (merged): grid, movement, reach, ranges.
- **3b (this plan): sight, light and stealth.**
- 3c: spell areas; Fog Cloud, Darkness and Light cast mid-fight; position-based class feature ranges.
- 3d: the drawn image with cairo, and Large+ creatures.

## Portfolio screenshot checklist (capture during the build)

- [ ] `isekai-dm board --scene night`: the public board with a "?" where Kaito hid, and Kaito's private view right after it (Task 9)
- [ ] `isekai-dm board --scene night`: a "👂 … hears something" line with the "?" it puts on the board, and a 💡 tip (Task 9)
- [ ] `isekai-dm board --scene night`: an attack noting cover that names its wall, e.g. "half cover from the wall at E4" (Task 9)
- [ ] `pytest -q` all green (end of Task 9)

## Global Constraints

- **UTF-8 output.** Every `isekai-dm` command writes UTF-8 to stdout, whether it goes to a console, a pipe or a file. Windows' cp1252 must never crash it.
- **Cover is traced square to square**, with squares as unit cells:
  - Pick the attacker's corner that gives the target the least cover.
  - From that corner, draw a line to each of the 4 corners of the target's square. A line is **blocked** if it passes through the open interior of a wall square; touching only an edge or a corner doesn't block.
  - Count the blocked lines: 0 is no cover, 1–2 is **half cover**, 3 is **three-quarters cover**, 4 is **total cover**.
  - Creatures between them (alive, not the attacker or the target) give at most **half cover**. Count the same lines against their squares; any blocked line gives half cover if walls gave none.
  - Adjacent squares get no cover from creatures.
  - Line of sight exists unless there is total cover from walls.
  - The result names its blockers: walls first, nearest the target first, then creatures.
- **Cover effects (2024):**
  - Half cover: +2 to AC and Dexterity saves.
  - Three-quarters cover: +5 to AC and Dexterity saves.
  - Total cover: can't be targeted.
  - Copy: "Goblin 1 has half cover from the wall at E4: +2 AC."; "Goblin 1 has half cover from Goro: +2 AC."; "Goblin 1 has total cover from Kaito." (a refusal; nothing spent).
- **Light levels**, per square, from the viewer's side: **bright**, **dim**, **darkness**.
  - The board has `ambient` (default "bright"; the night scene uses "dim").
  - A `darkness` terrain square is darkness, whatever the ambient.
  - Light sources raise a square's level: bright within their bright radius, dim out to bright + dim. They need line of sight from the source's square, and walls block light. A square takes the brightest level any source gives it.
  - **Torch** (2024): Bright Light 20 ft, Dim Light 20 ft more.
  - Sources are carried by a combatant (they move with it) or lie on a square.
  - A dropped torch stays lit on the square. Dropping costs nothing ("Sora drops the torch at C3.") and works once per turn as the free object interaction.
- **Obscurement:**
  - Dim light is **lightly obscured**: Disadvantage on Wisdom (Perception) checks to see into it.
  - Darkness and fog are **heavily obscured**: a creature can't see into them.
  - **Darkvision** to its range: darkness counts as dim and dim as bright.
  - Fog blocks everyone, darkvision or not.
- **Vision.** `can_see(observer, target)` is False when any of these is true:
  - the observer is Blinded;
  - the target is Invisible (unless the check ignores hiding's Invisible);
  - total cover from walls;
  - any square the center-to-center segment passes through is heavily obscured for the observer. That includes the target's square and excludes the observer's own; a creature can see out of fog it stands in only to adjacent squares.
- **Darkvision ranges:**
  - Characters by species trait: Dwarf and Orc 120 ft; Elf, Gnome, Dragonborn and Tiefling 60 ft; others none.
  - Monsters: `senses.darkvision`.
- **Unseen attackers and targets (2024):**
  - A target you can't see: Disadvantage, "Disadvantage: Kaito can't see Goblin 1."
  - An attacker the target can't see: Advantage, "Advantage: Goblin 1 can't see Kaito."
  - When the Invisible condition already gives one of these, it isn't added twice.
- **Hide on a board** (spec): allowed only if every enemy who can act either can't see the hider or sees it only past three-quarters or total cover. Otherwise: "Kaito can't hide here: Goblin 1 can see Kaito clearly."
  - `hide()` takes `concealed` from the board; off a board, the caller passes it as today.
  - On success, every enemy side knows the square where the hider was last seen.
  - Carrying a lit torch where enemies can see you fails the same check. The tip explains why.
- **When hiding ends:**
  - Kept: an attack roll; a spell with a Verbal component; a Search that beats the total.
  - **Spotted** (the spec's reading): after every move, push and turn start, a hidden creature is found if an enemy who can act can see it (ignoring hiding's Invisible), with no cover, and its square is bright for that enemy. Dim light is concealment and doesn't spot.
  - Copy: "👁️ Goblin 1 spots Kaito." Spotting removes Invisible and the hide total.
- **Noise ("heard something").** The spec says hiding ends on noise and a "?" shows only if the party heard something. This is our reading:
  - A hidden creature that moves is heard by each enemy within 30 ft of where the move ends who isn't Deafened and can't see it, if that enemy's **passive Perception** (10 + Perception bonus) is at least the hide total.
  - Hearing tells the listener's side the square ("👂 Rin hears something near F3."). It doesn't end hiding.
  - Each listener and each move is checked once; nothing is rolled.
  - Speaking aloud (a Verbal spell) already ends hiding.
- **Known squares.** `known: dict[str side, dict[str hider_id, Square]]` is per side. It is set at hide (the last-seen square), moved by noise, and cleared when the hider is found or stops hiding.
- **Attacking a hidden creature.**
  - Without a square: refused, "You can't see Goblin 2; guess a square with at=." Nothing is spent.
  - `attack(..., at="F3")` names a square. If the target is there, roll with the unseen Disadvantage. If not, the attack is spent and misses: "Kaito attacks F3: nothing there." The miss still ends Kaito's own hiding, because it was an attack roll.
  - `attack_square(srd, at, weapon, ...)` is for a guess at a square whose occupant is unknown. It resolves against whatever creature is there, or misses.
- **Hidden views (text):** `render_board_text(enc, names, viewer=None)`.
  - The public view draws each hidden creature as `" ? "` at the square the other side knows, if that square is free. A hidden enemy no one has heard isn't drawn.
  - The legend line is "? Kaito (hidden)" with no HP.
  - The Key gains "? last seen or heard".
  - `viewer=<id>` draws the viewer's own true square and HP, with "(hidden)".
  - Lit squares: the text board doesn't shade light. The legend lists "🔥 torch: Sora" or "🔥 torch at C3".
- **Teaching tips.** `teach(key) -> str` returns "💡 " + `TIPS[key]` the first time `key` comes up in an encounter, and "" afterward. The first note carrying each rule appends the tip. Keys and exact copy:
  - `cover`: "Walls and creatures between you and a target give it cover: half is +2 AC, three-quarters +5, total means you can't target it."
  - `unseen`: "Attacking something you can't see gives Disadvantage; attacking someone who can't see you gives Advantage."
  - `hide`: "To hide you need to be out of every enemy's sight (darkness, fog, or behind solid cover), then beat DC 15 with Stealth."
  - `spotted`: "The 2024 rules are unclear about when hiding ends. A common reading, used here: an enemy who sees you clearly, with no cover and not in dim light, finds you."
  - `heard`: "Hidden creatures can still be heard. Passive Perception (10 + your Perception bonus) tells you roughly where they moved."
  - `guess`: "You can attack a square you think a hidden creature is in, with Disadvantage. Guess wrong and the attack is wasted."
  - `dim`: "Dim light is lightly obscured: Perception checks to see into it have Disadvantage, and it's enough to stay hidden in, but not to hide in."
  - `darkvision`: "Darkvision sees darkness as dim light, and dim light as bright, out to its range. It can't see through fog."
  - `torch`: "A torch lights 20 feet brightly and 20 more dimly. Anyone carrying one is easy to see; drop it to slip away."

## Review Focus

1. **Corners and edges:**
   - A line along a wall's edge, or touching a wall's corner, doesn't block.
   - Diagonal wall gaps give the right cover both ways.
   - Total cover is symmetric.
   - (Task 2: `test_edges_and_corners_dont_block`, `test_symmetry_of_total_cover`)
2. **Light at boundaries:**
   - A torch behind a wall doesn't light the far side.
   - A carried torch moves with its carrier.
   - A dropped torch stays where it fell.
   - Darkvision's range is measured to the target's square.
   - Fog beats darkvision.
   - (Task 3: `test_walls_block_light`, `test_carried_light_moves`, `test_darkvision_range_edge`)
3. **Hidden state:**
   - Moving into bright view is spotted on that move.
   - A push into view reveals.
   - Dim light doesn't spot.
   - A hidden creature's move never updates the other side's "?" unless the move was heard.
   - (Task 5: `test_moving_into_view_reveals`, `test_push_reveals`, `test_dim_light_doesnt_spot`; Task 6: `test_unheard_move_keeps_old_spot`)
4. **The public view never leaks:** after any sequence of hidden moves, heard or not, the public text has no hidden token, no HP and nothing at the true square unless it is the known square. (Task 8: `test_public_view_never_leaks`, over a seeded random walk)
5. **Refusals spend nothing:**
   - hide with no spot;
   - an attack on a hidden target without `at`;
   - total cover;
   - `at` off the board or on a wall.
   - A wrong guess does spend the attack.
   - (Task 7: `test_guess_refusals_spend_nothing`, `test_wrong_guess_spends_the_attack`)

---

### Task 1: UTF-8 output on every platform

**Files:**
- Modify: `src/isekai_dm/cli.py` (`main()` starts with `_utf8_stdout()`)
- Test: `tests/test_cli.py` (append)

**Interfaces:** `_utf8_stdout() -> None` calls `sys.stdout.reconfigure(encoding="utf-8")` when stdout has `reconfigure`; it is a no-op otherwise.

- [ ] **Step 1: Write the failing test.** `test_main_survives_a_cp1252_stdout`: monkeypatch `sys.stdout` with `io.TextIOWrapper(io.BytesIO(), encoding="cp1252")`, run `main(["spells"])`, then decode the buffer as UTF-8 and check it contains "⚔️".
- [ ] **Step 2: Run → FAIL** with UnicodeEncodeError.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file and the full suite.
- [ ] **Step 5: Commit** — `fix: write UTF-8 output on every platform`

### Task 2: Line of sight and cover, with blockers

**Files:**
- Modify: `src/isekai_dm/combat/board.py`
- Test: `tests/test_cover.py`

**Interfaces:**
- `COVER = ("none", "half", "three-quarters", "total")`.
- `COVER_BONUS = {"none": 0, "half": 2, "three-quarters": 5}`.
- `@dataclass(frozen=True) class Cover: level: str; walls: tuple[Square, ...]; creatures: tuple[Square, ...]`.
- `segment_blocked(a, b, sq) -> bool`: the segment passes through the open interior of `sq`.
- `cover(board, from_sq, to_sq, *, creatures: frozenset[Square] = frozenset()) -> Cover`.
- `segment_squares(a: Square, b: Square) -> list[Square]`: the squares the center-to-center segment passes through, in order, ends excluded.
- `has_line_of_sight(board, from_sq, to_sq) -> bool`.

- [ ] **Step 1: Write failing tests:**
  - `test_open_field_no_cover`.
  - `test_wall_between_total`.
  - `test_half_cover_from_a_corner` (with `walls == (E4,)`).
  - `test_three_quarters`.
  - `test_edges_and_corners_dont_block`.
  - `test_symmetry_of_total_cover` (20 random layouts, fixed seed).
  - `test_creature_gives_half_at_most` (creatures named).
  - `test_adjacent_no_creature_cover`.
  - `test_segment_squares_diagonal`.
- [ ] **Steps 2–4.** Use a strict segment–open-box test (Liang–Barsky, interior only), with exact handling of corners; the tests pin it.
- [ ] **Step 5: Commit** — `feat: line of sight and cover on the battle board`

### Task 3: Light, senses and seeing

**Files:**
- Create: `src/isekai_dm/combat/sight.py`
- Modify:
  - `combat/board.py`: `Board.ambient: str = "bright"`; `board_from_layout(..., ambient="bright")`.
  - `combat/encounter.py`: `Encounter.lights: list[Light]`; `Encounter(..., lights=())`; `drop_light(srd) -> str` for the current combatant.
- Test: `tests/test_sight.py`

**Interfaces:**
- `@dataclass class Light: kind: str; bright: int; dim: int; carrier: str | None = None; square: Square | None = None`.
- `TORCH = ("torch", 20, 20)`; `torch(carrier=None, square=None) -> Light`.
- `light_source_square(enc, light) -> Square | None`: the carrier's square, or the light's own square.
- `light_at(enc, sq) -> str`, one of "bright", "dim", "darkness".
- `darkvision(srd, c) -> int`.
- `seen_level(enc, srd, observer_id, sq) -> str`: `light_at`, plus fog as "obscured", adjusted by the observer's darkvision within range.
- `can_see(enc, srd, observer_id, target_id, *, ignore_hiding=False) -> bool`.

- [ ] **Step 1: Write failing tests:**
  - `test_darkvision_values` (Rin, an Elf, 60; Goro, an Orc, 120; Mira, a Dwarf, 120; Kaito, a Human, 0; a Goblin Warrior 60).
  - `test_torch_radii` (20 ft bright, 40 ft dim, 45 ft at the ambient level).
  - `test_walls_block_light`.
  - `test_carried_light_moves`.
  - `test_dropped_torch_stays` (with the "drops the torch at" copy; a second drop in the same turn is refused).
  - `test_fog_blocks_everyone`.
  - `test_darkness_needs_darkvision`.
  - `test_darkvision_range_edge` (60 ft yes, 65 ft no).
  - `test_darkvision_upgrades_dim`.
  - `test_walls_block_sight`.
  - `test_blinded_sees_nothing`.
  - `test_seeing_out_of_fog_only_adjacent`.
  - `test_hiding_invisible_ignored_when_asked`.
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: light, darkvision and sight on the battle board`

### Task 4: Teaching tips, and cover and sight in attacks

**Files:**
- Create: `src/isekai_dm/combat/teaching.py` (`TIPS: dict[str, str]`, exact copy from Global Constraints; the `TeachingFeatures` mixin with `self.taught: set[str]` and `teach(key) -> str`).
- Modify:
  - `combat/movement.py`: `_geometry` adds `Geometry.cover: Cover`, `Geometry.advantage: tuple[str, ...]`, and `Geometry.unseen_disadvantage`.
  - `combat/encounter.py`: `attack()` passes the cover AC and the sight advantage and disadvantage. `cast()` refuses total cover and gives spell attacks the AC.
  - `combat/attack.py`: `character_attack` and `monster_attack` accept `cover_bonus: int = 0`.
  - `combat/spells.py`: `resolve_spell(..., cover_bonus: dict[str, int] | None = None)`.
- Test: `tests/test_board_cover_attacks.py`

- [ ] **Step 1: Write failing tests:**
  - `test_teach_once_per_encounter`.
  - `test_half_cover_adds_2_ac` (a 16 that would hit AC 15 misses at 17; the note names the wall; the cover tip appears once, on the first cover note only).
  - `test_creature_cover_note_names_creature`.
  - `test_total_cover_refused` (an attack and a Fire Bolt; nothing spent).
  - `test_unseen_target_disadvantage` (the target in fog).
  - `test_unseen_attacker_advantage` (the attacker in darkness; the target has no darkvision).
  - `test_invisible_not_doubled`.
  - `test_spell_attack_gets_cover`.
- [ ] **Steps 2–4.** All earlier tests keep passing.
- [ ] **Step 5: Commit** — `feat: cover, unseen attackers and teaching tips on the battle board`

### Task 5: Hide, Search and being spotted

**Files:**
- Modify:
  - `combat/movement.py`: a `StealthFeatures` mixin with:
    - `can_hide(c_id) -> tuple[bool, str]`;
    - `known: dict[str, dict[str, Square]]`;
    - `_reveal_hidden() -> list[str]`, called after `move`, `push` and turn start; its notes go into `MoveResult.notes` or the turn-start notes.
  - `combat/encounter.py`: `hide(srd, *, concealed: bool | None = None, bonus=False)`. `search()` gains Disadvantage when the hider's square is dim for the searcher (with the `dim` tip) and clears `known` when it succeeds.
- Test: `tests/test_board_stealth.py`

- [ ] **Step 1: Write failing tests:**
  - `test_hide_behind_a_wall` (Invisible; the enemy side's `known` is the last-seen square; the hide tip appears).
  - `test_hide_in_fog`.
  - `test_cant_hide_in_the_open` (copy; the action is unspent).
  - `test_cant_hide_carrying_a_lit_torch` (the torch tip; after `drop_light` and a step into darkness, hiding works).
  - `test_darkness_doesnt_hide_from_darkvision`.
  - `test_moving_into_view_reveals` ("👁️ Goblin Warrior spots Kaito." plus the spotted tip, which carries the "common reading" text).
  - `test_push_reveals`.
  - `test_dim_light_doesnt_spot`.
  - `test_turn_start_reveals`.
  - `test_search_dim_disadvantage`.
  - `test_search_clears_known`.
  - `test_off_board_hide_unchanged`.
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: hide, search and spotting on the battle board`

### Task 6: Noise

**Files:**
- Modify: `combat/movement.py` (`_listen(mover_id) -> list[str]` after a hidden creature's move; `passive_perception(srd, c) -> int`)
- Test: `tests/test_board_noise.py`

**Interfaces:** `passive_perception(srd, c)`:
- Characters: 10 + their Perception skill bonus.
- Monsters: 10 + `skills.perception` if present, else the Wisdom modifier. Where the monster data has `senses.passive_perception`, that value is used.

- [ ] **Step 1: Write failing tests:**
  - `test_heard_when_passive_meets_total` ("👂 Rin hears something near F3." plus the heard tip; the party's `known` is F3; the hider is still Invisible).
  - `test_not_heard_when_passive_below_total`.
  - `test_not_heard_beyond_30_ft`.
  - `test_deafened_doesnt_hear`.
  - `test_unheard_move_keeps_old_spot`.
  - `test_a_listener_who_can_see_spots_instead` (the spotting rule wins).
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: hearing hidden creatures on the battle board`

### Task 7: Attacking a square

**Files:**
- Modify: `combat/encounter.py` (`attack(..., at: str | None = None)`; `attack_square(srd, at, weapon, **kwargs) -> AttackOutcome`; monster attacks get the same `at` through `monster_attack_turn` or its equivalent)
- Test: `tests/test_board_guessing.py`

- [ ] **Step 1: Write failing tests:**
  - `test_hidden_target_needs_a_square` (refusal copy).
  - `test_right_guess_rolls_with_disadvantage` (plus the guess tip).
  - `test_wrong_guess_spends_the_attack` ("Kaito attacks F3: nothing there."; the attacker's own hiding ends).
  - `test_attack_square_finds_the_occupant`.
  - `test_attack_square_on_an_empty_square_misses`.
  - `test_guess_refusals_spend_nothing` (`at` off the board; `at` on a wall; `at` beyond range).
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: attacking a guessed square on the battle board`

### Task 8: Public and private board views

**Files:**
- Modify: `src/isekai_dm/present/board_text.py`
- Test: `tests/test_board_text.py` (append)

- [ ] **Step 1: Write failing tests:**
  - `test_public_view_shows_question_mark` (the exact row text; the legend "? Kaito (hidden)"; the Key "? last seen or heard").
  - `test_private_view_shows_true_square` (`viewer="Kaito"`: "Ka Kaito 24/24 HP (hidden)").
  - `test_heard_enemy_shows_question_mark`, `test_unheard_enemy_not_drawn`.
  - `test_torch_legend` (carried and dropped).
  - `test_public_view_never_leaks` (a seeded 30-step random walk by a hidden Kaito with goblins listening; after each step the public text shows no "Ka", no Kaito HP, and nothing at his true square unless that square is known).
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: hidden views on the text board`

### Task 9: `isekai-dm board --scene night` demo

**Files:**
- Modify: `src/isekai_dm/cli_board.py` (`night_demo(seed)`, `NIGHT_SEED`; the `board` subcommand gets `--scene {gate,night}`, defaulting to gate), `src/isekai_dm/cli.py`
- Test: `tests/test_cli.py` (append)

**Demo:**
- Board: a 12×8 temple courtyard at night, ambient "dim".
  - Walls: a broken colonnade and a shrine.
  - Darkness: the east third. Fog: a patch in the middle.
- Fighters:
  - Party: Kaito (the party 1 build), and Rin and Sora (the party 3 builds), level-up lines suppressed. Sora carries a torch.
  - Enemies: four Goblin Warriors (darkvision 60; Nimble Escape lets them Hide as a Bonus Action) and a Goblin archer.
- Behavior:
  - Kaito checks `can_hide` and hides with Cunning Action in the fog or behind a column, then Sneak Attacks from hiding.
  - Sora drops her torch once fighting starts, to light the ground in front of the party.
  - Goblins advance, hide in the dark when they can, and attack. The party guesses squares using what it heard.
  - The archer shoots, with cover and sight notes.
- Printing: each round prints the public board. After Kaito's first successful hide, print his private view once, headed "(only Kaito sees this)".

- [ ] **Step 1: Write the failing test** `test_night_demo_is_reproducible`: identical output twice. The output contains " ? ", "(only Kaito sees this)", "hides", "cover from", "👂", "💡", "spots" or "finds", "drops the torch", and "party wins" or "knocked out". `isekai-dm board` (gate) still passes.
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement.**
  - If monster Hide through Nimble Escape isn't supported yet, add it here, test-first (`test_goblin_nimble_escape_hide`), and ledger it.
  - Scan seeds 1–100 for both scenes with no errors (and all `classes` parties). Pick the lowest night seed that shows every needle and a party win; ledger the win rate.
- [ ] **Step 4: Run** the full suite, ruff, `isekai-dm board --scene night` and `isekai-dm board --scene night > night.txt` (the pipe check).
- [ ] **Step 5: Commit** — `feat: night stealth demo on the battle board`

## Not in this plan (ledger if touched)

- **Plan 3c:**
  - Spell area shapes and area spells, with Dex-save cover from the area's origin.
  - Fog Cloud, Darkness (magical: darkvision can't see through it, nonmagical light can't illuminate it) and Light, cast mid-fight and ending with concentration or duration.
  - Position-based feature ranges: Bardic Inspiration, Cutting Words, Divine Spark, Turn Undead, Preserve Life, Lay on Hands, Help, the Deflect redirect, Land's Aid, Dark One's Blessing within 10 ft, Distant Spell, Eldritch Spear.
- **Plan 3d:** the drawn image (light shading, the "?" and torch glow included), and Large+ creatures.
- **Later:**
  - Daylight, Faerie Fire, Silence, and Gust of Wind dispersing fog.
  - Lanterns and other light items.
  - Sneaking outside combat (sessions and the AI DM).

**Next plans:** 3c spell areas and battlefield magic · 3d board image · 4 Gifts library · 5 Discord shell, sessions, Postgres, admin · 6 AI DM · 7 Reincarnation flow · 8 Tournament · 9 AWS.
