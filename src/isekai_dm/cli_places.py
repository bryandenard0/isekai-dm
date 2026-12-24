"""The places dry run: an arrival, its scene and its map, coming back, the 3 scenes a session, a town that burns, and
another party hearing of it. The DM is scripted and a stand-in paints, so it needs no key and costs nothing."""
from __future__ import annotations

import random
import tempfile
from pathlib import Path

from isekai_dm.ai.client import ScriptedClient, text_result, tool_result
from isekai_dm.ai.painter import FakePainter
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore, Reply
from isekai_dm.bot.gallery import open_gallery
from isekai_dm.bot.store import SqliteStore
from isekai_dm.cli_bot import DM_START, SERVER, DemoClock
from isekai_dm.srd import load_srd

SEED = 4
TOWN = "A walled harbor town of grey stone. Gulls circle over tar-black docks."


def _near(name: str, kind: str, direction: str, distance: str = "near") -> dict:
    return {"name": name, "kind": kind, "direction": direction, "distance": distance}


def _scene(name: str, kind: str, look: str, *nearby: dict, inside: str = "", start: str = "", direction: str = "",
           distance: str = "", show: bool = False):
    return "p", {"name": name, "kind": kind, "look": look, "inside": inside, "from": start, "direction": direction,
                 "distance": distance, "nearby": list(nearby), "show": show}, "set_scene"


def places_dry_run(seed: int = SEED, boards: str | None = None) -> None:
    """`boards`: a folder to save every picture into."""
    with tempfile.TemporaryDirectory() as folder:
        _play(seed, folder, Path(boards) if boards else None)


