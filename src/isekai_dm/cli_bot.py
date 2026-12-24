"""`isekai-dm bot`: run the Discord bot, or `--dry-run` to play a scripted evening through the same core, on an
in-memory database with a fake clock, and print what Discord would show."""
from __future__ import annotations

import os
import random
import sys

from isekai_dm.ai.client import (
    DMClientError,
    DMRequest,
    DMResult,
    ScriptedClient,
    Usage,
    json_result,
    text_result,
    tool_result,
)
from isekai_dm.ai.pricing import price_cents
from isekai_dm.bot.admin import record_spend
from isekai_dm.bot.config import MissingToken, Settings, SettingsError, load_dotenv, load_settings
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.store import SqliteStore, open_store
from isekai_dm.srd import load_srd

BOT_SEED = 1
COMMAND_GRACE = 15.0        # live: after a slash command completes the plans, time to add another step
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
            text = worded(r)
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


def health() -> int:
    """Docker's healthcheck: is the running bot's scheduler still ticking?"""
    import time

    from isekai_dm.bot.logs import HEARTBEAT_MAX_AGE, Heartbeat
    path = os.environ.get("HEARTBEAT_FILE") or load_dotenv().get("HEARTBEAT_FILE", "")
    if not path:
        print("No heartbeat file is set (HEARTBEAT_FILE).")
        return 1
    age = Heartbeat(path).age(time.time())
    if age is None:
        print(f"No heartbeat at {path} yet.")
        return 1
    if age > HEARTBEAT_MAX_AGE:
        print(f"The heartbeat is stale: {age:.0f} seconds old.")
        return 1
    print(f"Healthy: the last tick was {age:.0f} seconds ago.")
    return 0


def _s3_for(url: str):
    if not url.startswith("s3://"):
        return None
    import boto3  # the `aws` extra

    from isekai_dm.bot.config import aws_region
    return boto3.client("s3", region_name=aws_region())


def backup_command(to: str | None) -> int:
    """`isekai-dm backup`: the nightly backup (logs `backup failed` for the CloudWatch alarm when it fails)."""
    import logging
    import time

    from isekai_dm.bot.backup import BackupError, backup_to
    from isekai_dm.bot.logs import setup_logging
    log = logging.getLogger("isekai_dm.backup")
    try:
        settings = load_settings()
        setup_logging(settings.log_level)
        url = to or settings.backup_url
        if not url:
            print("Say where: --to DIR or s3://bucket/prefix/, or set BACKUP_URL.", file=sys.stderr)
            return 2
        where = backup_to(open_store(settings.database_url), url, time.time(), s3=_s3_for(url))
    except (SettingsError, BackupError, OSError, ImportError) as e:
        log.error("backup failed: %s", e)
        return 1
    except Exception as e:  # noqa: BLE001 -- boto3's and the database's errors: report and fail
        log.error("backup failed: %s", type(e).__name__)
        return 1
    log.info("backup written to %s", where)
    return 0


def restore_command(source: str, replace: bool) -> int:
    from isekai_dm.bot.backup import BackupError, restore_from
    try:
        settings = load_settings()
        rows = restore_from(open_store(settings.database_url), source, s3=_s3_for(source), replace=replace)
    except (SettingsError, BackupError, OSError) as e:
        print(f"Restore failed: {e}", file=sys.stderr)
        return 1
    print(f"Restored {rows} rows from {source}.")
    return 0


def run_bot() -> int:
    try:
        settings = load_settings()
    except SettingsError as e:
        print(e, file=sys.stderr)
        return 2
    from isekai_dm.bot.logs import setup_logging
    setup_logging(settings.log_level)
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
    core = BotCore(open_store(settings.database_url), load_srd(), settings, command_grace=COMMAND_GRACE)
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
            text = name(worded(r))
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
    print("=== The month's spend ===")
    cmd("a1", "admin_spend", "admin spend", admin=True)


DM_SEED = 1
DM_PEOPLE = {"u1": "Kaito", "u2": "Mira", "a1": "Yuki"}
DM_START = 1_799_611_200.0          # 2027-01-10 20:00 UTC
COLD = Usage(900, 260, 6_000, 0)    # the first call writes the rules and primer to the prompt cache
WARM = Usage(1_400, 320, 0, 6_000)  # later calls read them back
CHECK = {"character": "Kaito", "kind": "save", "ability": "dex", "skill": None, "dc": 12,
         "reason": "the floor gives way"}


def dm_script() -> list[DMResult]:
    """What a DM might say tonight, scripted, so the demo runs without an API key and spends nothing real."""
    return [
        text_result("Rain needles the slate roofs of the harbor town, the first place most newcomers to Aetheris "
                    "ever see. Kaito, Mira: the guild clerk slides a sealed note across the counter. *An old "
                    "storehouse on Lantern Quay. Something under the floor has been scratching for three nights.* "
                    "The quay is a short walk through the fog. What do you do?", COLD),
        tool_result("You find the storehouse dark and the floorboards soft with damp. Kaito, as you kneel by the "
                    "trapdoor, the boards around it groan and give way!", ("check-1", CHECK), usage=WARM),
        text_result("You catch the lip of the hole and swing clear as the planks crash into the dark below. "
                    "Something down there goes very still. Mira, your shield is up and the lantern is in your "
                    "other hand: whatever was scratching has stopped.", WARM),
    ]


