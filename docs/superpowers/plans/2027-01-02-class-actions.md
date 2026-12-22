# Class Actions and Gifts in Discord Fights (Phase 2, Plan 10b) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task, inline (Native). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a player can use their class and their Gift in a Discord fight.
- **`/ability`** adds a class action or an activated Gift to the round's plan, and so does a plain message ("I rage, then charge the goblin").
- **`/ability` with no name** shows what the character can do right now, what it costs, and how many uses are left.
- **Reactions fire by themselves** when they would help, and each can be switched off.

Nothing here calls the API during the build: plan reading is tested with the scripted client.

**What already exists:**
- **The engine has the features.** `combat/class_features.py` and one module per class hold every level 1–3 feature. `gifts/use.py` has `use_gift`, the Gift reactions and the last stand.
- **The bot doesn't call them.** `ai/fight_ai.py: STEP_KINDS` is move, attack, cast, dash, disengage, dodge, hide, search and help. `bot/fights.py: _step` runs only those. The feature methods are called only from the command-line demos.
- **What already works in Discord:** passive features (Sneak Attack, Unarmored Defense, Fighting Styles, weapon masteries that apply on a hit) and Gifts that fire by themselves.

**Decisions to note:**
- **One new step kind, `ability`,** with a `name`, and an optional `target`, `option` and `amount`. A registry maps each name to the engine method, so a new class adds entries, not code paths.
- **An ability that needs a hit waits for one.** "Attack the ogre, then smite" is a legal plan. If the attack misses, the smite is skipped, nothing is spent, and the round says so: "Mira's Divine Smite needed a hit, so nothing was spent."
- **Some abilities change the next attack or spell:** Reckless Attack, Sacred Weapon and Metamagic. They are written before the attack or spell in the plan, and apply to it.
- **Reactions are automatic.** Players plan a round together and it plays out at once, so nobody can be asked mid-round. Each reaction has a fixed rule for when it's worth using (Global Constraints). `/ability` can switch one off or on, and the choice is kept on the profile.
- **At most one reaction answers each attack,** as the engine already requires. The order is fixed: Gift, then Deflect Attacks, then an ally's Cutting Words.
- **Off-turn choices stay simple:** a fighter gets one reaction a round, and the first reaction whose rule is met uses it.
- **A plan may have 6 steps,** up from 4: move, attack, on-hit ability, bonus action, move is already 5.
- **`/cast` gains an optional `slot`** so spells can be cast with a higher slot. The engine has supported this since Plan 3.

**Architecture:**
- `combat/abilities.py` (new): `Ability(key, name, cost, needs, timing, available, run)` and `ABILITIES`; `abilities_for(srd, c)`; `find_ability(srd, c, text)`; `run_ability(enc, srd, step)`.
- `combat/reactions.py` (new): `reactions_for(enc, srd, attacker, target, off)` returns the keyword arguments for `Encounter.attack`.
- `combat/tactics.py`: enemy attacks and opportunity attacks ask `reactions_for` first.
- `ai/fight_ai.py`: the `ability` step in the schema and rules, and the character's abilities in the request.
- `bot/fights.py`: `check_steps`, `plan_text` and `_step` for `ability`; reaction switches read when the fight starts.
- `bot/core.py`, `bot/discord_app.py`: `/ability name target option amount`, with autocomplete; `/cast slot`.
- `cli_bot.py`: `isekai-dm bot --dry-run abilities`.

**Tech Stack:** Python 3.12, pytest, ruff, discord.py. No new dependencies.

**Spec:**
- [The Phase 2 roadmap](../roadmap-phase-2.md), Plan 10b.
- Design doc "Discord D&D Isekai Bot — Design", Intent: after the tutorial a player "knows the basic rules of their own class".
- SRD 5.2.1, the class chapters, levels 1–3.

**Next plans:** 11 levels 4–5 and the Gift's awakenings, 11b the Pugilist and the Iaijutsu Practitioner. Both add entries to the registry built here.

