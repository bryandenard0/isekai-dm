# The tutorial for one

**Goal:** someone with no friends online can begin at once, reach level 3 with their Senpai, graduate, and go on to solo quests.

**Asked for on 2026-12-24:** "We need a tutorial for possible solo players too". The design was approved the same day.

## Approaches considered
- **The real tutorial, for a party of one (chosen).** The Senpai, the lessons and the tournament already work for one; what's missing is a way in and fair fights. Friends can join partway.
- **A scripted lesson without AI.** Free, but the same every time.
- **Beginner's solo quests.** They skip the Senpai and the tournament.

## Decisions
- **Who may play a session alone:** someone whose character hasn't graduated. After that a campaign needs 2 again.
- **The way in:** the last message of the White Void asks how to begin, with **Start on my own** and **Find a party**. `/tutorial` does the first at any time, and starts the next session too. Nobody is asked who is already in a party with others.
- **The party:** a real one, named for the character ("Haru's Tale"), with a public thread. So `/party invite`, `/session end` and the rest work as they do for any party.
- **Fights:** one enemy at a time at level 1. From level 2, one enemy, or two worth 50 XP or less together. The engine refuses anything else, and the DM is told the rule.
- **The DM** is told there's one player: more people to talk to, no problem that takes two, and the Senpai hints but never decides.
- **No cap on solo sessions yet.** They share the monthly AI limit.

## What was measured
All 14 classes with a Senpai, 56 fights in each cell, played very simply (a cantrip or a weapon, no other spells, no Gifts):

| | Won by the weakest class |
|---|---|
| Level 1, one enemy | 91% |
| Levels 2 and 3, one enemy, full budget | 88%, 89% |
| Levels 2 and 3, two enemies, 50 XP together | 70%, 77% |
| Levels 2 and 3, two enemies, 125 XP together | 25%, 29% |
| Level 1, one enemy, no Senpai | 25% |

`tests/test_solo_balance.py` keeps this: the toughest fights the rule allows, 28 for each class and level. The weakest class (Cleric, level 2) wins 71% against one enemy and 61% against two; the test asks for 70 and 60. A lost fight in the tutorial costs a setback in the story, not the character.

## Review focus
- Two quick presses, or a restart half-way, never leave two threads or a party that can't start.
- The White Void's thread isn't archived while it still asks something.
- A friend who joins, and one who leaves again.
- A graduate alone, or a new character in an old party.