def dm_dry_run(seed: int = DM_SEED) -> None:
    """A party's evening with the DM: an opening scene, a check the engine rolls, the spend, and a capped month."""
    clock = DemoClock()
    clock.now = DM_START
    client = ScriptedClient(dm_script())
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(seed), client=client)

    def show(replies: list[Reply], who: str | None = None) -> None:
        for r in replies:
            head = "   [#Lanterns thread] " if r.channel else "   "
            text = worded(r)
            for pid, name in DM_PEOPLE.items():
                text = text.replace(f"<@{pid}>", f"@{name}")
            for i, line in enumerate(text.split("\n")):
                print(f"{head if i == 0 else '   '}{line}")
            if r.thread:
                core.thread_created(SERVER, r.thread, THREAD)
            if r.ephemeral and who:
                print(f"   (only {who} sees this)")

    def cmd(player: str, command: str, label: str, admin: bool = False, **args) -> None:
        who = DM_PEOPLE[player]
        print(f"{who}{' (admin)' if admin else ''}: /{label}")
        show(core.command(SERVER, player, command, is_admin=admin, **args), who)

    def say(player: str, text: str) -> None:
        print(f"{DM_PEOPLE[player]} in #Lanterns: {text}")
        show(core.message(SERVER, player, THREAD, text))

    def wait(seconds: float) -> None:
        clock.now += seconds
        show(core.tick([SERVER]))

    print("=== Kaito and Mira start a session; the DM opens the scene ===")
    cmd("u1", "pregen", "character pregen Kaito", name="Kaito")
    cmd("u2", "pregen", "character pregen Mira", name="Mira")
    cmd("u1", "party_create", "party create Lanterns", name="Lanterns")
    cmd("u1", "party_invite", "party invite @Mira", invitee="u2")
    cmd("u2", "party_join", "party join Lanterns", name="Lanterns")
    cmd("u2", "here", "here")
    cmd("u1", "session_start", "session start")
    wait(1)
    print()
    print("=== The party acts; the DM asks for a save and the engine rolls it ===")
    clock.now += 30
    say("u1", "I head to the storehouse and look for the trapdoor.")
    clock.now += 2
    say("u2", "I follow with the lantern, shield ready.")
    wait(5)
    print()
    print("=== What the DM read for that turn (after the cached rules and world primer) ===")
    print(client.requests[1].messages[0]["content"])
    print()
    print("=== The month's spend ===")
    cmd("a1", "admin_spend", "admin spend", admin=True)
    print()
    print("=== Later that month, after other parties have spent the AI budget ===")
    record_spend(core.store, SERVER, "ai", 2_000, "other parties", clock.now)
    say("u1", "I lower the lantern into the hole.")
    wait(5)
    cmd("a1", "admin_spend", "admin spend", admin=True)


STORY_PEOPLE = {"u1": "Kaito", "u2": "Mira", "u3": "Rin", "u4": "Goro", "a1": "Yuki"}
EMBERS_THREAD = "thread-embers"
HELPER = Usage(3_000, 600)


def story_script() -> list[DMResult]:
    """Two parties' evenings and the chronicler's wrap-ups, scripted: no API key, nothing spent for real."""
    return [
        text_result("Fog over Lantern Quay. Kaito, Mira: a ferry bell rings where no ferry should be.", COLD),
        text_result("Rin, the river road is empty but for a lantern swinging on a post.", WARM),
        text_result("A grey ferry noses out of the fog. Its ferryman holds out a hand, palm up, and says nothing. "
                    "He looks at Kaito a long moment, then nods.", WARM),
        text_result("An old man rows up, smiling. \"Free for the girl with sparks in her pockets,\" he says.", WARM),
        json_result({"summary": "Rin met a smiling ferryman on the river road who carried her for free.",
                     "journals": [{"character": "Rin", "journal": "Rin arrived in Aetheris and took the river "
                                                                 "road, where a kindly ferryman carried her free."}],
                     "facts": [{"kind": "person", "name": "The Ferryman",
                                "text": "An old river ferryman. Kind; carries Rin for free."}],
                     "spotlight": ["Rin"]}, HELPER),
        json_result({"summary": "Kaito and Mira found a silent ferryman at Lantern Quay. He took Kaito's coin "
                                "and seemed to know him.",
                     "journals": [{"character": "Kaito", "journal": "Kaito woke in Aetheris and took the guild's "
                                                                   "first job at Lantern Quay. A silent ferryman "
                                                                   "seemed to know him."},
                                  {"character": "Mira", "journal": "Mira followed Kaito to Lantern Quay, shield "
                                                                  "up, and kept the lantern lit."}],
                     "facts": [{"kind": "person", "name": "The Ferryman",
                                "text": "Silent; takes coins, never words. Seems to know Kaito."},
                               {"kind": "place", "name": "Lantern Quay",
                                "text": "Foggy harbor quay of storehouses; a ferry bell rings there at night."}],
                     "spotlight": ["Kaito"]},
                    HELPER),
        text_result("Morning on Lantern Quay. The ferry is gone, but a coin sits on the mooring post, warm.", WARM),
    ]


def story_dry_run(seed: int = DM_SEED) -> None:
    """Story memory: two parties finish sessions, the first to finish sets the record, journals, admin lore, and
    "Previously on…" the next evening."""
    clock = DemoClock()
    clock.now = DM_START
    client = ScriptedClient(story_script())
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(seed), client=client)
    threads = {"Lanterns": THREAD, "Embers": EMBERS_THREAD}
    where = {THREAD: "#Lanterns thread", EMBERS_THREAD: "#Embers thread"}

    def show(replies: list[Reply], who: str | None = None) -> None:
        for r in replies:
            head = f"   [{where[r.channel]}] " if r.channel else "   "
            text = worded(r)
            for pid, name in STORY_PEOPLE.items():
                text = text.replace(f"<@{pid}>", f"@{name}")
            for i, line in enumerate(text.split("\n")):
                print(f"{head if i == 0 else '   '}{line}")
            if r.thread:
                core.thread_created(SERVER, r.thread, threads[r.thread])
            if r.ephemeral and who:
                print(f"   (only {who} sees this)")

    def cmd(player: str, command: str, label: str, admin: bool = False, **args) -> None:
        who = STORY_PEOPLE[player]
        print(f"{who}{' (admin)' if admin else ''}: /{label}")
        show(core.command(SERVER, player, command, is_admin=admin, **args), who)

    def say(player: str, thread: str, text: str) -> None:
        clock.now += 2
        print(f"{STORY_PEOPLE[player]} in {where[thread]}: {text}")
        show(core.message(SERVER, player, thread, text))

    def wait(seconds: float = 5) -> None:
        clock.now += seconds
        show(core.tick([SERVER]))

    print("=== Two parties play the same evening ===")
    for player, name in (("u1", "Kaito"), ("u2", "Mira"), ("u3", "Rin"), ("u4", "Goro")):
        core.command(SERVER, player, "pregen", name=name)
    print("(Kaito, Mira, Rin and Goro have taken ready-made characters.)")
    cmd("u1", "party_create", "party create Lanterns", name="Lanterns")
    core.command(SERVER, "u1", "party_invite", invitee="u2")
    core.command(SERVER, "u2", "party_join", name="Lanterns")
    cmd("u3", "party_create", "party create Embers", name="Embers")
    core.command(SERVER, "u3", "party_invite", invitee="u4")
    core.command(SERVER, "u4", "party_join", name="Embers")
    core.command(SERVER, "u2", "here")
    core.command(SERVER, "u4", "here")
    cmd("u1", "session_start", "session start")
    wait(1)
    cmd("u3", "session_start", "session start")
    wait(1)
    say("u1", THREAD, "I ring the bell back.")
    say("u2", THREAD, "Shield up. Lantern high.")
    say("u1", THREAD, "I hold out a coin.")
    wait()
    say("u3", EMBERS_THREAD, "I wave at the boat.")
    say("u3", EMBERS_THREAD, "Hello? Can you take me across?")
    say("u3", EMBERS_THREAD, "I don't have any money...")
    wait()
    print()
    print("=== Embers finish first, so their account of the Ferryman sets the record ===")
    clock.now += 20 * 60
    cmd("u3", "session_end", "session end")
    wait(1)
    cmd("u1", "session_end", "session end")
    wait(1)
    print("   (the Lanterns party log notes:)")
    for e in core.store.read_log(SERVER, "Lanterns"):
        if e.kind == "note":
            print(f"   📝 {e.text}")
    print()
    print("=== Journals and the world bible ===")
    cmd("u2", "journal", "journal Kaito", name="Kaito")
    cmd("a1", "admin_lore_list", "admin lore list", admin=True)
    cmd("a1", "admin_lore_edit", "admin lore edit Lantern Quay", admin=True, name="Lantern Quay",
        text="Foggy harbor quay of storehouses. The guild posts its first jobs for newcomers here.")
    print()
    print("=== The next evening: Previously on… ===")
    clock.now += 24 * 3600
    core.command(SERVER, "u2", "here")
    cmd("u1", "session_start", "session start")
    wait(1)
    print()
    print("=== What the DM read for that opening (the world bible block, then the story so far) ===")
    last = client.requests[-1]
    print(last.system[2]["text"])
    print()
    print(last.messages[0]["content"].split("## The story so far\n")[1].split("\n\nOpen the session")[0])
    print()
    print("=== The month's spend ===")
    cmd("a1", "admin_spend", "admin spend", admin=True)


