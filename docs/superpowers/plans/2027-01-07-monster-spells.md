# Monsters That Cast Spells (Phase 2, Plan 12) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task, inline (Native). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** enemies cast the spells in their stat blocks, chosen by fixed rules in code, with every number from the engine. The tournament gains a fourth challenger, a caster who forces saving throws.

It also repairs spells that players already have. Bless and Invisibility spend a slot and do nothing in a fight today. Sleep, Entangle, Command and Spiritual Weapon only do part of what they should.

**Decisions to note:**
- **Nine casters fit the levels we have.** The cap is CR 2 at level 5, so the roadmap's mages (CR 6) can't appear until raids (Plan 18). The engine will run a Mage's Fireball and Cone of Cold, and a test proves it, but no fight can include a Mage yet.
- **A caster's turn is predictable.** It follows one short list of rules (Task 5), so players can learn it. The AI DM never picks a spell.
- **Casters don't hit their own side.** An area that would catch an ally isn't cast.
- **A caster never swaps one concentration spell for another.** Breaking its concentration is worth the party's effort.
- **Command always means Grovel** in a fight, for players and monsters: the target falls Prone and loses its turn.
- **A sleeping party isn't a beaten party.** Someone put to sleep by a spell still counts as in the fight, on both sides.
- **The bot doesn't wait for a player who can't act.** Someone Paralyzed or asleep is told so, and the round goes on without their plan.
- **Counterspell works by itself,** like the bot's other reactions. It answers only spells of level 2 or higher, because it costs a level 3 slot. `/ability` switches it off.
- **The tournament grows to 16 entrants and 4 rounds,** so nobody misses a lesson. Tournaments already under way finish with their 8 seats and 3 rounds.
- **The fourth challenger is a Dryad.** Its Entangle forces a Strength save, and it's worth the same XP as the Spy. A Cultist Fanatic is worth more than twice as much, too strong for a level 3 duel.

**Architecture:**
- `casting_numbers` gives the save DC, attack bonus, ability modifier and level for any creature: from the sheet for a character, from the stat block for a monster. `resolve_spell` uses it in place of reading the character.
- `Encounter.cast` keeps the player's checks and costs. What happens once a spell lands moves to one shared method, which the new `Encounter.monster_cast` also calls.
- Which spell to cast lives in a new file, `combat/casting_tactics.py`. `tactics.py` asks it first, then falls back to moving and attacking as now.

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies.

**Spec:**
- [The Phase 2 roadmap](../roadmap-phase-2.md), Plan 12.
- SRD 5.2.1: the stat blocks and spells named below. Its text is in the vendored data.

**Next plan:** 13, treasure and magic items.

## Portfolio screenshot checklist (capture during the build)

- [ ] A Priest's Spirit Guardians on the board, and the party's saves (Task 5)
- [ ] A Cultist Fanatic's Hold Person, then a hit that breaks its concentration (Task 5)
- [ ] Counterspell stopping a foe's spell (Task 6)
- [ ] The 16-seat bracket and the Dryad's match, with the saving throw tip (Task 7)
- [ ] `pytest -q` all green and `ruff check .` clean (end of Task 9)

## Global Constraints

- **Security:** API keys live in AWS, never in the code or the repo; `.env` is git-ignored and `.env.example` stays blank. Stage with `git add -A src tests docs` plus named files. `spells.txt`, `tournament.txt`, `screenshots/`, `572234506-Iaijutsu-Practioner.txt` and `1022388365-The-Pugilist-Class-2024.txt` are never committed. No real API calls before Jan 23.
- **SRD 5.2.1 only.** No stat block is changed.
- **Line length** is 120. Dice come from the encounter's `rng`.
- **Saved fights and tournaments still load,** with a test for each.
- **Tutorial characters stay protected.** Nothing here can kill one.
- **The XP budgets and CR caps don't change:** CR 1/4 at level 1, 1/2 at level 2, 3/4 at level 3, 1 at level 4, 2 at level 5.
- **The casters,** with the numbers their stat blocks give:

  | Monster | CR | Save DC | What it casts in a fight |
  | --- | --- | --- | --- |
  | Priest Acolyte | 1/4 | 12 (worked out: 8 + 2 + 2) | Bless or Healing Word, 1 a day between them, as a Bonus Action |
  | Sprite | 1/4 | none | Invisibility on itself, at will |
  | Dust Mephit | 1/2 | 10 | Sleep, 1 a day |
  | Imp, Quasit | 1 | none | Invisibility on itself, at will |
  | Dryad | 1 | 14 | Entangle, 1 a day |
  | Cultist Fanatic | 2 | 12, +4 to hit | Hold Person, 1 a day; Command, 2 a day; Spiritual Weapon, 2 a day, as a Bonus Action |
  | Druid | 2 | 13 | Entangle, 2 a day; Thunderwave, 2 a day |
  | Priest | 2 | 13 | Spirit Guardians, 1 a day; Bless or Healing Word, 3 a day between them, as a Bonus Action |

