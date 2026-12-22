# Levels 4 and 5, and the Gift's Awakenings (Phase 2, Plan 11) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task, inline (Native). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** graduates grow to level 5, with every class's features working in Discord fights, a Gift that visibly awakens, and level-up picks the player can change. Nothing here calls the API during the build.

**A gap this plan has to close first: nobody can rest.** The engine has Short and Long Rests, but the Discord bot never uses them. A fight writes lost hit points, spent slots and used abilities back to the character, and nothing gives them back. A Wizard who casts both slots has none for the rest of the game. It affects players today, and five of the level-5 features are about rests, so it's Task 1.

**Decisions to note:**
- **Rests:**
  - `/session start` gives every party member a Long Rest, because time passes between sessions. If a fight was left unfinished, there's no rest.
  - The DM can call a rest during a session, up to two Short Rests and one Long Rest.
  - On a Short Rest, the bot spends Hit Point Dice for the player: one at a time, while at least half a die's worth of hit points is missing.
- **Only graduates pass level 3.** A newcomer stops at 3 until the tournament. In a mixed party, a milestone raises each member to their own cap.
- **Level 4's choice** is an Ability Score Improvement or one of three feats: Alert, Savage Attacker or Skilled. The suggestion is always the Ability Score Improvement.
  - **Grappler** comes with Plan 11b, which builds grappling. **Magic Initiate** needs a second spell list with its own casting ability, so it's left out and the refusal says so.
  - **The backgrounds' feats start working.** A Criminal should already have Alert and a Soldier Savage Attacker, but the engine never applied them. This plan turns both on. Acolytes and Sages still wait for Magic Initiate.
- **Extra Attack plays itself.** Most beginners will plan one attack, so the second swing follows automatically: at the same target or, if it fell, at the nearest enemy the weapon can reach. A plan with two attacks uses them as written.
- **The Gift's growth already works.** At levels 3 and 5 it gains a die, a use or a +1, and the engine applies it. What's missing is anyone being told. An awakening is that moment: a section in the Status Update, a line in the thread, and a note to the DM. Characters who are already level 3 hear about it at their next milestone.
- **Picks can be changed until the next level-up,** outside a fight, with `/character pick`. A beginner can try a choice and change their mind. This also covers the Wizard's Memorize Spell, more generously than the rules do.
- **Features with nothing to do on this board** are listed in the Status Update and left to the DM: Slow Fall (nobody falls) and the steed from Faithful Steed (no mounts yet).
- **Revivify is wired up but refused for now,** because it uses up a 300 gp diamond and those arrive with Plan 13. The refusal says so and spends nothing.
- **Cunning Strike's Poison** needs a Poisoner's Kit, so it also waits for Plan 13. Trip and Withdraw work.
- **Of the new level-5 invocations, only Thirsting Blade is built.** The five a Warlock is suggested by level 5 all exist already.

**Architecture:**
- `rules/levelup.py`, `rules/features.py`, `rules/spellcasting.py`, `rules/invocations.py`: levels 4 and 5 as data and checks. `rules/feats.py` (new): what each feat does.
- `combat/encounter.py`: attacks left in the Attack action. Class features go in their existing mixins.
- `combat/abilities.py`, `combat/reactions.py`: new registry entries. The Discord side needs no new commands for them.
- `bot/rests.py` (new): rests for a party. `bot/levelups.py`: suggestions, caps, swaps. `present/status_update.py`: the awakening.

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies.

**Spec:**
- [The Phase 2 roadmap](../roadmap-phase-2.md), Plan 11 and "Rules for every Phase 2 plan".
- SRD 5.2.1: class tables and features for levels 4 and 5, feats, resting. Feature text is in `srd/data/5e-SRD-Features.json`.

**Next plans:** 11b the Pugilist and the Iaijutsu Practitioner, 11c the Pugilist's other two subclasses, 12 monsters that cast spells.

## Portfolio screenshot checklist (capture during the build)