TEACH_PEOPLE = {"u1": "Kaito", "u2": "Mira"}


def _call(character: str, kind: str, ability: str, skill: str | None, dc: int, reason: str) -> dict:
    return {"character": character, "kind": kind, "ability": ability, "skill": skill, "dc": dc, "reason": reason}


def teach_script() -> list[DMResult]:
    """An evening that teaches: the DM asks for rolls, the engine rolls them and writes the tips."""
    return [
        text_result("Dust and old incense. The shrine's floor is a mosaic of cracked tiles, and one of them clicks.",
                    COLD),
        tool_result("The tile sinks under your heel, Kaito, and something hisses in the wall.",
                    ("t1", _call("Kaito", "save", "dex", None, 12, "a dart trap fires"))),
        text_result("You twist aside; the dart buries itself in the pillar behind you.", WARM),
        tool_result("Mira, you press an ear to the inner door.",
                    ("t2", _call("Mira", "check", "wis", "Perception", 12, "listening at the door"))),
        text_result("Footsteps, light and uneven. Someone small is pacing on the other side.", WARM),
        tool_result("The floor ahead drops into a gap, and the far ledge is crumbling.",
                    ("t3", _call("Kaito", "save", "dex", None, 12, "the ledge gives way")),
                    ("t4", _call("Kaito", "check", "dex", "Acrobatics", 12, "the jump"))),
        text_result("Kaito lands in a roll and comes up grinning, a shard of tile in one hand.", WARM),
        json_result({"summary": "Kaito and Mira slipped past a dart trap in an old shrine, heard someone pacing "
                                "behind its inner door, and crossed a collapsing gap.",
                     "journals": [{"character": "Kaito", "journal": "Kaito dodged a dart trap and leapt a crumbling "
                                                                   "gap in a ruined shrine."},
                                  {"character": "Mira", "journal": "Mira heard someone pacing behind the shrine's "
                                                                  "inner door."}],
                     "facts": [], "spotlight": ["Kaito"]}, HELPER),
        text_result("The inner door stands open this morning. On the threshold: a child's sandal.", WARM),
    ]


def teach_dry_run(seed: int = DM_SEED) -> None:
    """Teaching: tips on the DM's rolls, /tips, /lessons, /character story, and the next evening's nudges."""
    clock = DemoClock()
    clock.now = DM_START
    client = ScriptedClient(teach_script())
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(seed), client=client)

    def show(replies: list[Reply], who: str | None = None) -> None:
        for r in replies:
            head = "   [#Lanterns thread] " if r.channel else "   "
            for i, line in enumerate(worded(r).split("\n")):
                print(f"{head if i == 0 else '   '}{line}")
            if r.thread:
                core.thread_created(SERVER, r.thread, THREAD)
            if r.ephemeral and who:
                print(f"   (only {who} sees this)")

    def cmd(player: str, command: str, label: str, **args) -> None:
        who = TEACH_PEOPLE[player]
        print(f"{who}: /{label}")
        show(core.command(SERVER, player, command, **args), who)

    def say(player: str, text: str) -> None:
        clock.now += 2
        print(f"{TEACH_PEOPLE[player]} in #Lanterns thread: {text}")
        show(core.message(SERVER, player, THREAD, text))

    def wait(seconds: float = 5) -> None:
        clock.now += seconds
        show(core.tick([SERVER]))

    print("=== An evening that teaches ===")
    for player, name in TEACH_PEOPLE.items():
        core.command(SERVER, player, "pregen", name=name)
    print("(Kaito and Mira have taken ready-made characters.)")
    cmd("u1", "party_create", "party create Lanterns", name="Lanterns")
    core.command(SERVER, "u1", "party_invite", invitee="u2")
    core.command(SERVER, "u2", "party_join", name="Lanterns")
    core.command(SERVER, "u2", "here")
    cmd("u1", "session_start", "session start")
    wait(1)
    say("u1", "I step onto the mosaic, carefully.")
    wait()
    say("u2", "I listen at the inner door.")
    wait()
    say("u1", "I jump the gap!")
    wait()
    print()
    print("=== Tips, lessons and story threads ===")
    cmd("u2", "tips", "tips off", setting="off")
    cmd("u1", "lessons", "lessons")
    cmd("u1", "story", "character story")
    cmd("u1", "story", "character story goal:Find out who rang the shrine bell the night I arrived.",
        goal="Find out who rang the shrine bell the night I arrived.")
    print()
    print("=== The session ends; the wrap-up says who had the spotlight ===")
    clock.now += 20 * 60
    cmd("u1", "session_end", "session end")
    wait(1)
    print()
    print("=== The next evening ===")
    clock.now += 24 * 3600
    core.command(SERVER, "u2", "here")
    cmd("u1", "session_start", "session start")
    wait(1)
    print()
    print("=== What the DM read for that opening (the party, its threads and the nudges) ===")
    print(client.requests[-1].messages[0]["content"].split("\n\n## The story so far")[0])


