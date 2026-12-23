# Treasure and Magic Items (Phase 2, Plan 13) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task, inline (Native). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** characters win coins and magic items, carry them, use them in and out of fights, trade them and spend gold, with every roll, price and bonus from code.

**Decisions to note:**
- **The treasure tables are a house rule.** SRD 5.2.1 has magic items and their values, but no tables for how much treasure a fight gives. The bot labels them as ours.
- **29 magic items, not all 262.** Each one in the list does everything its text says, inside the engine. An item the engine would ignore is never handed out. Items that set an ability score (Gauntlets of Ogre Power and the like) wait, because a changed score touches level-ups, hit points and every class feature.
- **The dice decide who gets an item.** Everyone who can use it rolls a d20, and the highest takes it. After that, players can give it to each other.
- **Tutorial fights give coins and common items only.** Tournament matches give nothing until the prize.
- **Nobody can be robbed.** Only a player's own command, their own use of an item, or their death takes anything from their pack. Today the DM is told that a knockout may cost "lost gold"; that comes out.
- **The dead leave their things to the party.** If the party wins, survivors share a fallen ally's coins and roll for the items. If nobody wins, the things are lost with them. A retired character keeps theirs, out of the story.
- **Revivify gets one last chance.** If the last enemy falls while an ally is dead, a living ally who can cast it does so before the death becomes final, if it's still within the minute. It uses their diamond or scroll without asking.
- **Items are recognized when found.** The SRD's Short Rest to identify an item is skipped.
- **"Dawn" is a Long Rest,** because the bot keeps no clock. Wands and pearls recharge then.
- **One attunement change a rest,** at the end of a Short Rest or a Long Rest. The SRD says Short Rest; a night is long enough too.
- **A tournament prize can be given away but never sold.** Half of a rare item's value is 2,000 gp, which would upset every shop.
- **Shops buy at half price,** as the SRD says for equipment. We use the same for magic items. Gems sell for their full value.
- **Heavy armor's drawbacks arrive with it.** Some armor makes Stealth harder or slows a weak wearer, and the engine never checked. Players can now buy that armor, so it does. A few existing characters will notice.
- **Everyone starts with 0 gp.** Existing characters keep the gear they have, and it moves into their pack.

**Architecture:**
- `rules/items.py` is the catalogue: what exists, what it's worth, who can use it. `rules/gear.py` changes a character's pack and answers "what bonuses does this gear give?". The existing number functions ask it.
- A character's pack is one new field on `Character`, so it is saved, copied into fights and written back like everything else. `armor`, `shield` and `weapons` stay, and `gear.py` keeps them matching what's worn.
- Fights get one new step, `use`. Potions, wands and scrolls all go through it.
- Trades and purchases change characters in one locked step in the store, so two commands at once can't copy an item.

**Tech Stack:** Python 3.12, pytest, ruff. No new dependencies.

**Spec:**
- [The Phase 2 roadmap](../roadmap-phase-2.md), Plan 13.
- SRD 5.2.1, "Equipment" (coins, selling, attunement, Spell Scroll costs) and "Magic Items" (values, activation, each item). Checked against the official PDF for this plan.

**Next plan:** 14, player against player.

## Portfolio screenshot checklist (capture during the build)

- [ ] The treasure after a won fight, with the d20s for an item (Task 6)
- [ ] `/inventory` with worn, attuned and carried items (Task 5)
- [ ] A potion given to a dying ally, and a scroll cast in a fight (Tasks 3 and 4)
- [ ] A shop, and a purchase refused for lack of gold (Task 7)
- [ ] A champion's rare prize (Task 8)
- [ ] `pytest -q` all green and `ruff check .` clean (end of Task 9)

## Global Constraints

