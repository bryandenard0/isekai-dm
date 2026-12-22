# 120 Unique Gifts (Phase 2, Plan 11d) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task, inline (Native). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** every Gift a new character is offered does something no other Gift does. 120 hand-designed Gifts replace the 1,000 generated ones: 70 for fights and 50 for the story. Nothing here calls the API during the build.

**Why:** the 1,000 come from 15 kinds of effect. 163 of them regain HP, 161 add damage on a hit, and 155 give Temporary HP. In S rank, 10 of 50 do exactly the same thing.

**Architecture:** each Gift is one record of data that names a *trick*. Fight tricks are functions registered against a moment in the fight (`gifts/tricks/`). Story tricks are used by the DM through a new `use_gift` tool: the code checks and spends, the DM narrates. The old library stays readable for characters who already hold one of its Gifts.

**Spec:** the user's requests (each Gift unique, not story-breaking, as few healing Gifts as possible) and the Gift lists below, which are the design.

## Decisions to note

- **Healing is the smallest group: 3 Gifts of 120, all S rank.** Today about 4 players in 10 are offered at least one healing Gift. After this it is about 1 in 27. Only Iron Supper gives Temporary HP.
- **Existing characters keep their Gift exactly as it is,** including its growth and quest. An old Gift can still be inherited by an approved sibling. When its last holder dies it leaves the world instead of returning to the pool.
- **A creation already in progress keeps the three Gifts it was offered.**
- **The four ranks and their odds stay:** C 50%, B 30%, A 15%, S 5%. There are 48, 36, 24 and 12 Gifts.
- **120 is enough** for about 40 players on one server choosing at the same time. When a rank runs out, the pool already falls back to another.
- **Story Gifts are new to the bot.** Until now a Gift worked only in fights, and the DM was never told who holds what.

## What keeps a Gift from breaking the story

These are rules in the code or the DM's instructions, and each has a test:

1. **No Gift controls another player's character.** Anything done to an ally needs them willing.
2. **"Ordinary person" excludes anyone who matters:** a character in the party's story notes, or a foe in a fight, is never ordinary. The DM decides, and may refuse a use. **A refused use is not spent.**
3. **No Gift raises the dead or undoes what happened.**
4. **No Gift forces a secret out.** The answers are small: a word, a number, a yes or a no.
5. **Damage has a ceiling by rank** at level 1, on average and per rest: C 7, B 14, A 27, S 36.
6. **Every Gift has a price,** and the engine applies it.

## Global Constraints

- Python 3.12, line length 120, `ruff check` clean, the whole suite green.
- No anime names or text, and nothing from D&D outside the SRD.
- No Anthropic API calls before Jan 23. Tests use the fake client.
- `spells.txt`, `tournament.txt`, `screenshots/` and the two class documents are never committed.
- Gifts are always labeled a house rule, never official D&D.

## Portfolio screenshot checklist

- [ ] Three offers in the White Void, each a different kind of power (Task 7)
- [ ] A fight trick used from `/ability`, with its price (Task 4)
- [ ] A reaction Gift firing by itself (Task 5)
- [ ] A story Gift used in play: the DM's narration and the use spent (Task 3, after Jan 23)
- [ ] An existing character's old Gift, unchanged, on `/status` (Task 1)

---

## The Gifts

**Reading the tables**
- **Grows** happens at level 3 and again at level 5, unless it says otherwise.
- **Saves** are against 8 + the holder's Proficiency Bonus + their highest ability modifier.
- **"A minute"** is the rest of a normal fight (10 rounds).

**Prices**

| Price | What it means |
|---|---|
| Next check / Next attack | After a use, your next ability check (or attack roll) has Disadvantage |
| Glow | After a use, you can't Hide until the end of your next turn |
| Slowed | After a use, −10 ft of speed until the end of your next turn |
| Quirk | Always: Disadvantage on checks with that one skill |
| Weak to / Weak | Always: Disadvantage on saves against that damage type, or with that ability |
| Slow / Slow start / Thin guard | Always: −5 ft of speed / Disadvantage on Initiative / −1 AC |
| Exhaustion | Each use gives a level of Exhaustion |
| Blood price | Each use costs HP equal to twice your Proficiency Bonus, never below 1 HP |
| Poisoned | Each use leaves you Poisoned until the end of your next turn |
| Blinding risk / Binding risk | After each use, roll a d20: on 1–5 you're Blinded (or Restrained) for a turn |
| Deep Exhaustion | A level of Exhaustion each use, and another on a d20 roll of 1–5 |
| Vulnerable to | Each use leaves you Vulnerable to that damage for the rest of the fight |

