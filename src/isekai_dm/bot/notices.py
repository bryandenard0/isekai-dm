"""What greets a new player (Plan 17b): the welcome, the FAQ, the command list and the ticket desk, as Discord posts.

The words of the first two are the owner's files. `/admin setup` puts everything up, and brings it up to date when it's
run again (discord_app.publish_notices). The `notices` table remembers which message holds which post."""
from __future__ import annotations

import re
from pathlib import Path

ROOM = 1900                       # letters in a post: Discord takes 2,000
HEADING = re.compile(r"#{1,3} ")

# Every command a player has, by the first word. Admin commands aren't listed.
GROUPS = {
    "Your character": ("reincarnate", "character", "status", "portrait", "journal", "lessons", "tips"),
    "Your party": ("tutorial", "party", "here", "session", "senpai", "bracket"),
    "The world": ("look", "map", "quest"),
    "Things and gold": ("inventory", "item", "shop", "buy", "sell"),
    "In a fight": ("move", "attack", "cast", "ability", "do", "plan", "board", "hound", "practice"),
    "Player against player": ("duel",),
    "Help": ("ticket", "credits"),
}
# Which groups share a post. Each post has room to grow: another one would land under what players typed in #commands.
POSTS = (("Your character",), ("Your party", "The world"), ("Things and gold",), ("In a fight",),
         ("Player against player", "Help"))
COMMANDS_INTRO = ("# Commands\nType any of these here, or in your party's thread. Type / to see them all as you write. In your "
                  "party's thread you can mostly just say what your character does.")

TICKET_DESK = ("# Tickets\nPress a button and say what happened. It opens a private thread that only you and the admins can "
               "read. Neither the bot nor the AI keeps what you write there.\n\nYou can have 3 open at once. When it's "
               "sorted, press Close in the thread.")


def read_notice(path: str | Path) -> tuple[str, str]:
    """(the file's text, "") or ("", what's wrong with the file)."""
    try:
        text = Path(path).read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return "", f"{path} is missing"
    except (OSError, UnicodeDecodeError):
        return "", f"{path} can't be read as text"
    return (text, "") if text else ("", f"{path} is empty")


def patch_notes(text: str) -> list[tuple[str, str]]:
    """(title, the note with its heading) for each `## ` heading, in the file's order. What's above the first is for
    whoever edits the file."""
    parts = re.split(r"^## ", text, flags=re.MULTILINE)[1:]
    return [(part.split("\n", 1)[0].strip(), f"## {part.strip()}") for part in parts]


def _pieces(line: str) -> list[str]:
    """A line in parts that fit, cut between words where there are any."""
    out = []
    while len(line) > ROOM:
        cut = line.rfind(" ", 1, ROOM + 1)
        cut = cut if cut > 0 else ROOM
        out.append(line[:cut])
        line = line[cut:].lstrip(" ")
    return [*out, line]


def notice_posts(text: str) -> list[str]:
    """The text as posts that fit in a message. A new post starts at a heading if it can, and no heading ends one."""
    blocks: list[str] = []                   # a run of headings with what's under them
    headed = False                           # the last block is headings only, so far
    for line in text.strip().split("\n"):
        heading = HEADING.match(line) is not None
        if not blocks or (heading and not headed):
            blocks.append(line)
        else:
            blocks[-1] += f"\n{line}"
        headed = heading or (headed and not line.strip())
    posts: list[str] = []
    for block in blocks:
        if posts and len(posts[-1]) + len(block) + 1 <= ROOM:
            posts[-1] += f"\n{block}"
            continue
        post = ""
        for line in (p for whole in block.split("\n") for p in _pieces(whole)):
            if len(post) + len(line) + 1 > ROOM:
                kept, tail = post.rstrip().split("\n"), []
                while kept and HEADING.match(kept[-1]):          # a heading goes with what follows it
                    tail.insert(0, kept.pop())
                if kept:
                    posts.append("\n".join(kept))
                    post = "\n".join(tail)
                else:                                            # headings, then a line that fills a post by itself
                    room = ROOM - len(post) - 1
                    posts.append(f"{post}\n{line[:room]}")
                    post, line = "", line[room:]
            post = f"{post}\n{line}" if post else line
        posts.append(post)
    return [p.strip() for p in posts if p.strip()]


def with_links(text: str, channels: dict[str, int]) -> str:
    """#faq becomes a link to that channel, if it's one of `channels` (the name in the text → its id)."""
    return re.sub(r"(?<![\w#&])#([a-z0-9][\w-]*)",
                  lambda m: f"<#{channels[m[1]]}>" if m[1] in channels else m[0], text)


def _lines(command, prefix: str = "") -> list[str]:
    name = f"{prefix}{command.name}"
    if hasattr(command, "commands"):                             # a group, such as /party
        return [line for c in sorted(command.commands, key=lambda c: c.name) for line in _lines(c, f"{name} ")]
    return [f"`/{name}` {command.description}"]


def command_posts(tree) -> list[str]:
    """The player commands, made from the bot's own so the list is never out of date."""
    top = {c.name: c for c in tree.get_commands()}
    out = []
    for titles in POSTS:
        parts = [] if out else [COMMANDS_INTRO]
        for title in titles:
            parts += [f"## {title}", *(line for n in GROUPS[title] if n in top for line in _lines(top[n]))]
        out += notice_posts("\n".join(parts))
    return out
