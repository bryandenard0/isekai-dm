# The Hound and the Dread Hand (Phase 2, Plan 11c) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task, inline (Native). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the Pugilist's last two subclasses, playable from level 3 to 5:
- **Dog and Hound:** a dog that fights beside its owner, takes orders, can be hurt and can be brought back;
- **Hand of Dread:** a brawler with a little Warlock magic, and an arm that turns monstrous for 3 rounds.

It also fixes **Hex** for Warlocks. Today Hex spends a spell slot and concentration, then adds no damage. The Hand of Dread leans on Hex, so it's repaired first.

**Decisions to note:**
- **The hound acts on its owner's turn** and has no initiative of its own. Left without orders, it moves next to the foe its owner is fighting and Dodges. It makes opportunity attacks by itself.
- **The hound can't win a fight alone.** A fight is lost when no player character is standing, even if the dog is.
- **The hound is as safe as its owner.** With a newcomer, or in a tournament, a hound at 0 HP is knocked out and wakes with 1 HP after the fight. With a graduate, it dies.
- **Bringing it back** takes a minute, so it happens after the fight: `/hound revive`, for 2 Moxie Points. The source gives an hour. Here that means until the party's next rest, because a Short Rest is an hour long.
- **After a Long Rest,** an owner without a hound finds a new one. It takes the old one's name, and `/hound name:` changes it.
- **Stick and Move helps the hound without asking:** it Helps against the foe if it's next to it, and Dashes otherwise.
- **The hound's bite knocks its target prone** unless the player asks for a grab or a push.
- **The Dread Hand always keeps the better damage roll.** The source lets the player choose, and nobody chooses the lower one.
- **The Dread Hand's punch back is automatic,** like the bot's other reactions, and `/ability` can switch it off.
- **Hellish Rebuke can't be picked for the Hand of Dread yet.** It's a reaction, and players' reaction spells aren't built.
- **Hex's second effect** (Disadvantage on one ability's checks) always picks Strength. It's the one a fight uses, for breaking out of a grapple.
- **Sweet Science stays the suggested subclass,** as the simplest to play.

**Architecture:**
- The hound is a `Combatant` with an `owner`, on the board but outside the initiative order. `Encounter.acting(hound)` lends it the turn while it follows an order, so movement, attacks and opportunity attacks run through the code that exists.
- Its numbers depend on its owner, so they're computed when a fight starts. They live on the combatant, not in the monster list.
- Black Magic's spells sit in one new field on the character. `always_prepared` lists them, and one new function says which ability casts a given spell.

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies.

**Spec:**
- The Pugilist document in the project folder, levels 3 to 5. Where it and this plan differ, this plan's rulings win.
- [The Phase 2 roadmap](../roadmap-phase-2.md), Plan 11c, and [Plan 11b](2027-01-03-new-classes.md), which built the class.
- SRD 5.2.1: Hex, the Help action, Grappled, Prone, Concentration.

**Next plan:** 12, monsters that cast spells.

## Portfolio screenshot checklist (capture during the build)

- [ ] The board with a hound next to its owner, and its bite knocking a foe down (Task 5)
- [ ] One-Two Punch with the hound biting in place of a punch (Task 6)
- [ ] The Dread Hand: better damage roll kept, a miss rolled again, and the punch back (Task 3)
- [ ] Hex adding its damage to a Warlock's Eldritch Blast (Task 1)
- [ ] `/hound` and `/status` for a hound's owner (Task 7)
- [ ] `pytest -q` all green and `ruff check .` clean (end of Task 8)

## Global Constraints