- [ ] A Short Rest in the thread: hit points, dice spent and what came back (Task 1)
- [ ] A level-4 Status Update with the Ability Score Improvement explained (Task 7)
- [ ] A Gift awakening: before and after (Task 7)
- [ ] A Fighter's round with Extra Attack finding a second target (Task 4)
- [ ] Stunning Strike landing, and Uncanny Dodge firing by itself (Task 5)
- [ ] `/character pick` changing a choice (Task 8)
- [ ] `pytest -q` all green and `ruff check .` clean (end of Task 9)

## Global Constraints

- **Security:** API keys live in AWS, never in the code or the repo; `.env` is git-ignored and `.env.example` stays blank. Stage with `git add -A src tests docs` plus named files. `spells.txt`, `tournament.txt`, `screenshots/`, `572234506-Iaijutsu-Practioner.txt` and `1022388365-The-Pugilist-Class-2024.txt` are never committed. No real API calls before Jan 23.
- **Names:** no real anime IP, and nothing from D&D outside the SRD.
- **Rules are code:** the AI may call a rest or a milestone. The engine decides whether it's allowed and what it does.
- **Nothing is spent on a refusal,** as in Plan 10b. The registry-wide test covers every new entry.
- **Old data loads as before:** a character without `feats`, a profile without `picks` or `awakened`, a session without `rests`, and a saved fight whose turns have no `extra_attacks`.
- **What each class gains** (every number comes from the vendored class tables, except those marked *):

  | Class | Level 4 | Level 5 |
  | --- | --- | --- |
  | All | Ability Score Improvement or a feat | proficiency bonus +3; damage cantrips gain a die |
  | Barbarian | a 3rd weapon mastery | Extra Attack, Fast Movement |
  | Bard | a cantrip | Font of Inspiration; the die becomes a d8 |
  | Cleric | a cantrip | Sear Undead |
  | Druid | a cantrip; 6 Wild Shape forms, up to Challenge Rating 1/2* | Wild Resurgence |
  | Fighter | a 4th weapon mastery | Extra Attack, Tactical Shift |
  | Monk | Slow Fall | Extra Attack, Stunning Strike; the die becomes a d8 |
  | Paladin | — | Extra Attack, Faithful Steed, 2nd-level slots |
  | Ranger | — | Extra Attack, 2nd-level slots |
  | Rogue | — | Cunning Strike, Uncanny Dodge; Sneak Attack 3d6 |
  | Sorcerer | a cantrip | Sorcerous Restoration |
  | Warlock | a cantrip | two more invocations; both slots become 3rd level |
  | Wizard | a cantrip | Memorize Spell |

  Bards, Clerics, Druids, Sorcerers and Wizards get 3rd-level slots at level 5. Forms still can't have a Fly Speed.
- **Spells always prepared from level 5:**

  | Subclass | Spells |
  | --- | --- |
  | Life Domain | Mass Healing Word, Revivify |
  | Oath of Devotion | Aid, Zone of Truth |
  | Draconic Sorcery | Fear, Fly |
  | Fiend Patron | Fireball, Stinking Cloud |
  | Circle of the Land | Arid: Fireball. Polar: Sleet Storm. Temperate: Lightning Bolt. Tropical: Stinking Cloud |
  | Every Paladin | Find Steed, plus one free casting per Long Rest |

- **Fight budgets:** 375 XP per fighter at level 4 and 750 at level 5. The strongest single monster is Challenge Rating 1 at level 4 and 2 at level 5. Levels 1–3 are unchanged.

## Review Focus

- **A character who levelled before this plan** and has no recorded picks: `/character pick` explains it and changes nothing (Task 8).
- **A party with one graduate and one newcomer** at a milestone: the graduate reaches 4, the newcomer stays at 3 and gets no empty Status Update (Task 7).
- **A raised Constitution** at level 4: hit points go up for every earlier level too, and current hit points rise by the same amount (Task 3).
- **A pick changed while hurt, or with slots spent:** the damage and the spent slots stay (Task 8). Changing a pick is never a free heal.
- **The first swing ends the fight, or the attacker drops** between swings: no second swing, no error (Task 4).

## File Map

