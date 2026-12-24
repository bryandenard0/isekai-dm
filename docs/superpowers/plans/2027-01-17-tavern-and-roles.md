# The tavern, patch notes, roles and the door

**Goal:** someone new sees only the welcome. Pressing its button makes them an Adventurer and opens the rest of the server, which gains a tavern to talk in and a channel of patch notes. A finished character gives its player their class's role.

**Asked for on 2026-12-24.** The owner chose class roles as well as the Adventurer role.

## Approaches considered
- **Server-wide "View Channels" off for @everyone, on for Adventurers (chosen).** One switch, and channels added later are covered. It hides the owner's other channels too, which is what was asked ("the rest of the discord").
- **Hiding each channel by itself.** Every new channel would start open to newcomers.
- **The role when the character is finished.** Impossible with the first: the White Void's thread is in a channel a newcomer couldn't see.

## Decisions
- **Waking:** the welcome's button, `/reincarnate`, `/character pregen` and `/character sibling` give the Adventurer role whatever they answer, so someone who left and came back gets it again. It's given after the answer (Discord waits 3 seconds) and before the White Void's thread is made. Death and retirement don't take it away.
- **Class roles:** given with the new name, in place of any other class role. 14 roles with a colour and no permissions.
- **Roles are found by name, and only if harmless:** one that grants more than everyone already has is never given out by the bot. Setup says so.
- **Setup** makes the roles and channels, and gives roles to everyone who has or had a character. It never closes the door.
- **The door:** `/admin door close` (and setup's report) shows what will happen, with a button. Pressing it gives Adventurers and admins View Channels, opens the welcome to everyone, and only then takes View Channels from @everyone. It refuses, and changes nothing, if the welcome's post, the Adventurer role or the bot's own View Channels is missing. `/admin door open` undoes it. Only those who can run setup can use either.
- **The tavern:** slash commands and threads are off for everyone, and the bot refuses its own commands there, admins' too. The DM never reads it.
- **Patch notes:** `lore/patch-notes.md`, newest first, one `## ` heading for each. When the bot starts, it posts what it hasn't posted, oldest first; on a server's first time, only the newest. A posted note isn't edited.

## Not doing
- No members intent, no reaction roles, no pings.

## Review focus
- Nobody is locked out by a failure half-way: @everyone is changed last.
- A role the server already had, with powers, is never handed out.
- A reconnect or two starts at once don't post a note twice.
- Commands and buttons still work if setup hasn't been run again since the update.
