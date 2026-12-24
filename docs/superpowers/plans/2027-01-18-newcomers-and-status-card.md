# Approving newcomers, and the status card

**Goal:** no one new gets in, or uses the AI, until an admin says so; and `/status` is a pixel-art card like the level-up's.

**Approved on 2026-12-24** ("Build both"), the card from a picture of it.

## Approving newcomers
**Approaches considered:** (1) hold them at the welcome's button with a message to the admins (chosen: it's where they already are); (2) Discord's own applications to join (a form, and it's the owner's setting, not the bot's); (3) a password in the invite (it gets passed on).

- The welcome's button, `/reincarnate`, `/character pregen` and `/character sibling` ask first. The bot posts in `#isekai-admin`, pinging the owner and the admin role, with their name, their account's age (⚠️ under 30 days), **Approve** and **Decline**.
- Straight in: whoever can run setup, anyone with the Adventurer role, anyone who has or had a character or an open White Void, and anyone approved before.
- Approve gives the role, then sends a direct message. They press the button again to begin. If the role can't be given, nothing is decided.
- Decline: they're told when they press again. No kick, no more requests. **Approve** stays on the message.
- `/admin newcomers`: who is waiting or declined, with the buttons.
- Records are in `notices` (`newcomer:<player>`): no new table. The check is in the Discord adapter, like every other question of roles.

## The status card
- `present/status_card.py`, sharing the level-up card's frame, portrait and font. 280 wide; its height depends on its lines, which fold rather than being cut.
- `/status` sends the card, then what doesn't fit in a picture: the Gift's words, the saves' numbers, duels. The old text is the picture's alt text, and is sent instead if the card can't be drawn.
- The White Void's last step shows the same card.
- HP bar: green, gold from a half, red from a quarter. Fallen: grey, with a cross.

## Review focus
- Two presses at once make one request; two admins at once make one decision.
- A stale Decline can't undo an approval.
- A request that couldn't be posted isn't remembered as sent.