## Portfolio screenshot checklist (capture during the build)

- [ ] `/ability` with no name: a Barbarian's list with costs and uses left (Task 5)
- [ ] "I rage and charge the goblin" read as Rage, a move and an attack (Task 6)
- [ ] A Paladin's attack that hits, then Divine Smite (Task 2)
- [ ] A reaction firing by itself: the Monk's Deflect Attacks, or a Gift (Task 4)
- [ ] A Gift used from Discord, with its drawback (Task 3)
- [ ] `pytest -q` all green and `ruff check .` clean (end of Task 8)

## Global Constraints

- **Security:** API keys live in AWS, never in the code or the repo; `.env` is git-ignored and `.env.example` stays blank. Stage with `git add -A src tests docs` plus named files. `spells.txt`, `tournament.txt`, `screenshots/` and the two class documents (`572234506-Iaijutsu-Practioner.txt`, `1022388365-The-Pugilist-Class-2024.txt`) are never committed. No real API calls before Jan 23.
- **Rules are code:** the AI reads which ability a player means. The engine decides whether it's allowed and what it does.
- **Nothing is spent on a refusal.** If the engine refuses an ability, the round shows the reason, and the action, uses and slots are untouched. A test checks this for every entry in the registry.
- **The abilities, by class.** Each is checked against `feature_indexes`, so a character only sees what they have:

  | Class | Abilities |
  | --- | --- |
  | Barbarian | Rage, Reckless Attack (changes the next attack) |
  | Bard | Bardic Inspiration |
  | Cleric | Divine Spark (option: heal or harm), Turn Undead, Preserve Life |
  | Druid | Wild Shape (option: the form), Leave Wild Shape, Land's Aid |
  | Fighter | Second Wind, Action Surge |
  | Monk | Unarmed Strike (bonus action), Flurry of Blows (option: addle, push or topple), Patient Defense, Step of the Wind |
  | Paladin | Lay on Hands, Divine Smite, Divine Sense, Sacred Weapon (changes the next attack) |
  | Ranger | Move Hunter's Mark, Horde Breaker |
  | Rogue | Steady Aim; Dash, Disengage and Hide as bonus actions |
  | Sorcerer | Innate Sorcery, Metamagic (changes the next spell), Create Spell Slot, Convert Spell Slot |
  | Warlock | the invocations `invoke` accepts |
  | Any | the character's activated Gift, Off-hand Attack, Cleave (with the mastery) |

- **Defaults, so a beginner can leave things out:**
  - **Lay on Hands** with no amount heals what the target is missing, up to what's in the pool;
  - **Divine Smite** uses the free Paladin's Smite first, then the lowest slot;
  - **Preserve Life** with no target shares its healing among Bloodied allies in range, lowest HP first;
  - **Turn Undead** with no target picks every Undead in range;
  - **Focus options** of Patient Defense and Step of the Wind are used only when asked for (`option: focus`).
- **Reactions, and when each fires:**

  | Reaction | Fires when |
  | --- | --- |
  | A Gift that answers an attack | the attack would hit |
  | A Gift that answers damage | the attack hits |
  | Deflect Attacks | the attack hits with Bludgeoning, Piercing or Slashing damage; redirects only if a Focus Point is left |
  | Cutting Words | an ally within 60 feet would be hit, and the Bard has at least 2 uses left (it keeps one for Inspiration) |
  | Uncanny Metabolism | initiative is rolled with no Focus Points left |

- **The registry speaks plainly:** each ability has one line a beginner can follow, under 100 characters. A test checks the length.
- **Matching a name** ignores case, spaces and apostrophes. An unknown name gets the nearest matches: "Kaito has no Flurry. Did you mean Second Wind?"
- **Old data:** a saved fight whose plans have no `ability` steps loads as before. A profile with no reaction switches has them all on.

## File Map

