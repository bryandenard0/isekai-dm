# Battle Board, Part 1: Grid and Movement (Phase 1, Plan 3a) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fights get a real square grid: positions, movement with path costs, opportunity attacks, reach and ranges worked out from the board, forced movement, and the `/board text` view.

**Architecture:**
- A new `combat/board.py` holds the grid: squares, terrain, layout validation and pathfinding. It is pure data, with no Encounter imports.
- `Encounter` takes an optional `board`. A new mixin `combat/movement.py` adds `move`, opportunity attacks and geometry helpers.
- `attack()`, `cast()` and the features that care about distance derive `within_5ft`, reach, range and adjacency from the board when there is one.
- Board-less encounters behave exactly as today. Every existing test keeps passing.
- `present/board_text.py` draws the text grid.

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies (`heapq` for pathfinding).

**Spec:** Design doc "Discord D&D Isekai Bot — Design", https://claude.ai/artifact/RzzgTL2rVTUfQVR5mcD7hE, section Play → "The battle board" and Combat calls under "Calls made by Claude". Rules: SRD 5.2.1 (movement, opportunity attacks, ranged attacks, reach, Push mastery).

**This is part 1 of 3:**
- **3a (this plan):** grid, movement, reach, ranges, forced movement, text board.
- **3b:** line of sight, cover, obscurement and darkvision; Hide and Search on the board and the hidden "?" views; spell areas (cone, cube, sphere, line, emanation); the position-based class features waiting on positions (Dark One's Blessing within 10 ft, the 30 ft and 60 ft feature ranges, Distant Spell, Eldritch Spear).
- **3c:** the drawn board image with cairo: tokens, rings, the turn glow, HP bars, the blue reach and red threat overlays, the dashed move arrow, and spell areas.

## Portfolio screenshot checklist (capture during the build)

- [ ] `isekai-dm board`: the text board with terrain, a move warning that offers an opportunity attack, a long-range shot (Task 8)
- [ ] `pytest -q` all green (end of Task 8)

## Global Constraints

- **Grid (spec):**
  - Square grid of 5-foot squares, 8×8 up to 12×12. Columns are letters `A`–`L` left to right; rows are numbers `1`–`12` top to bottom. Square names look like `E5`, accepted case-insensitively.
  - A diagonal step costs 5 feet (2024 rules). Distance between squares is `5 × max(|Δcol|, |Δrow|)`.
- **Terrain kinds:**
  - `wall` blocks movement.
  - `rubble` and `water` are difficult terrain: each square entered costs 10 feet.
  - `darkness` and `fog` are stored now and used for sight in 3b; they cost normal movement.
  - A square has at most one kind.
- **Layout (what the AI describes when a fight starts).** A dict:

  ```python
  {"size": [10, 8],                                   # width, height: each 8–12
   "terrain": {"wall": ["C3", "C4"], "rubble": ["E5"], "water": [], "darkness": [], "fog": []},
   "positions": {"goblin-1": "H2", "goblin-2": "H6"},  # enemies (any combatant may be placed here)
   "party_start": ["A3", "A4", "A5", "B4"]}            # party members not in `positions`, in combatant order
  ```

  - Validation raises `BoardError(ValueError)` with a message naming the problem, and nothing is built. Errors:
    - size out of range;
    - a malformed or off-board square;
    - an unknown terrain kind;
    - a square given two terrain kinds;
    - a position on a wall or on another position;
    - an unknown combatant id;
    - a combatant with no square;
    - too few `party_start` squares.
  - Every square goes through `parse_square`.
- **One creature, one square** for every size in this plan. Large and bigger creatures taking 2×2 squares are left to the image plan, 3c.
- **Movement:**
  - A move goes along the cheapest path.
  - Walls and enemy-occupied squares can't be entered. Allies' squares can be passed through, but nobody ends on an occupied square.
  - A diagonal step between two orthogonal walls (corner-cutting) is not allowed.
  - Cost comes out of `TurnState.movement`. A move costing more than what's left is refused, and nothing moves.
  - A move sets `TurnState.moved = True`.
  - Incapacitated creatures, or any creature whose effective speed is 0, can't move.
- **Opportunity attacks (2024):**
  - A creature provokes when a step takes it from inside an enemy's reach to outside it.
  - It doesn't provoke if it Disengaged, or if that enemy has no Reaction, is Incapacitated or is dead.
  - Each enemy provokes at most once per move.
  - A move without `confirm=True` that would provoke doesn't happen; it returns the warning.
  - With `confirm=True`:
    - Monsters' opportunity attacks are rolled at once, using the monster's first melee attack action.
    - Characters' opportunity attacks become offers that the caller can take with `take_opportunity` until the next `move`, action or turn end.
    - If an opportunity attack drops the mover to 0 HP, the mover stops in the square it was leaving.
- **Reach and range:**
  - Melee reach is 5 ft, or 10 ft with the Reach property. Monster melee reach and ranged ranges come from the action text: `reach N ft.` and `range N/M ft.`.
  - Ranged and thrown weapons use `range` or `throw_range` {normal, long}. Past normal range is Disadvantage; past long range is refused.
  - A ranged attack while a conscious, non-Incapacitated enemy is within 5 ft of the attacker has Disadvantage.
  - On a board, `within_5ft` and `ally_adjacent` are derived. A caller passing a value that contradicts the board gets `ActionError`, and nothing is spent.
- **Spell range:** spell profiles gain `range_ft: int | None`:
  - `"N feet"` gives N.
  - `"Touch"` gives 5.
  - `"Self"` gives 0 (the caster, or an area from the caster; area targeting is 3b, so 3a doesn't range-check Self spells).
  - `"Sight"`, `"Unlimited"`, miles and `"Special"` give `None` (no check).
  - A trailing `Component: …` in the data is ignored.
  - On a board, a target farther than `range_ft` raises `SpellError`, and nothing is spent.
- **Forced movement:**
  - Push mastery, Repelling Blast and the Open Hand push actually move the target on a board, straight away from the attacker, square by square.
  - The push stops at a wall, an occupied square or the board edge.
  - Off the board, the current note stays.
- **Copy:**
  - A move: "🏃 Kaito moves to E5 (15 ft, 15 ft left)."
  - Difficult terrain: when the path crosses it, add the note "Difficult terrain costs double."
  - The warning: "⚠️ Moving to E5 leaves Goblin 1's reach, so it can make an opportunity attack. Move anyway, or Disengage first?" Several enemies are joined: "Goblin 1's and Goblin 2's reach … they can make opportunity attacks".
  - Refusals:
    - "E5 is a wall."
    - "E5 is taken by Goblin 1."
    - "There's no path to E5."
    - "E5 is 40 ft away by the shortest path; Kaito has 30 ft of movement left."
    - "Kaito can't move right now (speed 0)."
  - Reach: "Goblin 1 is 15 ft away; the Katana reaches 5 ft."
  - Range: "Goblin 1 is 400 ft away, past the Shortbow's long range (320 ft)."
  - Disadvantage reasons: "Disadvantage: Goblin 1 is past the Shortbow's normal range (80 ft)." / "Disadvantage: an enemy is within 5 feet of Kaito."
  - Spell range refusal: "Goblin 1 is 130 ft away, out of Fire Bolt's range (120 ft)."
  - Push: "Goblin 1 is pushed to F6." / "Goblin 1 is pushed but can't move (a wall)."

## Review Focus

1. **Path cost beats straight-line distance:**
   - A move around walls or enemies costs the detour, not the straight-line distance.
   - A move past the movement left is refused, with nothing moved and nothing spent.
   - Moving through an ally works; ending on an ally doesn't.
   - (Task 3: `test_detour_cost`, `test_through_ally_not_onto`)
2. **Opportunity attack bookkeeping:**
   - Disengage prevents them.
   - An enemy without its Reaction, or one that is Incapacitated, doesn't provoke.
   - The same enemy provokes at most once per move.
   - A mover dropped to 0 stops where it was leaving.
   - Offers expire.
   - (Task 4: `test_oa_edge_cases`)
3. **Board-less encounters keep working with explicit flags:** all current tests pass unchanged. With a board, contradicting flags are refused and nothing is spent. (Task 5: `test_contradicting_flags_refused`)
4. **A malformed layout from the AI fails loudly:**
   - Bad names ("Z9", "E13", "5E"), overlaps, unknown ids, size 7 or 13, missing positions, too few starts.
   - Each raises `BoardError` naming the problem.
   - (Task 1: `test_layout_errors`)
5. **Ranges:**
   - Long range gives Disadvantage; past long range is refused with nothing spent.
   - Thrown melee weapons use `throw_range`. Monster ranged actions use the parsed range.
   - Spells out of range are refused. Touch needs 5 ft.
   - (Task 5: `test_weapon_ranges`; Task 6: `test_spell_range`)

---

### Task 1: The board model and layout validation

**Files:**
- Create: `src/isekai_dm/combat/board.py`
- Test: `tests/test_board.py`

**Interfaces:**
- Produces:
  - `BoardError(ValueError)`.
  - `Square(col: int, row: int)`: a frozen dataclass, 0-based. `str()` gives "E5".
  - `TERRAIN = ("wall", "rubble", "water", "darkness", "fog")`; `DIFFICULT = ("rubble", "water")`; `MIN_SIZE, MAX_SIZE = 8, 12`.
  - `Board(width: int, height: int, terrain: dict[Square, str], positions: dict[str, Square])`, with:
    - `square(text: str) -> Square` (parse and bounds-check; raises `BoardError`);
    - `in_bounds(sq) -> bool`;
    - `terrain_at(sq) -> str | None`;
    - `occupant(sq) -> str | None`;
    - `distance(a: Square, b: Square) -> int` (feet);
    - `distance_between(id_a: str, id_b: str) -> int`.
  - `board_from_layout(layout: dict, combatants: list[Combatant]) -> Board`.

- [ ] **Step 1: Write failing tests:**
  - `test_square_names`: "e5" gives `Square(4, 4)` and back to "E5"; "L12" is fine on 12×12.
  - `test_distance`: A1 to C2 is 10; A1 to A1 is 0; a diagonal counts 5 per step.
  - `test_layout_builds`: walls, rubble, positions and party placement in combatant order. Uses the `fight` helper's combatants: `from_character(kaito)` and two `from_monster` goblins.
  - `test_layout_errors` is parametrized, with `match` on each message:
    - size [7, 8]: "8 to 12";
    - "Z9": "Z9";
    - "E13": "E13";
    - "5E": "5E";
    - a wall and rubble on the same square: "two terrain";
    - "lava": "lava";
    - a goblin on a wall: "wall";
    - two creatures on one square: "already";
    - unknown id "orc-9": "orc-9";
    - a goblin with no position: "goblin-2";
    - too few starts: "party_start".
- [ ] **Step 2: Run, expect failures.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file and the full suite.
- [ ] **Step 5: Commit** — `feat: battle board model and layout validation`

### Task 2: Pathfinding

**Files:**
- Modify: `src/isekai_dm/combat/board.py`
- Test: `tests/test_board.py` (append)

**Interfaces:**
- Produces:
  - `step_cost(board, sq) -> int`: 5, or 10 on difficult terrain.
  - `neighbors(board, sq) -> list[Square]`: 8-way, in bounds, no walls, no corner-cutting between two orthogonal walls.
  - `shortest_path(board, start, goal, *, blocked: frozenset[Square]) -> tuple[int, tuple[Square, ...]] | None`. Dijkstra with `heapq`. Ties are broken by fewer steps, then by row-major order, so results are deterministic. The path excludes `start` and includes `goal`. `blocked` holds enemy squares.
  - `reachable(board, start, budget, *, blocked, occupied) -> dict[Square, int]`: every square that can be reached within `budget` where the mover may end (not `occupied`). It's for the 3c overlays and the move hints.

- [ ] **Step 1: Write failing tests:**
  - `test_straight_and_diagonal_cost`.
  - `test_rubble_costs_double`.
  - `test_walls_force_a_detour`: a wall line with one gap. The cost equals the detour.
  - `test_no_corner_cutting`.
  - `test_enemy_squares_block`.
  - `test_no_path` (fully walled in) gives `None`.
  - `test_reachable_respects_budget_and_occupied`.
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: battle board pathfinding`

### Task 3: Positions and movement in an Encounter

**Files:**
- Create: `src/isekai_dm/combat/movement.py` (`MovementFeatures` mixin, `MoveResult`)
- Modify: `combat/encounter.py` (`Encounter(..., board: Board | None = None)`; `ClassFeatures` or `Encounter` gains the mixin)
- Test: `tests/test_movement.py`; `tests/helpers.py` gains `board_fight(srd, hero, after, layout, allies=(), monsters=None)`. It builds `Encounter(..., board=board_from_layout(...))` with the hero first, like `fight`.

**Interfaces:**
- Produces:
  - `MoveResult(moved: bool, path: tuple[str, ...], cost: int, left: int, provoked: tuple[str, ...], attacks: tuple[CombatAttack, ...], offers: tuple[str, ...], notes: tuple[str, ...])`.
  - `Encounter.move(srd, to: str, *, combatant_id: str | None = None, confirm: bool = False) -> MoveResult`. It moves the current combatant unless `combatant_id` is given. Moving someone else outside their turn is refused, except for forced movement (Task 5).
  - `Encounter.position(combatant_id) -> str | None`.
  - Raises `ActionError` with the refusal copy.
- Dead creatures keep their square, and it can't be entered; corpses aren't moved. Ledger it.

- [ ] **Step 1: Write failing tests:**
  - `test_move_and_copy` (one result line equals the move copy; the budget goes down; `turns[...].moved`).
  - `test_detour_cost`.
  - `test_through_ally_not_onto`.
  - `test_refusals_move_nothing` (wall, taken, no path, too far, speed 0 when Grappled).
  - `test_dash_adds_movement` (Dash, then a 50 ft move on an 8×12 board).
  - `test_steady_aim_after_move_refused` (Rogue; Steady Aim needs `moved` False).
  - `test_no_board_no_move`: `move` without a board raises `ActionError("This fight has no board.")`.
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: movement on the battle board`

### Task 4: Opportunity attacks

**Files:**
- Modify: `combat/movement.py`, `combat/encounter.py` (offers expire on `use()` of an action/bonus action and at `end_turn`)
- Test: `tests/test_opportunity_attacks.py`

**Interfaces:**
- Produces:
  - `Encounter.take_opportunity(srd, reactor_id: str, weapon: str) -> CombatAttack`. It needs a live offer and the reactor's Reaction, and is resolved as a melee attack with `reaction=True` and `within_5ft=True`.
  - `Encounter.offers: dict[str, str]` (reactor id → mover id).
  - `MoveResult.provoked`, `attacks` and `offers` are filled in.
  - A monster's opportunity attack uses its first action whose text says "Melee".

- [ ] **Step 1: Write failing tests:**
  - `test_warning_without_confirm` (exact warning copy; nothing moved; nothing spent).
  - `test_monster_oa_rolled_on_confirm` (`FixedRng`: a goblin Scimitar hit; HP down; mover ends at the target).
  - `test_character_oa_offer` (a goblin moves away from Goro; Goro's offer; `take_opportunity` hits; a second call → "no opportunity").
  - `test_disengage_prevents`.
  - `test_oa_edge_cases` (parametrized):
    - an enemy with no Reaction;
    - an Incapacitated enemy;
    - leaving and re-entering and leaving the same enemy's reach in one move → one attack;
    - the mover dropped to 0 stops in the square before it would leave reach;
    - an offer expires after the mover's next action.
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: opportunity attacks on the battle board`

### Task 5: Reach, ranges and adjacency from the board

**Files:**
- Modify:
  - `combat/movement.py`: `reach_of(srd, c, weapon) -> int`; `weapon_range(srd, c, weapon, *, thrown: bool) -> tuple[int, int] | None`; `_geometry(srd, attacker, target, weapon, ranged) -> Geometry`.
  - `combat/encounter.py`: `attack()` parameters become `within_5ft: bool | None = None`, `ranged: bool | None = None`, `ally_adjacent: bool | None = None`. Without a board, `within_5ft` and `ranged` are still required: `None` raises `ActionError("Say whether the attack is ranged and within 5 feet (no board).")`.
  - `combat/conditions.py`: `attack_context(..., disadvantage_from=())`.
  - `combat/class_features.py`: Cleave's second target must be within 5 ft of the first target and within reach. Push mastery moves the target.
  - `combat/monk.py`: the Open Hand push moves up to 15 ft.
  - `combat/spells.py`: Repelling Blast moves the target on a board.
- Test: `tests/test_board_attacks.py`

**Interfaces:**
- Produces:
  - `Geometry(distance: int, within_5ft: bool, ranged: bool, ally_adjacent: bool, disadvantage: tuple[str, ...])`.
  - `Encounter.push(target_id, away_from_id, feet) -> str`, which returns the push copy.
  - Monster reach and range come from parsing the action `desc` (`reach (\d+) ft\.` and `range (\d+)/(\d+) ft\.`). For "Melee or Ranged", `ranged` picks which.

- [ ] **Step 1: Write failing tests:**
  - `test_melee_needs_reach` (Katana at 15 ft → reach copy, action unspent; a Glaive reaches 10).
  - `test_weapon_ranges` (Shortbow at 100 ft → Disadvantage reason, at 400 → refused; a thrown Dagger uses 20/60; a goblin Shortbow 80/320).
  - `test_threatened_ranged_disadvantage`.
  - `test_derived_flags` (a prone target adjacent gives Advantage; Sneak Attack `ally_adjacent` from an ally next to the target).
  - `test_contradicting_flags_refused`.
  - `test_cleave_needs_adjacent_second_target`.
  - `test_push_mastery_moves_the_target` and `test_push_stops_at_a_wall`.
  - `test_repelling_blast_moves_on_board`.
  - `test_no_board_requires_flags`.
- [ ] **Steps 2–4.** All existing tests must still pass unchanged, since they pass explicit flags without a board.
- [ ] **Step 5: Commit** — `feat: reach, ranges and forced movement from the battle board`

### Task 6: Spell range on the board

**Files:**
- Modify:
  - `srd/spell_profiles.py`: `SpellProfile.range_ft: int | None`, parsed as in Global Constraints.
  - `combat/encounter.py`: `cast` checks each target's distance when there is a board; `within_5ft` for spell attacks is derived from the board.
- Test: `tests/test_spell_range.py`

- [ ] **Step 1: Write failing tests:**
  - `test_range_parsing` (Fire Bolt 120, Cure Wounds 5, Burning Hands 0, Hold Person 60, a "1 mile" spell None, "60 feet Component: V" 60).
  - `test_spell_range`:
    - Fire Bolt at 130 ft → SpellError copy, no slot or action spent;
    - Cure Wounds at 10 ft → refused; at 5 ft → works;
    - Magic Missile on a target at 115 ft and another at 125 ft → refused;
    - a Self spell isn't range-checked.
  - `test_spell_attack_threatened`: Fire Bolt with an enemy adjacent has Disadvantage on a board.
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: spell ranges on the battle board`

### Task 7: The text board

**Files:**
- Create: `src/isekai_dm/present/board_text.py`
- Test: `tests/test_board_text.py`

**Interfaces:**
- `token_labels(enc) -> dict[str, str]`:
  - Party members get the first two letters of the name, title-case ("Ka"). If two collide, the second letter becomes the next unused letter of the name.
  - Monsters get a lowercase first letter of the monster name plus a running number by monster kind ("g1", "g2", "b1").
- `render_board_text(enc, names: dict[str, str]) -> str`:
  - A header row of column letters.
  - Each row: a right-aligned row number, then 3-character cells. Empty is `" · "`; wall `"███"`; rubble `" ▒ "`; water `" ≈ "`; darkness `" ▓ "`; fog `" ░ "`; a creature's label padded to 3 (`"Ka "`, `"g1 "`). A dead creature is `" ✝ "`.
  - Then a legend:
    - One line per creature: `"Ka Kaito 12/12 HP"`, and a dead creature reads `"g1 Goblin 1 (dead)"`.
    - A key line: `"Key: ███ wall · ▒ rubble · ≈ water · ▓ darkness · ░ fog"` (only kinds present).
    - `"Turn: Kaito (25 ft of movement left)"`.

- [ ] **Step 1: Write failing tests:** `test_render_small_board` compares an exact 8×8 rendering with walls, rubble, two goblins and Kaito, as a literal multi-line string. Plus `test_label_collisions` and `test_dead_marker`.
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: text battle board`

### Task 8: `isekai-dm board` demo

**Files:**
- Create: `src/isekai_dm/cli_board.py` (`board_demo(seed)`, `BOARD_SEED`)
- Modify: `src/isekai_dm/cli.py` (a `board` subcommand with `--seed`)
- Test: `tests/test_cli.py` (append)

**Demo:**
- Board: a 10×8 ruined gate.
  - A wall line in column E with a gap at E4.
  - Rubble at F4 and F5, water at C7 and D7.
- Fighters:
  - Party: Goro, Mira and Kaito (the party 1 builds) start on the left.
  - Enemies: Goblin Warriors at H2 and H6, plus a Goblin archer (goblin-warrior with its Shortbow) at J4.
- Each round, print the text board, then each turn's actions:
  - Party melee fighters move through the gap toward the nearest goblin and attack when in reach.
  - Kaito shoots or throws from range, and moves away from an adjacent goblin with `confirm=True` once, showing the warning first.
  - Goblins close in, except the archer, who shoots.
  - At least one opportunity attack must show: a goblin's rolled attack, or a party member's offer taken.
- End with the winner line.

- [ ] **Step 1: Write the failing test** `test_board_demo_is_reproducible`: identical output twice. The output contains "  A  B  C" (the header), "███", "🏃", "⚠️", "opportunity attack", "Disadvantage: Goblin" or "past the", and "party wins".
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement.** Scan seeds 1–100 with no errors (and no errors for `classes --party 1–4`). Pick the lowest seed that shows every needle; ledger the win rate.
- [ ] **Step 4: Run** the full suite, ruff and `isekai-dm board`.
- [ ] **Step 5: Commit** — `feat: battle board demo`

## Not in this plan (ledger if touched)

- Line of sight, cover, obscurement, darkvision, Hide and Search on the board, hidden views, spell areas, and the position-based class features: all Plan 3b.
- The drawn image and its overlays: Plan 3c. Large+ creatures taking several squares: 3c, with the image.
- Climbing, swimming, flying speeds, jumping and squeezing.
- Discord buttons ("Move anyway", "Disengage"): the Discord shell plan uses `MoveResult`.
- The AI writing the layout: the AI DM plan. This plan only validates the dict.

**Next plans:** 3b sight, cover, stealth and areas · 3c board image · 4 Gifts library · 5 Discord shell, sessions, Postgres, admin · 6 AI DM · 7 Reincarnation flow · 8 Tournament · 9 AWS.