All but Quirk are the prices Gifts have now. A and S Gifts keep their quest, which lessens the price, and S Gifts still draw hunters.

### C rank: a small edge (48)

**In a fight (24)**

| Gift | What it does | Limit | Grows | Price |
|---|---|---|---|---|
| **Pocket Gale** | Bonus Action: a creature within 5 ft is pushed 10 ft (Strength save). | 2 / Long Rest | +1 use | Slowed |
| **Cat's Landing** | Standing up from Prone costs you only 5 ft. | Always on | +5 ft speed on a turn you stand up | Quirk: Persuasion |
| **Old Grudge** | Your first hit on the foe who last hurt you deals +1d6 damage. | 1 a fight | +1 die | Next check |
| **First to the Door** | +2 to your Initiative rolls. | Always on | +1 | Quirk: Insight |
| **Loose Stones** | Bonus Action: a 10-ft square within 30 ft is Difficult Terrain until your next turn. | 2 / Long Rest | +1 use | Slowed |
| **Pocket Candle** | A light only you can put out floats by your shoulder: Bright Light for 10 ft. | Always on | +5 ft | Quirk: Stealth |
| **Homeward Steel** | A weapon you throw is back in your hand at once. | Always on | +5 ft to the throw's normal range | Quirk: Sleight of Hand |
| **Stubborn Boots** | The first thing that would move you or knock you Prone doesn't. | 1 a fight | +1 use | Slowed |
| **Borrowed Shade** | The first ranged attack against you has Disadvantage. | 1 a fight | +1 use | Next attack |
| **Tripwire Shadow** | A foe that leaves your reach loses 10 ft of movement. | 1 a fight | +1 use | Slowed |
| **Bitter Aftertaste** | A foe that drops you to 0 HP is Poisoned until the end of its next turn. | 1 / Long Rest | +1 use | Next check |
| **Long Eye** | One ranged attack ignores the Disadvantage for long range. | 2 / Long Rest | +1 use | Next check |
| **Steady Pulse** | Add 1d4 to a save to keep Concentration, after you see the roll. | 2 / Long Rest | +1 use | Next attack |
| **Loud Heart** | Bonus Action: a Frightened ally within 30 ft shakes it off. | 1 / Long Rest | +1 use | Glow |
| **Possum's Mercy** | While you're down, a hit counts as one failed death save, never two. | Always on | +1 to death saves | Quirk: Intimidation |
| **Knuckle Rhyme** | Each miss in a row adds +1 to your next damage roll (up to +3). | Always on | the limit rises by 1 | Quirk: Performance |
| **Changing Places** | As you move, swap squares with a willing ally beside you. | 2 / Long Rest | +1 use | Slowed |
| **Weatherwise** | The first fire or cold damage you take each day is halved. | 1 / Long Rest | +1 use | Next check |
| **Handy Shadow** | Your shadow fetches or drops one small thing within 15 ft, for no action. | 2 / Long Rest | +1 use | Next check |
| **Short Fuse** | After a Critical Hit on you, your next attack has Advantage. | Always on | +2 damage on that attack | Quirk: Deception |
| **Low Sun** | Bonus Action: a foe within 15 ft can't make Opportunity Attacks until its next turn. | 2 / Long Rest | +1 use | Next attack |
| **Nape Prickle** | You know when a hidden creature is within 10 ft, though not where. | Always on | +5 ft | Quirk: Investigation |
| **Helping Elbow** | You can Help an ally's attack from 15 ft away. | Always on | +5 ft | Quirk: Acrobatics |
| **Lucky Thirteen** | A natural 13 on your attack roll always hits. | Always on | 12 counts too, then 11 | Quirk: History |

**In the story (24)**

