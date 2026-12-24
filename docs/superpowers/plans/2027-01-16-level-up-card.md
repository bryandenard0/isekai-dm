# Level-Up Card

**Goal:** a pixel-art card that celebrates a level-up: privately to each player, and one picture of everyone's cards in the party's thread.

**Approved from a mockup** ("Show the party too"). It was first proposed for the player alone. Set aside: a picture for each player in the thread (four posts in a row).

## The card
- Drawn on a 280×148 grid, enlarged 4 times, hard edges. No AI, nothing stored.
- Left: the character's 128×128 portrait in a gold frame. Without one, their first letter.
- Right: LEVEL UP!, name, class, old and new level, and maximum HP, with the bar's new part in green.
- Up to three highlights: a new subclass, raised ability scores, new features, then a better proficiency bonus.
- A Gift that awakens turns the frame purple, with sparkles, and always has the last of the three lines.
- Pillow's own pixel font; letters it lacks lose their accents or are left out (the message still names everyone). What's too long is cut short.

## Where it goes
- Private: a message of its own just before the Status Update, whose text doesn't change.
- Thread: one picture, two cards a row, under the last "reaches level" or "Gift awakens" line. The party sees each other's HP and scores: the owner's choice.
- If a card can't be drawn, everything else is still posted.

## Tasks
1. `present/level_card.py`: `highlights(srd, before, after, gift=None)`, `level_card(srd, before, after, face=None, gift=None) -> bytes`, `party_cards(cards) -> bytes`. Tests: `tests/test_level_card.py`.
2. `LevelUp` keeps `before` and `after`; `DungeonMaster.take_levels()`; `BotCore._with_cards`. Tests: `tests/test_bot_core.py`.
3. The dry runs name the card; README; the whole suite.
