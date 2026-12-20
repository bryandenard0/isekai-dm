# Phase 2 Roadmap: After the Tutorial

Phase 1 built the tutorial: a reincarnated character learns the rules from level 1 to 3 and ends in the tournament. Phase 2 is what comes after graduation. Characters can die, grow to level 5, find treasure, fight each other with an admin's approval, and meet harder monsters, including ones that cast spells.

Each plan below follows the Phase 1 house format: at most 9 tasks, test-first, one PR, and the screenshot checklist at the top. The numbering carries on from Phase 1.

## Where Phase 1 left things

- **Graduation is only a flag.** Finishing the tournament sets `graduated` on the profile and posts the 🎓 line. Nothing else changes yet.
- **Every fight is a tutorial fight.** Characters are protected (at 0 HP they fall, stable, and wake after the fight). Monsters die. Tournament matches knock everyone out.
- **Levels stop at 3.** `level_up` refuses 4 and above (`MAX_LEVEL_NOW = 3`); level 4 needs Ability Score Improvements, level 5 needs Extra Attack and level-3 spells.
- **The enemy AI moves and attacks,** but casts no spells.
- **Fights have two sides:** the party and the monsters.
- **Gifts** are offered at level 1. The design says they grow at levels 1, 3 and 5; the level-3 awakening hasn't been built.
- **Images:** the board is drawn by code. There are no portraits, tiles or item art, and no image model has been chosen. `MONTHLY_IMAGE_CAP_USD` already exists, so the spending cap is in place.
- **The admin queue** was built so a `pvp` kind of request can join it later.

## Before Phase 2: going live

This isn't a plan; it's a guided session using [the runbook](../runbook.md).
- **Now:** the AWS setup, the first deploy, and the restore drill.
- **From Jan 23:** the Anthropic key and the live check.

Going live first is worth it: the tutorial is complete, so players can be in it while Phase 2 is built. Phase 2 only matters to graduates.

## The sequence

| Plan | What it is | Needs |
| --- | --- | --- |
| 10 | Death, for graduates | — |
| 11 | Levels 4 and 5, and the Gift's awakenings | — |
| 12 | Monsters that cast spells | — |
| 13 | Treasure and magic items | 11 (item power fits levels 4–5) |
| 14 | Player against player | 10 (lethal fights), the admin queue |
| 15 | Senpai: graduates and newcomers | 10, 11 |
| 16 | Art: portraits, tiles and item pictures | your choice of image model |

Plans 10, 11 and 12 don't depend on each other and can be built in any order; 10 comes first because it is what graduation means. Plan 16 can slot in anywhere once the image model is chosen.

### Plan 10: Death, for graduates

What graduation changes, at its core: a graduate's fights are real.