VOID_THREAD = "thread-void"
VOID_ANSWERS = ("Haru Sato", "Short, wiry, a burn scar on one hand, and an old office lanyard he can't take off.",
                "I did the night accounts at a ferry company. Quiet work. I liked the numbers.",
                "I stepped off the late ferry in a storm and the gangway wasn't there.",
                "My little sister. I promised I'd come to her recital and I never did.")
VOID_DRAFTS = (
    {"backstory": "You balanced a ferry company's books by lamplight, and the numbers were kind to you. One stormy "
                  "night you stepped off the last ferry onto a gangway that wasn't there.",
     "goal": "Find a way to send one message home.",
     "unfinished": "An empty seat at your sister's recital."},
    {"backstory": "You kept the night ledgers for a ferry line, the only one awake with the tide charts. A storm, a "
                  "missing gangway, and the cold water took you before the dawn shift.",
     "goal": "Keep the promises you make here, every one.",
     "unfinished": "Your sister's recital, and the seat you promised to fill."},
)


def void_script() -> list[DMResult]:
    haiku = "claude-haiku-5-5"
    return [text_result("Criminal fits a Rogue nicely: you start trained in Sleight of Hand and Stealth, and the Alert "
                        "feat means you're rarely caught off guard. But a Sage Rogue who knows too much is fun too. "
                        "Any choice works.", Usage(1900, 70), model=haiku),
            json_result(VOID_DRAFTS[0], Usage(700, 110)),
            json_result(VOID_DRAFTS[1], Usage(700, 110))]


def void_dry_run(seed: int = DM_SEED) -> None:
    """The White Void: a new player makes a character with the goddess, from class to arrival."""
    clock = DemoClock()
    clock.now = DM_START
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(seed),
                   client=ScriptedClient(void_script()))
    last: list[Reply] = []

    def show(replies: list[Reply]) -> None:
        nonlocal last
        for r in replies:
            head = "   [✨ The White Void · Haru] " if r.channel else ("   [edited] " if r.edit else "   ")
            lines = worded(r).split("\n")
            if r.edit and not r.buttons:                   # the pressed message keeps its text and ends with the pick
                lines = ["…", lines[-1]]
            for i, line in enumerate(lines):
                print(f"{head if i == 0 else '   '}{line}")
            if r.buttons:
                print("   " + " · ".join(f"[{'(off) ' if b.disabled else ''}{b.label}]" for b in r.buttons))
            if r.ephemeral:
                print("   (only Haru sees this)")
            if r.private_thread:
                print(f"   (a private thread opens: {r.private_thread})")
                last = core.void_thread_created(SERVER, "u7", VOID_THREAD)
                show(last)
            if r.buttons:
                last = replies

    def press(label: str) -> None:
        button = next(b for r in last for b in r.buttons if b.label == label)
        print(f"Haru presses [{label}]")
        show(core.button(SERVER, "u7", button.custom_id))

    def say(text: str) -> None:
        clock.now += 5
        print(f"Haru in the White Void: {text}")
        show(core.message(SERVER, "u7", VOID_THREAD, text))

    def wait() -> None:
        clock.now += 5
        show(core.tick([SERVER]))

    print("=== A new player wakes in the White Void ===")
    print("Haru: /reincarnate")
    show(core.command(SERVER, "u7", "reincarnate", display="Haru"))
    press("Rogue")
    say("Which background suits a Rogue?")
    wait()
    press("Criminal")
    press("Human")
    press("Male")
    press("Swap Str")
    press("Swap Int")
    press("Use this")
    for label in ("Acrobatics", "Insight", "Perception", "Deception", "Investigation", "Done"):
        if label == "Investigation":
            press("✅ Insight")
        press(label)
    press("Take it")
    for text in VOID_ANSWERS:
        say(text)
        if text == VOID_ANSWERS[1]:                             # a second thought about the look, then on again
            press("← Back")
            press("Keep it")
    wait()
    press("Redraft (once)")
    wait()
    press("Keep it")
    press(next(b.label for r in last for b in r.buttons))       # the Gift, last
    print()
    print("=== Later: Haru checks the character ===")
    print("Haru: /status")
    show(core.command(SERVER, "u7", "status"))


FIGHT_SPEC = {
    "enemies": [{"monster": "Goblin Warrior", "count": 2, "squares": ["B4", "H5"]}], "size": [10, 8],
    "terrain": [{"kind": "wall", "squares": ["E2", "E3", "F2", "F3"]}, {"kind": "fog", "squares": ["A7", "A8", "B7", "B8"]},
                {"kind": "rubble", "squares": ["D6", "D7"]}],
    "party_start": ["A4", "A5"], "light": "bright", "surprise": "none",
    "reason": "Two goblins burst from behind the broken altar of the shrine."}
FIGHT_TALES = (
    "Steel scrapes on stone as the first goblin lunges; the second nocks an arrow by the far pillar.",
    "Incense smoke curls around the fighters, and the goblins snarl at shadows.",
    "Blades ring under the cracked bell, and the goblins give ground, then don't.",
    "The shrine echoes with the clash; one more push could end it.",
)


def _step(kind: str, **kw) -> dict:
    return {"kind": kind, "square": None, "target": None, "weapon": None, "spell": None, "aim": None,
            "ability": None, "option": None, "amount": None, "item": None} | kw