def _play(seed: int, folder: str, boards: Path | None) -> None:
    clock = DemoClock()
    clock.now = DM_START
    painter = FakePainter()
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(seed), senpai=(), painter=painter,
                   client=ScriptedClient([]), gallery=open_gallery(folder))
    who = {"u1": "Kaito", "u2": "Mira"}
    threads = {"u1": "t1", "u2": "t2"}
    saved = 0

    def show(replies: list[Reply]) -> None:
        nonlocal saved
        for r in replies:
            for line in r.text.split("\n"):
                print(f"   {line}")
            if r.image:
                saved += 1
                name = ("map" if r.image_name == "map.png" else r.text.split("**")[1] if r.text.startswith("🖼️")
                        else r.text.removeprefix("👀 ").split(" (")[0])
                at = ""
                if boards:
                    boards.mkdir(parents=True, exist_ok=True)
                    file = f"{saved:02d}-{name}.png"
                    (boards / file).write_bytes(r.image)
                    at = f" saved as {file}"
                print(f"   🖼️ [{'the map' if name == 'map' else f'a painting of {name}'}]{at}")
            if r.ephemeral:
                print("   (only the player sees this)")
        for job in [r.job for r in replies if r.job]:
            clock.now += 40
            show(core.paint(job))

    def say(player: str, text: str, *script) -> None:
        """A message in the party's thread, and the DM's scripted answer."""
        print(f"{who[player]}: {text}")
        core.dm.client = ScriptedClient(list(script))
        core.message(SERVER, player, threads[player], text)
        clock.now += 60
        show(core.tick([SERVER]))

    def use(player: str, command: str, **args) -> None:
        print(f"{who[player]}: /{command}" + "".join(f" {k}:{v}" for k, v in args.items()))
        show(core.command(SERVER, player, command, **args))

    for player, party, friend, name in (("u1", "Lanterns", "u3", "Sora"), ("u2", "Ravens", "u4", "Rin")):
        core.command(SERVER, player, "pregen", name=who[player])
        core.command(SERVER, friend, "pregen", name=name)
        core.command(SERVER, player, "party_create", name=party)
        core.command(SERVER, player, "party_invite", invitee=friend)
        core.command(SERVER, friend, "party_join", name=party)
        core.command(SERVER, friend, "here")
        core.thread_created(SERVER, party, threads[player])
        core.command(SERVER, player, "session_start")
    core.dm.client = ScriptedClient([text_result("")] * 2)
    core.tick([SERVER])

    print("=== An arrival ===")
    say("u1", "We walk through the gate. What's around us?",
        tool_result("", _scene("Saltmere", "settlement", TOWN, _near("Old Mill", "building", "north"),
                               _near("Drowned Chapel", "ruin", "east", "far"), show=True)),
        text_result("Grey walls close around you, loud with gulls. A mill turns to the north, and past the eastern "
                    "marsh leans a chapel nobody visits. Where first?"))
    use("u1", "look")
    print()

    print("=== Coming back ===")
    print("(The picture is reused, for free, and the DM is given the look it wrote the first time.)")
    say("u1", "I walk up to the mill.",
        tool_result("", _scene("Old Mill", "building", "A squat mill of white boards with one torn sail.",
                               start="Saltmere", direction="north", distance="near")),
        text_result("The torn sail groans overhead. The door stands open."))
    say("u1", "Back to town, then.", tool_result("", _scene("Saltmere", "settlement", "A small town.")),
        text_result("The harbor bell greets you again."))
    use("u1", "look")
    print()

    print("=== Three a session ===")
    for name, kind, look, start, direction in (
            ("Gull Inn", "building", "Low beams, a smoky hearth and nets on the walls.", "", ""),
            ("Tide Market", "field", "Rows of canvas stalls on wet cobbles.", "Gull Inn", "east"),
            ("Harbor Vault", "room", "A round stone cellar with an iron door.", "Tide Market", "south")):
        say("u1", f"On to the {name}.",
            tool_result("", _scene(name, kind, look, inside="Saltmere", start=start, direction=direction,
                                   distance="near" if start else "", show=True)),
            text_result("You step inside." if kind != "field" else "The stalls are waking up."))
    use("u1", "look")
    print()

    print("=== The map ===")
    use("u1", "map")
    use("u1", "map", place="Saltmere")
    use("u1", "map", view="text")
    print()

    print("=== Saltmere burns ===")
    say("u2", "The Ravens reach the gate.", tool_result("", _scene("Saltmere", "settlement", "A town.", show=True)),
        text_result("Grey walls and gulls. (The Ravens see the same picture, unpaid.)"))
    say("u2", "We ride on to the Glass Tower.",
        tool_result("", _scene("Glass Tower", "building", "A spire of green glass on a bare hill.", start="Saltmere",
                               direction="west", distance="far")),
        text_result("The road falls away behind you."))
    print("(Later, the Lanterns lose the town.)")
    core.command(SERVER, "u1", "session_end")
    core.store.delete_wrapup(SERVER, "Lanterns")
    core.command(SERVER, "u3", "here")
    core.command(SERVER, "u1", "session_start")
    core.dm.client = ScriptedClient([text_result("Smoke on the wind.")])
    core.tick([SERVER])
    say("u1", "We couldn't stop them.",
        tool_result("", ("c", {"name": "Saltmere", "what": "Raiders burned the town to its walls.", "kind": "ruin",
                               "look": "Black timbers and cold ash inside a ring of cracked grey walls.", "show": True},
                         "change_place")),
        text_result("By dawn there is only the wall, and the bell lying in the ash."))
    print()

    print("=== The other party returns ===")
    say("u2", "Back to Saltmere.", tool_result("", _scene("Saltmere", "settlement", "A town.", start="Glass Tower",
                                                         direction="east", distance="far", show=True)),
        text_result("You smell it before you see it. The gate stands, and nothing behind it does."))
    use("u2", "look")
    print()
    cost = sum(e.cents for e in core.store.spend_since(SERVER, 0)) / 100
    print(f"{len(painter.prompts)} paintings by a stand-in, so this cost nothing. In a real game the budget would count "
          f"${cost:.2f} for them.")
