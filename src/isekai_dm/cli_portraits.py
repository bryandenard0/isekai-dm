"""The art dry run: a first portrait, the rerolls, a new character, faces in a fight, and what 90 unused days do. A stand-in
paints, so it needs no key and costs nothing."""
from __future__ import annotations

import random
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from isekai_dm.ai.painter import FakePainter
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.gallery import open_gallery
from isekai_dm.bot.store import SqliteStore
from isekai_dm.cli_bot import DM_START, SERVER, DemoClock
from isekai_dm.srd import load_srd

SEED = 4
ADMIN = "boss"
AMBUSH = {"size": [10, 8], "terrain": [{"kind": "water", "squares": ["E6", "E7"]}], "light": "bright", "surprise": "none",
          "reason": "Goblins on the road to Saltmere!",
          "enemies": [{"monster": "Goblin Warrior", "count": 2, "squares": ["G4", "G5"]}],
          "party_start": ["C4", "C5"]}


def _dates(text: str) -> str:
    """Discord's own date tags, as a reader sees them."""
    def said(m: re.Match) -> str:
        return format(datetime.fromtimestamp(int(m[1]), UTC), "%B %d, %Y" if m[2] == "D" else "at %H:%M")
    return re.sub(r"<t:(\d+):([A-Za-z])>", said, text)


def portraits_dry_run(seed: int = SEED, boards: str | None = None) -> None:
    """`boards`: a folder to save every picture into."""
    with tempfile.TemporaryDirectory() as folder:
        _play(seed, folder, Path(boards) if boards else None)


def _play(seed: int, folder: str, boards: Path | None) -> None:
    from isekai_dm.bot.fights import opening_text, start_fight
    from isekai_dm.bot.portraits import DAY, UNUSED_DAYS, WARN_DAYS
    clock = DemoClock()
    clock.now = DM_START
    painter = FakePainter()
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(seed), senpai=(), painter=painter,
                   gallery=open_gallery(folder))
    who = {"u1": "Kaito", "u2": "Rin", ADMIN: "The admin"}
    saved = 0

    def show(replies: list[Reply], picture: str = "portrait") -> list[Reply]:
        nonlocal saved
        for r in replies:
            where = "[#isekai-admin] " if r.admin else ""
            for i, line in enumerate(_dates(r.text).split("\n") if r.text else []):
                print(f"   {where if i == 0 else ''}{line}")
            if r.image:
                saved += 1
                at = ""
                if boards:
                    boards.mkdir(parents=True, exist_ok=True)
                    name = f"{saved:02d}-{picture.split(',')[0].split()[-1]}.png"
                    (boards / name).write_bytes(r.image)
                    at = f" saved as {name}"
                print(f"   🖼️ [the {picture}]{at}")
            if r.buttons:
                print("   " + " ".join(f"[{b.label}]" for b in r.buttons))
            if r.ephemeral:
                print("   (only the player sees this)")
        return replies

    def portrait(player: str) -> Reply:
        print(f"{who[player]}: /portrait")
        return show(core.command(SERVER, player, "portrait"))[-1]

    def press(player: str, reply: Reply, label: str, **kw) -> Reply:
        """Press a button and, as the bot does in Discord, make the painting it asks for."""
        button = next(b for b in reply.buttons if b.label.startswith(label))
        print(f"{who[player]} presses [{button.label}]")
        out = show(core.button(SERVER, player, button.custom_id, **kw))
        for job in [r.job for r in out if r.job]:
            clock.now += 40
            out = show(core.paint(job))
        return out[-1]

    print("=== A first portrait ===")
    core.command(SERVER, "u1", "pregen", name="Kaito")
    shown = press("u1", portrait("u1"), "Paint me")
    print()

    print("=== Two rerolls ===")
    press("u1", press("u1", shown, "Reroll"), "Keep the new one")
    press("u1", press("u1", portrait("u1"), "Reroll"), "Keep the old one")
    portrait("u1")
    print()

    print("=== A new character ===")
    print("(Kaito retires, and the same player starts again as Mira. The first painting is free; the rerolls are the "
          "player's, so there are none yet.)")
    retire = core.command(SERVER, "u1", "retire")[-1]
    core.button(SERVER, "u1", retire.buttons[0].custom_id)
    core.command(SERVER, "u1", "pregen", name="Mira")
    who["u1"] = "Mira"
    press("u1", portrait("u1"), "Paint me")
    print()

    print("=== Faces on the board ===")
    core.command(SERVER, "u2", "pregen", name="Rin")
    press("u2", portrait("u2"), "Paint me")
    core.command(SERVER, "u1", "party_create", name="Lanterns")
    core.thread_created(SERVER, "Lanterns", "t1")
    core.command(SERVER, "u1", "party_invite", invitee="u2")
    core.command(SERVER, "u2", "party_join", name="Lanterns")
    core.command(SERVER, "u2", "here")
    fight = start_fight(core.srd, core.store, SERVER, "Lanterns", AMBUSH, core.rng, clock.now, players={"u1", "u2"})
    faces = " and ".join(sorted(core._faces(SERVER, fight)))
    show([Reply(opening_text(fight))])
    show(core._round_prompt(SERVER, "Lanterns", "t1"), f"board, with the faces of {faces}" if faces else "board")
    core.store.delete_fight(SERVER, "Lanterns")
    print()

    print("=== Ninety days ===")
    print("(Nobody plays again. A portrait counts as used when it's looked at or drawn on a board.)")
    last = clock.now

    def day(n: int) -> list[Reply]:
        clock.now = last + n * DAY
        print(f"Day {n}")
        out = show(core.tick([SERVER]))
        for r in out:
            if r.warned:                           # posted: its 7 days start now
                core.portrait_warned(SERVER, r.warned)
        return out

    warnings = day(UNUSED_DAYS - WARN_DAYS)
    press(ADMIN, next(r for r in warnings if "Mira" in r.text), "Keep forever", is_admin=True)
    day(UNUSED_DAYS)
    portrait("u2")
    portrait("u1")
    print()
    cost = sum(e.cents for e in core.store.spend_since(SERVER, 0)) / 100
    print(f"{len(painter.prompts)} paintings by a stand-in, so this cost nothing. In a real game the budget would count "
          f"${cost:.2f} for them.")
