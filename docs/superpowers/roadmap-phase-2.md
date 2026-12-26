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
| 10b | Class actions and Gifts in Discord fights | — |
| 11 | Levels 4 and 5, and the Gift's awakenings | 10b |
| 11b | Two new classes: the Pugilist and the Iaijutsu Practitioner | 10b, 11 |
| 11c | The Pugilist's Hound and Dread Hand subclasses | 11b |
| 12 | Monsters that cast spells | — |
| 13 | Treasure and magic items | 11 (item power fits levels 4–5) |
| 14 | Player against player | 10 (lethal fights), the admin queue |
| 15 | Senpai: graduates and newcomers | 10, 11 |
| 16 | Art: portraits, tiles and item pictures | your choice of image model |
| 16b | Places and maps: what's around the party | 16 |
| 17 | The quest board: solo quests, and adventures for 2 to 4 | 10 (lethal fights), 13 (gold and items) |
| 17b | Welcome, FAQ, a commands channel and tickets | 17 |
| 18 | Raids: quests for big groups | 17 |
| 19 | Levels 6 to 10 (later, no date set) | 11, 11b, 11c, 12 |

Plans 10, 10b, 11, 11b, 11c, [11d](plans/2027-01-05-unique-gifts.md) (120 unique Gifts, added along the way), 12, 13, 14, 15, [16](plans/2027-01-11-art.md), [16b](plans/2027-01-12-places-and-maps.md), [17](plans/2027-01-13-quest-board.md), [17b](plans/2027-01-14-welcome-and-tickets.md) and [18](plans/2027-01-15-raids.md) are built. Plan 19 is for later: it has no plan document yet.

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

### Plan 10b: Class actions and Gifts in Discord fights

**The gap:** the engine has every class's level 1–3 features, but a Discord fight only offers move, attack, cast and the basic actions. A Barbarian can't Rage, a Monk can't use Flurry of Blows, and a Gift that needs activating can't be used. Tutorial players are affected today, so this comes first.

- **`/ability`** and plain messages ("I rage and charge the goblin") add a class action or a Gift to the round's plan.
- **Reactions fire by themselves** when they would help, with a switch to turn each one off.
- The full plan: [2027-01-02-class-actions.md](plans/2027-01-02-class-actions.md).

### Plan 11: Levels 4 and 5, and the Gift's awakenings

- **The engine:**
  - level 4: Ability Score Improvement, or the SRD's feats;
  - level 5: Extra Attack, level-3 spell slots and spells, cantrips getting stronger, proficiency bonus +3;
  - each class's own level-4 and level-5 features.
- **Level-up picks for 4 and 5:** as in Plan 8c, suggested for a beginner and explained in the Status Update. **Swapping a pick by command** comes in here too (it was ledgered in 8c).
- **Two bugs to fix on the way,** both harmless until level 4:
  - the Monk's Martial Arts die is read under the wrong name, so it would stay a d6 at level 5 instead of growing to a d8;
  - the number of weapon masteries is always read from level 1, so Barbarians and Fighters would miss the extra one at level 4.
- **Milestones past 3:** the same DM tool, capped at 5, at most one a session. Only graduates pass level 3.
- **Rests in Discord:** the engine has Short and Long Rests, but the bot never used them, so lost hit points and spent slots never came back. A new session gives a Long Rest, and the DM can call rests during one.
- **The Gift's awakenings at levels 3 and 5:**
  - the Gift grows within its power budget, with a Status Update section of its own;
  - level 3 was skipped in Phase 1, so characters who are already level 3 get it at their next milestone.

### Plan 11b: Two new classes

**Decided (Dec 22):** the Pugilist and the Iaijutsu Practitioner join the twelve SRD classes, at levels 1 to 5. They are the one exception to "SRD only".

- **The Pugilist:** a brawler with a pool of Moxie, and four subclasses: Sweet Science, Squared Circle, Street Saint, and Piss and Vinegar.
- **The Iaijutsu Practitioner:** draws, strikes and sheathes in one motion, with four schools: Patience, Resilience, Persistence and Silence.
- **Grappling and shoving** come into the engine here, for everyone.
- The full plan: [2027-01-03-new-classes.md](plans/2027-01-03-new-classes.md).

