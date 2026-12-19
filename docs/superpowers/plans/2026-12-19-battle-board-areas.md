# Battle Board, Part 3: Spell Areas and Battlefield Magic (Phase 1, Plan 3c) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** On a board, spells and class features know where they reach:
- area spells (cones, cubes, spheres, lines, emanations) pick their own targets from the grid, friend and foe alike;
- walls between an area's point of origin and a creature shield it, and partial cover adds to its Dexterity save;
- Fog Cloud, Darkness and Light can be cast mid-fight and change who sees whom, ending with concentration;
- class features refuse a creature that's too far away.

Every new rule teaches itself with a 💡 tip the first time it comes up in a fight. Board-less fights behave exactly as today.

**Architecture:**
- A new `combat/areas.py` holds pure grid geometry: `area_squares(board, shape, size, origin, aim)` and the direction names. No encounter state.
- `srd/spell_profiles.py` gains `area: tuple[str, int] | None` (shape, feet) read from each spell's text.
- `Encounter.cast(..., at=None, aim=None)` resolves areas on a board. Targets come from the area; for spells "of your choice", `targets` filters them.
- `combat/sight.py` gains magical zones: `enc.zones` (fog and magical darkness from spells) and magical lights (the Light cantrip). `light_at`, `seen_level` and `can_see` read them.
- A new `combat/reach.py` holds `ReachFeatures` (a mixin): `_require_within(actor, target, feet, label)`, used by every class feature with a range.
- A new demo, `isekai-dm board --scene spells`, in `cli_spells_board.py`.

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies.

**Spec:** Design doc "Discord D&D Isekai Bot — Design", https://claude.ai/artifact/RzzgTL2rVTUfQVR5mcD7hE: Play → "The battle board" ("cover and spell areas (such as a 20-foot-radius Fireball) are drawn on the board"), "The engine decides visibility", "Rules are code, story is AI", "Teaching tips". Rules: SRD 5.2.1 (Areas of Effect: Cone, Cube, Cylinder, Emanation, Line, Sphere; Cover; Vision and Light; the spells Burning Hands, Thunderwave, Shatter, Color Spray, Sleep, Acid Splash, Fog Cloud, Darkness, Light; the class features listed in Task 7 and Task 8).

**Battle board plans:**
- 3a (merged): grid, movement, reach, ranges.
- 3b (merged): sight, light and stealth.
- **3c (this plan): spell areas and battlefield magic.**
- 3d (March): the drawn image with cairo, and Large+ creatures.

## Portfolio screenshot checklist (capture during the build)

- [ ] `isekai-dm board --scene spells`: Burning Hands catching two goblins from where it's aimed, with the cone drawn on the text board (Task 9)
- [ ] `isekai-dm board --scene spells`: Fog Cloud or Darkness cast mid-fight, changing who can see whom (Task 9)
- [ ] `isekai-dm board --scene spells`: a range refusal: Sora's Divine Spark at an archer 55 ft away, beyond its 30 ft (Task 9). The largest board is 12 squares, so nothing is ever more than 55 ft away and 60-ft refusals can't happen on a board; tests stretch the distance to check them.
- [ ] `isekai-dm board --scene spells > spells.txt` working on Windows (Task 9)
- [ ] `pytest -q` all green and `ruff check .` clean (end of Task 9)

## Global Constraints

