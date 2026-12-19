"""`isekai-dm bot`: run the Discord bot, or `--dry-run` to play a scripted evening through the same core, on an
in-memory database with a fake clock, and print what Discord would show."""
from __future__ import annotations

import os
import random
import sys

from isekai_dm.bot.config import MissingToken, Settings, load_dotenv
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.store import SqliteStore, open_store
from isekai_dm.srd import load_srd

BOT_SEED = 1
SERVER = "demo-server"
THREAD = "thread-lanterns"
PLAYERS = {"u1": "Kaito", "u2": "Mira", "u3": "Rin", "u4": "Sora"}


class DemoClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _clock_text(seconds: float) -> str:
    return f"{int(seconds // 3600)}:{int(seconds % 3600 // 60):02d}:{int(seconds % 60):02d}"


def dry_run(seed: int = BOT_SEED) -> None:
    clock = DemoClock()
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(seed))

    def show(replies: list[Reply], who: str | None = None) -> None:
        for r in replies:
            where = f"   [#{'Lanterns'} thread] " if r.channel else "   "
            private = f"   (only {who} sees this)" if r.ephemeral and who else ""
            text = r.text
            for player, name in PLAYERS.items():           # Discord draws <@id> as a mention
                text = text.replace(f"<@{player}>", f"@{name}")
            for i, line in enumerate(text.split("\n")):
                print(f"{where if i == 0 else '   '}{line}")
            if private:
                print(private)
            if r.thread:
                core.thread_created(SERVER, r.thread, THREAD)
                print(f"   🧵 A thread named {r.thread} opens under #adventures.")

    def cmd(player: str, command: str, label: str, **args) -> None:
        who = PLAYERS[player]
        print(f"[{_clock_text(clock.now)}] {who}: /{label}")
        show(core.command(SERVER, player, command, **args), who)

    def say(player: str, text: str) -> None:
        print(f"[{_clock_text(clock.now)}] {PLAYERS[player]} in #Lanterns: {text}")
        show(core.message(SERVER, player, THREAD, text))

    def tick(at: float) -> None:
        clock.now = at
        show(core.tick([SERVER]))

    print("=== Four players arrive and take ready-made characters ===")
    for player, name in PLAYERS.items():
        cmd(player, "pregen", f"character pregen {name}", name=name)
    print()
    print("=== Kaito makes a party and invites the others ===")
    cmd("u1", "party_create", "party create Lanterns", name="Lanterns")
    for player, name in list(PLAYERS.items())[1:]:
        cmd("u1", "party_invite", f"party invite @{name}", invitee=player)
        cmd(player, "party_join", "party join Lanterns", name="Lanterns")
    cmd("u1", "party_roster", "party roster")
    print()
    print("=== The first session: quorum ===")
    say("u2", "Is anyone around?")                      # no session yet: the bot stays quiet
    print("   (no session yet, so the bot says nothing)")
    cmd("u2", "here", "here")
    clock.now = 60.0
    cmd("u1", "session_start", "session start")
    clock.now = 90.0
    cmd("u3", "here", "here")
    clock.now = 120.0
    cmd("u1", "session_start", "session start")
    print()
    print("=== Everyone talks at once; the bot answers each burst once ===")
    for at, player, text in ((125.0, "u1", "I push the gate open."), (126.5, "u2", "Shield up, right behind you."),
                             (128.0, "u3", "I light the way with a spark.")):
        clock.now = at
        say(player, text)
    tick(131.0)
    print("   (3 seconds of quiet: still gathering)")
    tick(132.0)
    for at, player, text in ((140.0, "u4", "Wait for me!"), (142.0, "u1", "Hurry, Sora.")):
        clock.now = at
        say(player, text)
    tick(146.0)
    clock.now = 150.0
    cmd("u1", "status", "status")
    clock.now = 45 * 60.0
    cmd("u1", "session_end", "session end")
    print()
    print("=== The next evening: a session left running goes quiet ===")
    clock.now = 24 * 3600.0
    cmd("u2", "here", "here")
    cmd("u3", "here", "here")
    cmd("u1", "session_start", "session start")
    clock.now += 60
    say("u3", "Brb, dinner.")
    tick(clock.now + 5)
    tick(clock.now + 30 * 60)
    print()
    print("=== The party log (saved after every message) ===")
    for e in core.store.read_log(SERVER, "Lanterns"):
        who = PLAYERS.get(e.author, "DM" if e.kind == "dm" else "bot")
        print(f"[{_clock_text(e.at)}] {e.kind:<7} {who}: {e.text}")


