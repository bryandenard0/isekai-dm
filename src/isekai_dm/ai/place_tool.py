"""The DM's two tools for places (Plan 16b): where the party is, and what the story has done to a place."""
from __future__ import annotations

from isekai_dm.bot.places import DIRECTIONS, DISTANCES, KINDS, LOOK_WORDS, MOST_NEARBY, NAME_LETTERS, WHAT_WORDS


def _tool(name: str, description: str, properties: dict) -> dict:
    return {"name": name, "description": description, "strict": True, "input_schema": _object(properties)}


def _object(properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def _text(description: str, among=()) -> dict:
    return {"type": "string", "description": description} | ({"enum": list(among)} if among else {})


_LOOK = (f"What it looks like, for a painter, in at most {LOOK_WORDS} words: the place itself, without people, weather, "
         "time of day, events or names.")
_SHOW = {"type": "boolean", "description": "True to show the players a painting of it."}

PLACE_TOOL = _tool(
    "set_scene",
    "Record where the party is, each time they arrive somewhere. The bot draws the players' map from it and remembers "
    "the place. If it's known already, you get back how it looks and what has happened there since: describe that. "
    "Record only what the party can see or has been told.",
    {"name": _text(f"The place's name, under {NAME_LETTERS} letters, e.g. Saltmere. Use the same name every time, and "
                   "give common ones a name of their own: not The Temple but The Tide Temple."),
     "kind": _text("What it is.", KINDS),
     "look": _text(_LOOK),
     "inside": _text("The place it is inside, e.g. the town an inn is in; empty if it stands on its own."),
     "from": _text("The recorded place its direction counts from, usually where they came from; empty if none."),
     "direction": _text("Which way it lies from there; empty without from.", ("", *DIRECTIONS)),
     "distance": _text("How far; empty without from.", ("", *DISTANCES)),
     "nearby": {"type": "array", "description": f"Up to {MOST_NEARBY} places they can see or hear of from here, and "
                                                "which way each lies.",
                "items": _object({"name": _text("Its name."), "kind": _text("What it is.", KINDS),
                                  "inside": _text("The recorded place it is inside; empty if it stands on its own, "
                                                  "like a dungeon heard of in a tavern."),
                                  "direction": _text("Which way.", DIRECTIONS),
                                  "distance": _text("How far.", DISTANCES)})},
     "show": _SHOW})

CHANGE_TOOL = _tool(
    "change_place",
    "The story has changed a place for good: it burned, fell, was rebuilt or grew. Its map, description and painting "
    "follow, and every party finds it so. The party must know the place, but needn't be there.",
    {"name": _text("The place's recorded name."),
     "what": _text(f"What happened, in one sentence of at most {WHAT_WORDS} words. The players see it."),
     "kind": _text("What it is now.", KINDS),
     "look": _text(f"As it is now. {_LOOK}"),
     "show": _SHOW})

NO_PLACE = "Nothing is recorded yet. Call set_scene in this reply, with where the party is now."
CHANGED = "Recorded. Describe what it looks like now."


def did_it_reach(name: str) -> str:
    return f"If that changed {name} too, call change_place for {name}."


def arrived_text(place: dict, new: bool, news: list[str], outside: list[str]) -> str:
    if new:
        return "Recorded. Narrate the arrival."
    since = f" Since they last knew it: {' '.join(news)} Let them discover that." if news else ""
    if outside:
        since += f" Since that was written, this happened to {' And to '.join(outside)} {did_it_reach(place['name'])}"
    return f"This place is known already. {place['name']} ({place['kind']}): {place['look']} Describe that one.{since}"