- **Directions.** `aim` is one of `N, NE, E, SE, S, SW, W, NW` (case-insensitive). North is up the board (row 1), east is right (column L).
- **Areas on the grid.** Our reading of the 2024 rules on a grid of 5-foot squares, where a diagonal step counts 5 feet:
  - **Sphere** (and **Cylinder**, seen from above) of radius `r`: centered on the named square's center; it covers every square whose board distance from that square is at most `r`. A 10-foot-radius Sphere is 5×5 squares; 20 feet is 9×9. Because diagonals count 5 feet, a sphere is a square block on this grid, the same way ranges and darkvision are measured.
  - **Cube** of side `s` (n = s/5 squares):
    - from a point (`at`): `at` is the cube's northwest square; it covers n×n squares east and south of it.
    - from the caster (`aim`, Self spells): orthogonal aims put an n×n block with its near side against the caster's square, centered on the caster's column (or row); an even n shifts the extra column to the east (or the extra row to the south). Diagonal aims put an n×n block with its near corner touching the caster's corner. The caster isn't in it.
  - **Cone** of length `L` (n = L/5 squares), from the caster:
    - orthogonal: row k = 1..n out from the caster covers the squares with sideways offset `|dx| ≤ k/2`. A 15-foot Cone is 1, 3 and 3 squares (7).
    - diagonal: square (i, j) out from the caster's corner, with i, j in 1..n, is covered when `|i − j| ≤ (i + j − 1) / 2`. A 15-foot Cone is the 3×3 block minus its two far side corners (7).
    - The caster isn't in it.
  - **Line** of length `L`, 5 feet wide, from the caster: the n squares straight out in the aimed direction.
  - **Emanation** of radius `r` from a creature: every square within `r` of it, not its own square.
  - Squares off the board are dropped. Walls are kept in the shape (they matter for drawing) but no creature stands in them.