class FightClient:
    """The fight demo's scripted AI: DM turns from a list, plans from another, and a narration for every round."""

    def __init__(self) -> None:
        self.requests: list[DMRequest] = []
        self.dm = [
            text_result("The shrine on the hill is quiet: a cracked bell, an altar split in two, incense still "
                        "smoking in the corner. Something scuttles behind the altar.", COLD),
            tool_result("", ("f1", FIGHT_SPEC, "start_fight"), usage=WARM),
            text_result("Two goblins burst out, blades and bows up, shrieking at the intruders!", WARM),
            text_result("The last goblin falls. The bell hums once, though no one touched it. Mira, wiping her "
                        "blade, finds a goblin's crude map scratched on bark: a cave mouth, and a mark like an eye.",
                        WARM),
        ]
        self.plans = [json_result({"steps": [_step("move", square="A8"), _step("hide")]}, HELPER)]
        self.rounds = 0

    def respond(self, request: DMRequest) -> DMResult:
        from isekai_dm.ai.fight_ai import ACTION_SCHEMA, ROUND_RULES
        self.requests.append(request)
        if request.output_schema == ACTION_SCHEMA:
            return self.plans.pop(0)
        if any(ROUND_RULES in block.get("text", "") for block in request.system):
            self.rounds += 1
            return text_result(FIGHT_TALES[(self.rounds - 1) % len(FIGHT_TALES)], HELPER, model="claude-sonnet-5-5")
        return self.dm.pop(0)


FIGHT_SEED = 7


def fight_dry_run(seed: int = FIGHT_SEED, boards: str | None = None) -> None:
    """A fight: the DM sets the board, the players plan in words and commands, and the engine plays it out.
    `boards`: a folder to save every board image the fight posts."""
    from isekai_dm.bot.fights import load_fight
    clock = DemoClock()
    clock.now = DM_START
    client = FightClient()
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(seed), client=client,
                   senpai=())
    who = {"u1": "Kaito", "u2": "Mira"}
    saved: list[str] = []
    pressed: dict[str, str] = {}

    def save(r: Reply, player: str | None) -> str:
        from pathlib import Path
        folder = Path(boards)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{len(saved) + 1:02d}-{who[player].lower() if player else 'board'}.png"
        path.write_bytes(r.image)
        saved.append(str(path))
        return str(path)

    def show(replies: list[Reply], player: str | None = None) -> None:
        for r in replies:
            for b in r.buttons:
                pressed[b.label] = b.custom_id
            head = (f"   [only {who[r.dm]} sees this, by direct message] " if r.dm
                    else "   [#Lanterns thread] " if r.channel else "   ")
            lines = worded(r).split("\n") if worded(r) else []
            if r.image:
                viewer = r.dm or (player if r.ephemeral else None)
                whose = f"{who[viewer]}'s own board" if viewer else "the board"
                lines.append(f"🖼️ [{whose}, as an image]" + (f" saved to {save(r, viewer)}" if boards else ""))
            for i, line in enumerate(lines):
                print(f"{head if i == 0 else '   '}{line}")
            if r.buttons:
                print("   " + " · ".join(f"[{b.label}]" for b in r.buttons))
            if r.ephemeral and not r.dm:
                print("   (only the player sees this)")

    def cmd(player: str, command: str, label: str, **args) -> None:
        print(f"{who[player]}: /{label}")
        show(core.command(SERVER, player, command, **args), player)

    def press(player: str, label: str) -> None:
        print(f"{who[player]} presses [{label}]")
        show(core.button(SERVER, player, pressed[label]), player)

    def say(player: str, text: str) -> None:
        clock.now += 2
        print(f"{who[player]} in #Lanterns thread: {text}")
        show(core.message(SERVER, player, THREAD, text))

    def wait(seconds: float = 5) -> None:
        clock.now += seconds
        show(core.tick([SERVER]))

    def charge(player: str) -> None:
        """The rest of the fight, by command: close in on the nearest goblin and attack it."""
        fight = load_fight(core.store, SERVER, "Lanterns")
        me = fight.enc.combatants[fight.fighters[player]]
        if not me.conscious:
            return
        board = fight.enc.board
        foes = [c for c in fight.enc.combatants.values() if c.side == "enemy" and c.conscious]
        foe = min(foes, key=lambda c: (board.distance_between(me.id, c.id), c.name))
        if board.distance_between(me.id, foe.id) > 5:
            spot = _next_to(fight, me, foe)
            if spot:
                cmd(player, "move", f"move {spot}", square=spot)
        cmd(player, "attack", f"attack {foe.name}", target=foe.name)

    print("=== An evening in the shrine ===")
    for player, name in who.items():
        core.command(SERVER, player, "pregen", name=name)
    print("(Kaito and Mira have taken ready-made characters.)")
    core.command(SERVER, "u1", "party_create", name="Lanterns")
    core.thread_created(SERVER, "Lanterns", THREAD)
    core.command(SERVER, "u1", "party_invite", invitee="u2")
    core.command(SERVER, "u2", "party_join", name="Lanterns")
    core.command(SERVER, "u2", "here")
    cmd("u1", "session_start", "session start")
    from dataclasses import replace
    core.store.save_character(SERVER, "u2", replace(core.store.character_of(SERVER, "u2"), current_hp=4))
    print("(A loose step on the shrine stairs: Mira is down to 4 HP.)")
    wait(1)
    say("u1", "I step past the altar to see what's moving.")
    wait()
    print()
    print("=== Round 1: plans in words and by command ===")
    say("u1", "I run into the incense smoke at A8 and hide there.")
    wait(1)
    cmd("u1", "board", "board")
    press("u1", "Move anyway")
    cmd("u2", "attack", "attack Goblin Warrior 1", target="Goblin Warrior 1")
    wait(1)
    print()
    print("=== Round 2: Mira runs out the clock ===")
    charge("u1")
    print("(Mira steps away from the keyboard.)")
    wait(121)
    print()
    print("=== The rest of the fight ===")
    for _ in range(12):
        if load_fight(core.store, SERVER, "Lanterns") is None:
            break
        for player in who:
            charge(player)
        wait(1)
    wait(1)
    print()
    print("=== After the fight ===")
    cmd("u2", "lessons", "lessons")


CUP = {"name": "the Ember Cup", "place": "the old arena at Saltmere"}
AFTERMATH = (
    "The crowd roars as the healers drag the challenger off the sand. Someone in the stands starts a chant.",
    "Coins change hands in the stands; the bookmakers are adjusting the odds on the Lanterns.",
    "The herald bangs his staff. Water, a towel, and a minute to breathe before the next bell.",
)