- **Death saving throws, in the engine.** Rolled at the start of each turn at 0 HP: three successes and the character is stable, three failures and they die. A 20 regains 1 HP and a 1 counts as two failures. Taking damage at 0 HP is a failure, and a critical hit is two. Massive damage kills outright.
- **Stabilizing:** the Help action with a Medicine check (DC 10), *Spare the Dying*, and any healing.
- **A third kind of fight,** "adventure" (beside tutorial and tournament): monsters are lethal, and graduates are not protected. Tutorial characters stay protected wherever they are, so a mixed party is safe for its newcomers.
- **When a character dies:**
  - the DM gets one aftermath turn to give the death its weight;
  - the character's sheet and journal stay readable;
  - an `event` entry goes into the world bible ("The Fall of Kaito");
  - the player can begin again in the White Void (Plan 7's flow), and their next character starts with tips off.
- **The death-save lesson,** taught the first time a graduate falls.

**Bringing a character back (decided):** as the SRD writes it. *Revivify* works within a minute of death and uses up a 300 gp diamond; a Cleric can cast it from level 5 (Plan 11), and a *Spell Scroll* of it can turn up as treasure (Plan 13). Past that minute, death is final. Plan 10 builds the rule (the time of death is recorded, and the spell checks it); the casters and the diamonds arrive with Plans 11 and 13.

### Plan 11: Levels 4 and 5, and the Gift's awakenings

- **The engine:**
  - level 4: Ability Score Improvement, or the SRD's feats;
  - level 5: Extra Attack, level-3 spell slots and spells, cantrips getting stronger, proficiency bonus +3;
  - each class's own level-4 and level-5 features.
- **Level-up picks for 4 and 5:** as in Plan 8c, suggested for a beginner and explained in the Status Update. **Swapping a pick by command** comes in here too (it was ledgered in 8c).
- **Milestones past 3:** the same DM tool, capped at 5, at most one a session.
- **The Gift's awakenings at levels 3 and 5:**
  - the Gift grows within its power budget, with a Status Update section of its own;
  - level 3 was skipped in Phase 1, so characters who are already level 3 get it at their next milestone.

### Plan 12: Monsters that cast spells

- **The enemy AI casts spells:**
  - it chooses between a spell and an attack, by fixed rules: what it has left, how many targets an area would hit, whether a save suits the target;
  - it tracks concentration;
  - every number is the engine's, as now.
- **SRD casters at the right levels:** cultists, acolytes, mages and others whose stat blocks have spells, checked by a test as the tournament roster was.
- **The tournament's fourth challenger,** ledgered in 8c: a caster who forces saving throws. It comes with a lesson on saving throws, which the design's intent names ("understands saving throws").

### Plan 13: Treasure and magic items

- **Treasure after a fight:** coins and items scaled by the monsters' challenge ratings, from the SRD's magic items. Rolled by code; the DM only describes it.
- **Inventory and attunement:** three attuned items at most, and attuning takes a short rest. `/inventory`, plus giving an item to another character.
- **Consumables:** potions and scrolls, used as an action in a fight or out of it.
- **Tournament prizes:** a rare item for the Hall of Champions. Past champions get theirs at their next session.
- **Spending gold:** buying from a shop the DM describes, at SRD prices, with the purchase checked by code.

### Plan 14: Player against player

- **Fights with more than two sides,** in the engine. Each fighter has a side, and the board, turn order and enemy AI follow from that.
- **Friendly duels:** nonlethal and agreed to by both players, like a tournament match. Tutorial characters can duel.
- **Lethal PvP:**
  - graduates only, and only with an admin's approval through the existing queue (the `pvp` request kind);
  - the target's player is told, and the fight starts only after approval.
- **The tournament's PvP format:** party members can meet in the bracket, an option the design wanted and 8c set aside.

### Plan 15: Senpai: graduates and newcomers

**Decided:** a graduate who joins a party of tutorial characters becomes their Senpai, a mentor.

- **Fights scale to the newcomers.** Encounter difficulty is worked out from the tutorial characters only, so the Senpai can't make the tutorial trivial. The Senpai stays lethal-eligible while the newcomers stay protected (Plan 10's rule).
- **The Senpai teaches.** The DM gives the Senpai moments to explain a rule to the newcomers, and the lessons the newcomers pass count toward a small reward for the Senpai.
- **Limits:** at most one Senpai in a party, and a Senpai's own milestones stay tied to their own level, not the newcomers'.

### Plan 16: Art

- **The image model:** your choice. The plan compares cost, licence and quality, and uses the image cap already in settings.
- **Portraits** from the appearance description saved in the White Void (Plan 7). Round crops of them replace the initials on board tokens.
- **The tile pack:** a public-domain art pack you confirm the licence of, in place of the flat colours.
- **Item pictures** for Plan 13's magic items, kept in the world bible.
- **The bracket reveal art.**
- **Storage:** images in S3 beside the backups, with a lifecycle rule.

## Rules for every Phase 2 plan

- **SRD 5.2.1 only:** no rules, monsters, spells or items from outside it. No real anime IP.
- **Rules are code, story is AI:** every roll, death save, treasure roll and price comes from the engine. The DM narrates.
- **Tutorial characters stay safe:** nothing in Phase 2 can kill or rob a character who hasn't graduated.
- **Secrets stay in AWS** (SSM), never in the repo. Nothing calls the real API in tests. Live checks are opt-in, and they say what they cost.
- **Migrations:** each plan that changes a stored document loads old ones as before, with a test, because real players' data will exist by then.

## Decisions (Dec 19, 2026)

1. **Senpai** is a graduate mentoring a party of newcomers, with fights scaled to the newcomers and a small reward for teaching (Plan 15).
2. **Bringing characters back** follows the SRD: *Revivify* within a minute, with a 300 gp diamond. Otherwise death is final (Plan 10).
3. **The image model** is chosen when Plan 16 is written. Plans 10–15 don't need it.
4. **Order:** death first (Plan 10), then levels 4–5 (Plan 11).