- **Security:** API keys live in AWS, never in the code or the repo; `.env` is git-ignored and `.env.example` stays blank. Stage with `git add -A src tests docs` plus named files. `spells.txt`, `tournament.txt`, `screenshots/`, `572234506-Iaijutsu-Practioner.txt` and `1022388365-The-Pugilist-Class-2024.txt` are never committed. No real API calls before Jan 23.
- **No sentence from the class document appears in the repo.** Every description is written fresh. The local-only check from Plan 11b covers the new records: no run of 8 or more matching words.
- **Every player-facing description** is one or two plain sentences and no more than 200 characters.
- **Line length** is 120. Dice come from the encounter's `rng`.
- **Dog and Hound,** at the owner's level, with `CON` for the owner's Constitution modifier and `PB` for their proficiency bonus:

  | What | Value |
  | --- | --- |
  | Size, type | Medium Beast |
  | Armor Class | 12 + `CON` |
  | HP | 5 + 5 × level; Hit Dice: one d8 per level |
  | Speed, sight | 40 feet; Darkvision 60 feet |
  | Scores | Str 14, Dex 14, Con 15, Int 3, Wis 12, Cha 13 |
  | Saves and checks | ability modifier + `PB` for all six; Constitution's modifier counts as +3, as the document prints it |
  | Bite, to hit | `CON` + `PB`, reach 5 feet |
  | Bite, damage | 2d4 + 2 + `CON` Piercing |
  | Bite, on a hit | Large or smaller: a Strength save against DC 8 + `CON` + `PB`, or it is grabbed, prone, or pushed 5 feet |

  - **Orders:** a Bonus Action for Bite, Dash, Disengage or Help; or one attack of the Attack action for a Bite.
  - **An Incapacitated owner:** the hound picks its own action, by the rules monsters follow.
  - **Shared Moxie:** Brace Up gives it the same temporary HP. In One-Two Punch it can make one or both attacks. In Stick and Move it gets an action of its own.
- **Hand of Dread:**
  - **Black Magic:** two Warlock cantrips and one level 1 Warlock spell, cast with Constitution. The level 1 spell can be cast once per Long Rest without a slot. One of the three can be swapped at each later level, for one of the same spell level.
  - **Dread Hand,** once per Short or Long Rest: starts with an attack of the Attack action and lasts 3 rounds. (The plan first said 10. Measured, that dealt too much damage, so it was cut after the build.)
    - A melee hit on the Pugilist can be answered with an Unarmed Strike, as a Reaction.
    - An Unarmed Strike that hits rolls its damage dice twice and keeps the better.
    - The first Unarmed Strike to miss each turn is rolled again, and the new roll stands.
- **Hex:** 1d6 Necrotic on every attack roll that hits the cursed creature, with a weapon, a fist or a spell. A critical hit doubles the die. When the creature drops to 0 HP, a Bonus Action on a later turn moves the curse, with no new slot.
- **Balance is measured, not guessed.** Both subclasses join Plan 11b's test at levels 3 and 5, with the hound's damage counted as its owner's. Damage per round and rounds survived must fall between 70% and 130% of the front line's range. A result outside it is reported in the PR with a proposed change, not quietly tuned.
- **Old data:** characters and fights saved before this plan load as before, with a test.

## Review Focus

1. **An ally without a character sheet.** The party side has only ever held characters. Healing, Bardic Inspiration, Help, area spells and Gifts must treat the hound as an ally or refuse it in plain words, and never crash the round. (Task 4)
2. **Effects that end on a turn.** The hound has no turn of its own, so Prone, Sap, Slow, Frightened and repeated saves must still end for it, on its owner's turn. (Task 4)
3. **The owner falls mid-round,** or is held or asleep. The hound acts by itself, and the round still finishes when no one is left to plan. (Task 4)
4. **Two answers to one hit.** Revenging Strike, Bloodied But Unbowed and a Gift can all want the same blow. One Reaction is spent, once. (Task 3)
5. **A name already taken.** A hound can't share a name with anyone in the party or with a monster, or `/attack` and the DM couldn't tell them apart. (Task 7)

## File Map