| Gift | What it does | Limit | Grows | Price |
|---|---|---|---|---|
| **Rain-Reader** | Know tomorrow's weather, and one trouble it will bring. | 1 / Long Rest | +1 use | Next check |
| **Ash Letter** | Burn a note, and someone you've met within a mile finds it in their pocket. | 1 / Long Rest | +1 use | Next check |
| **Honest Coin** | Hold a thing and know whether it's a fake. | 2 / Long Rest | +1 use | Next check |
| **Key-Humming** | Hum to a simple lock and it opens, loudly. | 1 / Long Rest | +1 use | Next check |
| **Crumb Friend** | A small bird carries something light to a place you can describe. | 1 / Long Rest | +1 use | Next check |
| **Bread Memory** | Taste a food and know where it was made, and the cook's mood. | 2 / Long Rest | +1 use | Next check |
| **Stray's Welcome** | An animal that isn't already attacking stays calm around you for ten minutes. | 2 / Long Rest | +1 use | Next check |
| **Threadneedle** | Mend one broken or torn object no bigger than a chair. | 2 / Long Rest | +1 use | Next check |
| **Penny Dream** | Sleep holding an object and see its last owner's face. | 1 / Long Rest | +1 use | Next check |
| **Perfect Echo** | Say one sentence in any voice you've heard. | 2 / Long Rest | +1 use | Next check |
| **Dry Feet** | Walk on still water for a minute. | 2 / Long Rest | +1 use | Next check |
| **Door Sense** | Touch a door and know how many are breathing behind it. | 2 / Long Rest | +1 use | Next check |
| **Local Face** | In a new town, the first stranger you ask for directions takes you for a neighbor. | 1 / Long Rest | +1 use | Next check |
| **Ink Finger** | Write with a fingertip; only the person you name can read it. | 2 / Long Rest | +1 use | Next check |
| **Map Itch** | You always know north, and the way back to where you last slept. | Always on | one more place you've slept | Quirk: Arcana |
| **Quiet Pocket** | One small thing you carry can't be found by any ordinary search. | Always on | one more thing | Quirk: Medicine |
| **Borrowed Accent** | Hold a simple talk in a language you've listened to for an hour. | 1 / Long Rest | +1 use | Next check |
| **Tidy Step** | Your party leaves no tracks for an hour. | 1 / Long Rest | +1 use | Next check |
| **Secret Hearth** | Your campfire can't be seen or smelled from more than 10 ft away. | 1 / Long Rest | +1 use | Next check |
| **Fear-Scent** | Learn, in one word, what someone in front of you fears right now. | 1 / Long Rest | +1 use | Next check |
| **Seed Pocket** | Grow a vine that climbs 20 ft and holds one person at a time. | 1 / Long Rest | +1 use | Next check |
| **Feather Bones** | A fall of up to 60 ft doesn't hurt you. | 1 / Long Rest | +1 use | Next check |
| **Stone's Opinion** | Ask a wall how many passed today, and which way they went. | 1 / Long Rest | +1 use | Next check |
| **Kind Word** | After a failed Persuasion check with a minor character, try once more. | 1 / Long Rest | +1 use | Quirk: Intimidation |

### B rank: a useful trick (36)

**In a fight (22)**

| Gift | What it does | Limit | Grows | Price |
|---|---|---|---|---|
| **Borrowed Second** | Bonus Action: trade places in the turn order with a willing ally, for the rest of the fight. | 1 / Long Rest | +1 use | Slow start |
| **Paper Double** | Bonus Action: leave a paper copy of yourself. The next attack on you before your next turn hits it instead. | 1 / Long Rest | +1 use | Weak to fire |
| **Red String** | Bonus Action: pull a willing ally within 60 ft to a free square beside you, safely. | 2 / Long Rest | +1 use | Slow |
| **Heavy Shadow** | Bonus Action: a foe within 30 ft can't move until the end of its next turn (Strength save). | 1 / Long Rest | +1 use | Slow |
| **Second Glance** | When you miss, roll the attack again and keep the new roll. | 1 / Long Rest | +1 use | Weak Wisdom saves |
| **Ricochet** | After you hit, another foe within 10 ft of the first takes half as much damage. | 1 / Short Rest | +1 use | Thin guard |
| **Coward's Door** | After an attack hurts you, vanish and appear up to 15 ft away. | 1 / Short Rest | +5 ft | Weak Charisma saves |
| **Nail Rain** | Bonus Action: 2d6 piercing damage in a 10-ft square within 60 ft (Dexterity save for half). | 1 / Long Rest | +1 die | Slow |
| **Kindled Blade** | Bonus Action: an ally's next two hits deal +1d6 fire damage. | 1 / Long Rest | +1 die | Weak to cold |
| **Frost Print** | Bonus Action: the squares you leave this turn are ice. A foe entering one falls Prone (Dexterity save). | 1 / Long Rest | +1 use | Weak to fire |
| **Butterfingers** | After you hit, the foe fumbles: Disadvantage on its next attack (Strength save). | 2 / Long Rest | +1 use | Weak Dexterity saves |
| **Loaned Courage** | Reaction: an ally about to save uses your bonus instead of theirs. | 2 / Long Rest | +1 use | Weak Intelligence saves |
| **Long Arm** | Bonus Action: your melee attacks reach 5 ft farther this turn. | 2 / Long Rest | +1 use | Thin guard |
| **Hunter's Echo** | After you hit, the next ally to attack that foe has Advantage. | 2 / Long Rest | +1 use | Slow start |
| **Delayed Thunder** | After you hit, hold the blow: it lands at the end of the foe's next turn, with +2d6 thunder damage. | 1 / Long Rest | +1 die | Weak to lightning |
| **Grave Dirt** | When you drop a foe, the nearest other foe is Frightened (Wisdom save) until your next turn ends. | 1 / Short Rest | +1 use | Weak to radiant |
| **Bramble Pelt** | Bonus Action: for 3 rounds, a foe that ends its turn beside you takes 1d6 piercing damage. | 1 / Long Rest | +1 die | Slow |
| **Wall Walker** | Bonus Action: this turn, walk up walls and through foes without provoking. | 2 / Long Rest | +1 use | Weak Constitution saves |
| **Statue Breath** | Bonus Action, before anything else: until your next turn you take half damage, but can't move or attack. | 1 / Short Rest | +1 use | Slow |
| **Debt of Ash** | Reaction: take half of the damage an ally just suffered. Your next hit deals that much more (up to 10). | 1 / Long Rest | +1 use | Weak to cold |
| **Last Word** | When you drop to 0 HP, make one weapon attack before you fall. | 1 / Long Rest | +1 use | Weak Constitution saves |
| **Marching Song** | In the first round of a fight, your whole party has +10 ft of speed. | 1 / Short Rest | +5 ft | Weak Wisdom saves |