- Create: `src/isekai_dm/combat/abilities.py`, `src/isekai_dm/combat/reactions.py`, `tests/test_abilities.py`, `tests/test_reactions.py`, `tests/test_bot_abilities.py`.
- Modify: `combat/tactics.py`, `ai/fight_ai.py`, `bot/fights.py`, `bot/core.py`, `bot/discord_app.py`, `bot/profiles.py`, `bot/lessons.py`, `cli_bot.py`, `cli.py`, `README.md`.
- Tests touched: `test_bot_fights.py`, `test_bot_core.py`, `test_bot_lessons.py`, `test_cli.py`, and wherever the action schema is pinned.

### Task 1: The ability registry

**Files:** create `combat/abilities.py`, `tests/test_abilities.py`.

**Interfaces:** produces `abilities_for(srd, c) -> list[Ability]`, `find_ability(srd, c, text) -> Ability`, `run_ability(enc, srd, step) -> list[str]`. A step is `{"kind": "ability", "name": key, "target": id | None, "option": str | None, "amount": int | None}`.

- [ ] **Step 1: Write failing tests.**
  - For each of the twelve classes at levels 1, 2 and 3, `abilities_for` gives exactly the table's abilities the character has.
  - A Wizard with no activated Gift has only the "Any" abilities that apply.
  - Every ability runs in a prepared fight and returns at least one line.
  - Every ability refused for lack of uses, or of a bonus action, leaves the combatant and the turn unchanged.
  - `find_ability` finds "flurry of blows", "Flurry", and "lay on hands"; an unknown name gives the nearest matches.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.** The entries call the existing methods. No rule is written twice.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: one registry of class abilities`.

### Task 2: Abilities that wait for a hit, or change what follows

**Files:** `combat/abilities.py` (`timing`: `now`, `on_hit`, `next_attack`, `next_spell`), `bot/fights.py` (`_step`, `_fighter_turn`), `tests/test_abilities.py`, `tests/test_bot_abilities.py`.

- [ ] **Step 1: Write failing tests.**
  - Attack then Divine Smite: a hit smites; a miss skips it, says so, and spends nothing.
  - Reckless Attack before an attack passes `reckless=True`; Sacred Weapon passes `sacred_weapon=True`.
  - Quickened Spell before a cast passes the metamagic; before an attack it's refused with a reason.
  - A `next_attack` ability with no attack after it in the plan is refused when the plan is made, not when it plays out.
  - Off-hand Attack and Cleave work after the attack they depend on.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: smites, reckless attacks and metamagic in a plan`.

### Task 3: Gifts in a fight

**Files:** `combat/abilities.py` (the Gift entry, from `gifts/use.py: use_gift`), `bot/fights.py`, `tests/test_bot_abilities.py`.

- [ ] **Step 1: Write failing tests.**
  - An on-hit Gift works after a hit, once a turn; a bonus-action Gift works on its own.
  - `/ability gift` and `/ability <the Gift's name>` both find it.
  - Asking for a Gift that is a reaction, or fires by itself, explains which it is.
  - The drawback appears in the round's lines, and uses are written back to the character after the fight.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: using a Gift in a Discord fight`.

### Task 4: Reactions that fire by themselves

**Files:** create `combat/reactions.py`, `tests/test_reactions.py`; `combat/tactics.py` (`enemy_turn` and opportunity attacks pass its result to `Encounter.attack`), `bot/profiles.py` (`reactions_off`), `bot/fights.py` (the switches are saved with the fight).

- [ ] **Step 1: Write failing tests.**
  - Each row of the reactions table: it fires when its rule is met, and doesn't when it isn't.
  - A fighter who has used their reaction, or can't act, doesn't react.
  - Two possible reactions to one attack: only the first in the fixed order fires.
  - A reaction that is switched off never fires, and the others still do.
  - A reaction that turns out not to be needed (the attack misses anyway) spends nothing.
  - Opportunity attacks still use the reaction, so a fighter who made one can't Deflect that round.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: reactions fire when they would help`.