- **What an area catches.** Every living creature in the shape (either side; the caster only if the caster's square is in it), unless it has **total cover from walls** against the area's point of origin: "Goblin 3 is shielded from the Cone by the wall at E4." Creatures never block an area.
  - The **point of origin** is the caster's square for Self areas, the named square for spheres and cylinders, and the northwest square for cubes from a point. Cover is traced from it with the 3b rules (`cover(board, origin, target_square)`, walls only).
  - For spells that say "of your choice" or "creatures you choose", `targets` (optional) picks among the creatures caught. Naming a creature not caught is refused: "Goblin 4 isn't in the Sphere." Without `targets`, the spell takes everyone caught.
  - Other spells take everyone caught; naming `targets` too is refused: "Burning Hands catches everyone in its Cone; aim it and leave out targets."
- **Casting an area on a board.**
  - Self areas (cones, cubes from the caster, lines) need `aim`: "Burning Hands fills a 15-foot Cone from Rin: aim it with aim= (N, NE, E, SE, S, SW, W, NW)."
  - Point areas need `at`, within the spell's range of the caster and with a clear line from the caster (not total cover): "Shatter fills a 10-foot-radius Sphere: place it with at= (a square within 60 ft)."; "E9 is 70 ft away, out of Shatter's range (60 ft)."; "There's no clear line from Rin to E9."
  - A cast that catches no one still spends the slot (the area is real): "Burning Hands catches no one."
  - Every refusal spends nothing.
  - Off a board, area spells take `targets` exactly as today, and `at`/`aim` are refused: "at= and aim= need a battle board."
- **Area copy.** One summary note before the saves: "🔥 Burning Hands: a 15-foot Cone east from Rin catches Goblin 1 and Goblin 2." Shapes read "a 15-foot Cone east from Rin", "a 15-foot Cube north from Rin", "a 10-foot-radius Sphere around E5", "a 20-foot Cube from E5", "a 5-foot-wide Line east from Rin". The emoji is 🔥 for Fire, ⚡ for Thunder and Lightning, 💥 otherwise.
- **Dexterity saves get cover** from the point of origin: half +2, three-quarters +5. Copy: "Goblin 2 has half cover from the wall at E4: +2 to its Dexterity save." `combatant_save` gains `bonus: int = 0` and `bonus_from: tuple[str, ...] = ()`, added to the total and listed in its reasons.
- **Push on a failed save.** An area spell whose text says a creature "is pushed 10 feet away from you" (Thunderwave) pushes for real on a board, with `push()` from 3a, after damage.
- **Magical zones.** `enc.zones: list[Zone]`, with `Zone(kind, squares: frozenset[Square], caster_id, spell)`; kind is "fog" or "magical-darkness".
  - **Fog Cloud:** a 20-foot-radius Sphere at `at` (range 120 ft). Its squares are heavily obscured, like fog terrain. "🌫️ Rin's Fog Cloud fills a 20-foot-radius Sphere around F5."
  - **Darkness:** a 15-foot-radius Sphere at `at` (range 60 ft). Its squares are darkness, whatever torches or ambient light say, and **darkvision can't see through them**. "🌑 Rin's Darkness fills a 15-foot-radius Sphere around F5. Darkvision can't see through it."
  - Zones don't change movement or terrain; they stack on top of it. A wall square stays a wall.
  - Both are concentration spells: the zone goes when concentration ends ("The fog clears." / "The darkness lifts."), and when a new concentration spell replaces it.
  - After a zone appears or goes, hidden creatures are checked for being spotted (3b's `_reveal_hidden`), and creatures standing in a new zone may hide.
- **Light (cantrip, Touch).**
  - On a board, `cast(srd, "light", targets=[])` lights an object the caster carries (`Light("light", 20, 20, carrier=caster, magical=True, caster_id=caster)`); `at=` within 5 ft lights an object on that square. "✨ Mei's Light: Mei's gear sheds Bright Light for 20 ft and Dim Light for 20 ft more." / "✨ Mei's Light: the object at C3 sheds …"
  - Casting it again ends the caster's earlier Light.
  - Magical light illuminates magical darkness squares; nonmagical light (torches) doesn't.
  - Darkness dispels any Light whose lit area (squares it raises to bright or dim) overlaps the Darkness: "Rin's Darkness snuffs out Mei's Light."
- **Feature ranges** (2024), checked only on a board, before anything is spent. Copy: "Goro is 65 ft away, out of Bardic Inspiration's range (60 ft)." A name ending in s takes a bare apostrophe: "out of Cutting Words' range", "out of Deflect Attacks' range".
  - Bardic Inspiration: 60 ft. Cutting Words: 60 ft, and the Bard must be able to see the creature.
  - Divine Spark: 30 ft, and the Cleric must see the target. Turn Undead: 30 ft. Preserve Life: 30 ft.
  - Lay on Hands: 5 ft (touch). Help (assisting an attack): the enemy must be within 5 ft of the helper.
  - Deflect Attacks redirect: within 5 ft for a melee attack, within 60 ft and not behind total cover for a ranged one, and the Monk must see it. Otherwise the damage is still deflected, nothing is spent on the redirect, and the note says why.
  - Land's Aid: a 10-foot-radius Sphere at `at` within 60 ft; the thorns hit chosen creatures in it, and the healed creature must be in it.
  - Dark One's Blessing also triggers when someone else drops an enemy within 10 ft of the Fiend Warlock.
  - Distant Spell doubles a spell's range; a Touch spell's range becomes 30 ft.
  - Eldritch Spear: the chosen cantrip's range grows by 30 × Warlock level feet.
- **Text board.** `render_board_text(enc, names, viewer=None, area=None)`:
  - `area` (a set of squares) is drawn as ` * ` on empty squares, and the Key gains "* spell area".
  - Zones draw as their terrain glyphs (░ fog, ▓ darkness) and add their Key lines; a legend line names each: "░ Fog Cloud (Rin)", "▓ Darkness (Rin)".
  - Magical lights join the light legend: "✨ light: Mei" / "✨ light at C3".
- **Teaching tips.** New keys in `TIPS`, given once per fight like 3b's:
  - `area`: "Area spells hit everyone in their shape, friend or foe. A wall between the spell's point of origin and a creature shields it, and partial cover adds to Dexterity saves."
  - `magical-darkness`: "Magical Darkness blocks darkvision too, and ordinary light like torches can't brighten it."
  - `fog`: "Fog is heavily obscured: no one can see into it, darkvision or not, so creatures inside can hide."
  - `range`: "Class features reach only so far. Check the distance on the board before you spend your turn."

## File Map

- `src/isekai_dm/combat/areas.py` (new): `DIRECTIONS`, `parse_aim`, `area_squares`, `describe_area`.
- `src/isekai_dm/srd/spell_profiles.py`: `area` field, `of_choice` field, parsing.
- `src/isekai_dm/combat/combatant.py`: `combatant_save(bonus=, bonus_from=)`.
- `src/isekai_dm/combat/spells.py`: `resolve_spell(save_bonus=...)` per target.
- `src/isekai_dm/combat/encounter.py`: `cast(at=, aim=)`, area targeting, zones on concentration end, push on fail.
- `src/isekai_dm/combat/sight.py`: `Zone`, `Light.magical`, zone-aware `light_at`, `seen_level`, `can_see`; Light and zone casting helpers.
- `src/isekai_dm/combat/reach.py` (new): `ReachFeatures._require_within`.
- `src/isekai_dm/combat/{bard,cleric,paladin,druid,monk,warlock}.py`, `encounter.help_attack`: range checks.
- `src/isekai_dm/combat/teaching.py`: four tips.
- `src/isekai_dm/present/board_text.py`: area overlay, zones, magical lights.
- `src/isekai_dm/cli_spells_board.py` (new), `src/isekai_dm/cli.py`: `--scene spells`.
- Tests: `tests/test_areas.py`, `tests/test_area_spells.py`, `tests/test_spell_zones.py`, `tests/test_feature_ranges.py`, `tests/test_board_text.py`, `tests/test_cli.py`.

---

### Task 1: Area shapes on the grid

**Files:** create `combat/areas.py`, `tests/test_areas.py`.

- [ ] **Step 1: Write failing tests:**
  - `test_cone_15_east` and `test_cone_15_northeast`: exact square sets (7 each), caster not included.
  - `test_cube_15_from_caster_each_way`: north is the 3×3 above, centered; NE touches the caster's corner.
  - `test_cube_20_from_point`: `at` is the northwest square, 4×4.
  - `test_sphere_sizes`: 5 ft → 3×3, 10 ft → 5×5, 20 ft → 9×9 around the center; clipped at the board's edge.
  - `test_line_and_emanation`: a 30-foot Line east is 6 squares; a 10-foot Emanation is 24 squares (5×5 minus its center).
  - `test_parse_aim`: "ne", " E " parse; "up" raises `BoardError` naming the eight directions.
  - `test_describe_area`: "a 15-foot Cone east from Rin", "a 10-foot-radius Sphere around E5", "a 20-foot Cube from E5".
- [ ] **Steps 2–4.** Run → FAIL; implement; run the file and the full suite, and ruff.
- [ ] **Step 5: Commit** — `feat: spell area shapes on the battle board`

### Task 2: Spell profiles know their areas

**Files:** `srd/spell_profiles.py`, `tests/test_spell_profiles.py`.

- [ ] **Step 1: Write failing tests:**
  - `test_area_shapes_from_text`: Burning Hands ("cone", 15), Thunderwave ("cube", 15), Shatter ("sphere", 10), Acid Splash ("sphere", 5), Sleep ("sphere", 5), Color Spray ("cone", 15), Fog Cloud ("sphere", 20), Darkness ("sphere", 15), Moonbeam ("cylinder", 5), Faerie Fire ("cube", 20). Fire Bolt and Guiding Bolt have no area.
  - `test_of_choice`: Sleep and Calm Emotions are `of_choice`; Burning Hands isn't.
  - Existing profile tests still pass (Acid Splash keeps its save).
- [ ] **Steps 2–4.** Parse the first "N-foot[-radius] Shape" in the description (Cylinder radius from "N-foot-radius"); Darkness takes the Sphere, not the Emanation.
- [ ] **Step 5: Commit** — `feat: spell profiles read their area shapes`

### Task 3: Area spells pick their targets on a board

**Files:** `combat/encounter.py`, `combat/teaching.py`, `tests/test_area_spells.py`.

- [ ] **Step 1: Write failing tests** (a small board, Rin with Burning Hands, Thunderwave and Sleep, goblins placed by hand):
  - `test_burning_hands_catches_the_cone`: two goblins in the cone save, a third outside doesn't; the summary note lists the two; the `area` tip appears once.
  - `test_area_hits_allies_too`: an ally in the cone saves and takes damage.
  - `test_wall_shields_from_area`: a goblin behind a wall (total cover from the origin) isn't caught, and the note names the wall.
  - `test_sphere_at_point_range_and_line`: `at` out of range, or with no clear line, is refused; nothing spent.
  - `test_area_needs_aim_or_at` and `test_area_refuses_targets`: refusals copy as in the constraints; nothing spent.
  - `test_of_choice_filters`: Sleep with `targets` hits only the named creatures in the area; naming one outside is refused.
  - `test_catches_no_one_still_spends`: the slot is spent, note "Burning Hands catches no one."
  - `test_off_board_unchanged`: without a board, Burning Hands with `targets` works as before; `aim=` is refused.
  - `test_thunderwave_pushes_on_fail`: a failed save pushes 10 ft away from the caster on the board.
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: area spells pick their own targets on the battle board`

### Task 4: Dexterity saves get cover from the area's origin

**Files:** `combat/combatant.py`, `combat/spells.py`, `combat/encounter.py`, `tests/test_area_spells.py`.

- [ ] **Step 1: Write failing tests:**
  - `test_save_bonus_counts`: `combatant_save(bonus=2, bonus_from=("half cover",))` adds 2 and lists it.
  - `test_half_cover_dex_save`: a goblin with half cover from a wall against the cone's origin gets +2 on its Dex save; the note names the wall.
  - `test_cover_only_for_dex`: Thunderwave (Con) gets no cover bonus.
  - `test_cover_traced_from_sphere_center`: cover is traced from the sphere's center square, not the caster.
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: dexterity saves take cover from an area's point of origin`

### Task 5: Fog Cloud and Darkness cast mid-fight

**Files:** `combat/sight.py`, `combat/encounter.py`, `combat/teaching.py`, `tests/test_spell_zones.py`.

- [ ] **Step 1: Write failing tests:**
  - `test_fog_cloud_blocks_sight`: after casting, a goblin can't see Kaito across the fog; the `fog` tip appears.
  - `test_fog_ends_with_concentration`: when the caster's concentration breaks, the fog goes and the note says "The fog clears."
  - `test_new_concentration_replaces_zone`: casting another concentration spell removes the fog.
  - `test_darkness_beats_darkvision_and_torches`: inside Darkness, a goblin with darkvision can't see, and a torch there doesn't light it; outside it, nothing changes.
  - `test_zone_lift_can_spot`: a creature hidden in the fog is spotted when the fog clears, if it then stands in bright view.
  - `test_hide_in_fresh_fog`: a creature now inside fog can hide.
  - `test_zone_casting_refusals`: no `at`, out of range, no clear line; nothing spent.
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: fog cloud and darkness on the battle board`

### Task 6: The Light cantrip

**Files:** `combat/sight.py`, `combat/encounter.py`, `tests/test_spell_zones.py`.

- [ ] **Step 1: Write failing tests:**
  - `test_light_on_carried_object_moves`: Light on the caster lights 20 ft bright and 20 ft dim around them, and moves with them.
  - `test_light_at_square`: `at` within 5 ft lights that square; farther is refused.
  - `test_recast_moves_light`: casting Light again ends the first.
  - `test_magical_light_brightens_magical_darkness`: Light's squares inside Darkness are lit; a torch's aren't.
  - `test_darkness_dispels_light`: Darkness whose area overlaps Light's lit squares snuffs it out, with the note.
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: the light cantrip on the battle board`

### Task 7: Feature ranges, part 1 (Bard, Cleric, Paladin, Help)

**Files:** `combat/reach.py`, `combat/bard.py`, `combat/cleric.py`, `combat/paladin.py`, `combat/encounter.py`, `combat/teaching.py`, `tests/test_feature_ranges.py`.

- [ ] **Step 1: Write failing tests:** for each of Bardic Inspiration, Cutting Words, Divine Spark, Turn Undead, Preserve Life, Lay on Hands and Help:
  - just in range works; one square farther is refused with the copy above and spends nothing (uses, action, bonus action, reaction);
  - the `range` tip comes with the first refusal;
  - off a board, the same call works at any distance.
  - Cutting Words and Divine Spark also refuse a creature the user can't see.
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: class feature ranges on the battle board`

### Task 8: Feature ranges, part 2 (Monk, Druid, Warlock, Sorcerer)

**Files:** `combat/monk.py`, `combat/druid.py`, `combat/warlock.py`, `combat/encounter.py`, `tests/test_feature_ranges.py`.

- [ ] **Step 1: Write failing tests:**
  - `test_deflect_redirect_range`: a melee redirect at a creature 10 ft away is refused in the note; no Focus spent; the deflection itself still happens.
  - `test_lands_aid_sphere`: with `at`, only chosen creatures in the 10-foot-radius Sphere take thorns, the healed creature must be inside, and `at` beyond 60 ft is refused.
  - `test_dark_ones_blessing_nearby`: an ally drops a goblin within 10 ft of the Fiend Warlock; the Warlock gains temporary HP. At 15 ft, nothing.
  - `test_distant_spell_range`: Fire Bolt at 150 ft is refused, then allowed with Distant Spell (240 ft); Cure Wounds (Touch) reaches 30 ft with it.
  - `test_eldritch_spear_range`: Eldritch Blast at 150 ft is refused without the invocation and allowed with it (120 + 30 × 3 = 210 ft).
- [ ] **Steps 2–4.**
- [ ] **Step 5: Commit** — `feat: monk, druid, warlock and sorcerer ranges on the battle board`

### Task 9: Text board areas and the `isekai-dm board --scene spells` demo

**Files:** `present/board_text.py`, `cli_spells_board.py`, `cli.py`, `tests/test_board_text.py`, `tests/test_cli.py`.

The scene: Mei (Bard), Rin (Wizard, Elf, darkvision 60 ft) and Sora (Cleric) against two goblins, a goblin boss and two goblin archers in a walled hall at dusk (ambient dim). For the demo Rin prepares Fog Cloud and Darkness in place of Shield and Scorching Ray. The script (as built):
- Round 1: Rin aims Burning Hands where it catches the most foes and no friend, and the board shows the cone before the saves; Mei inspires Rin.
- Sora's first turn: a Divine Spark at the farthest foe, refused at 55 ft (30-ft range, with the `range` tip), then Sacred Flame.
- Round 2 or later: Rin casts Darkness on the nearer archer, and the log shows who can no longer see whom ("👁️ Archer 1 can't see Mei, Rin anymore.").
- Then a straightforward fight to the end, every creature using the same rules.

- [ ] **Step 1: Write failing tests:**
  - `test_area_overlay`: `render_board_text(..., area=squares)` draws ` * ` on empty squares in the area, not on tokens or walls, and the Key lists "* spell area".
  - `test_zones_drawn`: a Fog Cloud zone draws ░ on its squares and names "░ Fog Cloud (Rin)".
  - `test_spells_board_demo_is_reproducible`: identical output twice. The output contains "Cone east from Rin catches Goblin 1 and Goblin 2.", " * ", the "* spell area" key, "🌑 Rin's Darkness fills", "▓ Darkness (Rin)", "can't see", "out of Divine Spark's range (30 ft)", "💡", and "party wins" or "knocked out". `isekai-dm board` and `--scene night` still pass.
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement.** Scan seeds 1–100 with no errors; pick the lowest seed that shows every needle, a two-creature cone, Darkness before round 4 and a party win (13).
- [ ] **Step 4: Run** the full suite, ruff, `isekai-dm board --scene spells` and `isekai-dm board --scene spells > spells.txt` (the pipe check).
- [ ] **Step 5: Commit** — `feat: spell areas demo on the battle board`

## Review Focus

1. **Shapes are exact:** cone and cube squares for all eight directions, the caster never in its own cone, spheres clipped at the board edge. (Task 1: the shape tests.)
2. **Areas and walls:** a creature behind total cover from the point of origin is never caught; cover is traced from the origin, not the caster; only Dex saves get the bonus. (Tasks 3–4.)
3. **Refusals spend nothing:** missing `aim`/`at`, out of range, no clear line, a named target outside the area, out-of-range features. A cast that catches no one does spend. (Tasks 3, 5, 7, 8.)
4. **Zones end cleanly:** fog and darkness go with concentration (broken, replaced or the caster down), and hidden creatures are re-checked when they go. (Task 5.)
5. **Magical vs nonmagical light:** torches never brighten magical darkness; Light does; Darkness snuffs an overlapping Light; darkvision never sees into magical darkness. (Tasks 5–6.)
6. **Board-less fights unchanged:** the full existing suite passes untouched.

## Not in this plan (ledger if touched)

- Moonbeam, Spike Growth, Spirit Guardians and other areas that hurt on entering or at a turn's start (the save-on-cast of Moonbeam stays as today).
- Darkness cast on an object (the Emanation option), and opaque covers blocking Light.
- Daylight, Faerie Fire's outline effect, Silence, Web's difficult terrain, Gust of Wind dispersing fog.
- Larger creatures under areas (3d).
- The drawn image of areas, fog and darkness (3d).