**In the story (14)**

| Gift | What it does | Limit | Grows | Price |
|---|---|---|---|---|
| **Iron Supper** | A meal you cook on a Short Rest gives the party 1d6 + your Proficiency Bonus Temporary HP. | 1 / Long Rest | +1 die | Slow |
| **Lantern Tongue** | A dead creature truthfully answers one yes-or-no question about its own life. | 1 / Long Rest | +1 use | Weak to necrotic |
| **Borrowed Face** | Look like someone you've met for ten minutes. Your voice stays yours. | 1 / Long Rest | +1 use | Weak Charisma saves |
| **Thief's Minute** | Finish ten minutes of quiet work in one. | 1 / Long Rest | +1 use | Slow start |
| **Borrowed Wings** | See through a small wild creature's eyes for ten minutes. | 1 / Long Rest | +1 use | Thin guard |
| **Footprint Theater** | Watch pale outlines replay a minute from the last day, where you stand. | 1 / Long Rest | +1 use | Weak Intelligence saves |
| **Merchant's Ghost** | A ghost only you hear haggles for you: one ordinary item under 50 gp at half price. | 1 / Long Rest | +1 use | Weak Wisdom saves |
| **Two Cups** | Talk for a minute with someone you know, through any two still waters. | 1 / Long Rest | +1 use | Weak to lightning |
| **Sealed Lips** | No magic or pain can pull a secret from you that someone trusted you with. | Always on | covers one ally, then the party | Weak Charisma saves |
| **Root Bridge** | Grow a bridge or ladder of roots up to 30 ft long. It lasts an hour. | 1 / Long Rest | +5 ft | Weak to fire |
| **Elsewhere Noise** | Make any sound you've heard come from a spot up to 300 ft away. | 2 / Long Rest | +1 use | Weak to thunder |
| **Night's Ledger** | Your party can't be Surprised while it camps. | Always on | +1 to the party's Initiative at camp | Slow start |
| **Oathmark** | Shake hands on a deal: each of you knows at once if the other breaks it. | 1 / Long Rest | +1 use | Weak Wisdom saves |
| **Small Gravity** | One object of up to 500 lb weighs nothing for a minute. | 1 / Long Rest | +1 use | Slow |

### A rank: a signature power (24)

**In a fight (16)**