def run_bot() -> int:
    settings = Settings.from_env({**load_dotenv(), **os.environ})
    try:
        token = settings.require_token()
    except MissingToken as e:
        print(e, file=sys.stderr)
        return 2
    try:
        from isekai_dm.bot.discord_app import IsekaiBot
    except ImportError:
        print('The bot needs its extra: pip install -e ".[bot]"', file=sys.stderr)
        return 2
    core = BotCore(open_store(settings.database_url), load_srd(), settings)
    IsekaiBot(core, settings).run(token)
    return 0


ADMIN_SEED = 1
ADMIN_PEOPLE = {"u1": "Kaito", "u2": "Aoi", "u3": "Rin", "u4": "Hiro", "a1": "Yuki"}


def admin_dry_run(seed: int = ADMIN_SEED) -> None:
    """An evening at the admin desk: a sibling claim, a refused press, an approval, a Gift switched off, the spend."""
    clock = DemoClock()
    clock.now = 1_798_761_600.0         # 2027-01-01 00:00 UTC
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(seed))
    pressed: dict[str, str] = {}        # request id -> the admin-channel message shown

    def name(text: str) -> str:
        for pid, who in ADMIN_PEOPLE.items():
            text = text.replace(f"<@{pid}>", f"@{who}")
        return text

    def show(replies: list[Reply], who: str) -> None:
        for r in replies:
            text = name(r.text)
            if r.dm:
                head = f"   📨 DM to {ADMIN_PEOPLE[r.dm]}: "
            elif r.admin:
                head = "   [#isekai-admin, message updated] " if r.message_id else "   [#isekai-admin] "
            elif r.edit:
                head = "   [#isekai-admin, message updated] "
            else:
                head = "   "
            lines = text.split("\n")
            print(head + lines[0])
            for line in lines[1:]:
                print("   " + line)
            if r.buttons:
                print("   " + " ".join(f"[{b.label}]" for b in r.buttons))
                request_id = r.buttons[0].custom_id.split(":")[3]
                if r.admin and request_id not in pressed:
                    pressed[request_id] = "m1"
                    core.request_posted(SERVER, request_id, "m1")
            if r.ephemeral:
                print(f"   (only {who} sees this)")

    def cmd(player: str, command: str, label: str, admin: bool = False, **args) -> None:
        who = ADMIN_PEOPLE[player]
        print(f"{who}{' (admin)' if admin else ''}: /{label}")
        show(core.command(SERVER, player, command, is_admin=admin, **args), who)

    def press(player: str, label: str, custom_id: str, admin: bool) -> None:
        who = ADMIN_PEOPLE[player]
        print(f"{who}{' (admin)' if admin else ''} presses [{label}]")
        show(core.button(SERVER, player, custom_id, is_admin=admin), who)

    print("=== A sibling claim ===")
    cmd("u1", "pregen", "character pregen Kaito", name="Kaito")
    cmd("u2", "sibling", "character sibling Mei Kaito", name="Mei", of="Kaito")
    cmd("u2", "status", "status")
    print()
    print("=== Only admins decide ===")
    cmd("u3", "pregen", "character pregen Rin", name="Rin")
    press("u3", "Approve", f"isekai:approve:{SERVER}:claim-1", admin=False)
    cmd("u3", "admin_claims", "admin claims")
    cmd("a1", "admin_claims", "admin claims", admin=True)
    press("a1", "Approve", f"isekai:approve:{SERVER}:claim-1", admin=True)
    press("a1", "Deny", f"isekai:deny:{SERVER}:claim-1", admin=True)
    cmd("u2", "status", "status")
    print()
    print("=== A Gift turns out broken ===")
    cmd("a1", "admin_gift_off", "admin gift off Spark Bloom", admin=True, name="Spark Bloom")
    cmd("u4", "sibling", "character sibling Sora Kaito", name="Sora", of="Kaito")
    cmd("a1", "admin_gifts", "admin gifts", admin=True)
    cmd("a1", "admin_gift_on", "admin gift on Spark Bloom", admin=True, name="Spark Bloom")
    print()
    print("=== The month's spend (the AI DM arrives in Plan 6) ===")
    cmd("a1", "admin_spend", "admin spend", admin=True)