class TournamentClient:
    """The DM's side of the tournament dry run: two milestones, the tournament, and a line after each match."""

    def __init__(self) -> None:
        self.dm = [
            tool_result("", ("m1", {"reason": "The shrine goblins are beaten."}, "milestone"), usage=COLD),
            text_result("The bell on the hill rings once, for you. Something you were practising finally clicks.",
                        WARM),
            text_result("The village elder turns the bark map over twice, then goes very quiet. \"The cave of the "
                        "eye,\" she says. \"We stopped going there.\"", WARM),
            tool_result("", ("m2", {"reason": "The cave of the eye is cleared."}, "milestone"), usage=WARM),
            text_result("A month of road and cave has changed you. The guild clerk raises an eyebrow at your "
                        "new papers.", WARM),
            text_result("The guild hall smells of wet cloaks and ink. Every adventurer in town seems to be here.",
                        WARM),
            tool_result("", ("t1", CUP, "start_tournament"), usage=WARM),
            text_result("Banners snap over the old arena; the herald reads your names off a slate, wrong.", WARM),
        ]
        self.after = 0

    def respond(self, request: DMRequest) -> DMResult:
        from isekai_dm.ai.fight_ai import ROUND_RULES
        if any(ROUND_RULES in block.get("text", "") for block in request.system):
            return text_result("Steel rings on steel under the noon sun.", HELPER, model="claude-sonnet-5-5")
        if self.dm:
            return self.dm.pop(0)
        self.after += 1
        return text_result(AFTERMATH[(self.after - 1) % len(AFTERMATH)], WARM)


def worded(r: Reply) -> str:
    """What a reply says, with its picture's words in place of the picture."""
    return f"{r.text}\n```\n{r.alt}\n```".strip() if r.alt else r.text


def pictured(r: Reply) -> str:
    """What a demo prints for a picture."""
    what = {"level-up.png": "the level-up card" if r.dm else "the level-up cards",
            "status.png": "the status card"}.get(r.image_name, "the board")
    return f"🖼️ [{what}, as an image]"


def tournament_dry_run(seed: int = DM_SEED) -> None:
    """Two milestone level-ups with their Status Updates, then the tutorial's tournament: the format vote, the
    bracket, and the matches played out by command."""
    from isekai_dm.bot.fights import can_plan, load_fight
    from isekai_dm.bot.tournament import load_tournament
    clock = DemoClock()
    clock.now = DM_START
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(seed),
                   client=TournamentClient())
    who = {"u1": "Kaito", "u2": "Mira"}
    pressed: dict[str, str] = {}

    def show(replies: list[Reply]) -> None:
        for r in replies:
            for b in r.buttons:
                pressed[b.label] = b.custom_id
            head = (f"   [only {who[r.dm]} sees this, by direct message] " if r.dm
                    else "   [#Lanterns thread] " if r.channel else "   ")
            lines = worded(r).split("\n") if worded(r) else []
            if r.image:
                lines.append(pictured(r))
            for i, line in enumerate(lines):
                print(f"{head if i == 0 else '   '}{line}")
            if r.buttons:
                print("   " + " · ".join(f"[{b.label}]" for b in r.buttons))
            if r.ephemeral and not r.dm:
                print("   (only the player sees this)")

    def cmd(player: str, command: str, label: str, quiet: bool = False, **args) -> None:
        out = core.command(SERVER, player, command, **args)
        if not quiet:
            print(f"{who[player]}: /{label}")
            show(out)

    def press(player: str, label: str) -> None:
        print(f"{who[player]} presses [{label}]")
        show(core.button(SERVER, player, pressed[label]))

    def say(player: str, text: str) -> None:
        clock.now += 2
        print(f"{who[player]} in #Lanterns thread: {text}")
        show(core.message(SERVER, player, THREAD, text))

    def wait(seconds: float = 5) -> None:
        clock.now += seconds
        show(core.tick([SERVER]))

    def charge(player: str) -> None:
        fight = load_fight(core.store, SERVER, "Lanterns")
        if fight is None or player not in fight.fighters:
            return
        me = fight.enc.combatants[fight.fighters[player]]
        if not can_plan(fight, me.name):
            return
        board = fight.enc.board
        foes = [c for c in fight.enc.combatants.values() if c.side == "enemy" and c.conscious]
        if not foes:
            return
        foe = min(foes, key=lambda c: (board.distance_between(me.id, c.id), c.name))
        if board.distance_between(me.id, foe.id) > 5:
            if "vines" in me.effects:
                cmd(player, "do", "do escape", action="escape")
                return
            spot = _next_to(fight, me, foe)
            if not spot:                     # too far to reach this turn: wait behind a raised guard
                cmd(player, "do", "do dodge", action="dodge")
                return
            cmd(player, "move", f"move {spot}", square=spot)
        cmd(player, "attack", f"attack {foe.name}", target=foe.name)

    def session(n: int) -> None:
        print(f"=== Session {n} ===")
        core.command(SERVER, "u2", "here")
        cmd("u1", "session_start", "session start")
        wait(1)

    print("=== Two players, level 1 ===")
    for player, name in who.items():
        core.command(SERVER, player, "pregen", name=name)
    core.command(SERVER, "u1", "party_create", name="Lanterns")
    core.thread_created(SERVER, "Lanterns", THREAD)
    core.command(SERVER, "u1", "party_invite", invitee="u2")
    core.command(SERVER, "u2", "party_join", name="Lanterns")
    print("(Kaito and Mira have taken ready-made characters and formed the Lanterns.)")
    print()
    session(1)
    say("u1", "We carry the goblins' map back down to the village.")
    wait()
    cmd("u1", "session_end", "session end", quiet=True)
    print()
    clock.now += 7 * 86_400
    session(2)
    say("u2", "We come out of the cave into the daylight, blinking.")
    wait()
    say("u1", "A notice on the guild board: a tournament for new adventurers?")
    wait()
    print()
    print("=== The format vote ===")
    press("u1", "As a team")
    press("u2", "As a team")
    for _ in range(60):
        t = load_tournament(core.store, SERVER, "Lanterns")
        if t.done:
            break
        if load_fight(core.store, SERVER, "Lanterns") is None:
            wait()
            continue
        for player in who:
            charge(player)
        wait(1)
    print()
    print("=== After the tournament ===")
    cmd("u1", "bracket", "bracket")


DEATH_SEED = 4
DEATH_SPEC = {
    "enemies": [{"monster": "Hobgoblin Warrior", "count": 1, "squares": ["K4"]}], "size": [12, 8],
    "terrain": [{"kind": "wall", "squares": [f"H{row}" for row in range(1, 9)]}],
    "party_start": ["A4", "A5", "B4"], "light": "dim", "surprise": "none",
    "reason": "A hobgoblin holds the ruined bridge-tower and shoots from behind the broken wall."}