- **Casters at CR 2 or lower that cast nothing in a fight,** and why: the Giant Owl and Sea Hag have no combat spells, and an Ice Mephit's Fog Cloud would blind its own side.
- **Uses a day** start full in every fight, because each fight's monsters are new. They're spent when the spell is cast, even if everyone saves.

## Review Focus

- **A solo player put to sleep or paralyzed:** the fight goes on, the round doesn't wait two minutes for them, and they're told why they can't act.
- **A caster that is itself slowed, held, grappled or drawn to one foe (All Eyes):** it casts only what it still can, and never loses its turn to an engine error.
- **Everyone is out of the caster's sight, or in Darkness:** it doesn't target someone it can't see.
- **A caster killed, or knocked out in a tournament, while concentrating:** its Hold Person, Entangle and Spirit Guardians end at once.
- **A fight or tournament saved before this plan:** it loads and finishes.

---

### Task 1: Any creature can cast

**Files:** create `combat/casting.py`, `tests/test_monster_casting.py`; modify `combat/{spells,encounter,lasting,combatant}.py`, `present/spell_explain.py`.

**Interfaces:**
- Produces:
  - `CastingNumbers(dc: int, attack_bonus: int, modifier: int, level: int)` and `casting_numbers(srd, caster: Combatant, spell: str) -> CastingNumbers`.
  - `MonsterSpell(index: str, level: int, casting: str, uses_key: str | None, self_only: bool)` and `monster_spells(srd, c: Combatant) -> list[MonsterSpell]`. `uses_key` is None for at will. Spells that share uses share a key.
  - `MONSTER_SPELLS: dict[str, str]`: each spell a monster may cast in a fight, with one plain sentence for the thread. It covers the table above, plus `fireball`, `cone-of-cold`, `magic-missile`, `ray-of-sickness` and `hypnotic-pattern`.
  - `Combatant.spell_uses: dict[str, int] | None = None`, filled when a monster is built.
  - `Encounter.monster_cast(srd, spell: str, *, targets=None, at=None, aim=None) -> SpellResult`, and `SpellResult.innate: bool = False`.

- [ ] **Step 1: Write failing tests.**
  - `test_numbers_from_the_stat_block`: the DCs in the table. The Fanatic hits with +4. The Acolyte's Healing Word adds 2.
  - `test_numbers_from_the_sheet`: a level 5 Cleric's DC and bonus are what they were.
  - `test_a_monster_casts`: one attack spell, one save spell, one area and one heal. A Mage's Fireball is cast at level 4 (9d6) and its Cone of Cold at level 5 (8d8), both DC 14.
  - `test_uses_run_out`: the Fanatic's second Hold Person is refused. The Priest's fourth Divine Aid is refused, whichever spell it is.
  - `test_nothing_is_spent_on_a_refusal`: out of range, no line, not its action.
  - `test_concentration_on_a_monster`: damage forces its Constitution save. Falling, being Incapacitated or being knocked out ends the spell.
  - `test_spirit_guardians_from_a_monster`: DC 13 and 3d8, and half Speed for the party, not for its own side.
  - `test_the_lines`: "✨ Priest 1 casts Spirit Guardians." with the one sentence. No slot, and no full rules text.
  - `test_an_old_fight_loads`: combatants without `spell_uses`.