- Create: `src/isekai_dm/bot/rests.py`, `src/isekai_dm/rules/feats.py`, `tests/test_bot_rests.py`, `tests/test_feats.py`, `tests/test_levels_4_5.py`, `tests/test_extra_attack.py`, `tests/test_level_5_features.py`.
- Modify: `rules/` (`levelup.py`, `features.py`, `spellcasting.py`, `invocations.py`, `character.py`, `derived.py`, `rest.py`), `srd/spell_profiles.py`, `combat/` (`encounter.py`, `class_features.py`, `monk.py`, `cleric.py`, `druid.py`, `bard.py`, `movement.py`, `abilities.py`, `reactions.py`, `spells.py`), `bot/` (`levelups.py`, `fights.py`, `core.py`, `dm.py`, `sessions.py`, `profiles.py`, `lessons.py`, `discord_app.py`), `ai/fight_ai.py`, `ai/prompts/dm_rules.md`, `present/status_update.py`, `present/status.py`, `cli.py`, `cli_bot.py`, `README.md`.
- Tests touched: `test_levelup.py`, `test_bot_levelups.py` (the level-3 cap), `test_status_update.py`, `test_monk_martial_arts.py`, `test_features.py`, `test_bot_fights.py`, `test_cli.py` (seeded output changes once Soldiers roll Savage Attacker).

### Task 1: Rests in Discord

**Files:** create `bot/rests.py`, `tests/test_bot_rests.py`; `ai/fight_ai.py` (`REST_TOOL`), `ai/prompts/dm_rules.md`, `bot/dm.py`, `bot/core.py` (`_cmd_session_start`), `bot/sessions.py`, `bot/lessons.py`.

**Interfaces:** produces
- `rest_refusal(store, server, party_name, kind) -> str | None`, with `kind` `"short"` or `"long"`;
- `party_rest(srd, store, server, party_name, kind, rng) -> list[str]`: rests every living member, saves them, counts the rest in the session's `rests: {"short": n, "long": n}`, passes the `resting` lesson, and returns the thread's lines.

`REST_TOOL` is named `rest` and takes `kind` and a one-sentence `reason`. It's offered only when a rest is allowed.

- [ ] **Step 1: Write failing tests.**
  - A Wizard with no slots left has them all after `/session start`. With a fight still on, they don't.
  - A Short Rest gives back what the engine's `short_rest` does, and spends dice only while `max_hp - current_hp >= hit_die // 2`.
  - The post reads "🏕️ Short Rest: Kaito +7 HP (1 die); Mira is unhurt." A Long Rest reads "🌙 Long Rest: everyone is back to full strength."
  - The third Short Rest and the second Long Rest in a session are refused, and so is any rest during a fight. The refusal goes to the DM, and nothing changes.
  - An absent member rests too. A fallen character doesn't.
  - "Short and long rests" is ticked in `/lessons` afterwards.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.** Call `rules/rest.py`; write no rest rule twice.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: rests in Discord`.

### Task 2: Levels 4 and 5 in the rules

**Files:** `rules/levelup.py` (`MAX_LEVEL_NOW = 5`), `rules/features.py`, `rules/spellcasting.py`, `rules/invocations.py`, `combat/monk.py`, `tests/test_levels_4_5.py`.

**Interfaces:** `level_up` gains `weapon_mastery: str | None` and uses `cantrips: list[str]` for the new ones only. `wild_forms` at level 4 is the full list of six. `wild_shape_forms(srd, level) -> frozenset[str]` replaces `wild_shape_forms(srd)`.

- [ ] **Step 1: Write failing tests.**
  - The two known bugs: a level-5 Monk's Martial Arts die is 1d8 (`class_specific["martial_arts_die"]`), and `mastery_count` is 3 for a level-4 Barbarian and 4 for a level-4 Fighter. Level-1 characters are unchanged.
  - For each class, every row of the "What each class gains" table that is a count, a die or a slot.
  - A new cantrip is required at level 4 for the six classes that learn one, must be on the class list, and can't be a repeat. A Fighter offering one is refused.
  - A level-4 Druid may take Black Bear, not Brown Bear (Challenge Rating 1) and not Giant Wasp (it flies).
  - A Warlock adds two invocations at level 5. Thirsting Blade needs level 5 and Pact of the Blade.
  - Each row of the "always prepared" table, at level 5 and not at 4.
  - Level 6 is refused: "Levels above 5 arrive with a later update."
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.** The ability-score choice arrives in Task 3, so level 4 goes through here without one.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: levels 4 and 5 in the rules`.