### Plan 11c: The Hound and the Dread Hand

The Pugilist's other two subclasses. Each needs something the engine doesn't have yet:
- **Dog and Hound:** a companion that acts on its owner's turn, takes orders, can be hurt and can be brought back;
- **Hand of Dread:** a class with no spell slots that casts Warlock spells with Constitution, and a limb that changes for 3 rounds.
- The full plan: [2027-01-06-hound-and-dread-hand.md](plans/2027-01-06-hound-and-dread-hand.md). It also makes Hex add its damage, for Warlocks too.

### Plan 12: Monsters that cast spells

Built: [the plan](plans/2027-01-07-monster-spells.md). `isekai-dm bot --dry-run casters` shows it.

- **The enemy AI casts spells:**
  - it chooses between a spell and an attack, by fixed rules: what it has left, how many targets an area would hit, whether a save suits the target;
  - it tracks concentration;
  - every number is the engine's, as now.
- **SRD casters at the right levels:** acolytes, priests, cultist fanatics, druids, dryads and others whose stat blocks have spells, checked by a test as the tournament roster was. Mages are CR 6, above what a level 5 party can face, so they wait for raids (Plan 18).
- **Spells players already have, repaired:** Bless and Invisibility did nothing in a fight, and Sleep, Entangle, Command and Spiritual Weapon only did part of what they should.
- **Counterspell** works by itself against a foe's spell.
- **The tournament's fourth challenger,** ledgered in 8c: a caster who forces saving throws. It comes with a lesson on saving throws, which the design's intent names ("understands saving throws").

### Plan 13: Treasure and magic items

Built: [the plan](plans/2027-01-08-treasure-and-magic-items.md). `isekai-dm bot --dry-run treasure` shows it.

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

**Built** ([plan](plans/2027-01-10-senpai.md)), with one change: the Senpai are ten AI characters, one for each party with newcomers. Players as Senpai wait until there are plenty of graduates.
- **Fights scale to the newcomers.** The Senpai adds nothing to the enemy budget, and holds back until someone falls.
- **The Senpai teaches.** The DM has them explain a rule when a newcomer is missing its lesson.
- **Late joiners** get a tournament of their own, and the Senpai says goodbye once everyone has graduated.
- **For a later plan, player Senpai:** a graduate who mentors, with a small reward for the lessons the newcomers pass, and milestones tied to their own level.

### Plan 16: Art

- **The image model:** OpenAI's `gpt-image-2.5-flare` at medium, about 1.3 cents a picture, under the $5 monthly image cap. All art is 128×128 pixel art in one style.
- **Portraits** from the appearance description saved in the White Void (Plan 7), with rerolls counted by player. The faces replace the initials on board tokens.
- **Tiles, item pictures, the Senpai and the arena** are painted once for every game, by a command the owner runs.
- **Storage:** portraits in S3 beside the backups, kept while they're used and deleted after 90 unused days, with a warning first.

### Plan 16b: Places and maps

- **A painted scene of a place,** when players look around: once for each place, then reused free, with at most 3 new ones a session.
- **`/map`,** drawn by code from the places the DM has recorded.
- **Places change with the story:** a city burns down, a village is built up. The description, the map and the picture follow, and other parties hear of it.

## Campaigns and quests

**Decided (Dec 20):** two ways to play.

- **The campaign** is a party's main story: the sessions it plays together (`/session start`, with 60% of the party there). **Only campaigns progress a character.** Milestones (levels and the Gift's awakenings) come from campaign sessions alone.
- **Quests** can be played any time, with whoever is around. They give **gold and items** (Plan 13) and **story elements** that build each character's arc. They never give a level.

### Plan 17: The quest board

Built: [the plan](plans/2027-01-13-quest-board.md). What the owner decided along the way:

- **Quests build character depth; campaigns build story depth.** A solo quest lasts an hour or more. A campaign adventure takes 2 or 3 sessions of about 2 hours, and a campaign needs at least 2 players.
- **One shared board** in `#adventurers-guild`: 4 solo quests and 4 adventures for 2 to 4 players. These two sizes replace solo, duo, trio and party.
- **One quest at a time,** with anyone who has graduated, from any party or none.
- **Danger:** easy, normal and hard solo quests can't kill. A Deadly solo quest can, for better rewards, and so can every adventure.
- **Rewards** are coins and items rolled by code, and a lead, contact, rumour or rival in `/character story` that the campaign's DM hears about. Never a level.
- **The board** is filled at most once a day, when someone looks. A quest nobody takes comes down after 14 days.
- **No practice quests** for characters still in the tutorial.

### Plan 17b: Welcome, FAQ, commands and tickets

Built: [the plan](plans/2027-01-14-welcome-and-tickets.md). Channels that tell a new player what to expect, one for commands, and a ticket system.

### Plan 18: Raids

Built: [the plan](plans/2027-01-15-raids.md).

- **Bigger groups than a party:** a raid is for 5 or more players, possibly from different campaign parties. It's posted on the same board, and takes longer to fill.
- **Balanced for many:** encounter difficulty works for large groups. There's a boss with lair or legendary actions from the SRD's stat blocks, and more than one group of monsters.
- **Keeping a big fight moving:** the round-planning batch (`/move`, `/attack`, `/cast`) gets a firmer deadline, and anyone who misses it takes the Dodge action.
- **Rewards:** larger treasure shares, plus a story element tied to the world itself: the raid's outcome goes into the world bible as an `event`.
- **Still no levels:** raids follow the quest rule.

**Decided:** 5 to 8 raiders. Bosses are ordinary SRD monsters with a house rule for acting between turns, since only two SRD monsters in reach have legendary actions. A raider can die only if the whole raid falls.

### Plan 19: Levels 6 to 10

**Decided (Dec 24):** later. Until then, level 5 is the highest (`MAX_LEVEL_NOW`, in `rules/levelup.py` and `bot/levelups.py`).

What it needs:

- **Every class's features for levels 6 to 10,** its subclass's too, with level-up picks suggested and explained as in Plan 11.
- **Level 4 and 5 spells,** with their slots.
- **Tougher monsters,** and fights, raids and treasure rebalanced for higher levels.
- **The Pugilist and the Iaijutsu Practitioner** past level 5, from their class documents, which stay out of the repo.

To decide when it's planned:

- Do Gifts keep growing after level 5?
- Do levels still come only from campaigns, at most one a session?

## Rules for every Phase 2 plan

- **SRD 5.2.1 only,** with one exception: the two classes in Plans 11b and 11c. No other rules, monsters, spells or items from outside it. No real anime IP.
- **Class documents stay out of the repo,** which is public. Rules are built as code, descriptions are written fresh, and both sources are credited.
- **Rules are code, story is AI:** every roll, death save, treasure roll and price comes from the engine. The DM narrates.
- **Tutorial characters stay safe:** nothing in Phase 2 can kill or rob a character who hasn't graduated.
- **Secrets stay in AWS** (SSM), never in the repo. Nothing calls the real API in tests. Live checks are opt-in, and they say what they cost.
- **Migrations:** each plan that changes a stored document loads old ones as before, with a test, because real players' data will exist by then.

## Decisions (Dec 19, 2026)

1. **Senpai** are ten AI mentors, one for each party with newcomers (Plan 15). Graduates as mentors, with a small reward for teaching, come later.
2. **Bringing characters back** follows the SRD: *Revivify* within a minute, with a 300 gp diamond. Otherwise death is final (Plan 10).
3. **The image model** is OpenAI's `gpt-image-2.5-flare`, chosen when Plan 16 was written.
4. **Order:** death first (Plan 10), then levels 4–5 (Plan 11).

## Decisions (Dec 20, 2026)

5. **Quest boards** come after the tutorial (Plans 17 and 18). Solo quests and adventures for 2 to 4 can be played any time, and raids are for bigger groups.
6. **Only campaigns progress a character.** Quests give gold, items and story elements for character arcs, never levels.

## Decisions (Dec 22, 2026)

7. **Two classes from outside the SRD:** the Pugilist and the Iaijutsu Practitioner (Plans 11b and 11c).
8. **Class actions come before levels 4 and 5** (Plan 10b), because every class needs them in Discord fights and both new classes are built around them.