| Gift | What it does | Limit | Grows | Price |
|---|---|---|---|---|
| **Not Yet** | When you drop to 0 HP, you stay on your feet until the end of your next turn. Then you fall. | 1 / Long Rest | +1 use | Exhaustion |
| **Stillwater Hush** | Bonus Action: for a minute, no one within 15 ft of you can take Reactions, friend or foe. | 1 / Long Rest | +1 use | Poisoned |
| **Spare Moment** | Take one more Bonus Action this turn. | 2 / Long Rest | +1 use | Blood price |
| **Answering Steel** | Bonus Action: until your next turn, each foe that misses you in melee takes your weapon's damage, once. | 1 / Long Rest | +1 use | Exhaustion |
| **Mirror Wound** | Reaction: a Critical Hit on you becomes an ordinary hit, and its extra dice hurt the attacker. | 1 / Long Rest | +1 use | Blood price |
| **Blade Orchard** | Bonus Action: for 3 rounds, a floating blade strikes a foe within 30 ft each turn, for 1d4 force damage. | 1 / Long Rest | +1 die | Exhaustion |
| **Gate Step** | Bonus Action: you and one willing ally beside you appear up to 60 ft away. | 1 / Long Rest | +1 use | Poisoned |
| **Storm's Ledger** | Each hit on you stores a charge, up to 4. Bonus Action: a 30-ft line deals 1d8 lightning damage per charge (Dexterity save for half). | 1 / Long Rest | one more charge | Blood price |
| **Traded Fate** | Reaction: a foe's attack roll on an ally becomes the last number you rolled. | 2 / Long Rest | +1 use | Poisoned |
| **Giant's Minute** | Bonus Action: for a minute you are Large, and your weapon hits deal +1d4 damage. | 1 / Long Rest | +1 die | Exhaustion |
| **Hollow Point** | Your next attack ignores cover and Resistance. | 2 / Long Rest | +1 use | Blood price |
| **Pyre Oath** | Bonus Action: name a foe. Until it falls, your hits on it deal +1d8 fire damage, and your hits on others deal half. | 1 / Long Rest | +1 die | Blood price |
| **Rewound Step** | At the end of your turn, be back where it began, free of any condition you gained during it. | 1 / Short Rest | +1 use | Poisoned |
| **Captain's Breath** | Bonus Action: an ally who can hear you uses their Reaction to make one weapon attack. | 1 / Long Rest | +1 use | Exhaustion |
| **Living Wall** | Bonus Action: for a minute you can't be moved, and allies beside you have Half Cover. | 1 / Long Rest | +1 use | Poisoned |
| **Black Tide** | Bonus Action: for a minute, a 15-ft sphere of Darkness that you can see through. | 1 / Long Rest | +1 use | Exhaustion |

**In the story (8)**

| Gift | What it does | Limit | Grows | Price |
|---|---|---|---|---|
| **Paper Road** | Draw on a door: for a minute it opens onto another door you've touched, within a mile. | 1 / Long Rest | +1 use | Exhaustion |
| **City's Ear** | Whisper a rumor, and by tomorrow the whole town is repeating it. Believing it is up to them. | 1 / Long Rest | +1 use | Blood price |
| **Day Mask** | No ordinary person remembers your party's faces from this scene. | 1 / Long Rest | +1 use | Exhaustion |
| **Weather Crown** | Choose the weather for a mile around, for an hour. | 1 / Long Rest | +1 use | Exhaustion |
| **Mist Coach** | A coach of mist carries your party for a day, at twice the usual pace. | 1 / Long Rest | +1 use | Blood price |
| **Unburnt Page** | Read a destroyed page from its ashes or scraps. | 1 / Long Rest | +1 use | Blood price |
| **Dream Guest** | Visit a sleeper you've met and talk in their dream. They may refuse you. | 1 / Long Rest | +1 use | Blood price |
| **Truce Flag** | No ordinary person starts violence near you for ten minutes, unless someone is harmed. | 1 / Long Rest | +1 use | Blood price |

### S rank: story-defining (12)

**In a fight (8)**