### Task 3: Ability scores and feats

**Files:** create `rules/feats.py`, `tests/test_feats.py`; `rules/levelup.py`, `rules/character.py` (`feats: tuple[str, ...] = ()`), `rules/derived.py`, `combat/combatant.py`, `combat/class_features.py`, `present/status.py`.

**Interfaces:** `level_up` gains `increase: dict[str, int] | None` and `feat: str | None`, plus `feat_skills=()` for Skilled. Level 4 needs exactly one of `increase` and `feat`. `has_feat(srd, ch, index) -> bool` is true for a chosen feat or the background's.

- [ ] **Step 1: Write failing tests.**
  - `{"str": 2}` and `{"str": 1, "con": 1}` are accepted. `{"str": 3}`, three abilities, and anything taking a score above 20 are refused.
  - Constitution 13 → 14 at level 4 adds 1 hit point for each of the four levels, to both maximum and current.
  - Alert adds the proficiency bonus to initiative, for the feat and for a Criminal. A Criminal choosing Alert is told they already have it.
  - Savage Attacker rolls the weapon's dice twice and keeps the better total, once a turn, and the explanation shows both rolls.
  - Skilled adds exactly three new skills.
  - Grappler and Magic Initiate are refused with "comes with a later update"; an Epic Boon is refused for its level.
  - `/status` lists feats. A saved character without `feats` loads.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.** Alert's initiative swap needs a question mid-fight, so it's left out and its line doesn't mention it.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: ability score improvements and feats`.

### Task 4: Extra Attack

**Files:** `combat/encounter.py` (`TurnState.extra_attacks: int = 0`), `combat/class_features.py` (`attacks_per_action(srd, c) -> int`), `bot/fights.py`, `tests/test_extra_attack.py`.

**Interfaces:** `Encounter.attack` spends the Action for the first attack and adds `attacks_per_action - 1` to `extra_attacks`. While that is above 0, the next attack on the attacker's own turn spends one of those instead. Discord fights use `next_target(enc, srd, me, weapon, last) -> str | None`: the same target if it's still up, or the nearest enemy the weapon can reach from here, lowest hit points first on a tie.

- [ ] **Step 1: Write failing tests.**
  - A level-5 Fighter attacks twice with one Action and is refused a third time. Action Surge gives two more.
  - Two attacks for the five classes with the feature. One for a level-4 Fighter, a level-5 Rogue, a Druid in Wild Shape, and any opportunity attack.
  - Thirsting Blade: two with the pact weapon, one with anything else.
  - Moving between the two attacks works.
  - In a Discord round, one planned attack makes two swings. If the first drops the target, the second goes to the next enemy in reach. With no one in reach, there's no second swing and no error line.
  - Two planned attacks at different targets are followed as written, with no third.
  - Attack then Divine Smite: if the first swing misses and the second hits, the smite lands on the second. It's never spent twice.
  - The fight ending on the first swing, or the attacker dropping, stops the second.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.** Reckless Attack already lasts the turn, so the second swing keeps it.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: extra attack`.

### Task 5: Level 5 for the fighters

**Files:** `rules/derived.py`, `combat/class_features.py`, `combat/monk.py`, `combat/movement.py`, `combat/abilities.py`, `combat/reactions.py`, `tests/test_level_5_features.py`, `tests/test_reactions.py`.

New registry entries:

| Entry | Kind | Rule |
| --- | --- | --- |
| Stunning Strike | on a hit, once a turn, 1 Focus | Constitution save, DC 8 + Wisdom + proficiency. Fail: Stunned until the Monk's next turn. Success: half Speed, and the next attack on it has Advantage |
| Cunning Strike | with an attack; option `trip` or `withdraw` | costs one Sneak Attack die. Trip: Dexterity save, DC 8 + Dexterity + proficiency, or Prone (Large or smaller). Withdraw: the next move, up to half Speed, provokes nothing |
| Uncanny Dodge | reaction | halves the damage of a hit from an attacker the Rogue can see |

- [ ] **Step 1: Write failing tests.**
  - Each entry above, on a success and on a failure.
  - Cunning Strike with no Sneak Attack on the hit does nothing and says so. `poison` is refused with the reason.
  - Reactions answer in this order: the Gift, Deflect Attacks, Uncanny Dodge, Cutting Words. Only one fires.
  - Fast Movement: +10 feet, but not in Heavy armor.
  - Tactical Shift: after Second Wind, the next move of up to half Speed provokes nothing and doesn't use the turn's movement.
  - A Stunned enemy loses its turn and the round goes on.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: level 5 features for the martial classes`.

