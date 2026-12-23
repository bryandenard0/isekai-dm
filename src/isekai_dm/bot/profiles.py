"""Story profiles: one per character, holding its threads (old life, goal, unfinished thing), the player's tips
setting, the lessons learned and tips given, and the spotlight counters. Every write is one step under the store's
lock, because DM turns write from the worker thread and commands from the event loop."""
from __future__ import annotations

from collections.abc import Callable

from isekai_dm.bot import BotError

THREAD_LIMITS = {"backstory": (80, "the backstory"), "goal": (25, "the goal"),
                 "unfinished": (25, "the unfinished thing")}

PREGEN_THREADS: dict[str, dict[str, str]] = {
    "kaito": {"backstory": "A night-shift clerk in a rainy city who sold cigarettes to strangers and dreamed of being "
                           "someone worth remembering. He died stepping in front of a delivery truck to pull a "
                           "schoolgirl clear.",
              "goal": "Become someone people tell stories about.",
              "unfinished": "He never called his younger brother back."},
    "mira": {"backstory": "A firefighter's daughter who became a firefighter herself, steady when everyone else "
                          "panicked. She died holding a stairwell door so a family could get out.",
             "goal": "Keep the people beside her alive, every time.",
             "unfinished": "She left her old crew one short."},
    "rin": {"backstory": "A graduate student who lived in a library carrel and forgot to eat. She died of a fever she "
                         "ignored to finish a thesis nobody will read.",
            "goal": "Learn how this world's magic really works.",
            "unfinished": "Her thesis is still unsubmitted, and her mother never understood it."},
    "sora": {"backstory": "A hospice nurse who sat with the dying through the night shift. She died in her sleep after "
                          "a double shift, and woke in this world feeling rested for the first time in years.",
             "goal": "Find out whether the goddess who sent her here is kind.",
             "unfinished": "A patient asked her to deliver a letter she never posted."},
    "mei": {"backstory": "A street musician who played the same twelve songs at the same train station for six years. "
                         "She died in a stampede when a crowd panicked on the platform.",
            "goal": "Write a song that a whole city sings.",
            "unfinished": "She owes her landlord three months of rent and an apology."},
    "goro": {"backstory": "A construction worker who carried other people's loads and never complained. He died when "
                          "a crane cable snapped above his crew and he shoved two of them clear.",
             "goal": "Build something here that lasts.",
             "unfinished": "He promised his daughter he'd be at her graduation."},
}


def _fold(name: str) -> str:
    return " ".join(name.split()).casefold()


def default_profile(name: str) -> dict:
    threads = PREGEN_THREADS.get(_fold(name), {"backstory": "", "goal": "", "unfinished": ""})
    return {**threads, "appearance": "", "tips": None, "reactions_off": [],
            "learned": [], "tipped": {}, "spotlight_sessions": 0, "spotlights": 0,
            "awakened": [], "picks": None, "prizes": [], "duels": {"won": 0, "lost": 0},
            "portrait": None, "painting": None}


def load_profile(store, server: str, name: str) -> dict:
    return {**default_profile(name), **(store.load_profile(server, name) or {})}


def change_profile(store, server: str, name: str, change: Callable[[dict], None]) -> dict:
    """Load (or start from the defaults), change and save the profile as one step."""
    def apply(p: dict) -> None:
        for key, value in default_profile(name).items():
            p.setdefault(key, value)
        change(p)
    return store.update_profile(server, name, apply, default={})


def tips_on(profile: dict) -> bool:
    return profile.get("tips") is not False


def set_tips(store, server: str, name: str, on: bool) -> dict:
    return change_profile(store, server, name, lambda p: p.__setitem__("tips", on))


def set_threads(store, server: str, name: str, *, backstory: str | None = None, goal: str | None = None,
                unfinished: str | None = None) -> dict:
    given = {k: " ".join(v.split()) for k, v in
             (("backstory", backstory), ("goal", goal), ("unfinished", unfinished)) if v is not None}
    for key, text in given.items():
        limit, label = THREAD_LIMITS[key]
        if len(text.split()) > limit:
            raise BotError(f"Keep {label} under {limit} words.")
    return change_profile(store, server, name, lambda p: p.update(given))


_MOMENT = ("When it fits, give {name} one: a vision, an NPC who knows something about {name}, or a choice that tests "
           "{name}'s goal.")


def spotlight_nudge(present: list[tuple[str, dict]]) -> str | None:
    """Toward the present character longest without a story moment; only when two or more are present."""
    if len(present) < 2:
        return None
    name, p = min(present, key=lambda x: (-x[1]["spotlight_sessions"], x[1]["spotlights"], x[0].casefold()))
    n = p["spotlight_sessions"]
    if n == 0 and p["spotlights"] == 0:
        head = f"{name} hasn't had a story moment of their own yet."
    else:
        head = f"{name} has gone {n} session{'s' if n != 1 else ''} without a story moment of their own."
    return f"{head} {_MOMENT.format(name=name)}"