### Task 5: `/ability`

**Files:** `bot/core.py`, `bot/discord_app.py` (`/ability name target option amount`, autocomplete for `name` from the character's list; `/cast slot`), `bot/fights.py` (`check_steps`, `plan_text`), `tests/test_bot_core.py`, `tests/test_bot_abilities.py`.

- [ ] **Step 1: Write failing tests.**
  - `/ability` with no name, in or out of a fight, privately lists the character's abilities: name, cost, uses left, one line each. Reactions are listed separately, with on or off.
  - `/ability rage` adds the step and echoes "📝 Goro: Rage."
  - `/ability` with a reaction's name and the option `off` or `on` flips the switch.
  - An ability that needs a target and has none asks for one: "Who? Add a target."
  - Outside a fight, using an ability says it's for fights and spends nothing.
  - `/cast spell slot:2` casts with a 2nd-level slot; a slot the character doesn't have is refused.
  - The list fits in one Discord message for every class at level 3.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the ability command`.

### Task 6: Reading abilities from a message

**Files:** `ai/fight_ai.py` (`ability` in `STEP_KINDS`; `ability`, `option` and `amount` in the schema; `MAX_STEPS = 6`; the character's abilities in the request; the rules text), `bot/dm.py` or wherever plans are read, `tests/test_bot_abilities.py`.

- [ ] **Step 1: Write failing tests.**
  - The request lists only this character's abilities, each with its one line.
  - "I rage and charge the goblin", scripted as Rage, a move and an attack, becomes those three steps.
  - An ability the character doesn't have, returned by the model, is refused by `check_steps`, not run.
  - The schema stays strict: every property is required and nullable, with no extra properties.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: plans can use class abilities`.

### Task 7: Teaching it

**Files:** `bot/lessons.py` (a class feature becomes teachable when it has an entry in the registry; using it in a fight passes its lesson), `bot/fights.py` (record which abilities each fighter used), `bot/core.py` (the round prompt offers one ability the player hasn't tried: "💡 You could also try Second Wind: /ability"), `tests/test_bot_lessons.py`.

- [ ] **Step 1: Write failing tests.**
  - Using Rage in a fight passes the Rage lesson, once.
  - The hint is private, appears at most once a round, never repeats an ability already used, and stops with `/tips off`.
  - An ability with no uses left is never suggested.
  - Lessons for passive features are unchanged.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: fights teach class features`.

### Task 8: The dry run, README and PR

**Files:** `cli_bot.py` (`abilities_dry_run`: a Barbarian, a Paladin and a Monk against SRD monsters; `/ability` lists; Rage; a smite that lands and one that is skipped; Flurry of Blows; Deflect Attacks firing by itself; a Gift), `cli.py`, `README.md` ("### Using your class in a fight"), `tests/test_cli.py`.

- [ ] **Step 1: Write failing tests.** The dry run is reproducible and shows each step above in order.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Run `python -m pytest -q`, plain `pytest -q` and ruff.** Run `isekai-dm bot --dry-run abilities` from PowerShell, save the output to a file, and look at it. Commit: `feat: the abilities dry run and readme`.
- [ ] **Step 4: Push, and open one PR, ready for review, with the screenshot checklist at the top.** Check that CI passes before offering to merge.

## Review Focus

1. **Nothing is spent on a refusal or a skipped ability:** no action, use, slot or Gift.
2. **Reactions never fire when switched off,** never fire twice in a round, and never cost anything when they weren't needed.
3. **The model can't grant an ability.** Everything it returns passes `check_steps`.
4. **Uses survive the fight:** what was spent is written back to the character, including after a bot restart mid-fight.
5. **Enemy turns play as before** for a party with no reactions.

## Not in this plan (ledger if touched)

- Features from level 4 on (Plan 11).
- The two new classes (Plan 11b).
- Asking a player mid-round whether to react.
- Class abilities outside fights (healing with Lay on Hands between fights, for example).
- Monster reactions.