- [ ] **Step 2: Run them.** Expected: FAIL, no module `combat.casting`.
- [ ] **Step 3: Implement.** Move the part of `cast` after the costs are paid into `_spell_lands(...)` first, with the suite green before `monster_cast` is added.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: monsters can cast spells`.

### Task 2: Saving throws against a foe's spell

**Files:** `combat/{casting,spells,conditions}.py`, `tests/test_monster_casting.py`.

Until now almost nothing in a fight made a player roll a save, so what helps on one was never wired in.

**Interfaces:**
- Produces: `spell_save_edges(srd, target: Combatant, p: SpellProfile) -> tuple[tuple[str, ...], bool]`: reasons for Advantage, and whether the target succeeds automatically.

- [ ] **Step 1: Write failing tests.**
  - `test_species_traits`: Advantage for an Elf against Charmed (Fey Ancestry), a Halfling against Frightened (Brave), a Dwarf against Poisoned (Dwarven Resilience), and a Gnome on Intelligence, Wisdom and Charisma saves (Gnomish Cunning). Each names its reason.
  - `test_elves_do_not_sleep`: an automatic success against Sleep.
  - `test_magic_resistance`: a Dryad, Imp and Quasit have Advantage on saves against spells.
  - `test_bardic_inspiration_on_a_spell_save`: a held die is added after a failed save, and spent.
  - `test_repeat_saves_count_too`: the same edges apply at the end of a turn.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: what helps on a save against a spell`.

### Task 3: Bless and Invisibility

**Files:** create `combat/blessings.py`, `tests/test_blessings.py`; modify `combat/{encounter,attack,spells,combatant,lasting}.py`.

**Interfaces:**
- Produces: the effect `blessed`, held by concentration like `slow-spell`. Invisibility uses the `invisible` condition, held the same way.

- [ ] **Step 1: Write failing tests,** each for a player caster and a monster.
  - `test_bless_adds_a_d4`: to weapon attacks, spell attacks, monster attacks and saves, including the save to keep concentrating. Shown as its own part of the roll. Two Blesses don't add up.
  - `test_bless_picks_up_to_three`: one more for each slot level above 1.
  - `test_bless_ends_with_concentration`.
  - `test_invisible_until_it_acts`: it ends right after an attack roll, dealing damage or casting. The attack that ends it still has Advantage.
  - `test_invisible_is_not_hidden`: the board still shows the creature, and attacks against it have Disadvantage.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Bless is a Cleric's and Paladin's starting pick, so check the ready-made characters' fights still read well.
- [ ] **Step 4: Run pytest and ruff.** Commit: `fix: bless and invisibility work`.

### Task 4: Sleep, Entangle, Command and Spiritual Weapon

**Files:** create `combat/holding.py`, `tests/test_holding.py`; modify `combat/{encounter,lasting,grapple,area_spells}.py`, `srd/spell_profiles.py`, `bot/fights.py`, `present/{board_text,board_image}.py`.

**Interfaces:**
- Produces: the effects `drowsy`, `asleep`, `vines` and `groveling`; the zone kind `vines`; `Encounter.shake_awake(target_id) -> str`; `can_plan(fight, name) -> bool`.
- Changes: `conscious_fighters` is no longer what a round waits for. `everyone_planned`, `waiting` and `fill_timeouts` use `can_plan`.

- [ ] **Step 1: Write failing tests,** each for a player caster and a monster.
  - `test_sleep_in_two_steps`: Incapacitated first. At the end of its next turn the target saves again: free, or Unconscious for the rest of the spell.
  - `test_what_wakes_a_sleeper`: damage, or a creature within 5 feet using its action. `/do help` on a sleeper does that.
  - `test_a_sleeping_side_is_still_in_the_fight`: a lone player asleep hasn't lost, and sleeping goblins aren't beaten. A knocked-out side still is.
  - `test_entangle`: a 20-foot square placed with `at=`. Everyone in it but the caster saves or is Restrained, and it costs double to cross. `/do escape` is an Athletics check against the DC.
  - `test_command_is_grovel`: on its next turn the target falls Prone and the turn ends. Then it's over.
  - `test_spiritual_weapon_strikes_again`: a Bonus Action on later turns, no new slot, while concentration lasts.
  - `test_the_round_does_not_wait`: for a Paralyzed, sleeping or groveling player. The prompt says who can't act and why. If nobody can act, the round plays at once.
  - `test_a_plan_made_too_late`: a player who planned, then was paralyzed before their turn, gets one plain line, not a refusal for each step.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Entangle's area goes in `OVERRIDES` as `("cube", 20)`. After the fight, a sleeper wakes and isn't counted as knocked out.