class DeathClient:
    """The death demo's scripted AI: the DM's turns from a list, and a narration for every round."""

    def __init__(self) -> None:
        self.requests: list[DMRequest] = []
        self.dm = [
            text_result("Rain on the old bridge-tower. Half its wall has fallen into the river; the other half "
                        "hides someone patient, with a longbow.", COLD),
            tool_result("", ("f1", DEATH_SPEC, "start_fight"), usage=WARM),
            text_result("A hobgoblin rises behind the broken wall, an arrow already nocked.", WARM),
            text_result("The hobgoblin slips away into the rain, satisfied. Mira wakes first, to the sound of the river. "
                        "Kaito lies where he fell, one hand still reaching for the bridge he meant to cross: the way "
                        "home he never stopped looking for. Rin closes his eyes, and neither of them speaks for a "
                        "long time.", WARM),
            text_result("They carry him down to the village, and the bell rings once for him.", WARM),
        ]

    def respond(self, request: DMRequest) -> DMResult:
        from isekai_dm.ai.fight_ai import ROUND_RULES
        self.requests.append(request)
        if any(ROUND_RULES in block.get("text", "") for block in request.system):
            return text_result("Arrows hiss off the wet flagstones, and the rain keeps falling.", HELPER,
                               model="claude-sonnet-5-5")
        return self.dm.pop(0)


def death_dry_run(seed: int = DEATH_SEED) -> None:
    """Death, for graduates: Kaito and Mira have graduated, Rin hasn't. Rin falls and is safe; Mira falls and Kaito
    saves her with a Medicine check; Kaito falls, rolls his death saves alone, and dies. Then the aftermath, his
    journal, and his player's next life in the White Void."""
    from isekai_dm.bot.fights import load_fight, save_fight
    from isekai_dm.bot.levelups import apply_level_up
    from isekai_dm.bot.profiles import change_profile
    from isekai_dm.combat.hp import apply_damage
    clock = DemoClock()
    clock.now = DM_START
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(seed), client=DeathClient(),
                   senpai=())
    who = {"u1": "Kaito", "u2": "Mira", "u3": "Rin"}

    def show(replies: list[Reply]) -> None:
        for r in replies:
            head = (f"   [only {who[r.dm]} sees this, by direct message] " if r.dm
                    else "   [the White Void] " if r.channel == "void-u1"
                    else "   [#Lanterns thread] " if r.channel else "   ")
            lines = worded(r).split("\n") if worded(r) else []
            if r.image:
                lines.append(pictured(r))
            for i, line in enumerate(lines):
                print(f"{head if i == 0 else '   '}{line}")
            if r.buttons:
                print("   " + " · ".join(f"[{b.label}]" for b in r.buttons))
            if r.ephemeral and not r.dm:
                print("   (only the player sees this)")

    def cmd(player: str, command: str, label: str, **args) -> list[Reply]:
        print(f"{who[player]}: /{label}")
        out = core.command(SERVER, player, command, **args)
        show(out)
        return out

    def say(player: str, text: str) -> None:
        clock.now += 2
        print(f"{who[player]} in #Lanterns thread: {text}")
        show(core.message(SERVER, player, THREAD, text))

    def wait(seconds: float = 5) -> None:
        clock.now += seconds
        show(core.tick([SERVER]))

    def blow(name: str, what: str) -> None:
        """Drop `name` to 0 HP: exactly their HP, so no one dies outright of massive damage."""
        fight = load_fight(core.store, SERVER, "Lanterns")
        damage = fight.enc.combatants[name].hp
        apply_damage(fight.enc.combatants[name], damage, "piercing")
        save_fight(core.store, SERVER, fight)
        print(f"(Scripted for the demo: {what} {name} takes {damage} piercing damage.)")

    def dying(name: str) -> bool:
        fight = load_fight(core.store, SERVER, "Lanterns")
        return fight is not None and fight.enc.dying(fight.enc.combatants[name])

    print("=== Kaito and Mira graduated at level 3; Rin is still in the tutorial ===")
    for player, name in who.items():
        core.command(SERVER, player, "pregen", name=name)
    for player in ("u1", "u2"):
        ch = core.store.character_of(SERVER, player)
        for _ in range(2):
            ch, _picks = apply_level_up(core.srd, ch)
        core.store.save_character(SERVER, player, ch)
        change_profile(core.store, SERVER, ch.name, lambda p: p.update(graduated=True))
    core.command(SERVER, "u1", "party_create", name="Lanterns")
    core.thread_created(SERVER, "Lanterns", THREAD)
    for player in ("u2", "u3"):
        core.command(SERVER, "u1", "party_invite", invitee=player)
        core.command(SERVER, player, "party_join", name="Lanterns")
    print("(The Lanterns: Kaito, a level 3 Rogue; Mira, a level 3 Fighter; Rin, a level 1 Wizard.)")
    print()
    print("=== The bridge-tower ===")
    for player in ("u2", "u3"):
        core.command(SERVER, player, "here")
    cmd("u1", "session_start", "session start")
    wait(1)
    say("u1", "We climb the stairs to the bridge-tower.")
    wait()
    print()
    print("=== Rin falls, and is safe ===")
    blow("Rin", "an arrow from over the wall:")
    for player in ("u1", "u2"):
        cmd(player, "do", "do dodge", action="dodge")
    wait(1)
    print()
    print("=== Mira falls, and Kaito saves her ===")
    blow("Mira", "a second arrow:")
    for _ in range(6):
        if not dying("Mira"):
            break
        cmd("u1", "do", "do help Mira", action="help", target="Mira")
        wait(1)
    print()
    print("=== Kaito falls, with no one left to tend him ===")
    blow("Kaito", "a third arrow:")
    wait(1)
    print()
    print("=== The aftermath ===")
    wait(60)
    print("Mira: /journal Kaito")
    show(core.command(SERVER, "u2", "journal", name="Kaito"))
    print("Kaito's player: /status")
    show(core.command(SERVER, "u1", "status"))
    print("The admin: /admin lore list events")
    show(core.command(SERVER, "u2", "admin_lore_list", kind="event", is_admin=True))
    print()
    print("=== Beginning again ===")
    print("Kaito's player: /reincarnate")
    show(core.command(SERVER, "u1", "reincarnate", display="Kaito's player"))
    show(core.void_thread_created(SERVER, "u1", "void-u1"))