- Create: `src/isekai_dm/rules/hound.py`, `src/isekai_dm/combat/hound.py`, `src/isekai_dm/combat/dread.py`, `src/isekai_dm/combat/hex.py`, `src/isekai_dm/homebrew/companions.json`, `src/isekai_dm/bot/hound.py`, `src/isekai_dm/cli_hound.py`, `tests/test_hex.py`, `tests/test_dread.py`, `tests/test_hound.py`, `tests/test_bot_hound.py`.
- Modify: `homebrew/{subclasses,features}.json`, `homebrew/SOURCE.md`, `srd/loader.py`, `rules/{character,spellcasting,features,levelup,rest}.py`, `combat/{combatant,encounter,attack,class_features,pugilist,ranger,spells,movement,abilities,reactions}.py`, `bot/{fights,picks,levelups,core,discord_app}.py`, `present/{board_text,combat_explain}.py`, `cli.py`, `README.md`, `docs/superpowers/roadmap-phase-2.md`.
- Tests touched: `test_homebrew.py`, `test_class_balance.py`, `test_bot_levelups.py`, `test_bot_picks.py`, `test_cli.py`.

### Task 1: Hex works

**Files:** create `combat/hex.py`, `tests/test_hex.py`; modify `combat/{encounter,class_features,spells,abilities}.py`.

**Interfaces:**
- Produces: `class HexFeatures` (mixed into `Encounter`), with `hexes: dict[str, str]` (caster → cursed creature) and `move_hex(srd, target_id: str) -> str`; `hex_dice(enc, attacker: Combatant, target: Combatant) -> str | None`, which is `"1d6"` or None. Ability key `move-hex`.

- [ ] **Step 1: Write failing tests** in `tests/test_hex.py`:
  - `test_hex_adds_a_d6_to_a_weapon_hit` and `test_hex_adds_a_d6_to_each_beam_that_hits`: the extra Necrotic damage is there, and not on a miss or against another creature.
  - `test_a_critical_hit_doubles_the_hex_die`.
  - `test_hex_ends_with_concentration`: no extra damage afterwards.
  - `test_moving_the_hex_needs_a_fallen_foe`: refused while the first is standing. It costs a Bonus Action and no slot once it has dropped, on a later turn.
  - `test_the_hexed_escape_a_grapple_with_disadvantage`: Athletics only.
  - `test_hex_needs_one_target`: refused with none or two, and with a creature already down. Nothing is spent.
  - `test_a_fight_saved_without_hexes_loads`.
- [ ] **Step 2: Run** `python -m pytest tests/test_hex.py -q`. Expected: FAIL, no extra damage.
- [ ] **Step 3: Implement,** following Hunter's Mark (`marks`, `_place_mark`, `move_mark` in `combat/ranger.py`). Hexes stay apart from marks, so a creature can carry both.
- [ ] **Step 4: Run pytest and ruff.** Commit: `fix: hex adds its damage`.

### Task 2: Black Magic

**Files:** `homebrew/{subclasses,features}.json`, `homebrew/SOURCE.md`, `rules/{character,spellcasting,features,levelup}.py`, `combat/{ranger,spells,encounter}.py`, `bot/fights.py`, `tests/test_dread.py`, `tests/test_homebrew.py`.

**Interfaces:**
- Produces:
  - subclass index `hand-of-dread`; features `hand-of-dread-black-magic`, `hand-of-dread-dread-hand`; resources `black-magic` (1, Long Rest) and `dread-hand` (1, any rest);
  - `Character.dark_spells: tuple[str, ...] = ()`: two cantrips, then the level 1 spell;
  - `spell_ability(srd, ch, spell: str) -> str | None`: `"con"` for a dark spell, otherwise `casting_ability(srd, ch)`;
  - `spell_save_dc`, `spell_attack_bonus`: an optional `spell: str | None = None`, passed by every caller that has a spell;
  - `free_cast(srd, ch, spell: str) -> tuple[str, str] | None`: the feature and resource that cast it without a slot. It replaces direct reads of `FREE_CASTS`;
  - `level_up(..., dark_spells=(), replace_dark_spell: tuple[str, str] | None = None)`.