- [ ] **Step 4: Run pytest and ruff.** Commit: `fix: sleep, entangle, command and spiritual weapon`.

### Task 5: How a caster fights

**Files:** create `combat/casting_tactics.py`, `tests/test_casting_tactics.py`; modify `combat/tactics.py`.

**Interfaces:**
- Consumes: `monster_spells`, `monster_cast` (Task 1).
- Produces: `CastPlan(spell: str, targets: tuple[str, ...], at: str | None, aim: str | None)`, `choose_action_spell(enc, srd, me) -> CastPlan | None` and `choose_bonus_spell(enc, srd, me) -> CastPlan | None`. Neither changes the encounter or rolls dice.

**The rules, in order.** A caster takes the first that applies, and skips any spell that is spent, out of range, out of sight or would replace its concentration.

1. **Bonus Action, before the action:** Healing Word on the most hurt of its side at half HP or less. Otherwise Bless on itself and up to two allies in range, if there's at least one ally and it has no Spirit Guardians left to cast.
2. **An area** (Spirit Guardians, Entangle, Sleep, Thunderwave, in that order) that catches at least two foes, or the only foe left standing, and no ally. Spirit Guardians counts foes within 15 feet after it has moved toward them.
3. **Hold Person** on the foe it can see with the lowest Wisdom save bonus. Ties go to the nearest.
4. **An attack,** if it can reach anyone this turn, moving as now.
5. **Command** on the nearest foe, or **Invisibility,** if it can't.
6. **Bonus Action, after the action:** Spiritual Weapon, or its next strike, on the most hurt foe in range.

- [ ] **Step 1: Write failing tests.**
  - One test for each rule, with a board where it applies and one where it doesn't.
  - `test_every_caster_plays`: each monster in the table casts at least one of its spells in a seeded fight. Every SRD monster at CR 2 or lower with spellcasting is in the table or in the list of those that don't cast.
  - `test_never_its_own_side`: no area ever catches an ally, over 200 seeded fights.
  - `test_casters_in_trouble`: slowed (one of the two actions), grappled, held by All Eyes, in Darkness, fleeing. The turn always completes.
  - `test_the_same_seed_plays_the_same`.
- [ ] **Step 2: Run them.** Expected: FAIL, no module `combat.casting_tactics`.
- [ ] **Step 3: Implement.** For an area, try every square in range and keep the one with the most foes; ties go to the square nearest the caster. An `ActionError`, `SpellError` or `BoardError` from a cast falls through to the next rule.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: enemies choose their spells`.

### Task 6: Counterspell

**Files:** `combat/{reactions,encounter,lasting}.py`, `bot/{abilities,fights}.py`, `tests/test_reactions.py`.

**Interfaces:**
- Consumes: `monster_cast` (Task 1).
- Produces: the reaction key `counterspell`, offered to a character who has the spell prepared.

- [ ] **Step 1: Write failing tests.**
  - `test_counterspell_answers`: a foe within 60 feet that the caster can see, casting a spell of level 2 or higher. The foe makes a Constitution save against the character's DC. On a failure the spell does nothing and the foe's action is gone, but its use for the day isn't.
  - `test_what_it_costs`: the Reaction and the lowest slot of level 3 or higher, whether or not the foe saves.
  - `test_when_it_stays_quiet`: a level 1 spell, no slot left, Reaction used, switched off, out of sight, or raging.
  - `test_only_one_answers`: with two casters who could, the nearer one does.
  - `test_casting_it_by_hand`: `/cast Counterspell` is still refused before anything is spent. The new text says it works by itself.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** A stopped Hold Person never ends the foe's earlier concentration.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: counterspell answers a foe's spell`.

### Task 7: The fourth challenger

**Files:** `bot/tournament.py`, `bot/{core,lessons,fights}.py`, `combat/teaching.py`, `tests/{test_bot_tournament,test_bot_lessons}.py`.

**Interfaces:**
- Changes: `ROUNDS` and `ROUND_NAMES` become `rounds(d: Division) -> int` and `round_name(rnd: int, total: int) -> str`, from the number of seats. `challenger(rnd)` becomes `challenger(rnd: int, total: int)`.
- Produces: `Fight.saved: set[str]`, the fighters who made a save in the fight, and `fight_lessons(fought, attacked, hurt, saved)`.