def _next_to(fight, me, foe, taken=()) -> str | None:
    """A free square next to `foe`, as close to `me` as the board allows, within this turn's walk, and not `taken`."""
    from isekai_dm.combat.board import Square, shortest_path
    board = fight.enc.board
    best = None
    for dc in (-1, 0, 1):
        for dr in (-1, 0, 1):
            col, row = board.positions[foe.id].col + dc, board.positions[foe.id].row + dr
            if not (0 <= col < board.width and 0 <= row < board.height):
                continue
            sq = Square(col, row)
            if board.occupant(sq) is not None or board.terrain_at(sq) == "wall" or str(sq) in taken:
                continue
            found = shortest_path(board, board.positions[me.id], sq, blocked=fight.enc._enemy_squares(me))
            if found and found[0] <= me.speed and (best is None or found[0] < best[0]):
                best = (found[0], str(sq))
    return best[1] if best else None


class _Recording:
    def __init__(self, inner) -> None:
        self.inner, self.results = inner, []

    def respond(self, request: DMRequest) -> DMResult:
        result = self.inner.respond(request)
        self.results.append(result)
        return result


def live_check() -> int:
    """One real opening scene for a two-character party, twice, then one real wrap-up, one real question to the
    goddess, one real backstory draft, and one real fight (the DM's layout and one round's narration), printing tokens,
    cache reads and the cost. Opt-in only: it spends real money (about 8 cents)."""
    try:
        settings = load_settings()
    except SettingsError as e:
        print(e, file=sys.stderr)
        return 2
    if not settings.anthropic_api_key:
        print("Set ANTHROPIC_API_KEY (see .env.example).", file=sys.stderr)
        return 2
    try:
        from isekai_dm.ai.client import AnthropicClient
        client = _Recording(AnthropicClient(settings.anthropic_api_key))
    except ImportError:
        print('The live check needs its extra: pip install -e ".[ai]"', file=sys.stderr)
        return 2
    clock = DemoClock()
    clock.now = DM_START
    core = BotCore(SqliteStore(), load_srd(), settings, clock=clock, rng=random.Random(DM_SEED), client=client)
    for player, name in (("u1", "Kaito"), ("u2", "Mira")):
        core.command(SERVER, player, "pregen", name=name)
    core.command(SERVER, "u1", "party_create", name="Lanterns")
    core.thread_created(SERVER, "Lanterns", THREAD)
    core.command(SERVER, "u1", "party_invite", invitee="u2")
    core.command(SERVER, "u2", "party_join", name="Lanterns")
    core.command(SERVER, "u2", "here")
    core.command(SERVER, "u1", "session_start")
    for attempt in (1, 2):
        try:
            posts = core.dm.opening(SERVER, "Lanterns")
        except DMClientError as e:
            print(f"The call failed: {e}", file=sys.stderr)
            return 1
        r = client.results[-1]
        print(f"=== Call {attempt}: {r.model}, stop: {r.stop_reason} ===")
        print("\n".join(posts))
        u = r.usage
        print(f"tokens: {u.input_tokens} in, {u.output_tokens} out, {u.cache_write_tokens} cache write, "
              f"{u.cache_read_tokens} cache read · {price_cents(settings.dm_model, u)}¢")
        print()
    print("=== A real wrap-up of that scene ===")
    for player, text in (("u1", "I look around."), ("u2", "I stay close to Kaito."), ("u1", "Let's find the guild.")):
        core.message(SERVER, player, THREAD, text)
        clock.now += 1
    core.command(SERVER, "u1", "session_end")
    posts = core.dm.wrapup(SERVER, "Lanterns")
    print("\n".join(posts) or "(no summary: see the party log)")
    if len(client.results) < 3:
        print("The wrap-up call failed.", file=sys.stderr)
        return 1
    r = client.results[-1]
    print(r.text)
    print(f"tokens: {r.usage.input_tokens} in, {r.usage.output_tokens} out · "
          f"{price_cents(settings.helper_model, r.usage)}¢")
    print()
    print("=== The White Void: one real question and one real backstory draft ===")
    from isekai_dm.ai.void_ai import draft_request, question_request, validate_draft
    for request in (question_request(model=settings.helper_model, step_text="Pick a class: Fighter, Rogue or Wizard.",
                                     question="Which is easiest for my first game?"),
                    draft_request(model=settings.helper_model, answers=list(VOID_ANSWERS[2:]), cls="Rogue",
                                  background="Criminal", species="Human")):
        try:
            r = core.dm.helper(SERVER, request, "live check")
            print(validate_draft(r.json()) if request.output_schema else r.text)
        except (DMClientError, ValueError) as e:
            print(f"The call failed: {e}", file=sys.stderr)
            return 1
        print(f"tokens: {r.usage.input_tokens} in, {r.usage.output_tokens} out · "
              f"{price_cents(settings.helper_model, r.usage)}¢")
        print()
    print("=== A real fight: the DM sets the board, then narrates one round ===")
    core.command(SERVER, "u2", "here")
    core.command(SERVER, "u1", "session_start")
    clock.now += 1
    try:
        posts = core.dm.turn(SERVER, "Lanterns", ["Kaito: A goblin with a rusty blade blocks the road. I draw my katana!",
                                                  "Mira: I step up beside him, ready to fight."], since=clock.now)
    except DMClientError as e:
        print(f"The call failed: {e}", file=sys.stderr)
        return 1
    print("\n".join(posts))
    if core.store.load_fight(SERVER, "Lanterns") is None:
        print("The DM didn't start a fight this time (it may narrate instead); run the check again to see one.")
    else:
        core._round_prompt(SERVER, "Lanterns", THREAD)          # posts the prompt, which starts the round's clock
        core.command(SERVER, "u1", "do", action="dodge")
        core.command(SERVER, "u2", "do", action="dodge")
        turns, _ = core.due([SERVER])
        for turn in turns:
            if turn.fight_round:                # not the openings that starting the session queued: a call each
                for r in core.run(turn):
                    print(r.text)
        r = client.results[-1]
        print(f"tokens: {r.usage.input_tokens} in, {r.usage.output_tokens} out · "
              f"{price_cents(settings.dm_model, r.usage)}¢")
    print()
    if client.results[1].usage.cache_read_tokens == 0:
        print("No cache reads on the second call: the rules and primer may be shorter than the model's minimum "
              "cacheable prefix. Caching starts working as the primer grows.")
    return 0