| Gift | What it does | Limit | Grows | Price |
|---|---|---|---|---|
| **Returning Tide** | Healing. When an ally within 30 ft drops to 0 HP, they regain 1d8 + your Proficiency Bonus HP. | 1 / Long Rest | +1 die | Deep Exhaustion |
| **Heart's Exchange** | Healing. Bonus Action: give an ally within 5 ft any number of your own HP. You can't go below 1. | 1 / Long Rest | +1 use at level 5 | Vulnerable to necrotic |
| **Green Hour** | Healing. Bonus Action: for 3 rounds, a Bloodied ally still standing who starts a turn within 10 ft of you regains 2d6 HP. | 1 / Long Rest | +1 die | Binding risk |
| **Stopped Clock** | Take another turn right after this one. In it you can't attack or deal damage. | 1 / Long Rest | +1 use at level 5 | Deep Exhaustion |
| **Falling Star** | Bonus Action: mark a 20-ft square. At the start of your next turn a star lands there for 3d6 radiant damage (Dexterity save for half). It spares no one. | 1 / Long Rest | +1 die | Blinding risk |
| **Rising Shadow** | Bonus Action: your shadow stands up and fights for 3 rounds. It copies your weapon attack for half damage. | 1 / Long Rest | +1 use at level 5 | Vulnerable to radiant |
| **Struck from the Book** | Bonus Action: name a damage type. Until your next turn it can't harm anyone in the fight. | 1 / Long Rest | +1 use at level 5 | Blinding risk |
| **All Eyes** | Bonus Action: until your next turn, foes within 60 ft can attack only you (Wisdom save), and you take half damage. | 1 / Long Rest | +1 use at level 5 | Binding risk |

**In the story (4)**

| Gift | What it does | Limit | Grows | Price |
|---|---|---|---|---|
| **Open Sky Gate** | Your party steps to any place where one of you has slept. | 1 / Long Rest | +1 use at level 5 | Deep Exhaustion |
| **Kingmaker's Seal** | A letter you seal is taken as genuine by every ordinary person until sunset. | 1 / Long Rest | +1 use at level 5 | Deep Exhaustion |
| **Sleeping House** | Everyone ordinary in one building sleeps for ten minutes. A loud noise wakes them. | 1 / Long Rest | +1 use at level 5 | Deep Exhaustion |
| **Unmade Wall** | A wall or gate up to 20 ft wide isn't there for a minute. Then it is again. | 1 / Long Rest | +1 use at level 5 | Deep Exhaustion |

---

## File structure

| File | Responsibility |
|---|---|
| `gifts/data/unique.json` (new) | The 120 Gifts as data: the tables above, plus a flavor line each, and a quest for A and S |
| `gifts/data/gifts.json` | Unchanged. The old 1,000, for their holders |
| `gifts/model.py` | `UniqueGift` beside `Gift`; the text functions handle both |
| `gifts/library.py` | Reads both files; `by_rank` returns only Gifts that can be offered |
| `gifts/tricks/__init__.py` (new) | The `Trick` record, the registry, and the save DC |
| `gifts/tricks/passive.py`, `actions.py`, `strikes.py`, `answers.py` (new) | Fight tricks by moment: always on, Bonus Actions, on a hit or miss, reactions |
| `gifts/use.py` | Prices, uses, and calling a trick at its moment |
| `ai/gift_tool.py` (new) | The DM's `use_gift` tool and its rules |
| `bot/gifts.py` (new) | A story use: check, spend, apply the price, answer the DM |

**Built as two PRs.** The first is Tasks 1–3 and changes nothing about what is offered. The second is Tasks 4–8 and ends by switching the offers over, so no one is ever offered a Gift that doesn't work yet.

---

### Task 1: Two libraries, one way to read a Gift

**Files:** create `gifts/data/unique.json`; modify `gifts/model.py`, `gifts/library.py`, `gifts/pool.py`, `rules/gift_uses.py`; test `tests/test_unique_gifts.py`.

**Interfaces**
- `UniqueGift(id, name, rank, where, trick, text, uses, per, grows, price, price_arg, flavor, quest=None)`. `where` is `"fight"` or `"story"`; `per` is `"long" | "short" | "fight" | "always"`. Ids are `u-001` to `u-120`, in table order.
- `library.OFFERED: str` is `"old"` until Task 7, then `"unique"`. `by_rank(rank)` returns the offered library only. `gift(id)` and `find(name)` read both.
- `power_text`, `drawback_text`, `heat_text`, `max_uses` and `recharge` accept either kind.
- `GiftPool.died` returns an old Gift's id as now, but once `OFFERED` is `"unique"` it can't be rolled again.

- [ ] **Step 1: Write the failing tests.**
  - `test_there_are_120_and_each_is_unique`: 48, 36, 24 and 12 by rank; 120 different names, tricks and texts; no name shared with the old library.
  - `test_healing_is_the_smallest_group`: exactly Returning Tide, Heart's Exchange and Green Hour restore HP, all S; only Iron Supper gives Temporary HP.
  - `test_every_gift_has_a_price_of_its_rank`, `test_always_on_c_gifts_have_a_quirk`.
  - `test_story_prices_make_sense_outside_a_fight`: no story Gift has Glow, Slowed, Next attack or Poisoned.
  - `test_old_gifts_still_read`: Hound's Nose and a saved character with an old `gift_id` give the same `/status` text as before.
  - `test_no_borrowed_words`: no name or text appears in the local class documents (skipped when they are absent).