- [ ] **Step 1: Write failing tests.**
  - `test_sixteen_seats`: four rounds (Round 1, The quarterfinal, The semifinal, The final), against the Guard, Scout, Dryad and Spy in that order. No name appears twice in a bracket.
  - `test_an_old_bracket_finishes`: a saved tournament with 8 seats keeps its 3 rounds, names and challengers.
  - `test_the_engine_can_play_every_challenger`: the existing test, for four. The Dryad casts Entangle in its match.
  - `test_the_saving_throw_tip`: the first time a foe's spell forces a save in a fight, the thread explains it once.
  - `test_a_fight_teaches_saves`: making one marks the saving throw lesson as learned.
  - `test_the_bracket_fits_a_message`: solo brackets for a full party are split, not cut off.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** The Dryad's lesson: "Saving throws: some attacks don't roll to hit. You roll instead, to resist." It fights as Briar of the Old Grove, Thornmother Ysa or Fennel Greenhand. `FILLERS` grows from 10 names to at least 24. The names are new, and none comes from existing fiction.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: a fourth tournament challenger who casts`.

### Task 8: In Discord

**Files:** `ai/fight_ai.py`, `bot/fights.py`, `present/{board_text,board_image}.py`, `tests/{test_ai_fight,test_bot_fights,test_board_text}.py`.

- [ ] **Step 1: Write failing tests.**
  - `test_the_dm_knows_who_casts`: the `start_fight` description names the casters and the level each fits. It never says which spell to cast.
  - `test_a_casters_round_reads_well`: the exact lines of one round with a Priest and a Cultist Fanatic, from the cast to the saves to a broken concentration.
  - `test_the_board_shows_spells`: vines have their own mark and legend entry. A creature that is Paralyzed, asleep or Restrained is marked in the initiative list.
  - `test_plain_words`: "wake Mira" and "break out of the vines" become steps. So does "hit the priest again with my spiritual weapon".
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: enemy casters in discord`.

### Task 9: Balance, the dry run, README and PR

**Files:** create `cli_casters.py`, `tests/test_caster_balance.py`; modify `cli.py`, `README.md`, `docs/superpowers/roadmap-phase-2.md`, `tests/test_cli.py`.

- [ ] **Step 1: Write failing tests.**
  - `test_casters_are_fair`: four ready-made characters at the caster's lowest allowed level fight it, with the budget filled the same way both times. The win rate is no more than 15 points below the same fight with that XP in monsters that don't cast. 150 seeded fights each.
  - `test_the_dryads_match`: alone at level 3, the win rate against the Dryad is no more than 10 points below the Spy's, averaged over the classes.
  - `test_casters_dry_run`: reproducible, and shows in order a fanatic's Hold Person, its concentration broken, Bless on the party, a Priest's Spirit Guardians, a Counterspell and the Dryad's Entangle.
- [ ] **Step 2: Implement.** `isekai-dm bot --dry-run casters`. If a caster is outside a limit, change its rule in Task 5, never its stat block, and put the change in the PR.
- [ ] **Step 3: Run** `python -m pytest -q`, plain `pytest -q` and ruff. Run the dry run from PowerShell, save its output to a file, and read it. Commit: `feat: the casters dry run and readme`.
- [ ] **Step 4: One fresh review of the whole branch,** then fix what it finds, each fix with a test seen failing first.
- [ ] **Step 5: Push and open one PR, ready for review, with the screenshot checklist at the top.** The balance numbers go in the PR.

## Not in this plan (ledger if touched)

- **Multiattack.** Every monster still makes one attack a turn, as today. Adding it would change every fight's difficulty, so it needs its own plan and measurements.
- **Special actions that aren't spells:** breath weapons, a Quasit's Scare, a Sea Hag's Death Glare and Death Bursts.
- **Spells left out for these casters:** Sanctuary, Moonbeam's later turns, Charm Monster, Dispel Magic, Lesser Restoration and Longstrider.
- **Players' other reaction spells:** Shield and Hellish Rebuke.
- **Foes that counter the party's spells.** No caster at these levels has Counterspell.
