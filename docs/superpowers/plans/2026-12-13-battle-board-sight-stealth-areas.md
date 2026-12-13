# Battle Board, Part 2: Sight, Cover, Stealth and Areas (Phase 1, Plan 3b) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The board decides what each creature can see and how much cover it has. Hiding and finding work from that, with a public "?" view and a private view for the hidden player. Area spells pick their own targets on the grid, and the class features waiting on positions get their ranges. Also: demo output no longer crashes on Windows when it goes to a file.

**Architecture:**
- Geometry stays pure in `combat/board.py`: line-of-sight and cover tracing, and area templates.
- A new `combat/sight.py` holds senses and `can_see`. It needs creatures, conditions and the SRD, so it's kept out of `board.py`.
- The Encounter mixins in `combat/movement.py` gain stealth and the area hooks. `attack()`, `cast()`, `hide()` and `search()` use them when there's a board.
- Board-less fights behave exactly as today.

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies.

**Spec:** Design doc "Discord D&D Isekai Bot — Design", https://claude.ai/artifact/RzzgTL2rVTUfQVR5mcD7hE: Play → "The battle board" (cover and spell areas), "Stealth", "The engine decides visibility", "Hidden means hidden", "When hiding ends". Rules: SRD 5.2.1 (Cover, Vision and Light, the Hide and Search actions, Areas of Effect, Unseen Attackers and Targets).

**This is part 2 of 3:**
- 3a (merged): grid, movement, reach, ranges.
- **3b (this plan).**
- 3c: the drawn image with cairo (tokens, rings, HP bars, the reach and threat overlays, the move arrow, spell areas, the faded "?"), and Large+ creatures taking 2×2 squares.

## Portfolio screenshot checklist (capture during the build)

- [ ] `isekai-dm board --scene night`: the public board with a "?" where Kaito hid, and Kaito's private view (Task 10)
- [ ] `isekai-dm board --scene night`: a Burning Hands cone catching two goblins, and a "half cover" note (Task 10)
- [ ] `pytest -q` all green (end of Task 10)

## Global Constraints

- **UTF-8 output.** Every `isekai-dm` command writes UTF-8 to stdout, whether it goes to a console, a pipe or a file. Windows' cp1252 must never crash it.
- **Line of sight and cover.** Cover is traced from the attacker's square to the target's square, with squares as unit cells:
  - Pick the attacker's corner that gives the target the least cover.
  - From that corner, draw a line to each of the 4 corners of the target's square. A line is **blocked** if it passes through the open interior of a wall square; touching only an edge or a corner doesn't block.
  - Count the blocked lines: 0 is no cover, 1–2 is **half cover**, 3 is **three-quarters cover**, 4 is **total cover**.
  - Creatures between them (alive, not the attacker or the target) give at most **half cover**. Count the same lines against their squares; any blocked line gives half cover if walls gave none.
  - Adjacent squares get no cover from creatures.
  - Line of sight exists unless there is total cover.
- **Cover effects (2024):**
  - Half cover: +2 to AC and Dexterity saves.
  - Three-quarters cover: +5 to AC and Dexterity saves.
  - Total cover: can't be targeted by an attack or a spell.
  - For a Dex save against an area, cover is traced from the area's origin square.