- [ ] **Step 1: Write failing tests.**
  - `test_dark_spells_use_constitution`: with Constitution 16 at level 3, the attack bonus is +5 and the save DC is 13.
  - `test_the_dark_spell_is_free_once_per_long_rest`: the second casting is refused with "back after a Long Rest". A Short Rest doesn't restore it.
  - `test_picking_dark_spells`: exactly two cantrips and one level 1 spell, all from the Warlock list. Refused, with the reason: a Wizard spell, a level 2 spell, a repeat, and Hellish Rebuke.
  - `test_swapping_a_dark_spell`: one per level, of the same spell level, at levels 4 and 5 only.
  - `test_other_pugilists_cannot_cast` and `test_warlocks_still_use_charisma`.
  - `test_a_character_saved_without_dark_spells_loads`.
  - The Plan 11b tests on descriptions (200 characters, nothing copied) include the new records.
- [ ] **Step 2: Run them.** Expected: FAIL, no such subclass.
- [ ] **Step 3: Implement.** `casting_ability` keeps returning None for a Pugilist, so nothing treats the class as a spellcaster.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: black magic for the hand of dread`.

### Task 3: The Dread Hand

**Files:** create `combat/dread.py`; modify `combat/{attack,class_features,encounter,abilities,reactions}.py`, `tests/test_dread.py`.

**Interfaces:**
- Consumes: the `dread-hand` resource (Task 2).
- Produces: `class DreadFeatures`, with `dread_hands: dict[str, int]` (who → the last round) and `raise_dread_hand(srd) -> str`; ability key `dread-hand` (timing `NEXT_ATTACK`); reaction key `revenging-strike`.

- [ ] **Step 1: Write failing tests.**
  - `test_the_hand_rises_with_an_attack`: it takes no action, the use is spent once, and it's refused with a Bonus Action punch alone.
  - `test_it_lasts_ten_rounds`, and a Short Rest brings it back.
  - `test_the_better_damage_roll_is_kept`: the line shows both rolls. A critical hit rolls all its dice twice. Haymaker, already at its maximum, rolls nothing extra.
  - `test_the_first_miss_each_turn_is_rolled_again`: once per turn, the second roll stands even if it's worse, and a new turn allows it again.
  - `test_only_unarmed_strikes_benefit`: not a club, and not Eldritch Blast.
  - `test_revenging_strike`: after a melee hit and within reach. Not after a miss, a ranged attack, or a blow that drops the Pugilist, and not with the Reaction spent or switched off.
  - `test_one_reaction_per_hit`: with Bloodied But Unbowed ready as well, one fires. Bloodied But Unbowed goes first when Moxie is at 0.
  - `test_a_gift_that_changes_the_roll_and_the_reroll_both_work`: Gift first, then the reroll, each at most once.
- [ ] **Step 2: Run them.** Expected: FAIL, no ability `dread-hand`.
- [ ] **Step 3: Implement.** The better roll reuses Savage Attacker's double roll, with its own name in the line. The reroll joins the existing `d20_hook`. The punch back shares `_strike_back` with Cross Counter.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the dread hand`.

### Task 4: A hound at your side

**Files:** create `rules/hound.py`, `combat/hound.py`, `homebrew/companions.json`, `tests/test_hound.py`; modify `srd/loader.py`, `rules/{character,rest,levelup}.py`, `combat/{combatant,encounter,attack,movement}.py`, `bot/fights.py`, `present/{board_text,combat_explain}.py`.

**Interfaces:**
- Produces:
  - `Character.hound: dict | None = None`: `{"name": str, "hp": int, "dice_spent": int, "fallen": bool}`; subclass index `dog-and-hound`;
  - `rules/hound.py`: `hound_max_hp(ch) -> int`, `new_hound(ch, name: str) -> dict`, `revive(srd, ch) -> Character`;
  - `Combatant.owner: str | None = None`, and `Combatant.attacks: tuple[dict, ...] = ()`, stat-block attacks that replace the record's;
  - `from_hound(srd, ch, *, protected: bool) -> Combatant`, with the id `"<owner's id>'s hound"`;
  - `Encounter.hound_of(owner_id: str) -> Combatant | None`, `Encounter.acting(cid: str)` (a context manager), and `Encounter.hound_turn(srd) -> list[str]`.