### Task 6: Level 5 for the casters

**Files:** `rules/features.py` (`RESOURCES`), `rules/rest.py`, `srd/spell_profiles.py`, `combat/bard.py`, `combat/cleric.py`, `combat/druid.py`, `combat/spells.py`, `combat/encounter.py`, `combat/abilities.py`, `tests/test_level_5_features.py`, `tests/test_spell_profiles.py`.

- [ ] **Step 1: Write failing tests.**
  - **Font of Inspiration:** a Short Rest restores every use, and the entry Regain Inspiration trades a slot for one use.
  - **Sear Undead:** each Undead that fails against Turn Undead takes Wisdom-modifier d8s of Radiant damage (at least 1d8), rolled once, and stays turned.
  - **Wild Resurgence:** a slot buys a use of Wild Shape when none are left, once a turn. A use buys a level 1 slot, once per Long Rest.
  - **Sorcerous Restoration:** a Short Rest gives back up to 2 Sorcery Points at level 5, once per Long Rest.
  - **Faithful Steed:** Find Steed can be cast once without a slot.
  - **Level-3 spells in a fight:**

    | Spell | What the test pins |
    | --- | --- |
    | Fireball, Lightning Bolt | 8d6, Dexterity for half; 9d6 from a 4th-level slot |
    | Call Lightning | 3d10, Dexterity for half, everyone within 5 feet of the point; again on later turns as an action, with no new slot |
    | Spirit Guardians | 15 feet around the Cleric, moving with them. An enemy that enters or ends its turn there takes 3d8 Radiant, Wisdom for half, once a turn; its Speed there is halved. Today the engine only spends the slot |
    | Mass Healing Word | a Bonus Action, 2d4 + the casting modifier, up to 6 creatures |
    | Vampiric Touch | 3d6 on a hit, and the caster heals half the damage dealt |
    | Fear | Frightened on a failed save (missing today) |
    | Hypnotic Pattern | Charmed, Incapacitated and Speed 0, ending when the target takes damage |
    | Slow | half Speed, −2 AC and Dexterity saves, no Reactions, one attack; the save repeats each turn |

  - **Counterspell** is refused in a fight until monsters cast spells (Plan 12). **Revivify** on an ally who died within a minute is refused for want of a diamond; after a minute, for time. Neither spends anything.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.** Revivify calls the existing `combat/hp.py: revivify` with `diamond=False` until Plan 13.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: level 5 features and spells for casters`.

### Task 7: Milestones past 3, and awakenings

**Files:** `bot/levelups.py`, `bot/fights.py` (budgets, `cr_cap`), `bot/dm.py`, `bot/profiles.py` (`awakened: []`), `ai/fight_ai.py` (`MILESTONE_TOOL`, `milestone_result`), `ai/prompts/dm_rules.md`, `present/status_update.py`, `tests/test_bot_levelups.py`, `tests/test_status_update.py`, `tests/test_bot_fights.py`.

**Interfaces:** `level_cap(profile) -> int` is 5 for a graduate and 3 otherwise. `awakening_text(gift, told: list[int], level: int) -> str | None` compares the Gift at the last level the player was told about with the Gift now.

Suggested picks:
- **Ability scores:** the class's main ability and Constitution +1 each if both are odd, otherwise +2 to the main ability. At 20, the points go to Constitution.
- **Cantrip and mastery:** a preference list per class, filtered by what the engine allows. **Druid:** the four known forms plus Black Bear and Warhorse.
- **Level-3 spells:** only spells the fights play out. Fireball (Wizard, Sorcerer), Mass Healing Word (Bard), Spirit Guardians (Cleric), Call Lightning (Druid), Vampiric Touch (Warlock).

- [ ] **Step 1: Write failing tests.**
  - All twelve kits with all four backgrounds, and every pregen, reach level 5 with the suggested picks.
  - A graduate goes from 3 to 4. A newcomer at 3 doesn't. In a mixed party each stops at their own cap, and one left at the cap gets no Status Update. With everyone at their cap, the tool isn't offered.
  - The Status Update explains the ability increase ("Strength 17 → 18: +1 to hit and damage with your Katana"), Extra Attack, and the +3 proficiency bonus.
  - The awakening section reads "🌀 Your Gift awakens: Ember Fang", then before and after in the Gift's own words, then "Its price is unchanged."
  - A character at level 3 who was never told gets the level-3 awakening on reaching 4. The next one comes at 5, and no level is announced twice.
  - No Gift means no section. The thread gets "🌀 Kaito's Gift awakens." and the DM's tool result names it.
  - The budgets and Challenge Ratings in Global Constraints. A tournament match is unaffected.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: graduates level up, and Gifts awaken`.