- **Security:** API keys live in AWS, never in the code or the repo; `.env` is git-ignored and `.env.example` stays blank. Stage with `git add -A src tests docs` plus named files. `spells.txt`, `tournament.txt`, `screenshots/`, `572234506-Iaijutsu-Practioner.txt` and `1022388365-The-Pugilist-Class-2024.txt` are never committed. No real API calls before Jan 23.
- **SRD 5.2.1 only.** Every item's text is written fresh, in one plain line under 100 characters.
- **Rules are code, story is AI.** The DM never decides coins, items, prices or bonuses.
- **Tutorial characters stay safe:** nothing here can kill or rob one.
- **Old characters, fights, sessions and tournaments still load,** with a test for each.
- **Line length** is 120. Dice come from the encounter's or the bot's seeded `rng`.
- **XP budgets, CR caps and item drop rates stay separate.** The fights don't get harder because the party has better gear.
- **Money** is a whole number of copper pieces (1 gp = 10 sp = 100 cp). It is shown as gp, sp and cp, and never goes below 0.
- **Values by rarity:** Common 100 gp, Uncommon 400 gp, Rare 4,000 gp. Half that for a consumable other than a scroll. A magic weapon, armor or shield adds its ordinary cost. Exceptions: a Potion of Healing is 50 gp; scrolls are 30, 50, 200 and 300 gp for a cantrip and levels 1, 2 and 3.
- **The catalogue** (`*` needs attunement):

  | Rarity | Lasting items | Consumables |
  | --- | --- | --- |
  | Common | none | Potion of Healing (2d4+2); Spell Scroll of a cantrip or level 1 spell |
  | Uncommon | Weapon +1, Shield +1, Adamantine Armor, Cloak of Protection\*, Stone of Good Luck\*, Bracers of Archery\*, Brooch of Shielding\*, Periapt of Wound Closure\*, Pearl of Power\*, Wand of the War Mage +1\*, Wand of Magic Missiles, Cloak of Elvenkind\*, Boots of Elvenkind, Eyes of the Eagle | Potion of Healing (greater) (4d4+4); Potion of Resistance; Spell Scroll of level 2 or 3 |
  | Rare | Weapon +2, Shield +2, Armor +1, Vicious Weapon, Ring of Protection\*, Ring of Resistance, Bracers of Defense\*, Wand of the War Mage +2\* | Potion of Healing (superior) (8d4+8); Potion of Heroism; Potion of Invisibility |

  The Pearl and the Wands of the War Mage need a spellcaster. A Diamond (300 gp) is in the catalogue too, as a gem.
- **Scroll numbers:** cantrip to level 2, save DC 13 and +5 to hit; level 3, DC 15 and +7.

## Review Focus

- **Two commands at once, or a command during a DM turn:** no item or coin is copied or lost (Task 5).
- **Gear changed in the middle of a fight:** refused, because the fight's own copy of the character is written back at the end (Task 5).
- **A weapon named in chat that the character doesn't hold** ("I attack with my longsword +3"): no bonus, a plain refusal (Task 2).
- **A plan that uses the same potion twice, or a potion someone has already drunk:** the second use is refused and the turn goes on (Task 3).
- **Two protection items, two cloaks, a two-handed weapon with a shield:** only what the rules allow counts (Task 2).

---

### Task 1: The catalogue

**Files:** create `rules/items.py`, `tests/test_items.py`; modify `srd/loader.py`, `srd/errata.py`, `srd/data/SOURCE.md`.

**Interfaces:**
- Produces: `srd.magic_item(name) -> dict`; `MagicItem(key, name, rarity, slot, attune, spellcaster, base, consumable, line)`; `CATALOGUE: dict[str, MagicItem]`.
- Produces: `Item(id, key, base=None, spell=None, damage=None, spent=0, worn=False, attuned=False, prize=False)`, with `to_dict` and `from_dict`. `key` is a catalogue key or an SRD equipment index. `base` is the weapon or armor a magic one is made from. `damage` is a resistance type. `id` is unique in one pack.
- Produces: `item_name(srd, item) -> str` ("Longsword +1", "Spell Scroll of Bless"); `value(srd, item) -> int` in copper; `sale_price(srd, item) -> int`; `coins(copper) -> str` ("12 gp 5 sp"); `usable_by(srd, ch, item) -> bool`.
- `slot` is one of `weapon`, `armor`, `shield`, `cloak`, `feet`, `hands`, `eyes`, `neck`, `ring`, `held`, `None`.

