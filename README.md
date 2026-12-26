# Isekai DM

A Discord bot that acts as an AI Dungeon Master and teaches new players D&D 5e (2024 rules) by playing it with them, in an anime isekai world the whole server shares. This repository starts with the rules core: every die roll, modifier and saving throw is computed by code, and the AI only tells the story.

## Run the rules demo

```bash
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
.venv/bin/isekai-dm demo
```

## Run the Discord bot

Try it offline first: `isekai-dm bot --dry-run` plays a scripted session (a party, quorum, batched chat, a pause) and prints what Discord would show.

To run it on your own test server:

1. Create an application at https://discord.com/developers/applications. On its **Bot** tab, copy the token and turn on the **Message Content** intent.
2. Invite the bot with the OAuth2 URL generator: scopes `bot` and `applications.commands`; permissions Send Messages, Send Messages in Threads, Create Public Threads, Create Private Threads, Read Message History, Attach Files (the battle board is posted as an image), Manage Threads (so admins can see tickets, and closed ones are locked), Manage Messages (so only the players in an adventure can type in its thread) and Manage Nicknames (so players go by their character's name). In Server Settings → Roles, put the bot's role above the players' roles, or it can't rename them.
3. Channels: once the bot is running (step 5), the server owner runs `/admin setup`. It needs **Manage Channels** for that one run, and **Manage Roles** for good (it gives players their roles). It creates what is missing, in an **Isekai** category:
   - `#welcome-to-aetheris`, `#faq`, `#commands` and `#tickets`: where a new player starts ([Welcome and help](#welcome-and-help)). `WELCOME_CHANNEL`, `FAQ_CHANNEL`, `COMMANDS_CHANNEL` and `TICKETS_CHANNEL` rename them.
   - `#patch-notes` and `#the-tavern` (`PATCH_NOTES_CHANNEL`, `TAVERN_CHANNEL`): what's new, and a place just to talk.
   - `#adventures`: party threads, where sessions are played. Everyone can read them, but only the party can type: the bot removes other people's messages and tells them why. Admins can type anywhere, players whose character fell there can still say goodbye, and duels are open to the crowd.
   - `#adventurers-guild` (`QUEST_CHANNEL`): the quest board; each quest is played in a thread under it.
   - `#white-void`: private character-creation threads. Only made when `VOID_CHANNEL` is set (for example `white-void`); otherwise those threads open in `#adventures`.
   - `#party-finder` (`PARTY_FINDER_CHANNEL`): players looking for a party post here.
   - `#isekai-admin`: hidden from everyone but admins, for sibling claims.
   - The `isekai-admin` role, given to whoever ran setup.
   - The `Adventurer` role (`ADVENTURER_ROLE`) and one for each class ([Roles and the door](#roles-and-the-door)).

   Channels that already exist by name are left alone, so it is safe to run again; it also brings the bot's posts in the first four up to date. You can also make the channels by hand. A `#tickets` you make yourself needs the admin role to have **Manage Threads** in it, or only the player and the bot can see a ticket.
4. Copy `.env.example` to `.env` and fill in `DISCORD_TOKEN`. Leave `DATABASE_URL` empty to use a local SQLite file, or set a `postgresql://` address.
5. Install the bot extra and run it:

```bash
.venv/bin/pip install -e ".[dev,bot]"
.venv/bin/isekai-dm bot
```

With Docker installed, `docker compose up --build` runs the bot with Postgres instead. The Postgres store tests run when `ISEKAI_TEST_DATABASE_URL` points at an empty test database.

Commands: `/character pregen|sibling|withdraw`, `/status`, `/party create|invite|join|leave|roster`, `/tutorial`, `/here`, `/session start|end`, `/quest board|take|start|leave`, `/ticket open|close`, `/credits`, and for admins `/admin gift off|on`, `/admin gifts`, `/admin claims`, `/admin tickets`, `/admin spend`.

### Welcome and help

`/admin setup` fills these channels, so someone who has just joined can start without asking. No AI is involved, and it costs nothing.

- **`#welcome-to-aetheris`** says what to expect, step by step. Its button, **Wake in the White Void**, does what `/reincarnate` does.
- **`#faq`** answers the questions new players ask.
- **`#commands`** starts with a list of every player command, made from the bot's own. Anyone can type there; commands still work everywhere else.
- **`#tickets`** has a button for each kind of ticket: something's broken, a rules question, my character or story, or something else.
- **Your words:** the welcome is [lore/welcome.md](lore/welcome.md) and the FAQ is [lore/faq.md](lore/faq.md). Change a file and run `/admin setup` again: the posts are edited, not repeated. `WELCOME_FILE` and `FAQ_FILE` point at other files.
- **A ticket is a private thread** between the player and the admins. The player says what happened in a small form, and the admins get a line in `#isekai-admin` with who, what kind and a link. **`/ticket open`** does the same from anywhere. A player can have 3 open at once.
- **Closing:** the player or an admin presses **Close**, or uses **`/ticket close`** in the thread. The thread is locked. Deleting a ticket's thread closes the ticket too. **`/admin tickets`** lists what's open.
- **What's kept:** what people write in a ticket stays in Discord. The database holds only who opened it, the kind, when, and who closed it, and forgets that 90 days after it's closed.

`isekai-dm bot --dry-run welcome` prints what those channels say and a ticket's life, offline.

### Roles and the door

- **Newcomers wait for an admin:** the first press of the welcome's button (or `/reincarnate`, `/character pregen` or `/character sibling`) only asks. The bot posts the request in `#isekai-admin`, pinging the owner, with the age of their account (⚠️ if it's under 30 days), **Approve** and **Decline**. Admins, and anyone who has or had a character, walk straight in. `/admin newcomers` lists who is waiting or declined.
- **Adventurer:** approving gives the role at once. It's kept through death, and given again to someone who left and came back.
- **Class roles:** a finished character gives its player a coloured role such as Fighter, in place of the last one. None of these roles has any permissions, and the bot never gives out a role by the same name that does.
- **The door:** `/admin door close` shows what will happen, with a button. Once it's pressed, anyone without a role sees only the welcome, on the whole server, until they're let in. It won't close if newcomers would be stuck. `/admin door open` undoes it. Setup never closes it.
- **`#the-tavern`** is only for talk: the bot refuses its commands there, and the DM never reads it.
- **`#patch-notes`:** the bot posts each `## ` heading of [lore/patch-notes.md](lore/patch-notes.md) once, when it starts after a deploy. No AI, no cost.

### Admins

1. Create a role named `isekai-admin` (or set `ADMIN_ROLE`) and give it to yourself and any co-admins.
2. Create a private text channel named `isekai-admin` (or set `ADMIN_CHANNEL`): visible to the admin role and the bot, hidden from everyone else.
3. Sibling claims arrive there with Approve and Deny buttons, which keep working after the bot restarts. Players hear the outcome by DM.

`isekai-dm bot --dry-run admin` plays an evening at the admin desk offline. `MONTHLY_AI_CAP_USD` and `MONTHLY_IMAGE_CAP_USD` set the caps `/admin spend` reports against.

### The AI DM

In party threads, the DM narrates with Claude (Sonnet 5.5 by default). The rules engine does every roll: the DM asks for a check or a saving throw, the engine rolls it with the character's real modifiers and posts the roll, and the DM narrates the result.

- **The world.** The DM reads the world primer, `lore/aetheris.md`, with every prompt. Edit it to shape the world; the "Still to write" section at the end is a to-do list and is left out. Keep the primer under 20,000 characters. `WORLD_PRIMER` points at a different file. The bot reads it at startup, so restart after editing.
- **The key.** Put `ANTHROPIC_API_KEY` in `.env` (or the environment), and install the extra: `pip install -e ".[ai]"`. Without a key the bot still runs, and the DM says it isn't connected.
- **Try it offline.** `isekai-dm bot --dry-run dm` plays an evening with a scripted DM: an opening scene, a save the engine rolls, the spend, and the pause when a month's AI budget runs out.
- **Check the key.** `isekai-dm bot --live-check` makes two real opening-scene calls and prints the tokens, the prompt-cache reads and the cost of each (a few cents).
- **Cost.** Every call is priced and recorded; `/admin spend` shows the month. The DM stops for the month at `MONTHLY_AI_CAP_USD`, and a session stops at `SESSION_TOKEN_BUDGET` tokens. `DM_MODEL`, `DM_EFFORT`, `DM_MAX_TOKENS` and `DM_LOG_LINES` tune the rest (see `.env.example`).

### Story memory

When a session ends (with `/session end` or a pause), a small helper model (`HELPER_MODEL`, Haiku 5.5 by default) reads the session and writes three things:

- **A summary**, posted in the party thread as "📖 Session summary". The next session opens with "📜 Previously on…", and the DM reads the last two summaries.
- **Journals.** Each character's story so far, updated every session. `/journal` shows yours; `/journal name` shows anyone's. Only you see the reply.
- **The world bible.** The places, people, factions, events and items the session established, kept per server. The DM reads it with every prompt. The first party to finish a session sets the record: a later party's different account is noted in its log and not saved. Admins manage it with `/admin lore add|edit|remove|list|show`. The primer stays the canon; the bible holds what play has added. `BIBLE_MAX_CHARS` caps how much the DM reads (the newest entries are kept).

Sessions with fewer than 3 messages are not summarized, and none are when the month's AI budget is spent. A failed wrap-up is retried up to 3 times. `isekai-dm bot --dry-run story` shows two parties, the record, journals, admin lore and "Previously on…" offline.

### Teaching

The bot teaches by playing. The rules engine writes every tip, so a tip can't teach a rule wrong.

- **Tips on rolls.** When the DM asks for a check or a save, the engine posts the roll and then a 💡 tip built from that roll's own numbers, pointing at the sheet. With tips on, each kind of roll gets a tip once per session. `/tips off` keeps only the first tip for a rule a player has never met.
- **Lessons.** `/lessons` shows each character's checklist: checks, saves, attacks and AC, initiative, damage, rests, class features and spellcasting. Checks and saves can be taught in Discord today; the rest come with fights. The DM's turn carries one nudge toward a lesson someone present still needs.
- **Spotlight.** Each session's wrap-up names who had a story moment of their own, and the DM is nudged toward whoever present has gone longest without one.
- **Character threads.** Each character's old life, goal and unfinished thing go to the DM every turn. The ready-made characters come with their own; `/character story` shows and rewrites them.

`isekai-dm bot --dry-run teach` shows all of it offline.

### New classes

Two homebrew classes sit beside the twelve in the free rules, from the White Void to level 5. The class list marks them "(Homebrew)".

- **Pugilist:** a brawler who fights with bare fists, simple melee weapons or anything within reach. Tough without armor, and fueled by **Moxie Points**: brace for blows, throw a one-two punch, or slip away. Subclasses: Sweet Science (a boxer), Squared Circle (a wrestler), Street Saint, Piss and Vinegar, Dog and Hound (a dog that fights beside you) and Hand of Dread (a little Warlock magic, and an arm that turns monstrous).
- **Iaijutsu Practitioner:** a duelist whose **draw** hits hardest. The first strike from the scabbard adds Charisma to its damage; **`/ability Sheathe`** readies the next one. Subclasses: the Schools of Resilience, Patience, Persistence and Silence.
- **Your card:** **`/status`** is a pixel-art card with the portrait, health bar and uses left; what the Gift does is written below it, and the whole sheet is its alt text. It shows Moxie, or whether the blade is sheathed, and in a fight it shows the fight's own numbers.
- **Grappling and shoving, for everyone:** **`/do grapple`**, **`/do shove`**, **`/do knock down`**, **`/do escape`** and **`/do let go`**, by the free rules.
- **They fire by themselves:** Cross Counter, Bloodied But Unbowed and Swagger Streak. **`/ability name:Cross Counter option:off`** switches one off.

- **The hound:** **`/hound`** shows how your dog is doing, **`/hound name:<name>`** renames it, and **`/hound action:revive`** brings it back after a fight for 2 Moxie Points. In a fight it follows you and Dodges until you give an order: **`/ability name:Hound`** (a Bonus Action: bite, grapple, push, dash, disengage or help), **`/ability name:Hound's Bite`** in place of an attack, or bites as part of One-Two Punch. "Attack the goblin with Biscuit" works too.
- **The Dread Hand:** add **`/ability name:Dread Hand`** to an attack, once per rest. For 3 rounds your punches keep the better of two damage rolls, the first miss each turn is rolled again, and you punch back when a melee attack hits you.
- **Hex** now adds its damage, for Warlocks too, and moves to a new target when the first one falls.

`isekai-dm bot --dry-run hound` shows a hound's fight, its fall and its return, then the Dread Hand, offline.

`isekai-dm bot --dry-run classes` makes one of each in the White Void and follows them from level 1 to level 5, offline. Where each class comes from, and the Pugilist's Open Game License, are in [SOURCE.md](src/isekai_dm/homebrew/SOURCE.md).

### Reincarnation

New players make their own character in the White Void, guided by the goddess.

- **`/reincarnate`** opens a private thread, "✨ The White Void · <name>", in the adventures channel, with only that player added. The bot needs the **Create Private Threads** permission.
- **The 2024 rules' order, with buttons:** class, background, species, gender (male, female or non-binary), ability scores (the standard array in a suggested arrangement for the class, with swaps), skills, then the class's starting kit. Every step says in plain words what the choice does and where it shows on the Status screen. Species and background details come from the rules data.
- **Going back:** **← Back** on every step after the first goes one step back, as often as the player likes. Earlier choices are kept: buttons already picked are green, and a typed answer can be kept or rewritten. A new class or background resets the ability scores and skills that hang on it. New answers use up the one redraft; after that they go into the story as written.
- **Questions:** at any button step the player can type a question, and the goddess (Haiku) answers before they choose; up to 10 per character.
- **Name, look and story:** the player types a name and a description of how they look (the artist paints portraits from it), then answers three questions. The goddess drafts the backstory, goal and unfinished thing from the answers; the player keeps it, asks for one redraft, or writes their own later with `/character story`.
- **The Gift, last:** three offers from the 120 Gifts, at least one of them for fights, and picking one finishes the character. The other two go back to the pool. Going back doesn't roll new ones.
- **Arrival:** the Status screen with a guided tour, then the character steps into Aetheris and the thread is archived.
- **Your name on the server:** the bot changes the player's nickname to their new character's name, also when they take a ready-made character. Discord doesn't let any bot rename the server's owner, who gets a private note to do it themselves. The name isn't changed back when the character dies or retires; the next one replaces it.
- **`/reincarnate cancel`** abandons a creation; the offered Gifts go back to the pool. **`/character retire`** retires a living character for good (after a confirm button), returns its Gift to the world, and lets the player start over.

Every character the White Void makes is built and checked by the rules engine; the AI writes only words. Ready-made characters stay available with `/character pregen`. `isekai-dm bot --dry-run void` shows a whole creation offline.

### Fights

When combat breaks out, the DM describes the battlefield (SRD monsters, walls and terrain, starting squares, the light) and the rules engine checks it, rolls initiative and posts the board. From then on the engine runs the fight.

- **The board is an image:** each round's prompt carries the battle board, drawn by code from the engine's own data (no AI, no cost): a lettered grid, walls, rubble, water, fog and darkness, gold rings for the party and red for enemies, an HP bar under each token (enemies' bars show no numbers), and a glow on every fighter who still has to post a plan. Tokens show initials until a character has a portrait.
- **Post freely, resolve in order:** each round, players post what they do in their own words ("I run into the smoke and hide") or with **`/move`**, **`/attack`**, **`/cast`**, **`/ability`** and **`/do`** (dodge, dash, disengage, hide, search, help). The bot echoes each plan. When a move would provoke an opportunity attack, the echo warns and offers **Move anyway** and **Disengage first**. A newer message replaces the plan; a message that starts with `(` is table talk.
- **Quick off the mark:** what you write while the DM is still setting up a fight counts as your move for round 1.
- **What can I do?** The button under each round's board opens a private card with buttons that build the turn step by step (`bot/action_buttons.py`): each ends in the same plan step as its command. The first choice is **Move**, **Main action**, **Bonus action** or **Extras** (what uses neither, such as Action Surge, or Reckless Attack once an attack is planned), and the card lists everything under the same headings. After a step the card shows the turn so far and what is still possible; the round waits for **End turn** (or its own deadline), and the thread hears the turn once. The card lists the presser's options: how far they can move, who their attacks reach, their spells with slots left, abilities with uses left and items. It's in raids and duels too, and costs no turn.
- **The clock:** the round plays out when every fighter has a plan, or after 2 minutes. Anyone in the fight can press **Need more time** once per round for 2 more minutes. A fighter with no plan takes the Dodge action.
- **The engine plays the enemies:** they go for the nearest fighter they can see, close in and attack, by the same rules as everyone else.
- **Every number is the engine's:** Haiku only turns a player's words into steps, and the DM narrates each round after the engine has played it.
- **Hidden means hidden:** the thread's board shows a faded `?` where a hidden character was last seen or heard; that player gets their own board, with their true square, by direct message.
- **Your own board:** **`/board`** sends you, privately, the board with the teaching overlays: the squares you can reach this round in blue, enemy reach striped red, your planned move as a dashed arrow with its distance, and whether you can hide where you stand. **`/board view:text`** is the text grid, for screen readers and slow connections.
- **Tutorial fights don't kill the characters:** a character at 0 HP falls, wakes at 1 HP when the fight ends, and the DM writes what it cost them. Monsters die. Fights teach the initiative, attack and damage lessons.

**Enemies cast spells too.** Priest Acolytes, Sprites, Dust Mephits, Dryads, Imps, Quasits, Cultist Fanatics, Druids and Priests use the spells in their stat blocks, by fixed rules in the engine; the AI never picks a spell.

- **What it costs them:** a use for the day, and concentration. Hit the caster: a failed Constitution save ends what it's holding.
- **When it's you:** the thread says who can't act and why. A round never waits for someone who is asleep or Paralyzed, but they can still post a plan: it plays if someone frees them before their turn. **`/do escape`** breaks out of vines, and **`/do help <ally>`** wakes a sleeper next to you.
- **Counterspell** works by itself, when a foe you can see within 60 feet casts a level 2 or higher spell. **`/ability name:Counterspell option:off`** switches it off.
- **One dangerous caster a fight:** two at once are far deadlier than their XP says, so the engine lets the DM use only one Priest Acolyte, Dryad, Imp, Cultist Fanatic, Druid or Priest at a time. Sprites, Dust Mephits and Quasits may come in groups.
- **A Priest saves Spirit Guardians** until it has lost half its hit points.

`isekai-dm bot --dry-run casters` shows a Hold Person, a Priest's last prayer, a Counterspell and a Dryad's vines, offline.

A fight survives a bot restart and a session ending; it resumes at the next session. `isekai-dm bot --dry-run fight` shows a whole fight offline; add `--boards DIR` to save every board image it posts. The images need Pillow, which comes with the `bot` extra; without it, every post uses the text board.

### Using your class in a fight

Every class ability and Gift the rules engine knows works in Discord fights, up to level 5.

- **Say it or type it:** "I rage and charge the goblin" becomes Rage, a move and an attack. **`/ability rage`** adds one step to the plan instead. Haiku only sees the abilities the character has, and the engine checks every step.
- **Your list:** **`/ability`** on its own shows, privately, each ability with its cost, uses left and one plain line. It works outside fights too.
- **After a hit:** plan Divine Smite, Cleave or a Gift that waits for a hit after an attack. If the attack misses, nothing is spent.
- **With an attack or a spell:** Reckless Attack, Sacred Weapon and Metamagic change the attack or spell that follows them. **`/cast slot:2`** casts a spell with a bigger slot.
- **Reactions fire by themselves,** because the round doesn't stop to ask. At most one answers each attack, in this order: a Gift that reacts, Deflect Attacks, Uncanny Dodge, then Cutting Words (it keeps one Bardic Inspiration back). Uncanny Metabolism fires when a fight starts with no Focus left. **`/ability name:Deflect Attacks option:off`** switches one off, and `on` brings it back.
- **Extra Attack:** from level 5 one attack step swings twice (martial classes). If the first swing drops its target, the second goes to another foe in reach.
- **Spells that last:** Spirit Guardians moves with its caster. Call Lightning and Vampiric Touch strike again each turn with no new slot: cast them again. So does Spiritual Weapon. *Revivify* says why it can't be used yet, and costs nothing.
- **Time to finish typing:** when a slash command completes everyone's plans, the round waits 15 seconds for more steps.
- **Learning by doing:** using an ability passes its lesson. Once a round the bot may privately suggest one you haven't tried; **`/tips off`** stops that.

`isekai-dm bot --dry-run abilities` shows a Barbarian, a Paladin and a Monk doing all of this offline.

### Gifts

Every character holds one Gift: a power of their own, with a price. Gifts are this world's house rule, never official D&D.

- **120 Gifts, each different:** 70 for fights and 50 for the story, in ranks C, B, A and S. One character holds each Gift on a server, apart from siblings. `isekai-dm gifts list` prints them all, and `isekai-dm gifts` shows three offers and a short fight with five Gifts in it.
- **On your turn, after a hit, or on a miss:** add the Gift to your plan by its name, or with **`/ability name:gift`**. If it can't work (no target, too far, the attack missed), it says why and nothing is spent.
- **By themselves:** Gifts that answer an attack, a fall or an ally in trouble fire the first time they help. The Gift goes first, and one reaction answers each attack. Switch it off with **`/ability name:<Gift> option:off`**.
- **Allies' Gifts** may move you or have you attack. **`/ability name:Allies' Gifts option:off`** says no to all of them.
- **Always on:** some Gifts need nothing from you.
- **Healing is rare:** only three Gifts heal, all rank S.
- **Older characters keep theirs:** Gifts from the earlier library of 1,000 still work and can pass to a sibling, but aren't offered any more.

### Levels and the tutorial's tournament

Characters level up by story, not experience points: up to level 3 in the tutorial, and up to level 5 after graduating.

- **Milestones:** when the story has earned it, the DM calls a milestone and every member of the party levels up, those who missed the session too, except anyone already at their highest level. It happens at most once a session, and never during a fight.
- **Picks made for you:** the bot picks each new choice (a fighting style, spells, Metamagic, Expertise, a Wild Shape form, an ability score increase) with a beginner in mind, and explains every pick.
- **Changing a pick:** **`/character pick`** shows this level's picks and what else there is. Add a choice and a value to change one, such as `choice:ability value:str 1, con 1` or `choice:feat value:Alert`. It works until the next level, outside fights, and never heals or gives anything back.
- **Story Gifts:** some Gifts work outside fights. The player says how they use it, the DM calls the `use_gift` tool, and the code checks it, spends the use and applies the price. The DM can refuse a use that would break the story, and a refused use isn't spent.
- **Awakenings:** a Gift grows at levels 3 and 5. The holder's Status Update shows its words before and after, and the DM hears about it so the story can show it.
- **The Status Update:** each player gets a private message: new hit points and how they were worked out, each new feature in a sentence, the picks and why, the subclass at level 3, and any change to the proficiency bonus.
- **The card:** a pixel-art card with the character's portrait, new level, hit points and biggest gains comes just before it. The party's thread gets one picture with everyone's cards, so the party sees each other's hit points and ability scores. An awakened Gift turns the card purple. The bot draws the cards itself: no AI, no cost, and nothing stored.
- **The tournament:** once everyone still in the tutorial is level 3, the DM can open its tournament. Only they enter; graduates in the party watch. A party that has had its tournament can hold another for members who join later. Members who are here vote **As a team** (one bracket; the party fights teams), **Each of us alone** (a bracket each; one-on-one duels) or **Against each other** (one bracket for everyone, where friends can meet, with a single champion). A majority decides; without one, it's the team. A party of one goes straight to its bracket.
- **The bracket:** 16 entrants and 4 rounds, with a challenger chosen to teach one thing each round: Armor Class (a Guard), range and cover (a Scout), saving throws (a Dryad) and finding a hidden foe (a Spy). The engine plays every match on a 10×8 arena; matches that don't involve the party are settled by a seeded roll. Friends who meet fight a practice duel with secret plans; a draw is played again once, then a d20 each decides. **`/bracket`** shows it privately. A tournament that opened with 8 entrants finishes with 8.
- **Losing isn't dying:** everyone is knocked out, never killed. Losing to a friend costs nothing. The rival who won goes into the world bible, and the DM writes what the loss cost (a nickname, a debt, the start of a rivalry).
- **The end of the tutorial:** a champion's name goes into the world bible's Hall of Champions. When the tournament ends, everyone who entered has finished the tutorial (🎓).

`isekai-dm bot --dry-run tournament` shows two milestones, the format vote and the tournament offline. `isekai-dm bot --dry-run levels` shows three graduates reaching levels 4 and 5, an awakening, a changed pick, a fight at level 5 and both rests.

### Senpai

A party with someone still in the tutorial is looked after by a **Senpai**, one of ten mentors the AI plays. One arrives when a session starts, and no two parties share one until all ten are busy.

- **In the story** the DM plays them: they explain a rule when a newcomer hasn't learned it yet, and never solve the problem or choose for the players.
- **In a fight** the engine plays them, with an SRD stat block. They hold back, making openings that give the party Advantage, until one of the characters falls; then they fight for real. They don't make the enemies any stronger, take no treasure, and can be knocked out but never die. If every character is down, they fight on for three rounds at most and then get everyone out.
- **`/senpai`** shows who yours is. The leader can ask for someone else once, with `swap:True`.
- **Goodbye:** once everyone has graduated they leave for another party. They stay in the world bible, so the DM can bring them back.

The ten are in [lore/senpai.md](lore/senpai.md), which you can edit; the bot reads it when it starts. To use another file, set `SENPAI_FILE`.

`isekai-dm bot --dry-run senpai` shows two parties with their own Senpai, a fight, and a late joiner's tournament, offline.

### Pictures

All the art is 128×128 pixel art in one style, painted by an OpenAI image model and turned into pixels by code. Without a key, or before the shared pictures are painted, the game looks as it did: text and plain tokens.

- **Portraits:** **`/portrait`** paints your character from the look you described. `describe:` changes the description, `gender:` says male, female or non-binary (the DM uses it too), and `share:True` shows the picture to everyone. The first painting of each character is free.
- **Rerolls** belong to the player, not the character: two after the first painting, then one every 30 days, which don't pile up. You see the old and the new side by side and keep one. A painting that fails costs nothing.
- **How long they're kept:** for as long as they're used. A portrait nobody has looked at or played for 90 days is deleted; the admins hear of it at least 7 days before, with a **Keep forever** button. **`/admin portrait keep|delete`** does the same by name.
- **On the battle board** each character is their portrait's face, with their initials beside it. The floor, walls, water and rubble are painted too.
- **Items:** **`/item look`** shows one thing you carry, what it does and what it's worth. Treasure and prizes come with their pictures.
- **The bracket** is drawn over the arena, with its text still there.
- **Cost:** a portrait is about 1.3 cents, counted as 2, and all of them together stop at `MONTHLY_IMAGE_CAP_USD` ($5) a month.

The 105 pictures every game shares are painted once, by the owner: `isekai-dm art paint` prints the cost (about $1.49), and adding `--yes` paints them. [art/README.md](src/isekai_dm/art/README.md) has the steps, and the [runbook](docs/runbook.md) turns portraits on.

`isekai-dm bot --dry-run art` shows a portrait's whole life offline, and `--boards DIR` saves its pictures.

### Places and maps

The DM records each place as the party arrives: what it looks like, which way it lies from the last one, and what can be seen from there. The game remembers it from then on.

- **`/look`** tells you, privately, where you are and what lies nearby, with a picture of the place. If it has none yet, one is painted and posted for the whole party. The DM can also show a place when you arrive or ask what's around you.
- **`/map`** draws the places your party has been to, and in faded ink the ones it has only heard of. `place:` shows the inside of a town or a dungeon, and `view:text` is the map in words. It's drawn by code and costs nothing.
- **Places change.** When a town burns down or a village grows into a city, the DM records what happened. The map, the description and the next painting follow, and a party that returns later is told what happened while it was away.
- **Places are shared, maps aren't.** Two parties can visit the same town and see the same picture, but your map shows only what your party knows.
- **Scenes** are painted once for each look a place has, then reused free, with at most 3 new ones a session. Each costs about 1.3 cents, counted as 2 toward the same `MONTHLY_IMAGE_CAP_USD` as portraits. The DM's description of the place goes to OpenAI; your character isn't in it. Scenes are kept until an admin removes them.
- **Admins** have `/admin place edit|repaint|undo|remove`. `undo` takes back the last change the story made.

`isekai-dm bot --dry-run places` shows it all offline, and `--boards DIR` saves the pictures and maps.

### The tutorial for one

Someone whose character hasn't graduated can play without a party. The White Void ends by asking how to begin: **Start on my own** or **Find a party**. **`/tutorial`** starts alone at any time, and starts the next session too.

- It's an ordinary party of one, named for the character, with its own thread, a Senpai, milestones and a tournament at level 3. `/party invite` brings a friend in.
- **Fights:** one enemy at level 1. From level 2, one enemy, or two worth 50 XP or less together. The engine refuses more. `tests/test_solo_balance.py` plays all 14 classes through such fights.
- The DM is told there's one player, so it sets no problem that takes two.
- It costs about as much AI for one player as for a party. Everything stays within the monthly limit.

`isekai-dm bot --dry-run solo` shows it offline.

### Quests

A campaign builds the party's story. Quests build each character's: short adventures from the board in `#adventurers-guild`, for graduates, alone or with friends from any party. **A campaign session needs at least 2 members** once you've graduated; a solo quest is then how you play alone. Before that, there's the tutorial for one.

- **One board for everyone:** 4 solo quests and 4 adventures for 2 to 4 players, written from the world as play has left it. When there are gaps, looking at **`/quest board`** fills them, at most once a day. A quest nobody takes comes down after 14 days.
- **Joining:** press **Join** on a quest's post, or use **`/quest take`**. A solo quest starts at once. An adventure starts when its fourth player joins, or when anyone in it presses **Start** once there are 2. **`/quest leave`** gives up your place, or the quest.
- **One adventure at a time:** you can be on one quest, and your campaign's session waits until its members are back.
- **Who can die:** nobody dies on an easy, normal or hard **solo** quest: you fall, and wake when the fight ends. On a **Deadly** solo quest, and on **every adventure**, falling is real and death is for good. Deadly asks you to confirm first, and pays the most.
- **How long:** a solo quest is meant to last an hour or more, and a campaign adventure 2 or 3 sessions of about 2 hours. The DM can't end a quest in success before its players have posted 25 messages.
- **The end:** the DM ends a quest in success or failure. Success pays coins, and often an item, by a house rule the code rolls; failure pays nothing. A quest left silent for 30 minutes ends unfinished, with no reward.
- **What it leaves you:** a lead, a contact, a rumour or a rival, kept in **`/character story`**. Your campaign's DM is told, and can bring it back. Quests never give a level.
- **Cost:** each quest stops at `QUEST_TOKEN_BUDGET` tokens. Once 80% of the month's AI limit is spent, no new quest starts, so the campaign keeps the rest. `/admin spend` shows what quests cost.
- **Admins** can write their own with `/admin quest add`, and take one down with `/admin quest remove`. A raid also needs `boss` and `boss_name`.

**Raids** are quests for 5 to 8 graduates from any parties, against a boss. There's one on the board at a time, and the next is posted a week after the last one ends.

- **Joining** asks "I'm sure" first. A seat in a raid can wait for weeks, so it doesn't stop you taking other quests until the raid starts.
- **The call:** once 5 have joined, anyone in it presses **Call everyone** (or uses `/quest start`). Everyone who joined is pinged and has 15 minutes to press **I'm here**. It sets out once all have, or when the time is up with whoever came, if that's at least 5. If too few came, everyone keeps their seat.
- **The fights:** up to two against guards, then the boss: a giant, a beast, an undead, something from the deep or an outlaw. The DM describes the battlefield; the code picks the monster from the raid's levels, and scales its Hit Points and followers to the raid's size.
- **Bosses are a house rule**, after the SRD's legendary creatures. A boss also acts between the raiders' turns (👑), moving up to half its Speed and making one attack, two or three times a round. It turns its first two failed saves into successes, unless the save was only against damage.
- **Rounds take 2 minutes and don't wait.** The bot reminds whoever has no plan 30 seconds before the end, and without one you Dodge. After two missed rounds in a row, the round stops waiting for you until you plan again. If nobody at all acts for three rounds, the raid breaks off: no reward, but nobody dies.
- **Who can die (a house rule):** whoever falls is out cold until someone heals them or the fight is won. Only if the whole raid falls does everyone roll death saves, and then death is for good. A raid that is hurt gets a Short Rest just before the boss.
- **What it leaves:** coins, one Rare item and an Uncommon one for every three raiders. Won or lost, the raid goes into the world's history, where every party's DM can read it. Raids never give a level.
- **Cost:** a raid stops at `RAID_TOKEN_BUDGET` tokens, and counts as a quest in `/admin spend`.

`isekai-dm bot --dry-run raids` shows a raid from its post to its reward, and another that is lost, offline.

`isekai-dm bot --dry-run quests` shows a safe solo quest, a Deadly one's warning, an adventure for two and the campaign hearing about it, offline.

### Rests

- **Between sessions:** everyone takes a Long Rest when a session starts, unless a fight is still on: hit points, spell slots and abilities come back.
- **During a session:** ask the DM for a breather. The DM calls a Short Rest (at most two a session) or a Long Rest (at most one) when the party is safe. On a Short Rest the bot spends Hit Dice for whoever is hurt and restores what a Short Rest restores.

### Treasure, gear and shops

Finding treasure is a house rule, always labeled: SRD 5.2.1 has the items and their worth, but no tables for finding them. The engine rolls everything; the DM only describes it.

- **After a won fight** the party splits coins worth more the harder the fight was, and may find items. Everyone who can use an item rolls a d20 for it, and the highest takes it. Enemies that ran off keep their purses, and tournament matches give nothing. Fights where nobody has finished the tutorial give coins and Common items only.
- **What you carry:** **`/inventory`** shows your gold, what's in use, what's attuned and what's in the pack. **`/item wear`** and **`/item remove`** put things on and take them off.
- **Attunement:** some magic needs it, three items at most. **`/item attune`** picks an item for your next rest, or lets one go.
- **Sharing:** **`/item give <item> <ally>`** and **`/item pay <amount> <ally>`** (`25 gp`, `3 sp`).
- **Potions, wands and scrolls:** **`/item use`**, with a target or a square if it needs one. In a fight it joins your plan, or just write it: "I give Mira my healing potion". A scroll works if its spell is on your class's list. Outside a fight, healing works at once.
- **Shops:** ask the DM to find one. **`/shop`** shows what it sells, **`/buy`** and **`/sell`** trade. A village has simple gear, a town all of it and a few scrolls, a city also diamonds and a few magic items. Prices are the SRD's, so a discount is story only. Shops pay half, and full price for gems.
- **Bringing a friend back:** *Revivify* uses up a 300 gp Diamond, or a Spell Scroll of Revivify. If the fight is won with a dead friend on the ground, whoever can cast it does.
- **Champions** win a Rare item that lasts and that their class can use. It can be given away, never sold. Champions from before there were prizes get theirs when their next session starts.
- **Trading and changing gear wait** until a fight is over.

`isekai-dm bot --dry-run treasure` shows a fight's treasure, an attunement, a potion, a scroll, a shop, a Revivify and a champion's prize, offline.

### Death, for graduates

Finishing the tutorial makes fights real. Characters still in the tutorial stay safe wherever they are, so a mixed party is safe for its newcomers.

- **Who is at risk:** only graduates (🎓); a safe solo quest and a raid have [rules of their own](#quests). A fight with a graduate in it is an adventure, with monsters up to the graduates' level. Tournament matches stay nonlethal for everyone.
- **Dying, by the SRD:** at 0 HP a graduate makes a death saving throw at the start of each turn. 10 or higher is a success, and three successes make them stable. Three failures kill. A 20 brings them back with 1 HP, and a 1 counts as two failures. Damage while down is a failure (a critical hit, two), and damage of at least their maximum HP kills outright. The first time it happens, the player gets a private lesson on what the rolls mean.
- **Saving a friend:** **`/do help <ally>`** on a dying ally within 5 feet is a DC 10 Medicine check, and *Spare the Dying* stabilizes them with no check. Any healing wakes them.
- **No one is left in limbo:** when a fight ends with someone dying, the engine plays it out. After a win, the standing ally best at it tends them each round. If the whole party is down, the dying roll alone.
- **A death is final.** The character leaves the party, their Gift returns to the world, "The Fall of …" goes into the world bible, and the DM gives the death its weight in one moment. **`/journal`** and **`/status`** still show the fallen, and their name stays theirs.
- **Beginning again:** **`/reincarnate`** works at once. A player who has lost or retired a graduate starts their next character with tips off; **`/tips on`** brings them back.

`isekai-dm bot --dry-run death` shows a newcomer falling safely, a friend saved by a Medicine check, and a death with its aftermath, offline.

### Practice fights

**`/practice`** starts a fight on your own, in a thread of its own, against one monster chosen for your level (`bot/practice.py`). No session or party is needed. It plays like a story fight: type your turn, use the commands, or press **What can I do?** A rested copy of the character fights, so nothing touches the real one (a house rule), and nothing is won. The DM doesn't narrate it; only a turn typed in your own words uses the AI. **`/practice`** with **stop** ends it, as do two rounds in a row without a plan, 20 rounds, or a fight your party needs you in.

### Duels

Players can fight each other, in a thread of the duel's own. No session or party is needed, and the bot runs the rounds.

- **Friendly duels:** **`/duel challenge`** one to three others. Everyone has 10 minutes to press **Accept**. Rested copies of the characters fight, so nothing that happens touches the real ones (a house rule), and newcomers can join in. The last one standing wins, and `/status` counts duels won and lost.
- **Secret plans:** plan with the usual commands, or in your own words with **`/plan`**. The thread only says that you have a plan. What you type in the thread is talk.
- **Giving up:** **`/duel yield`**. Two rounds in a row without a plan count as giving up, and after 20 rounds it's a draw.
- **Fights to the death** are for graduates (🎓), two at a time, and only with an admin's yes. **`/duel lethal`** sends the request and your reason to the admins; the other player is told at once and can add their side with **`/duel answer`**, or refuse with **`/duel withdraw`**. After approval both must press **Ready** within 10 minutes of each other. The approval lasts 7 days.
- **At 0 HP the winner chooses:** **Spare** (the loser wakes with 1 HP) or **Finish**. With no answer in 5 minutes, the engine rolls the death saves. Damage of at least your maximum HP kills outright. You can yield until you fall.
- **It's your real character:** wounds, spell slots and used items stay as the fight left them, and a death is final, as above. The winner gains nothing: no coins, no items.

`isekai-dm bot --dry-run duels` shows a four-way duel, two fights to the death and a bracket where friends meet, offline.

## Hosting on AWS

The bot runs on one small ARM server on EC2, with Postgres beside it in Docker, for about $22 a month. Everything is code:

- `infra/`: Terraform for the network (no inbound ports), the server, the image repository, secrets in SSM Parameter Store, backups to S3 and daily disk snapshots, CloudWatch logs and alarms, a budget alarm, and the role GitHub deploys with (OIDC: no AWS keys in GitHub).
- `deploy/`: the server's Compose file, the deploy script (it waits for the bot to report healthy and goes back to the previous image if it doesn't), the nightly backup and first boot.
- `.github/workflows/`: CI on every pull request (tests, lint, `terraform validate`) and a deploy on every push to `main`.

The bot reads its settings from SSM when `SSM_PREFIX` is set; the environment wins over SSM, and SSM over `.env`. `isekai-dm health` reports whether a running bot's scheduler is ticking. `isekai-dm backup --to DIR|s3://…` and `isekai-dm restore FILE` copy every table to and from a gzipped JSON file, between SQLite and Postgres in either direction.

[docs/runbook.md](docs/runbook.md) covers the first-time setup, deploying and rolling back, the alarms, restoring, and rotating keys.

## Attribution

This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1") by Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0 International License, available at https://creativecommons.org/licenses/by/4.0/legalcode.

Rules data in machine-readable form comes from [5e-bits/5e-database](https://github.com/5e-bits/5e-database) (MIT License). See `src/isekai_dm/srd/data/SOURCE.md`.

The Pugilist's game mechanics are Open Game Content from The Pugilist Class, published by Sterling Vermin Adventuring Co. under the Open Game License version 1.0a. Copyright 2014 Sterling Vermin Adventuring Co. All Rights Reserved. The licence, and what it covers, are in `src/isekai_dm/homebrew/`.

The Iaijutsu Practitioner is our own version of a class by StevTheRenegade, inspired by the "Iaijutsu Swordsman" by D&D Wiki user Quel.

The pictures (portraits, items, board tiles and the arena) are made with an OpenAI image model, from our own descriptions. The bot shows these credits with `/credits`.