### Task 8: Changing a pick

**Files:** `bot/levelups.py`, `bot/core.py` (`_cmd_pick`), `bot/discord_app.py` (`/character pick choice value`, both optional, `choice` with autocomplete), `present/status_update.py`, `tests/test_bot_levelups.py`, `tests/test_bot_core.py`.

**Interfaces:**
- `milestone` saves `picks = {"level", "before": Character.to_dict(), "kwargs"}` in the profile.
- `suggested_choices(srd, ch, fixed: dict | None = None)` keeps the player's own picks and fills in the rest.
- `change_pick(srd, store, server, player, choice, value) -> tuple[Character, list[str]]` runs `level_up` again from `before`, then copies only the fields a level-up sets onto the current character.

- [ ] **Step 1: Write failing tests.**
  - `/character pick` alone privately lists this level's choices, the current pick and the options, in one Discord message for every class.
  - `/character pick choice:ability value:"str 1, con 1"` changes it. So do `feat`, `cantrip`, `mastery`, `subclass`, `metamagic`, `invocations`, `forms`, `expertise` and `spells`.
  - An illegal value is refused in the engine's words, and the character is unchanged.
  - Changing a pick keeps lost hit points, spent slots, used abilities, the Gift, and anything else that happened since. Swapping away from Constitution lowers maximum hit points and never takes current ones below 1.
  - Refused during a fight. Refused at level 1, and for a character who levelled before this plan: "Your next level-up will have picks you can change."
  - The next milestone closes the old picks and opens the new ones.
  - Status Updates end with "Change a pick any time before your next level: /character pick".
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: change a level-up pick`.

### Task 9: Dry run and README

**Files:** `cli_bot.py` (`levels_dry_run`), `cli.py`, `README.md` (rests, levels 4 and 5, awakenings, `/character pick`), `tests/test_cli.py`.

- [ ] **Step 1: Write a failing test.** `isekai-dm bot --dry-run levels` runs offline with a fixed seed and shows, in order: graduates at level 3; the milestone to 4 with a Status Update and a late level-3 awakening; a pick changed; a new session's Long Rest; the milestone to 5 with the second awakening; a fight with Extra Attack, Stunning Strike and Fireball; and a Short Rest.
- [ ] **Step 2: Run it and watch it fail.**
- [ ] **Step 3: Implement,** and re-pin any seeded output that changed because Soldiers now roll Savage Attacker.
- [ ] **Step 4: Run pytest and ruff.** Commit: `docs: levels 4 and 5 demo and readme`.
- [ ] **Step 5: Final review and PR.** The branch is `feat/levels-4-and-5`. The PR body starts with the screenshot checklist.

## After Jan 23 (live check)

One short live session with a graduated party: the DM calls a Short Rest and a milestone when the story earns them, and names the awakened Gift in its narration. It costs a few cents; say so before running it.