- **Vision.** `can_see(observer, target)` is False when any of these is true:
  - the observer is Blinded;
  - the target is Invisible (unless the check ignores the hiding Invisible; see Stealth);
  - total cover by walls (creatures don't block sight);
  - the target's square, or any square the center-to-center segment passes through, is **fog**;
  - the same, for **darkness**, unless the observer has darkvision reaching the target.
- **Darkvision.**
  - Characters: their species has a `darkvision-N` trait (Dwarf and Orc 120; Elf, Gnome, Dragonborn and Tiefling 60).
  - Monsters: `senses.darkvision` ("60 ft.").
  - Humans have none.
- **Unseen attackers and targets (2024):**
  - Attacking a target the attacker can't see: Disadvantage, "Disadvantage: Kaito can't see Goblin 1."
  - Attacking while the target can't see the attacker: Advantage, "Advantage: Goblin 1 can't see Kaito."
  - When the Invisible condition already gives one of these, it isn't added twice.
- **Hide on a board:**
  - Allowed only if every enemy who can act either can't see the hider or sees them only past three-quarters or total cover. Otherwise: "Kaito can't hide here: Goblin 1 can see Kaito clearly."
  - `hide()` takes its `concealed` flag from the board. Off the board, the caller still passes it.
  - Success records `last_seen` (the hider's square).
- **When hiding ends (the spec's reading).** After every move, push and turn start, a hidden creature is found if any enemy who can act can see it (ignoring the hiding Invisible) with no cover. Copy: "👁️ Goblin 1 spots Kaito." The Invisible condition and the hide total are removed.
  - The existing endings stay: an attack roll, or a spell with a Verbal component.
  - Search works as before, and also clears `last_seen`.
- **Hidden views (text):**
  - `render_board_text(enc, names, viewer=None)`. The public view draws a hidden party member as `" ? "` at `last_seen` (if that square is free), and the legend line is "? Kaito (hidden)" with no HP. A hidden enemy isn't drawn at all; noise-based "heard something" is left out.
  - `viewer=<id>` draws the viewer's own true position and HP, with "(hidden)" after the name.
  - The `Key:` line gains "? last seen" when a "?" is drawn.
- **Spell areas.** `SpellProfile.area: tuple[str, int] | None` is (shape, feet), parsed from the description: `N-foot Cone|Cube|Emanation|Line`, `N-foot-radius Sphere|Cylinder`, `N-foot-long, M-foot-wide Line`. Overrides go in `OVERRIDES`: Entangle is ("cube", 20); Gust of Wind is ("line", 60). Templates on the grid:
  - **Sphere or Cylinder** (point): every square within N feet of the aim square, counting a 5-ft diagonal.
  - **Emanation** (self): every square within N feet of the caster's square, except the caster's own.
  - **Cube from self:** N/5 squares deep, starting next to the caster, in the direction of `aim` (one of 8). An orthogonal cube is N/5 wide and centered on the caster's row or column. A diagonal cube is the N/5 × N/5 block whose corner is the diagonal neighbor.
  - **Cube at a point:** the N/5 × N/5 block covering the aim square, with offset `-(n-1)//2`, so the aim square is the top-left of the middle.
  - **Cone** (self): squares within N feet (Chebyshev, 5 ft per step) whose center lies within 26.57° (atan ½) of the direction from the caster's center to the aim square's center. The caster's own square is excluded. A 15-ft cone straight right covers 1 + 3 + 3 = 7 squares.
  - **Line** (self, 5 ft wide): squares whose center is within half a square of the ray from the caster's center toward the aim, and in front of the caster up to N feet.
  - Every template is clipped to the board, drops walls, and drops squares with total cover from the origin.
- **Area spells in `cast()` on a board:**
  - `aim: str | None` gives the point (range checked against `range_ft`; it needs line of sight) or the direction for self shapes. An Emanation needs no aim.
  - Targets are the living creatures in the area.
  - A spell whose text says "of your choice" takes `targets` as a subset that must lie in the area. For any other spell, `targets` must be empty: "Burning Hands affects every creature in its area; aim it with aim=."
  - Dex saves get the cover bonus from the origin.
  - Copy: "🔥 The Cone catches Goblin 1 and Goblin 2." uses 🔥 for any area. With nobody in the area: "The Cone catches no one."
- **Feature ranges on a board.** A refusal: "Goro is 70 ft away; Bardic Inspiration reaches 60 ft."
  - Bardic Inspiration: 60 ft.
  - Cutting Words: the Bard within 60 ft of the attacker, and able to see it.
  - Divine Spark: 30 ft. Turn Undead: each target within 30 ft. Preserve Life: each creature within 30 ft.
  - Lay on Hands: 5 ft.
  - Help: the enemy within 5 ft of the helper.
  - Deflect Attacks redirect: a creature within 5 ft of the Monk.
  - Land's Aid: the aim point within 60 ft, a 10-ft-radius Sphere. Targets of choice must be in the Sphere, and so must the healed creature.
  - Dark One's Blessing also triggers when someone else drops an enemy within 10 ft of the conscious Fiend Warlock.
  - Distant Spell: doubles `range_ft`; Touch becomes 30 ft.
  - Eldritch Spear: Eldritch Blast's range +30 × Warlock level.

## Review Focus

1. **Corners and edges:**
   - A line along a wall's edge, or touching a wall's corner, doesn't block.
   - Two diagonal walls with a gap between them give the right cover in both directions.
   - Cover is symmetric enough that an attacker can't shoot a target that couldn't shoot back past total cover.
   - (Task 2: `test_edges_and_corners_dont_block`, `test_symmetry_of_total_cover`)
2. **Hidden state:**
   - A hidden creature that moves into the open in front of an enemy is spotted on that move.
   - Being pushed into view reveals.
   - A hidden creature's "?" doesn't show its new square after it moves while hidden.
   - The public view never leaks a hidden creature's HP or true square.
   - (Task 5: `test_moving_into_view_reveals`, `test_push_reveals`; Task 6: `test_public_view_never_leaks`)
3. **Area templates at the board edge and next to walls:** a Cone aimed into a corner, a Sphere at the board's edge, a Line stopped by a wall. No out-of-bounds squares, no wall squares, and nothing behind total cover. (Task 7: `test_templates_clip_to_board_and_walls`)
4. **Area spells and choice:**
   - Careful Spell still protects allies inside an area.
   - An area that includes the caster's allies hits them (Burning Hands), but not the caster.
   - A target list for a non-choice spell is refused with nothing spent.
   - (Task 8: `test_area_hits_allies_not_caster`, `test_area_refusals_spend_nothing`, `test_careful_inside_area`)
5. **Feature ranges are checked before spending, everywhere:** each refusal leaves the action, the use and the Reaction unspent. (Task 9: `test_feature_range_refusals_spend_nothing`, parametrized over every feature)

---

### Task 1: UTF-8 output on every platform

**Files:**
- Modify: `src/isekai_dm/cli.py` (`main()` starts with `_utf8_stdout()`)
- Test: `tests/test_cli.py` (append)

**Interfaces:** `_utf8_stdout() -> None` calls `sys.stdout.reconfigure(encoding="utf-8")` when stdout has `reconfigure`. It is a no-op otherwise.

- [ ] **Step 1: Write the failing test.** `test_main_survives_a_cp1252_stdout`: monkeypatch `sys.stdout` with `io.TextIOWrapper(io.BytesIO(), encoding="cp1252")`, run `main(["spells"])`, then decode the buffer as UTF-8 and check it contains "⚔️".
- [ ] **Step 2: Run → FAIL** with UnicodeEncodeError.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file and the full suite.
- [ ] **Step 5: Commit** — `fix: write UTF-8 output on every platform`

### Task 2: Line of sight and cover

**Files:**
- Modify: `src/isekai_dm/combat/board.py`
- Test: `tests/test_cover.py`

**Interfaces:**
- `COVER = ("none", "half", "three-quarters", "total")`.
- `COVER_BONUS = {"none": 0, "half": 2, "three-quarters": 5}`.
- `segment_blocked(a: tuple[float, float], b: tuple[float, float], sq: Square) -> bool` is true when the segment passes through the open interior of `sq`.
- `cover(board, from_sq, to_sq, *, creatures: frozenset[Square] = frozenset()) -> str`.
- `has_line_of_sight(board, from_sq, to_sq) -> bool`: walls only, cover isn't "total".

- [ ] **Step 1: Write failing tests:**
  - `test_open_field_no_cover`.
  - `test_wall_between_total` (a solid wall row between them).
  - `test_half_cover_from_a_corner` (a wall square diagonally between, blocking 1–2 lines).
  - `test_three_quarters` (a layout that blocks 3 of 4 lines).
  - `test_edges_and_corners_dont_block`.
  - `test_symmetry_of_total_cover` (total one way means total the other way, on 20 random layouts with a fixed seed).
  - `test_creature_gives_half_at_most` (a creature in line gives half; a creature plus a wall stays at the wall's level).
  - `test_adjacent_no_creature_cover`.
- [ ] **Steps 2–4.** Use a precise, documented segment–open-box test (Liang–Barsky with a strict interior), with no float drift at exact corners. The tests pin it.
- [ ] **Step 5: Commit** — `feat: line of sight and cover on the battle board`

### Task 3: Senses and seeing

**Files:**
- Create: `src/isekai_dm/combat/sight.py`
- Test: `tests/test_sight.py`

**Interfaces:**
- `darkvision(srd, c) -> int` in feet; 0 for none.
- `can_see(enc, observer_id, target_id, *, ignore_hiding: bool = False) -> bool`. `ignore_hiding` treats the Invisible condition from Hide (the target is in `enc.hide_totals`) as not there.
- `obscured_between(board, a: Square, b: Square) -> list[Square]`: the fog and darkness squares the center-to-center segment passes through, plus `b`'s own square.

- [ ] **Step 1: Write failing tests:**
  - `test_darkvision_values` (Rin, an Elf, 60; Goro, an Orc, 120; Mira, a Dwarf, 120; Kaito, a Human, 0; a goblin 60).
  - `test_fog_blocks_everyone`.
  - `test_darkness_blocks_without_darkvision` (Kaito can't see into darkness; Rin can within 60 ft; at 65 ft she can't).
  - `test_walls_block_sight`.
  - `test_blinded_sees_nothing`.
  - `test_hiding_invisible_ignored_when_asked`.
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: senses and sight on the battle board`

### Task 4: Cover and sight in attacks and spell targeting

**Files:**
- Modify:
  - `combat/movement.py` (`_geometry` adds cover and sight: `Geometry.cover: str`, `Geometry.advantage: tuple[str, ...]`).
  - `combat/encounter.py` (`attack()` passes the cover AC bonus and the sight Advantage/Disadvantage; `cast()` refuses total cover and gives spell attacks the AC bonus).
  - `combat/attack.py` (`character_attack` and `monster_attack` accept `cover_bonus: int = 0`, added to the target's AC for that roll).
  - `combat/spells.py` (`resolve_spell(..., cover_bonus: dict[str, int] = {})` for spell attacks).
- Test: `tests/test_board_cover_attacks.py`

**Copy:**
- A note on the attack or outcome: "Goblin 1 has half cover: +2 AC." or "…three-quarters cover: +5 AC."
- Refusal: "Goblin 1 has total cover from Kaito."

- [ ] **Step 1: Write failing tests:**
  - `test_half_cover_adds_2_ac` (a roll of 16 that would hit AC 15 misses at 17).
  - `test_total_cover_refused` (attack and Fire Bolt; nothing spent).
  - `test_unseen_target_disadvantage` (the target in fog).
  - `test_unseen_attacker_advantage` (the attacker in darkness, the target without darkvision).
  - `test_invisible_not_doubled`.
  - `test_spell_attack_gets_cover`.
- [ ] **Steps 2–4.** All earlier tests keep passing.
- [ ] **Step 5: Commit** — `feat: cover and unseen attackers on the battle board`

### Task 5: Hide and Search on the board

**Files:**
- Modify: `combat/movement.py` (a `StealthFeatures` mixin: `hiding_check(c_id) -> str | None`, `can_hide(c_id) -> tuple[bool, str]`, `_reveal_hidden() -> list[str]`), `combat/encounter.py` (`hide(srd, *, concealed: bool | None = None, bonus=False)`; `last_seen: dict[str, Square]`; reveal after moves, pushes and turn starts), `combat/movement.py` (`MoveResult.notes` include reveals).
- Test: `tests/test_board_stealth.py`

**Copy:**
- `can_hide` returns (True, "Kaito can hide here.") or (False, "Kaito can't hide here: Goblin 1 can see Kaito clearly.").
- `hide` on a board with no spot raises that False text as `ActionError`, with nothing spent.

- [ ] **Step 1: Write failing tests:**
  - `test_hide_behind_a_wall` (success with `FixedRng`; Invisible; `last_seen` set).
  - `test_hide_in_fog`.
  - `test_cant_hide_in_the_open` (copy; the action is unspent).
  - `test_darkness_doesnt_hide_from_darkvision` (goblins have darkvision 60).
  - `test_moving_into_view_reveals` ("👁️ Goblin Warrior spots Kaito." in the move's notes).
  - `test_push_reveals`.
  - `test_turn_start_reveals` (a goblin walks around the wall on its turn).
  - `test_search_clears_last_seen`.
  - `test_off_board_hide_unchanged`.
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: hide and search on the battle board`

### Task 6: Public and private board views

**Files:**
- Modify: `src/isekai_dm/present/board_text.py`
- Test: `tests/test_board_text.py` (append)

- [ ] **Step 1: Write failing tests:**
  - `test_public_view_shows_question_mark` (exact row text with `" ? "` at `last_seen`; the legend "? Kaito (hidden)"; the key "? last seen").
  - `test_private_view_shows_true_square` (`viewer="Kaito"`: the true square drawn "Ka", "Ka Kaito 24/24 HP (hidden)").
  - `test_public_view_never_leaks`: after a hidden move, the public text has no "Ka" token, no Kaito HP and nothing at the new square.
  - `test_hidden_enemy_not_drawn`.
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: hidden views on the text board`

### Task 7: Area shapes and templates

**Files:**
- Modify: `srd/spell_profiles.py` (`SpellProfile.area`, parsing, overrides), `combat/board.py` (`area_squares(board, shape: str, size: int, origin: Square, aim: Square | None, *, from_self: bool) -> frozenset[Square]`)
- Test: `tests/test_areas.py`

- [ ] **Step 1: Write failing tests:**
  - `test_area_parsing`: Burning Hands ("cone", 15); Thunderwave ("cube", 15); Shatter ("sphere", 10); Sleep ("sphere", 5); Lightning Bolt ("line", 100); Spirit Guardians ("emanation", 15); Fog Cloud ("sphere", 20); Entangle ("cube", 20); Fire Bolt None. At least 38 of the level 0–3 spells with a shape word parse; print the count with `-s`.
  - `test_cone_15_right` (exactly the 7 squares from Global Constraints, from D4 toward H4).
  - `test_cube_15_from_self` (orthogonal 3×3 in front; diagonal 3×3 off the corner).
  - `test_sphere_10_at_point` (the 5×5 block).
  - `test_line_100_stops_at_board_edge`.
  - `test_emanation_excludes_caster`.
  - `test_templates_clip_to_board_and_walls` (a cone into a corner; a sphere at the edge; a line stopped by a wall: no squares past it).
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: spell area templates on the battle board`

### Task 8: Area spells in a fight

**Files:**
- Modify:
  - `combat/encounter.py`: `cast(..., aim: str | None = None)` with area targeting, the range and line-of-sight check for the aim point, and the "of your choice" subset rule.
  - `combat/spells.py`: `resolve_spell(..., save_bonus: dict[str, int] = {})` for Dex-save cover.
  - `combat/combatant.py`: `combatant_save(..., flat_bonus: int = 0, bonus_reason: str = "")`, which adds the bonus to the total and the reason to `reasons`.
  - `combat/druid.py`: `lands_aid(srd, target_ids, heal_id, *, aim: str | None = None)`; on a board, `aim` is required.
- Test: `tests/test_board_area_spells.py`

- [ ] **Step 1: Write failing tests:**
  - `test_burning_hands_cone_targets` (two goblins in the cone and one outside; the copy line "🔥 The Cone catches Goblin Warrior and Goblin Warrior.", or with display names if the test passes them).
  - `test_area_hits_allies_not_caster`.
  - `test_careful_inside_area`.
  - `test_sleep_of_your_choice_subset` (targets outside the area are refused).
  - `test_aim_out_of_range_or_unseen_refused`.
  - `test_dex_save_cover_from_origin` (+2 "half cover" on a Burning Hands save behind a corner).
  - `test_area_refusals_spend_nothing` (no aim; targets given for Burning Hands; aim on a wall).
  - `test_lands_aid_sphere_on_board`.
  - `test_off_board_area_unchanged`.
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: area spells on the battle board`

### Task 9: Position-based class features

**Files:**
- Modify:
  - `combat/bard.py`, `combat/cleric.py`, `combat/paladin.py` (Lay on Hands), `combat/encounter.py` (Help; Distant Spell and Eldritch Spear in `cast()`).
  - `combat/monk.py` (the Deflect redirect).
  - `combat/warlock.py` (Dark One's Blessing within 10 ft).
  - `combat/movement.py`: `_within(srd, a_id, b_id, feet, feature: str) -> None`, which raises the range copy on a board and is a no-op off a board.
- Test: `tests/test_board_feature_ranges.py`

- [ ] **Step 1: Write failing tests:**
  - `test_feature_range_refusals_spend_nothing`, parametrized over Bardic Inspiration (65 ft), Cutting Words (65 ft), Divine Spark (35 ft), Turn Undead (35 ft), Preserve Life (35 ft), Lay on Hands (10 ft), Help (enemy 10 ft from the helper) and the Deflect redirect (10 ft). Each checks the copy and that nothing is spent.
  - `test_dark_ones_blessing_for_an_allys_kill_within_10_ft` (and not at 15 ft).
  - `test_distant_spell_doubles_range` (monkeypatch the distance as in 3a; Touch becomes 30 ft).
  - `test_eldritch_spear_range` (Warlock 3: 120 + 90 = 210 ft).
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: class feature ranges on the battle board`

### Task 10: `isekai-dm board --scene night` demo

**Files:**
- Modify: `src/isekai_dm/cli_board.py` (`night_demo(seed)`, `NIGHT_SEED`; the `board` subcommand gets `--scene {gate,night}`, defaulting to gate), `src/isekai_dm/cli.py`
- Test: `tests/test_cli.py` (append)

**Demo:**
- Board: a 12×8 temple courtyard at night.
  - Walls: a broken colonnade and a shrine.
  - Darkness: the east half. Fog: a patch in the middle.
- Fighters:
  - Party: Kaito (the party 1 build), and Rin and Sora (the party 3 builds), level-up lines suppressed.
  - Enemies: four Goblin Warriors (darkvision 60) and a Goblin archer.
- Behavior:
  - Kaito uses `can_hide` and hides as a Bonus Action (Cunning Action) in the fog or behind a column, then Sneak Attacks from hiding.
  - Rin aims Burning Hands (a Cone) where it catches at least two goblins, otherwise Fire Bolt.
  - Sora casts Sacred Flame, noting cover on the Dex save, or heals.
  - Goblins advance and attack; the archer shoots, with cover and sight notes.
- Printing: each round prints the public board. After Kaito's first successful hide, print his private view once, headed "(only Kaito sees this)".
- At least one spot ("👁️") or one Search must show.

- [ ] **Step 1: Write the failing test** `test_night_demo_is_reproducible`: identical output twice. The output contains " ? ", "(only Kaito sees this)", "hides", "🔥 The Cone catches", "cover", and "party wins" or "knocked out". `isekai-dm board` (gate) still passes its own test.
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement.** Scan seeds 1–100 for both scenes with no errors (and all `classes` parties). Pick the lowest night seed that shows every needle and a party win; ledger the win rate.
- [ ] **Step 4: Run** the full suite, ruff, `isekai-dm board --scene night` and `isekai-dm board --scene night | Out-File night.txt`. The last one is a Windows-style pipe check; on Linux, `> night.txt`.
- [ ] **Step 5: Commit** — `feat: night stealth demo on the battle board`

## Not in this plan (ledger if touched)

- The drawn image and its overlays, and Large+ creatures on 2×2 squares: Plan 3c.
- Noise and "heard something" for hidden enemies; passive Perception against moving hidden creatures; group sneaking outside combat: the AI DM and sessions plans.
- Light sources and dim light (lightly obscured); spells that create darkness or fog during a fight (the layout gives these squares for now).
- "A creature you can see" requirements on spell targets, beyond total cover.

**Next plans:** 3c board image · 4 Gifts library · 5 Discord shell, sessions, Postgres, admin · 6 AI DM · 7 Reincarnation flow · 8 Tournament · 9 AWS.
