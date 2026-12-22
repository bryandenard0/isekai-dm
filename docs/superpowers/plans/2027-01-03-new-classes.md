# The Pugilist and the Iaijutsu Practitioner (Phase 2, Plan 11b) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task, inline (Native). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** two new classes, playable from the White Void to level 5:
- **the Pugilist,** a brawler who fights with fists and whatever is at hand, and runs on Moxie;
- **the Iaijutsu Practitioner,** a swordfighter whose best strike is the one that leaves the scabbard.

They work everywhere the twelve SRD classes do: the White Void, `/status`, `/ability`, level-ups, lessons, the tournament and the DM's notes. Nothing here calls the API during the build.

**What it builds on:**
- **Plan 10b:** the ability registry and automatic reactions. Both classes are mostly entries in it.
- **Plan 11:** level 4's Ability Score Improvement, Extra Attack, and choosing a subclass by command.
- **The engine already has** the pieces of similar features: the Monk's bonus strikes, Deflect Attacks, Lay on Hands, temporary HP, critical hits on a 19.

**Decisions to note:**
- **The sources stay out of the repo,** which is public. The two documents are read from the project folder and never committed.
  - **The Pugilist** (Sterling Vermin Adventuring Co.) declares its game mechanics Open Game Content under the Open Game License 1.0a. Its names, story text and art are reserved. We use the mechanics, include the licence and its copyright notice, and write every description ourselves.
  - **The Iaijutsu Practitioner** (StevTheRenegade, inspired by Quel's class on D&D Wiki) states no licence. We build our own version of its ideas, write every description ourselves, and credit both.
- **Class data lives beside the SRD data, not in it.** `srd/data/` stays a clean copy of its source. The new records are in `src/isekai_dm/homebrew/`, in the same shape, and the loader adds them.
- **Subclasses in this plan:** all four Iai Schools, and four of the Pugilist's six. Dog and Hound and Hand of Dread need new machinery, so they are Plan 11c.
- **Grappling and shoving come into the engine for everyone,** because the Pugilist's level 3 feature uses them. They follow the SRD's Unarmed Strike options. The Grappler feat, left out of Plan 11, becomes a level 4 choice here.
- **Both classes stop at level 5,** like the others.
- **Rulings where the Iaijutsu document is silent, or was written for the 2014 rules:**
  - **Every fight starts with the blade sheathed.**
  - **Any attack with the Iai Blade draws it.** The bonus for drawing applies to that attack only. Sheathing it again is a Bonus Action, so the steady rhythm is draw, strike, sheathe.
  - **The free hand:** the draw bonus and every "while sheathed" benefit need a hand free, so a Shield turns them off.
  - **Shaking off the blood** (Chiburi) is a line of story, never a penalty. The document leaves the penalty to the DM, and in this bot rules are code.
  - **Concentrated Blow** doubles the strike's total damage, after a critical hit is rolled. Taking damage while waiting calls for a Concentration save, as for a spell.
  - **No Weapon Mastery,** as in the document.
- **Weapon Refinement** (fusing a magic weapon into the blade, level 3) needs magic items, so it arrives with Plan 13. Until then, its level 3 line says it comes with treasure.
- **Improvised weapons** are one record, "Improvised Weapon": 1d4 bludgeoning, no properties. The DM and the player say what it is.

**Architecture:**
- `src/isekai_dm/homebrew/` (new): `classes.json`, `levels.json`, `subclasses.json`, `features.json`, `equipment.json`, `SOURCE.md`, `OGL-1.0a.txt`.
- `srd/loader.py`: adds the homebrew records to its tables; each carries `"source": "homebrew"`.
- `combat/grapple.py` (new): grapple, shove, escape, and moving while grappling.
- `combat/pugilist.py`, `combat/iaijutsu.py` (new): one mixin each, as for the other classes.
- `combat/combatant.py`: `sheathed: bool`, `grappling: str | None`, `focused_blow: bool`, all round-tripped.
- `rules/features.py`: `LEVEL_CHOICES` and `RESOURCES` for both; `rules/derived.py`: Armor Class.
- `combat/abilities.py`, `combat/reactions.py`: their entries.
- `bot/kits.py`, `bot/void_text.py`, `bot/levelups.py`: starting kits, pitches, suggested picks.

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies.

**Spec:**
- The two class documents in the project folder, levels 1–5. Where this plan and a document differ, this plan's rulings win.
- [The Phase 2 roadmap](../roadmap-phase-2.md), Plan 11b, and its decisions of Dec 22, 2026.
- SRD 5.2.1: Unarmed Strike (Damage, Grapple, Shove), the Grappled condition, improvised weapons, Bloodied, temporary HP.

**Next plans:** 11c the Pugilist's other two subclasses, 12 monsters that cast spells, 13 treasure (Weapon Refinement).

## Portfolio screenshot checklist (capture during the build)

- [ ] The White Void offering 14 classes, with the two new pitches (Task 8)
- [ ] An Iaijutsu Practitioner's round: draw, strike with the bonus shown, sheathe (Task 3)
- [ ] A Pugilist's One-Two Punch, and Bloodied But Unbowed firing by itself (Task 6)
- [ ] A grapple on the battle board, and the escape check (Task 2)
- [ ] `/ability` for both classes at level 3 (Task 7)
- [ ] `/credits` with the new notices (Task 1)
- [ ] `pytest -q` all green and `ruff check .` clean (end of Task 9)

## Global Constraints

- **Security:** API keys live in AWS, never in the code or the repo; `.env` is git-ignored and `.env.example` stays blank. Stage with `git add -A src tests docs` plus named files. `spells.txt`, `tournament.txt`, `screenshots/`, `572234506-Iaijutsu-Practioner.txt` and `1022388365-The-Pugilist-Class-2024.txt` are never committed. No real API calls before Jan 23.
- **No sentence from either document appears in the repo.** Every description is written fresh. While the documents are in the project folder, a local-only check compares every homebrew description with them and fails on any run of 8 or more matching words. The check skips itself when the files are absent, as on CI.
- **Every player-facing description** is one or two plain sentences a beginner can follow, and no more than 200 characters.
- **The Pugilist, levels 1–5:**
  - **Core:** d10 hit die; Strength and Constitution saves; two skills from Acrobatics, Athletics, Deception, Intimidation, Perception, Sleight of Hand and Stealth; Simple and improvised weapons; Light armor.

    | Level | Fist die | Moxie | Gains |
    | --- | --- | --- | --- |
    | 1 | d8 | — | Fisticuffs, Iron Chin |
    | 2 | d8 | 2 | Moxie, Bloodied But Unbowed, Swagger Streak |
    | 3 | d8 | 2 | Heavy Hitter, subclass |
    | 4 | d8 | 3 | Ability Score Improvement, Dig Deep |
    | 5 | d10 | 3 | Extra Attack, Haymaker |

  - **Fisticuffs:** with no Shield, and Light or no armor, the fist die replaces the damage die of Unarmed Strikes, Simple Melee weapons and improvised weapons. An Unarmed Strike is available as a Bonus Action. Improvised weapons have Sap.
  - **Iron Chin:** Armor Class is 12 + Constitution modifier, under the same conditions. It's used only when better than the armor worn.
  - **Moxie** returns on a Short or Long Rest. One point buys one of these, as a Bonus Action:
    - **Brace Up:** temporary HP equal to the fist die + level + Constitution modifier;
    - **One-Two Punch:** two Unarmed Strikes;
    - **Stick and Move:** one Unarmed Strike, and Dash or Disengage.
  - **Bloodied But Unbowed,** once per rest: a Reaction to taking damage that restores all Moxie. If Bloodied, it also gives temporary HP equal to 4 × level.
  - **Swagger Streak:** after a failed Strength, Dexterity, Constitution or Charisma check, spend a point to add the fist die. If it still fails, the point comes back and the feature is spent until a rest.
  - **Heavy Hitter:** an Unarmed Strike that hits can also Grapple or Shove.
  - **Dig Deep,** once per Long Rest: a Bonus Action for Resistance to Bludgeoning, Piercing and Slashing damage, and Exhaustion below 6 is ignored. It lasts 10 minutes. It can be used again by taking an Exhaustion level, never one that would reach 6.
  - **Haymaker:** spend a point on an attack. A hit deals maximum damage and gives the point back; a miss loses it.
- **The Pugilist's subclasses at level 3:**
  - **Sweet Science:** Unarmed Strikes are critical on a 19 or 20. **Cross Counter:** a Reaction and 1 Moxie cut a melee attack's damage by 1d10 + Strength modifier + level; if nothing is left, strike back.
  - **Squared Circle:** at the start of the turn, each creature it has Grappled takes the fist die + Strength modifier. A hit can both Grapple and Shove. 1 Moxie gives Disadvantage on a roll against the grapple. Training in Acrobatics or Athletics, or Expertise if already trained.
  - **Street Saint:** once per rest, for a minute, either +1d4 Radiant on Unarmed Strikes (2d4 against Fiends and Undead), or Resistance to Necrotic damage and +1d4 on saves. A healing pool of 3 × level.
  - **Piss and Vinegar:** training in Intimidation, plus the Strength modifier (at least +1). A Bonus Action insult at 60 feet: a failed Wisdom save means the fist die + Constitution modifier Psychic damage, and Disadvantage on attacks against anyone else until the Pugilist's next turn.
- **The Iaijutsu Practitioner, levels 1–5:**
  - **Core:** d10 hit die; Dexterity and Charisma saves; three skills from Acrobatics, Animal Handling, Athletics, History, Insight, Persuasion, Perception, Sleight of Hand and Survival; the Iai Blade and improvised weapons; Light and Medium armor.

    | Level | Blade die | Draw bonus | Gains |
    | --- | --- | --- | --- |
    | 1 | d6 | Charisma | Iai Blade, the draw |
    | 2 | d6 | Charisma | Breathing Technique |
    | 3 | d6 | Charisma | Iai School, Weapon Refinement (Plan 13) |
    | 4 | d6 | Charisma | Ability Score Improvement |
    | 5 | d8 | 2 × Charisma | Quick Hands |

  - **The Iai Blade:** a Martial melee weapon with Finesse, slashing, one-handed. Only a Practitioner is trained in it. It counts as a katana in story.
  - **The draw bonus** is extra damage on a hit with a blade that was sheathed. It isn't doubled by a critical hit, and is never below 0.
  - **Breathing Technique:** while the blade is sheathed in a fight, Advantage on Dexterity and Constitution saves.
  - **Quick Hands:** training in Sleight of Hand, or Expertise if already trained.
- **The Iai Schools at level 3:**
  - **Patience:** give up the turn to sheathe and focus. The next draw, on the next turn or as an opportunity attack, has Advantage and deals double damage.
  - **Resilience:** +1 Armor Class while the blade is sheathed.
  - **Persistence:** a draw lets the Practitioner dash up to 10 feet in a straight line without provoking opportunity attacks, through enemies, landing on an empty square. Each enemy passed is attacked separately. These attacks add the Sleight of Hand bonus in place of the draw bonus, and every one after the first hit deals half damage.
  - **Silence:** training in Stealth, and Hide as a Bonus Action.
- **Balance is measured, not guessed.** A test plays each new class at levels 1, 3 and 5 through seeded fights beside a Fighter, a Barbarian and a Monk. Damage per round and rounds survived must fall between 70% and 130% of those three's range. A result outside it is reported in the PR with a proposed change, not quietly tuned.
- **Old data:** a combatant without the new fields loads as not sheathed and not grappling. The twelve SRD classes' numbers don't change, and a test pins them.

## File Map

- Create: `src/isekai_dm/homebrew/*`, `src/isekai_dm/combat/grapple.py`, `src/isekai_dm/combat/pugilist.py`, `src/isekai_dm/combat/iaijutsu.py`, `tests/test_homebrew.py`, `tests/test_grapple.py`, `tests/test_pugilist.py`, `tests/test_iaijutsu.py`, `tests/test_class_balance.py`.
- Modify: `srd/loader.py`, `rules/{features,derived,levelup}.py`, `combat/{combatant,encounter,class_features,attack,movement,abilities,reactions}.py`, `bot/{kits,void_text,levelups,lessons,core}.py`, `ai/fight_ai.py`, `cli_bot.py`, `cli.py`, `pyproject.toml` (package data), `README.md`.
- Tests touched: `test_srd_loader.py` (twelve SRD classes, fourteen in all), `test_bot_kits.py`, `test_bot_levelups.py`, `test_character.py`, `test_bot_void*.py`, `test_cli.py`.

### Task 1: The class data, its licence and credits

**Files:** `homebrew/*`, `srd/loader.py`, `rules/features.py`, `pyproject.toml`, `README.md` and `CREDITS` (the Pugilist's Open Game License notice; StevTheRenegade and Quel for the Iaijutsu Practitioner), `tests/test_homebrew.py`, `tests/test_srd_loader.py`.

- [ ] **Step 1: Write failing tests.**
  - `srd.cls("Pugilist")` and `srd.cls("Iaijutsu Practitioner")` load with the right hit die, saves, skills and weapon training.
  - `srd.level` gives the two tables above for levels 1–5.
  - The SRD's own records are unchanged, and homebrew records are marked.
  - Every description is 200 characters or fewer, and the local-only comparison with the documents passes.
  - The licence file is in the built package, and `/credits` shows both notices.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: class data for the pugilist and the iaijutsu practitioner`.

### Task 2: Grappling and shoving, for everyone

**Files:** create `combat/grapple.py`, `tests/test_grapple.py`; `combat/{combatant,encounter,movement,abilities}.py`, `ai/fight_ai.py`.

- [ ] **Step 1: Write failing tests,** from the SRD:
  - **Grapple and Shove** take the place of an attack: the target makes a Strength or Dexterity save (its choice) against DC 8 + Strength modifier + proficiency bonus. The target can be at most one size larger, and grappling needs a free hand.
  - A failed save against Shove means pushed 5 feet or Prone, the attacker's choice.
  - A Grappled creature has Speed 0, and Disadvantage on attacks against anyone but the grappler.
  - Escaping is an action: Athletics or Acrobatics against the same DC.
  - Moving with a grappled creature costs double, unless it is two or more sizes smaller.
  - The grapple ends if the grappler is Incapacitated, or the two are moved apart.
  - Grappled monsters try to escape when they can't reach a target.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: grappling and shoving`.

### Task 3: The draw

**Files:** create `combat/iaijutsu.py`, `tests/test_iaijutsu.py`; `combat/{combatant,encounter,class_features,attack}.py`, `combat/abilities.py` (Sheathe).

- [ ] **Step 1: Write failing tests.**
  - A fight starts sheathed, for a surprised Practitioner too.
  - The first attack draws and adds Charisma; the second in the same turn doesn't. After Sheathe, the next one does.
  - An opportunity attack with a sheathed blade draws it, with the bonus.
  - A critical hit doubles the dice, not the bonus. At level 5 the die is d8 and the bonus doubles.
  - With a Shield there is no draw bonus.
  - Breathing gives Advantage on Dexterity and Constitution saves only while sheathed.
  - The attack's explanation names the bonus: "+3 from the draw".
  - `sheathed` survives saving and loading the fight.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the iaijutsu draw`.

### Task 4: The four Iai Schools

**Files:** `combat/iaijutsu.py`, `combat/movement.py` (the dash through enemies), `rules/derived.py`, `rules/levelup.py`, `tests/test_iaijutsu.py`.

- [ ] **Step 1: Write failing tests,** one group for each school:
  - **Patience:** the focus takes the whole turn; the next draw has Advantage and double damage; losing Concentration, or a turn passing without a draw, loses it.
  - **Resilience:** Armor Class rises by 1 when sheathed and falls when drawn, in the fight and on `/status`.
  - **Persistence:** the line, the empty landing square, no opportunity attacks; full damage on the first hit and half on later ones; a wall or a full square refuses the dash before anything is spent.
  - **Silence:** Stealth training, and Hide as a Bonus Action.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the four iai schools`.

### Task 5: The Pugilist, levels 1 and 2

**Files:** create `combat/pugilist.py`, `tests/test_pugilist.py`; `rules/{features,derived}.py`, `combat/{class_features,abilities,reactions}.py`.

- [ ] **Step 1: Write failing tests.**
  - The fist die applies to fists, a club and an improvised weapon. It doesn't apply to a Martial weapon, with a Shield, or in Medium armor.
  - Iron Chin gives 12 + Constitution, and better armor wins.
  - Each Moxie option costs one point and a Bonus Action. With none left, it's refused and nothing is spent.
  - Bloodied But Unbowed fires by itself when the Pugilist is hurt and either Bloodied or out of Moxie, once per rest. It never fires on damage that drops them to 0 HP.
  - Swagger Streak works on a failed check, gives the point back on a second failure, and never applies to Intelligence or Wisdom.
  - Temporary HP doesn't stack: the higher amount stays.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the pugilist's fists and moxie`.

### Task 6: The Pugilist, levels 3 to 5

**Files:** `combat/pugilist.py`, `combat/abilities.py` (Heavy Hitter and Haymaker change the next attack), `rules/{features,rest}.py`, `tests/test_pugilist.py`.

- [ ] **Step 1: Write failing tests.**
  - Heavy Hitter: a hit deals damage and the target saves against the Grapple or Shove; a miss does neither.
  - Dig Deep: Resistance, Exhaustion ignored, once per Long Rest. Using it again costs an Exhaustion level, and is refused at level 5.
  - Extra Attack: two attacks with the Attack action, and One-Two Punch still adds two more.
  - Haymaker: maximum damage and the point back on a hit; the point lost on a miss. On a critical hit, the doubled dice are at their maximum too.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the pugilist to level 5`.

### Task 7: Four Pugilist subclasses

**Files:** `combat/pugilist.py`, `combat/{abilities,reactions}.py`, `rules/{features,levelup,derived}.py`, `tests/test_pugilist.py`.

- [ ] **Step 1: Write failing tests,** one group for each subclass, for every line in Global Constraints. In particular:
  - Cross Counter follows the same rule as Deflect Attacks for when it fires, and the strike back uses no second Reaction.
  - Squared Circle's damage at the start of the turn doesn't happen when the Pugilist is Incapacitated.
  - Street Saint's two effects can't both be active from one use, and the healing pool is separate from a Paladin's.
  - The insult needs a target that can see or hear the Pugilist.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: four pugilist subclasses`.

### Task 8: From the White Void to level 5

**Files:** `bot/kits.py` (score arrangements and kits), `bot/void_text.py` (pitches), `bot/levelups.py` (suggested picks, with reasons; Sweet Science and Resilience are suggested first, as the simplest to play), `bot/lessons.py`, `tests/test_bot_kits.py`, `tests/test_bot_void*.py`, `tests/test_bot_levelups.py`, `tests/test_class_balance.py`.

- [ ] **Step 1: Write failing tests.**
  - The White Void offers 14 classes, within Discord's button limits, and both new ones build with every species and background.
  - Kits: the Pugilist gets a club and handaxe; the Practitioner gets an Iai Blade and Leather Armor. Suggested scores put Strength and Constitution, or Dexterity and Charisma, first.
  - Both level from 1 to 5 on suggested picks, for every background, and every subclass can be chosen by command.
  - `/status` for both fits a phone, and shows Moxie or whether the blade is sheathed.
  - The balance test, within the range in Global Constraints.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the new classes from the White Void to level 5`.

### Task 9: The dry run, README and PR

**Files:** `cli_bot.py` (`classes_dry_run`: a Pugilist and an Iaijutsu Practitioner are made in the White Void, fight at level 1, level to 3 and pick subclasses, and fight again at level 5), `cli.py`, `README.md` ("### New classes"), `tests/test_cli.py`.

- [ ] **Step 1: Write failing tests.** The dry run is reproducible and shows each step above in order.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Run `python -m pytest -q`, plain `pytest -q` and ruff.** Run `isekai-dm bot --dry-run classes` from PowerShell, save the output to a file, and look at it. Commit: `feat: the new classes dry run and readme`.
- [ ] **Step 4: Check that neither document, nor text from one, is in the diff. Then push, and open one PR, ready for review, with the screenshot checklist at the top.** Check that CI passes before offering to merge.

## Review Focus

1. **Licensing:** no text from either document, the Open Game License and its notice included, both sources credited.
2. **The twelve SRD classes are unchanged.** Their numbers, picks and tests are the same as before.
3. **"While sheathed" is never out of date:** Armor Class, saves and the draw bonus all follow the blade, through saving, loading and reactions.
4. **Moxie can't go negative or be created:** Haymaker and Swagger Streak give back only the point they spent.
5. **Grappling follows the SRD** for monsters and characters alike.
6. **Balance:** the measured numbers are in the PR.

## Not in this plan (ledger if touched)

- Dog and Hound, and Hand of Dread (Plan 11c).
- Weapon Refinement, and the Pugilist document's weapons, magic items and monsters (Plan 13 at the earliest, and only if you want them).
- Levels 6 and up.
- Multiclassing, which the bot doesn't support for any class.