- `Srd.monster()` finds the hound's record, but `Srd.monsters()` leaves it out, so Wild Shape never lists it. `start_fight` refuses it as an enemy.

- [ ] **Step 1: Write failing tests.**
  - `test_the_hounds_numbers`: every row of the table, at levels 3, 4 and 5, with Constitution 16.
  - `test_it_starts_beside_its_owner`: the nearest free square that isn't a wall. It isn't in the initiative order or the initiative lines.
  - `test_it_follows_and_dodges_without_orders`, and `test_it_makes_opportunity_attacks`.
  - `test_it_fights_on_when_its_owner_is_held` (and when they're down, if an ally still stands), and `test_the_hound_alone_loses_the_fight`.
  - `test_it_leaves_when_its_owner_dies`.
  - `test_turn_effects_end_for_the_hound`: Prone, Sap, Slow and a repeated save, on the owner's turn.
  - `test_allies_can_use_everything_on_a_hound`: each ability and healing spell that takes an ally, each area spell the engine plays, and each fight Gift with an ally in its text. Each works, or is refused in plain words.
  - `test_a_protected_owners_hound_wakes`, `test_a_graduates_hound_dies`, and `test_the_hounds_hp_is_kept_after_a_fight`.
  - `test_rests_heal_the_hound`: its own d8s on a Short Rest, by the rule characters follow. A Long Rest gives full HP and all its dice.
  - `test_a_fallen_hound`: `revive` costs 2 Moxie and gives full HP. It's refused with too little Moxie or after a rest. A Long Rest brings a new hound.
  - `test_its_max_hp_grows_with_a_level`.
  - `test_an_older_fight_and_character_load_without_a_hound`.
- [ ] **Step 2: Run them.** Expected: FAIL, no module `isekai_dm.rules.hound`.
- [ ] **Step 3: Implement.** `is_over` counts only combatants without an `owner`. The parts of `start_turn` and `end_turn` that end effects run for the owner, then for the hound. A hound acting by itself uses `tactics._act`.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: a hound that fights beside its owner`.

### Task 5: Orders

**Files:** `combat/{hound,abilities,grapple}.py`, `bot/fights.py`, `tests/test_hound.py`.

**Interfaces:**
- Consumes: `hound_of`, `acting` (Task 4).
- Produces: `order_hound(srd, what: str, target_id: str | None = None, then: str = "prone") -> list[str]` (Bonus Action; `what` is `bite`, `dash`, `disengage` or `help`), and `hounds_bite(srd, target_id: str, then: str = "prone") -> list[str]` (one attack). Ability keys `hound` and `hounds-bite`.

- [ ] **Step 1: Write failing tests.**
  - `test_each_order`: what it costs, and what the hound does. It walks to the target first, within its Speed. Out of reach is refused before anything is spent.
  - `test_the_bites_save`: grabbed, prone or pushed on a failed save. No effect on a success, or on a Huge creature.
  - `test_a_bite_takes_one_attack`: at level 5, one bite and one punch. In a plan, the engine doesn't add a third attack.
  - `test_two_orders_in_one_turn`: a bite for an attack and another for the Bonus Action both happen. Each is paid for by its owner.
  - `test_a_hound_that_holds_a_foe`: the grab ends if the hound falls or is moved away.
  - `test_no_hound_no_orders`: refused in plain words when it has fallen.
- [ ] **Step 2: Run them.** Expected: FAIL, no ability `hound`.
- [ ] **Step 3: Implement.** The hound's own Dodge is settled at the end of its owner's turn, once it's clear no order came.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: orders for the hound`.

### Task 6: Shared Moxie

**Files:** `combat/{pugilist,hound,abilities}.py`, `tests/test_hound.py`.

**Interfaces:**
- Produces: options `one-bite` and `two-bites` for `one-two-punch`, offered only to an owner whose hound is standing.

- [ ] **Step 1: Write failing tests.**
  - `test_brace_up_covers_both`: the same amount. A higher amount already there stays.
  - `test_one_two_punch_with_bites`: one punch and one bite, or two bites. One Moxie Point and one Bonus Action either way.
  - `test_stick_and_move_frees_the_hound`: Help when it's next to the foe, Dash otherwise.
  - `test_a_fallen_hound_shares_nothing`: all three still work for the owner alone.
- [ ] **Step 2: Run them.** Expected: FAIL, unknown option `one-bite`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the hound shares its owner's moxie`.

### Task 7: In Discord

**Files:** create `bot/hound.py`, `tests/test_bot_hound.py`; modify `bot/{picks,levelups,core,discord_app}.py`, `present/board_text.py`, `tests/test_bot_levelups.py`, `tests/test_bot_picks.py`.

**Interfaces:**
- Consumes: `level_up(dark_spells=, replace_dark_spell=)` (Task 2), `new_hound`, `revive` (Task 4).
- Produces: `/hound` with the optional `name` and `action` (`revive`); the level-up choice `dark spells`.

- [ ] **Step 1: Write failing tests.**
  - `test_both_subclasses_can_be_chosen`: the choice lists all six, the suggestion is still Sweet Science, and each levels from 3 to 5 on suggested picks with every background.
  - `test_suggested_dark_spells`: Eldritch Blast, Chill Touch and Hex, with a reason. The options list only spells that would be accepted.
  - `test_hound_command`: HP, how to give orders, and whether it has fallen. A reply only the player sees.
  - `test_renaming`: 1 to 20 letters, spaces, hyphens or apostrophes. Refused if anyone in the party, one of their hounds or a monster has it, ignoring capitals.
  - `test_revive_command`: refused during a fight ("it takes a minute"). The party's thread sees it when it works.
  - `test_status_and_the_dms_notes`: `/status` has one line for the hound. The DM's notes name it and give its HP.
  - `test_the_board_labels_the_hound` from its name, in the party's color, in text and in the picture.
  - `test_attacks_name_the_hound`: "attack the goblin with Biscuit" reaches the bite through `/ability`. `/attack` on your own hound is refused.
- [ ] **Step 2: Run them.** Expected: FAIL, no command `hound`.
- [ ] **Step 3: Implement.** A new hound is called Biscuit until it's renamed. If that name is taken, it gets the next free one of Rusty, Pepper, Bruno and Maple.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the hound and the dread hand in discord`.

### Task 8: Balance, the dry run, README and PR

**Files:** `tests/test_class_balance.py`, `cli_hound.py`, `cli.py`, `README.md`, `docs/superpowers/roadmap-phase-2.md`, `tests/test_cli.py`.

- [ ] **Step 1: Write failing tests.** Balance for both subclasses at levels 3 and 5. The dry run is reproducible and shows, in order: a hound's fight with an order, shared Moxie and a fall; the revival; then the Hand of Dread casting Hex, raising the hand and striking back.
- [ ] **Step 2: Implement.** `isekai-dm bot --dry-run hound`.
- [ ] **Step 3: Run** `python -m pytest -q`, plain `pytest -q` and ruff. Run the dry run from PowerShell, save its output to a file, and read it. Commit: `feat: the hound dry run and readme`.
- [ ] **Step 4: One fresh review of the whole branch,** then fix what it finds, each fix with a test seen failing first.
- [ ] **Step 5: Check that neither the document nor text from it is in the diff, then push and open one PR, ready for review, with the screenshot checklist at the top.** The balance numbers go in the PR.

## Not in this plan (ledger if touched)

- Levels 6 and up, for both subclasses.
- Players' reaction spells: Hellish Rebuke and Shield.
- Other companions that fight: familiars and Find Steed. `owner` and `acting` are built so that they can use them later.
- The document's weapons, magic items and monsters.
- Pictures of the hound (Plan 16).