- [ ] **Step 1: Write failing tests.**
  - `test_catalogue_matches_the_srd`: every lasting item's name, rarity and attunement equal the SRD record's.
  - `test_the_catalogue`: exactly the items in Global Constraints, 29 magic items with the scroll counted once. The scroll takes its rarity from its spell: cantrip and level 1 Common, levels 2 and 3 Uncommon.
  - `test_values`: Longsword +1 415 gp, Armor +1 on Plate 5,500 gp, greater healing 200 gp, Potion of Healing 50 gp, scrolls 30, 50, 200 and 300 gp, Diamond 300 gp.
  - `test_selling`: half, rounded down to a copper. A Diamond sells for 300 gp. A prize raises `ItemError`.
  - `test_coins`: 0 is "0 gp", 1250 is "12 gp 5 sp", 7 is "7 cp".
  - `test_who_can_use_it`: a weapon needs proficiency, armor and shields need training, the Pearl and the Wands of the War Mage need a spellcaster, and a scroll needs its spell on the class list.
  - `test_scrolls_only_hold_spells_the_engine_casts`: every spell `scroll_spells(srd)` lists has a spell profile and is level 0 to 3.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** The vendored text of two potion records is scrambled: Potions of Healing (its table is run together and stops at superior) and Potion of Heroism (it holds Gaseous Form's text). Correct both in `errata.py` from the official document and note them in `SOURCE.md`.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the magic item catalogue`.

### Task 2: What gear does

**Files:** create `rules/gear.py`, `tests/test_gear.py`; modify `rules/{character,derived,resolve,reskins,rest}.py`, `combat/{combatant,attack,class_features,spells,stealth,hp,encounter}.py`, `ai/checks.py`, `present/status.py`.

**Interfaces:**
- Changes: `Character` gains `copper: int = 0`, `pack: tuple[dict, ...] | None = None` and `focus: str | None = None` (the item to attune to, or let go, at the next rest).
- Produces: `items_of(srd, ch) -> list[Item]`. For `pack is None` it lists the armor, shield and weapons on the sheet as worn items.
- Produces: `add(srd, ch, item) -> Character`, `remove(srd, ch, item_id) -> tuple[Character, Item]`, `wear(srd, ch, item_id)`, `take_off(srd, ch, item_id)`, `set_focus(srd, ch, item_id)`, `finish_focus(srd, ch) -> tuple[Character, str | None]`, each returning a new `Character`. They raise `ItemError` with a line for the player.
- Produces: `active(srd, ch) -> frozenset[str]`: the keys of items that are worn, and attuned if they need it. `wielded(srd, ch, weapon) -> Item | None`.

- [ ] **Step 1: Write failing tests.**
  - `test_an_old_character_keeps_its_gear`: a document without the new fields loads with 0 cp, the same AC and attacks, and its gear in `items_of`. After any change it saves and loads the same.
  - `test_armor_class_and_saves`: Cloak and Ring of Protection stack for +2 to both. Bracers of Defense give +2 only without armor or a Shield. Shield +1, Armor +1 and a Stone of Good Luck count once each.
  - `test_the_stone_helps_checks`: +1 in `ability_check`, `skill_bonus` and passive Perception, and named in the breakdown.
  - `test_magic_weapons`: +1 and +2 to attack and damage. A Vicious Weapon adds 2d6 of the weapon's own type, doubled on a Critical Hit. Bracers of Archery give +2 damage and proficiency with Longbow and Shortbow. A katana can be +1 too.
  - `test_a_weapon_you_do_not_hold`: "Longsword +3", or a Longsword +1 left in the pack, gives no bonus and is refused in a plan.
  - `test_what_can_be_worn`: one body armor, Shield, cloak, pair of boots, pair of bracers and neck item; two rings. A Shield can't be worn with only two-handed weapons in hand. Armor you aren't trained in is refused. Heavy armor above your Strength costs 10 feet of Speed.
  - `test_attunement`: three at most; not two copies of one item; a fourth names the three. It works only after a rest. Giving an item away ends it.
  - `test_the_other_items`: Adamantine turns a Critical Hit into a hit. The Brooch resists Force and stops Magic Missile. A Ring of Resistance halves its type. The Periapt makes a death save of 9 or lower a 10 (a rolled 1 too) and doubles what Hit Point Dice heal. Elvenkind gives Advantage on Stealth, the Eyes on Perception. The War Mage wand adds to spell attacks and ignores Half Cover.
  - `test_armor_that_clanks`: armor the SRD marks for it gives Disadvantage on Stealth, for checks and hiding.
  - `test_advantage_and_disadvantage_cancel`: Boots of Elvenkind with noisy armor, or with a Gift's price, roll one die.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** `resolve_weapon` strips "+1", "+2" and "Vicious" to find the base weapon, and keeps them in the display name. The bonus itself comes only from `wielded`. `/status` shows Gold and Attuned lines. Spell attack and damage lines name the item ("Longsword +1").
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: a pack, attunement and what magic items do`.

### Task 3: Potions, wands and the pearl

**Files:** create `combat/item_use.py`, `tests/test_item_use.py`; modify `combat/encounter.py`, `rules/rest.py`, `ai/fight_ai.py`, `bot/fights.py`, `present/spell_explain.py`.

**Interfaces:**
- Consumes: `items_of`, `remove`, `active` from Task 2.
- Produces: `Encounter.use_item(srd, item_id, *, target=None, at=None, aim=None, amount=None) -> UseResult(line, healed, notes)`.
- Produces: `usable_items(srd, ch) -> list[Item]`; the plan step `{"kind": "use", "item": name, "target", "square", "aim", "amount"}`. `ACTION_SCHEMA` gains a nullable `item`.

- [ ] **Step 1: Write failing tests.**
  - `test_drinking`: a Bonus Action, on yourself or a creature within 5 feet. The potion leaves the pack. Healing rolls 2d4+2, 4d4+4 or 8d4+8.
  - `test_a_potion_for_the_dying`: an ally at 0 HP wakes with the HP healed. An unconscious character can't drink by themselves.
  - `test_resistance_heroism_invisibility`: Resistance to the potion's type; 10 Temporary Hit Points and the Bless die with no concentration; Invisible until they attack, deal damage or cast. They last the whole fight.
  - `test_wand_of_magic_missiles`: an action, 1 to 3 charges for levels 1 to 3, no spell slot. Spending the last charge rolls a d20, and a 1 destroys it. A Long Rest gives back 1d6+1.
  - `test_pearl_of_power`: an action, back comes the highest spent slot of level 3 or lower, once a Long Rest.
  - `test_the_same_potion_twice`: a plan with one potion and two uses refuses the second. A potion that has gone by the turn gets one plain line, and the rest of the turn runs.
  - `test_used_up_after_the_fight`: a potion drunk in a fight is gone from the saved character.
  - `test_an_old_fight_loads`: one saved before this plan, with no `item` in its steps.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Long Rest recharging needs dice, so `long_rest` gains `rng: Rng | None = None`; without one, wands regain the average, 4. `party_rest` and `rest_between_sessions` pass the bot's `rng`. "I drink my potion" picks the strongest healing potion the character has if they're Bloodied, else the weakest. The echo names it.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: potions, wands and the pearl of power`.

### Task 4: Spell Scrolls and the diamond

**Files:** `combat/{item_use,encounter,casting,lasting}.py`, `bot/{fights,core}.py`, `tests/{test_scrolls,test_bot_death}.py`.

**Interfaces:**
- Changes: `Encounter.cast(..., scroll: str | None = None)`, an item id. `casting_numbers(..., scroll_level: int | None = None)` gives the scroll's DC and attack bonus, with the reader's own ability modifier.
- Produces: `last_revivify(fight, srd) -> list[str]`, called by `_fight_over` before anyone is laid to rest.

- [ ] **Step 1: Write failing tests.**
  - `test_reading_a_scroll`: the spell needn't be prepared, no slot is spent, and it can follow a spell cast with a slot in the same turn. The scroll is used up. DC and attack bonus are the scroll's.
  - `test_not_on_your_list`: refused, and the scroll is kept.
  - `test_a_scroll_above_your_level`: a check with the spellcasting ability, DC 10 + the spell's level. On a failure the action and the scroll are gone, and the line says why.
  - `test_a_refused_cast_keeps_the_scroll`: out of range, no target, or raging.
  - `test_a_countered_scroll_is_kept`: the SRD says an interrupted casting doesn't use it up.
  - `test_revivify_needs_the_diamond`: a prepared Revivify spends a slot and one Diamond. Without one it's refused, and nothing is spent. A scroll of it needs no Diamond.
  - `test_the_last_chance`: the party wins with an ally dead 10 rounds or less. A living, conscious ally with a scroll, or with the spell, a slot and a Diamond, brings them back at 1 HP, and the thread says who and what it cost. At 11 rounds, with no means, or after a loss, the death stands.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** A scroll is chosen before a Diamond, because it's cheaper to lose.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: spell scrolls and revivify's diamond`.

### Task 5: The pack in Discord

**Files:** create `bot/inventory.py`, `present/inventory.py`, `tests/test_bot_inventory.py`; modify `bot/{store,core,discord_app,rests,dm}.py`.

**Interfaces:**
- Produces: `store.update_character(server, player, change) -> Character` and `store.update_two(server, a, b, change) -> tuple[Character, Character]`. Each reads, changes and saves inside one lock and one transaction. If `change` raises, nothing is saved.
- Produces the commands:

  | Command | What it does |
  | --- | --- |
  | `/inventory` | Gold, worn, attuned (n of 3), carried. Only you see it |
  | `/item wear`, `/item remove` | Put on or take off |
  | `/item attune` | Attune at the next rest; on an attuned item, let it go |
  | `/item use item target` | In a fight, adds it to the plan. Outside, uses it now |
  | `/item give item to` | To a character in your party |
  | `/item pay amount to` | Gold to a character in your party |

- [ ] **Step 1: Write failing tests.**
  - `test_inventory`: the sections in order, equal items counted ("Potion of Healing ×2"), values shown, and "Your pack is empty" lines that say how to get things.
  - `test_giving`: the item moves, attunement ends, and the thread is told. Refused for someone outside the party, for yourself and for the dead.
  - `test_nothing_is_copied`: 20 threads give the same item and pay the same last coin at once, and it moves once. A DM check that finishes during a purchase doesn't undo it.
  - `test_not_during_a_fight`: every change but `use` is refused with a reason while a member's party is fighting. In a fight `use` joins the plan.
  - `test_using_items_outside_a_fight`: a potion heals. A scroll of a healing spell heals by its own numbers. Any other scroll is read and used up, and a note tells the DM what was cast. A Wand of Magic Missiles is for fights.
  - `test_attuning_at_a_rest`: the DM's Short Rest and the Long Rest between sessions both finish one change and say so.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Move `dm._keep_spent`, rests and the hound commands to `update_character`, changing only their own fields. Item names match as ability names do (`fold`); if two items fit, the reply lists them. In SQLite and Postgres alike, the two rows are locked in name order.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: inventory, giving and attuning in discord`.

### Task 6: Treasure after a fight

**Files:** create `rules/treasure.py`, `bot/loot.py`, `tests/{test_treasure,test_bot_loot}.py`; modify `bot/{core,death,fights}.py`, `ai/prompts/dm_rules.md`.

**Interfaces:**
- Produces: `roll_treasure(srd, monsters: list[dict], fighters: list[Character], rng, *, common_only=False) -> Treasure(copper, items)`. Plan 17's quests will call it.
- Produces: `share(srd, treasure, fighters, rng) -> tuple[dict[str, Character], list[str]]`.
- Consumes: `store.update_character` from Task 5.

**The house tables:**
- **Coins:** the defeated enemies' total XP × 2d4 ÷ 25, in gp, at least 1 gp. That averages 15 gp for each fighter at level 1 and 150 gp at level 5. It's split evenly, and odd coppers go to the first fighter.
- **One roll for an item for every two fighters,** rounded up, by the highest challenge rating beaten:

  | Highest CR | Nothing | Common | Uncommon | Rare |
  | --- | --- | --- | --- | --- |
  | 1/4 or lower | 01–60 | 61–95 | 96–00 | none |
  | 1/2 to 1 | 01–45 | 46–80 | 81–98 | 99–00 |
  | 2 or higher | 01–30 | 31–60 | 61–92 | 93–00 |

- **Which item:** an equal chance among that rarity's items that at least one fighter can use. Weapons and armor take the type of something a fighter already uses.

- [ ] **Step 1: Write failing tests.**
  - `test_coins_follow_the_xp` and `test_the_item_table`: 20,000 seeded rolls a row, each share within 1.5 points of the table.
  - `test_someone_can_always_use_it`: 2,000 rolls for a lone Monk, a lone Wizard and a mixed party.
  - `test_the_d20s`: only those who can use an item roll. Ties roll again. The line shows every roll and the winner.
  - `test_who_gets_treasure`: a won adventure fight. In the tutorial an uncommon or rare result becomes common. A lost fight and a tournament match give nothing. An enemy that ran off isn't counted.
  - `test_the_fallen_leave_their_things`: after a win, coins are split and each item is rolled for. After a loss they stay with the dead, and `/inventory` of a new character is empty.
  - `test_treasure_is_given_once`: a round button pressed twice, or a restart after the fight ended, adds nothing.
  - `test_the_dm_is_told`: the aftermath note lists what was found and by whom, and no longer suggests lost gold.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** The thread gets one "💰 Treasure" block, marked "house rule". Add to the DM's rules: only the engine gives or takes coins and items; describe what it lists, and never offer a chest, a reward or a price of your own. Remove the old lines there saying fights aren't run in the channel yet, which contradict the Fights section.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: treasure after a fight`.

### Task 7: Shops

**Files:** create `bot/shops.py`, `tests/test_bot_shops.py`; modify `ai/fight_ai.py`, `ai/prompts/dm_rules.md`, `bot/{dm,core,discord_app}.py`.

**Interfaces:**
- Produces: the DM tool `open_shop(name, place, size)`, with `size` one of `village`, `town`, `city`; `stock(srd, size, rng) -> list[Item]`; the commands `/shop`, `/buy item amount` and `/sell item amount`.
- The open shop is kept in the session document as `shop`. It closes when a fight starts, another opens or the session ends.

**What a shop sells:**

| Size | Stock |
| --- | --- |
| Village | SRD equipment up to 50 gp, Potions of Healing |
| Town | All SRD weapons, armor and gear, Potions of Healing, 4 scrolls of level 0 or 1 |
| City | A town's stock, Diamonds, 4 scrolls of level 2 or 3, and 3 uncommon items |

Rare items aren't sold.

- [ ] **Step 1: Write failing tests.**
  - `test_buying`: exact SRD prices, coins and item change together, and the thread is told. Short of gold, the reply gives the price, what they have and what's missing.
  - `test_not_in_stock` and `test_no_shop_open`: a plain refusal that says what to do.
  - `test_amounts`: 1 to 20. Zero, negatives and more than they own are refused.
  - `test_selling`: half price, a Diamond in full. A prize is refused. Selling a worn item takes it off; selling the last weapon is allowed.
  - `test_no_profit`: buying and selling back never gains a copper, for every item in every stock.
  - `test_the_dm_opens_a_shop`: only during a session and outside fights. The tool's answer gives the DM the stock's highlights and says prices are fixed. Asking again for the same shop in one session keeps its stock.
  - `test_an_old_session_loads`: with no `shop` in it.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** `/shop` lists what the player can afford first, in short groups that fit one message. `/buy` autocompletes from the open shop's stock. A discount the DM describes is story only, and the DM's rules say so.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: shops at srd prices`.

### Task 8: The champion's prize

**Files:** create `bot/prizes.py`, `tests/test_bot_prizes.py`; modify `bot/{store,core,tournament,profiles}.py`.

**Interfaces:**
- Produces: `store.tournaments(server) -> list[dict]`; `prize_for(srd, ch, rng) -> Item`; `owed_prize(store, server, player) -> str | None`, the tournament's name; the profile key `prizes: list[str]`.

- [ ] **Step 1: Write failing tests.**
  - `test_a_champion_wins_a_rare_item`: one lasting rare item each, that their class can use, marked `prize`. A team's win gives one to every member. The Hall of Champions entry names the items.
  - `test_every_class_has_a_prize`: all 14 classes, 200 seeds each.
  - `test_a_past_champion_is_paid`: at `/session start`, once, with a line in the thread. It works if they have changed party.
  - `test_not_owed`: a runner-up, a new character whose player's earlier one was the champion, and someone already paid.
  - `test_a_prize_waits_for_the_fight`: if a fight resumes at the session's start, the prize comes at the next one.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** A past champion is found from the saved tournaments: finished, the player's division won, and the character has graduated and holds no prize from it. Record the prize in the profile and save the item in that order, so a crash can't pay twice.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: a rare prize for champions`.

### Task 9: Balance, the dry run, README and PR

**Files:** create `cli_treasure.py`, `tests/test_treasure_balance.py`; modify `cli.py`, `README.md`, `docs/superpowers/roadmap-phase-2.md`, `.github/workflows/ci.yml`, `tests/test_cli.py`.

- [ ] **Step 1: Write failing tests.**
  - `test_gear_is_a_help_not_a_walkover`: four ready-made characters against full-budget fights, 150 seeded fights each. One uncommon item each at level 3, and one uncommon and one rare each at level 5, raise the win rate by no more than 20 points.
  - `test_the_economy`: over 1,000 seeded parties of four, each with 10 full-budget fights at level 4 and 10 at level 5 after a tournament win, the median character finds 1,500 to 3,000 gp and ends with 2 to 5 lasting items, the prize included.
  - `test_treasure_dry_run`: reproducible, and shows in order a fight's treasure with the d20s, `/inventory`, an attunement at a rest, a potion for a dying ally, a scroll, a shop, a purchase, a refused one, a Revivify with a Diamond and a champion's prize.
- [ ] **Step 2: Implement.** `isekai-dm bot --dry-run treasure`. If a measurement is outside its limit, change the house tables in Task 6, never an item or the limit, and put the change in the PR. Add the balance test to a CI part.
- [ ] **Step 3: Run** `python -m pytest -q`, plain `pytest -q` and ruff. Run the dry run from PowerShell, save its output to a file, and read it. Commit: `feat: the treasure dry run and readme`.
- [ ] **Step 4: One fresh review of the whole branch,** then fix what it finds, each fix with a test seen failing first.
- [ ] **Step 5: Push and open one PR, ready for review, with the screenshot checklist at the top.** The balance and economy numbers go in the PR.

## Not in this plan (ledger if touched)

- **Items that set an ability score:** Gauntlets of Ogre Power, Headband of Intellect, Amulet of Health, Belt of Dwarvenkind.
- **Items the engine can't fully run yet:** Flame Tongue, Cloak of Displacement, Weapon of Warning, Winged Boots, Bag of Holding, staffs, and wands other than those listed.
- **Very rare and legendary items, and cursed ones.**
- **Crafting,** brewing potions and scribing scrolls, and copying a scroll into a spellbook.
- **Ammunition, carrying weight and the cost of living.**
- **Treasure outside fights.** Quests (Plan 17) will use Task 6's tables; raids (Plan 18) get larger shares.
- **Pictures of items** (Plan 16).