- [ ] **Step 2: Run them.** Expected: FAIL, `unique.json` missing.
- [ ] **Step 3: Write the data and the readers.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: a library of 120 unique Gifts beside the old one`.

### Task 2: Growth and prices for the new Gifts

**Files:** `gifts/model.py`, `gifts/use.py`, `combat/combatant.py`, `bot/levelups.py`; test `tests/test_unique_growth.py`.

**Interfaces**
- `grown(g: UniqueGift, level: int) -> Growth` with `uses`, `dice`, `feet` and `bonus`, following the Grows column.
- `text_at(g, level) -> str` is the Gift's text with those numbers in it. `awakening_text` uses it.
- `apply_price(enc, c, g) -> list[str]` in a fight. `price_outside(ch, g, rng) -> tuple[Character, str]` in the story; Exhaustion stops at 5 and HP at 1, as now.
- Quirk is Disadvantage on one skill, in `_gift_check` and in the DM's checks (`ai/checks.py`).

- [ ] **Step 1: Write the failing tests.** Every Gift's text differs between levels 1, 3 and 5, except the "+1 use at level 5" ones, which change only at 5. A Quirk gives Disadvantage in and out of a fight. "1 a fight" comes back in the next fight. A finished quest lessens A and S prices as before.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: the new Gifts grow, and have prices in and out of fights`.

### Task 3: Story Gifts, and a DM who knows them

**Files:** create `ai/gift_tool.py`, `bot/gifts.py`; modify `ai/prompt.py`, `bot/dm.py`, `bot/core.py`; test `tests/test_story_gifts.py`.

**Interfaces**
- The party notes gain a line for each holder: name, Gift, what it does, uses left. Old Gifts are listed too.
- Tool `use_gift(character, purpose, refused=False, reason="")`.
- `story_use(store, server, party, character, purpose, *, refused, rng) -> tuple[str, bool]` returns the answer to the DM and whether it was an error.

**Rules the code enforces**
- The character is in this party, and the player who holds the Gift wrote in the batch the DM is answering. The DM can't spend a Gift for someone who didn't ask.
- The Gift is a story Gift with a use left, and no fight is running.
- `refused` spends nothing, and the reason reaches the player in the story.
- One use per character per DM turn.

**What the DM is told:** the six rules above, in the cached part of the prompt, and that a Gift's effect is exactly its text.

- [ ] **Step 1: Write the failing tests,** one for each rule, plus: the use and its price are saved; the thread shows "🌀 Haru uses Lantern Tongue (0 left until a Long Rest)."; `/ability Lantern Tongue` says to use it in the story, in your own words; a restart between the tool call and the narration doesn't spend it twice.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: Gifts work in the story, and the DM knows who holds them`.

**The first PR ends here.**

### Task 4: Always-on and Bonus Action tricks

**Files:** create `gifts/tricks/__init__.py`, `passive.py`, `actions.py`; modify `gifts/use.py`, `combat/abilities.py`, `combat/board.py`, `combat/movement.py`; test `tests/test_tricks_actions.py`.

**Interfaces**
- `Trick(key, moment, run, target=None)`; `moment` is one of `always, fight_start, turn_start, turn_end, bonus, hit, miss, kill, save, attacked, hurt, ally_hurt, ally_attacked, down, ally_down`.
- `trick(key) -> Trick`; `gift_dc(ch) -> int`.
- `run(enc, srd, me, g, step) -> list[str]`. A refusal raises `ActionError` before anything is spent.
- `/ability` takes a target or a square when the trick needs one, as class abilities do.
- `Encounter.lasting_gifts` holds what outlasts a turn. `__setstate__` gives older saved fights an empty one.

- [ ] **Step 1: Write the failing tests:** one per always-on or Bonus Action Gift, asserting its table row with a fixed seed, and one asserting each refuses without spending when it has no legal target. The healing tests also check that Heart's Exchange never takes the giver below 1 HP and Green Hour stops after 3 rounds.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Reuse what exists: `push`, `dash`, zones for Black Tide, Difficult Terrain for Loose Stones, the save code for everything with a save.
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: always-on and Bonus Action Gifts`.

### Task 5: Tricks that answer something

**Files:** create `gifts/tricks/strikes.py`, `answers.py`; modify `combat/encounter.py`, `combat/reactions.py`, `gifts/use.py`; test `tests/test_tricks_answers.py`.

**When they fire in Discord,** where no one can be asked mid-round:
- **On a hit or a miss:** planned through `/ability`, and nothing is spent if the moment never comes, as with Divine Smite.
- **Reactions and "when you drop" Gifts** fire by themselves the first time they would help. Players can switch each off, as now.
- **The existing order stays:** one reaction answers each attack, and the Gift goes first.
- **Debt of Ash, Loaned Courage and Traded Fate** answer for an ally. They fire only when they change the result: the damage would drop the ally, the save would otherwise fail, or the attack would otherwise hit.

- [ ] **Step 1: Write the failing tests:** one per Gift from its table row; one per "changes the result" rule; Last Word and Not Yet each work with a class's own drop-to-0 feature; Returning Tide reaches an ally but never the holder.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: Gifts that answer hits, misses, falls and allies`.

### Task 6: Balance and the story rules

**Files:** test `tests/test_gift_balance.py`; numbers in `unique.json` if a test asks for it.

- [ ] **Step 1: Write the tests.**
  - `test_damage_stays_under_its_ranks_ceiling`: average damage per rest at level 1 is at most C 7, B 14, A 27, S 36.
  - `test_healing_stays_rare`: over 20,000 rolled sets of three offers, between 2% and 6% hold a healing Gift.
  - `test_allies_are_only_moved_or_used_when_willing`.
- [ ] **Step 2: Measure win rates with a script,** not in the test suite, since it is slow: 200 seeded fights for each fight Gift, with and without it. The aim is that one Gift moves the party's win rate by at most 5 points in C, 8 in B, 12 in A and 15 in S. With 200 fights a few points are noise, so rerun any Gift over its limit with 1,000.
- [ ] **Step 3: Run the tests.** A Gift that fails either is lowered in the data, and the PR lists each change.
- [ ] **Step 4: Run pytest and ruff.** Commit: `test: Gift balance by rank`.

### Task 7: Switch the offers over

**Files:** `gifts/library.py` (`OFFERED = "unique"`), `bot/void_text.py`, `bot/pregens.py`, `bot/admin.py`, `cli_gifts.py`; tests `tests/test_unique_offers.py`, `tests/test_gift_pool.py`.

- [ ] **Step 1: Write the failing tests.** New offers come only from the 120. A creation holding old offers can still pick one. A sibling can still inherit an old Gift. A dead holder's old Gift is never offered again. The offer card says "In a fight" or "In the story". A set of three never holds only story Gifts, so everyone can choose something for fights. `/admin gift off` finds both kinds.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run pytest and ruff.** Commit: `feat: new characters are offered the unique Gifts`.

### Task 8: Demo, README and the look-up page

**Files:** `cli_gifts.py`, `cli_bot.py`, `README.md`, `tests/test_cli.py`.

- [ ] **Step 1: Write the failing test:** `isekai-dm gifts` rolls three unique offers and plays a short fight with one Gift from each moment; `isekai-dm gifts list` prints all 120 by rank. Both are the same on every run.
- [ ] **Step 2: Implement,** and update the README's Gift section: 120 hand-designed Gifts, and the old library kept for its holders.
- [ ] **Step 3: Run pytest and ruff,** and read the demo from start to finish. Commit: `feat: the Gift demo and list`.

---

## Review Focus

1. **A fight or creation saved before the deploy** loads and finishes.
2. **A Gift whose target dies, moves or was never there** refuses, and spends nothing.
3. **Two Gifts answering the same moment** (two holders in one party) both work, in a fixed order, without looping. Mirror Wound against Mirror Wound is the hard case.
4. **A player who types "I use my Gift" in a fight,** when it is a story Gift, gets a plain answer.
5. **A Gift at level 3 or 5 whose growth adds nothing visible** still has an awakening message that makes sense.

## Final checks

- [ ] The whole suite and `ruff check` are green.
- [ ] `isekai-dm gifts` and `isekai-dm bot --dry-run void` read well from start to finish.
- [ ] A fresh reviewer checks the branch against this plan and its Review Focus.
- [ ] **After Jan 23:** one short live session in which a player uses a story Gift. It costs a few cents; say so first.

**Next plans:** 11c the remaining Pugilist subclasses, 12 monsters that cast spells.
