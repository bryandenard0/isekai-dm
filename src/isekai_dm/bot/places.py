"""Places (Plan 16b): what each one looks like, how they lie from each other, what the story has done to them, and
where each party is. Places belong to the server; what's known of them belongs to the party.

A place keeps its look until the story changes it. Nothing here draws or paints."""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

from isekai_dm.ai.wrapup import trim_words
from isekai_dm.bot import BotError
from isekai_dm.bot.bible import TEXT_WORDS, name_key

KINDS = ("settlement", "building", "room", "road", "forest", "field", "hills", "mountain", "water", "cave", "ruin",
         "other")
DIRECTIONS = {"north": (0, -1), "northeast": (1, -1), "east": (1, 0), "southeast": (1, 1), "south": (0, 1),
              "southwest": (-1, 1), "west": (-1, 0), "northwest": (-1, -1)}
DISTANCES = {"near": 1, "far": 2, "very far": 3}
NAME_LETTERS = 40           # so a name fits the map
LOOK_WORDS, WHAT_WORDS = 40, 25
LONGEST = 400               # letters in a look, however long its words are
MOST_NEARBY = 3
NAMES_SHOWN = 8

_ARTICLE = re.compile(r"^the (?=\S)")
_SORT = re.compile(r"^(?:town|city|village) of (?=\S)")


class PlaceError(BotError):
    pass


@dataclass(frozen=True)
class Arrived:
    place: dict | None = None
    new: bool = False                                  # nothing was written about it before
    news: list[str] = field(default_factory=list)      # what happened here since the party last knew it
    outside: list[str] = field(default_factory=list)   # what happened to the places it's inside, after it was described
    error: str = ""                                    # for the DM, who can call again


@dataclass(frozen=True)
class Changed:
    place: dict | None = None
    line: str = ""                                     # for the party's thread
    error: str = ""


# --- names ---------------------------------------------------------------------------------------------
def place_key(name: str) -> str:
    """"Saltmere", "SALTMERE" and "the town of Saltmere" are one place. Nothing looser: a wrong match can't be undone."""
    return _ARTICLE.sub("", _SORT.sub("", _ARTICLE.sub("", name_key(name))))


def find_place(store, server: str, text: str) -> dict | None:
    return store.load_place(server, place_key(text)) if text.strip() else None


def opposite(direction: str) -> str:
    x, y = DIRECTIONS[direction]
    return next(d for d, at in DIRECTIONS.items() if at == (-x, -y))


def _text(call: dict, key: str, need: bool = True) -> str:
    if not isinstance(call, dict):
        raise PlaceError("The call must be an object with the tool's fields.")
    value = call.get(key, "")
    if not isinstance(value, str):
        raise PlaceError(f"{key} must be text.")
    value = " ".join(value.split())
    if need and not value:
        raise PlaceError(f"The call is missing {key}.")
    return value


def _name(call: dict, key: str = "name", need: bool = True) -> str:
    name = _text(call, key, need)
    if len(name) > NAME_LETTERS:
        raise PlaceError(f"Keep names under {NAME_LETTERS} letters: {name[:NAME_LETTERS]}… is too long.")
    return name


def _choice(call: dict, key: str, among) -> str:
    value = _text(call, key).lower()
    if value not in among:
        raise PlaceError(f"{key} must be one of: {', '.join(among)}.")
    return value


def _way(call: dict) -> tuple[str, int]:
    distance = _text(call, "distance", need=False).lower() or "near"
    return _choice(call, "direction", DIRECTIONS), DISTANCES[_choice({"distance": distance}, "distance", DISTANCES)]


# --- how places lie --------------------------------------------------------------------------------------
def _new(name: str, kind: str, look: str, inside: str | None, now: float) -> dict:
    return {"name": name, "kind": kind, "look": look, "inside": inside, "links": [], "picture": None, "painting": None,
            "at": now, "as_of": now, "changes": []}


def holders(places: dict[str, dict], key: str) -> list[str]:
    """The place itself, what it is inside, what that is inside, and so on."""
    out = []
    while key in places and key not in out:
        out.append(key)
        key = places[key]["inside"]
    return out


def holder_known(places: dict[str, dict], known, key: str) -> str | None:
    """What a place is inside, as far as a party knows."""
    return next((h for h in holders(places, key)[1:] if h in known), None)


def overtaken(places: dict[str, dict], key: str, known) -> list[str]:
    """What the story has done to the places this one is inside since its own look was written: an inn in a town that
    burned. Only the DM can say what that did to the inn. Holders the party doesn't know (`known`) stay unsaid."""
    return [f"{places[h]['name']}: {places[h]['changes'][-1]['what']}" for h in holders(places, key)[1:]
            if h in known and places[h]["changes"] and places[h]["changes"][-1]["at"] > places[key]["as_of"]]


def neighbors(places: dict[str, dict], key: str) -> list[tuple[str, str, int]]:
    """(place, direction, steps) for each place that lies beside this one, inside the same thing."""
    level = places[key]["inside"]
    out = [(k["to"], opposite(k["direction"]), k["steps"]) for k in places[key]["links"]]
    out += [(other, k["direction"], k["steps"]) for other, p in places.items() for k in p["links"] if k["to"] == key]
    return [n for n in out if n[0] in places and n[0] != key and places[n[0]]["inside"] == level]


def _join(places: dict[str, dict], key: str, other: str, direction: str, steps: int, touched: set[str]) -> None:
    """`key` lies `direction` of `other`. From inside one place to somewhere outside it, the way counts from the outer
    place. Two places that are joined already stay as they are."""
    for a in holders(places, key):
        for b in holders(places, other):
            if a != b and places[a]["inside"] == places[b]["inside"]:
                if all(n[0] != b for n in neighbors(places, a)):
                    places[a]["links"].append({"to": b, "direction": direction, "steps": steps})
                    touched.add(a)
                return


def _move_inside(places: dict[str, dict], key: str, inside: str | None, touched: set[str]) -> None:
    """A place turns out to stand somewhere else than was thought. The ways to and from it are kept."""
    if places[key]["inside"] == inside:
        return
    ways = [(key, k["to"], k["direction"], k["steps"]) for k in places[key]["links"]]
    places[key].update(inside=inside, links=[])
    for other, p in places.items():
        ways += [(other, key, k["direction"], k["steps"]) for k in p["links"] if k["to"] == key]
        if any(k["to"] == key for k in p["links"]):
            p["links"] = [k for k in p["links"] if k["to"] != key]
            touched.add(other)
    for a, b, direction, steps in ways:
        _join(places, a, b, direction, steps, touched)


def _same_place(places: dict[str, dict], known, name: str, inside: str | None) -> None:
    """Every town may have a temple. Refuse a name that belongs to a place somewhere else, so that two never become
    one and nobody learns of a town they haven't found. `inside` is a key, or None if the DM named nothing."""
    key = place_key(name)
    place = places.get(key)
    if place is None or inside in (key, place["inside"]):
        return
    if inside and (inside in holders(places, key) or place["inside"] in holders(places, inside)
                   or inside in [k["to"] for k in place["links"]]):
        return                                                   # said more, or less, exactly
    if place["inside"] is None and not place["look"]:            # a bare name: nobody has said where it stands
        return
    if key in known and (not inside or not place["look"] or place["inside"] is None):
        return                                                   # their own place: only heard of so far, or clear enough
    where, how = ((f"inside {places[place['inside']]['name']}", "say so in inside") if place["inside"] in places
                  else ("standing on its own", "leave inside empty"))
    raise PlaceError(f"{place['name']} is recorded already, {where}. If they mean that one, {how}. "
                     f"If this is another, give it a name of its own, e.g. {name} of somewhere.")


# --- arriving ------------------------------------------------------------------------------------------
def arrive(store, server: str, party: str, call: dict, now: float) -> Arrived:
    """The party is somewhere: record the place if it's new, how it lies, and that they know it. All or nothing."""
    try:
        with store.locked():
            return _arrive(store, server, party, call, now)
    except PlaceError as e:
        return Arrived(error=str(e))


def _arrive(store, server: str, party: str, call: dict, now: float) -> Arrived:
    name, kind = _name(call), _choice(call, "kind", KINDS)
    look = trim_words(_text(call, "look", need=False), LOOK_WORDS)[:LONGEST]
    inside, came_from = _name(call, "inside", need=False), _text(call, "from", need=False)
    way = _way(call) if came_from and place_key(came_from) not in (place_key(name), place_key(inside)) else None
    listed = call.get("nearby", [])
    if not isinstance(listed, list) or len(listed) > MOST_NEARBY or not all(isinstance(n, dict) for n in listed):
        raise PlaceError(f"nearby is a list of at most {MOST_NEARBY} places.")
    nearby = [(_name(n), _choice(n, "kind", KINDS), *_way(n), _name(n, "inside", need=False) if "inside" in n else None)
              for n in listed]

    places, touched = store.places(server), set()
    travels = store.load_travels(server, party)
    key = place_key(name)
    start = place_key(came_from) if came_from else ""
    if start and start != key and not (start in places and start in travels["known"]) and start != place_key(inside):
        known = [places[k]["name"] for k in travels["known"] if k in places][-NAMES_SHOWN:]
        raise PlaceError(f"The party knows no place called {came_from}. " + (
            f"The party knows: {', '.join(known)}." if known else "None is yet: leave from empty."))

    _same_place(places, travels["known"], name, place_key(inside) if inside else None)
    new = key not in places or not places[key]["look"]
    if new and not look:
        raise PlaceError("The call is missing look: say what the place looks like.")
    if key not in places:
        places[key] = _new(name, kind, look, None, now)
        touched.add(key)
    within = place_key(inside) if inside else None
    if new:
        if within and within not in places:
            places[within] = _new(inside, "other", "", None, now)
            touched.add(within)
        if within and key in holders(places, within):      # not inside itself
            within = None
        _move_inside(places, key, within, touched)
        places[key].update(kind=kind, look=look, as_of=now)
        touched.add(key)
    if way and start in places:
        _join(places, key, start, *way, touched)
    heard = []
    for other, other_kind, direction, steps, said in nearby:
        o = place_key(other)
        held = places[key]["inside"] if said is None else place_key(said) if said else None
        if o != key:
            _same_place(places, travels["known"], other, held)
        if held and held not in places:
            places[held] = _new(said, "other", "", None, now)
            touched.add(held)
        if o not in places:
            places[o] = _new(other, other_kind, "", None if held == o else held, now)
            touched.add(o)
        heard += [o, held] if held else [o]
        if o != key:
            _join(places, o, key, direction, steps, touched)
    for k in touched:
        store.save_place(server, k, places[k])

    news: list[str] = []

    def move(t: dict) -> None:
        last = t["seen"].get(key)
        news.extend(c["what"] for c in places[key]["changes"] if last is not None and c["at"] > last)
        t["here"] = key
        for k in (*holders(places, key), *([start] if start in places else [])):
            t["known"][k] = "been"
            t["seen"].setdefault(k, now)
        t["seen"][key] = now
        for k in heard:
            t["known"].setdefault(k, "heard")
            t["seen"].setdefault(k, now)
    store.update_travels(server, party, move)
    return Arrived(places[key], new, news, overtaken(places, key, travels["known"]))


# --- when the story changes a place -----------------------------------------------------------------------
def _entry_name(place: dict) -> str:
    return f"What became of {place['name']}"


def _tell_the_bible(store, server: str, key: str, place: dict, now: float) -> None:
    """One event entry for each changed place, so every party's DM knows. Anyone else's entry of that name stands."""
    name, source = _entry_name(place), f"place:{key}"
    existing = store.load_entry(server, name)
    if existing is not None and existing["source"] != source:
        return
    if place["changes"]:
        text = trim_words(f"{place['changes'][-1]['what']} {place['look']}", TEXT_WORDS)
        store.save_entry(server, {"kind": "event", "name": name, "text": text, "source": source, "at": now})
    elif existing is not None:
        store.delete_entry(server, name)


def change(store, server: str, party: str, call: dict, now: float) -> Changed:
    """An event changed a place for good. Its old look and picture are kept, so an admin can undo it."""
    try:
        name, kind = _name(call), _choice(call, "kind", KINDS)
        what, look = trim_words(_text(call, "what"), WHAT_WORDS)[:LONGEST], trim_words(
            _text(call, "look"), LOOK_WORDS)[:LONGEST]
        with store.locked():
            key, travels = place_key(name), store.load_travels(server, party)
            place = store.load_place(server, key)
            if place is None or key not in travels["known"]:
                places = store.places(server)
                known = [places[k]["name"] for k in travels["known"] if k in places][-NAMES_SHOWN:]
                raise PlaceError(f"{name} isn't a place this party knows. " + (
                    f"They know: {', '.join(known)}." if known else "Record it with set_scene first."))
            before = {"at": now, "party": party, "what": what, "kind": place["kind"], "look": place["look"],
                      "picture": place["picture"]}
            place.update(kind=kind, look=look, as_of=now, picture=None, painting=None,
                         changes=[*place["changes"], before])
            store.save_place(server, key, place)
            store.update_travels(server, party, lambda t: t["seen"].update({key: now}))
            _tell_the_bible(store, server, key, place, now)
            return Changed(place, f"🗺️ {place['name']} has changed: {what}")
    except PlaceError as e:
        return Changed(error=str(e))


def undo_change(store, server: str, name: str, now: float) -> tuple[dict, str | None]:
    """The place as it was before its last change, and the picture that no longer belongs to it."""
    with store.locked():
        place = place_named(store, server, name)
        if not place["changes"]:
            raise PlaceError(f"{place['name']} hasn't changed since it was recorded.")
        *earlier, last = place["changes"]
        dropped = place["picture"]
        place.update(kind=last["kind"], look=last["look"], as_of=now, picture=last["picture"], painting=None,
                     changes=earlier)
        store.save_place(server, place_key(place["name"]), place)
        _tell_the_bible(store, server, place_key(place["name"]), place, now)
        return place, dropped


# --- for admins -------------------------------------------------------------------------------------------
def place_named(store, server: str, name: str) -> dict:
    place = find_place(store, server, name)
    if place is not None:
        return place
    names = {k: p["name"] for k, p in store.places(server).items()}
    close = difflib.get_close_matches(place_key(name), names, n=1, cutoff=0.6)
    hint = f" Did you mean {names[close[0]]}?" if close else ""
    raise PlaceError(f"There's no place called {name.strip()[:NAME_LETTERS]}.{hint}")


def edit_look(store, server: str, name: str, look: str, now: float) -> dict:
    look = " ".join(look.split())
    if not look or len(look.split()) > LOOK_WORDS or len(look) > LONGEST:
        raise PlaceError(f"Say how it looks in at most {LOOK_WORDS} words and {LONGEST} letters.")
    with store.locked():
        place = place_named(store, server, name)
        place.update(look=look, as_of=now, painting=None)        # a picture of the old look isn't wanted
        store.save_place(server, place_key(place["name"]), place)
        return place


def remove_place(store, server: str, name: str, now: float) -> tuple[dict, list[str]]:
    """Take a place off every map. What was inside it moves out to where it stood. Returns it, and every picture it had."""
    with store.locked():
        place = place_named(store, server, name)
        key = place_key(place["name"])
        store.delete_place(server, key)
        for other, p in store.places(server).items():
            links = [k for k in p["links"] if k["to"] != key]
            if p["inside"] == key or links != p["links"]:
                store.save_place(server, other, {**p, "links": links,
                                                 "inside": place["inside"] if p["inside"] == key else p["inside"]})

        def forget(t: dict) -> None:
            t["here"] = None if t["here"] == key else t["here"]
            t["known"].pop(key, None)
            t["seen"].pop(key, None)
        for party in store.parties(server):
            if key in store.load_travels(server, party["name"])["known"]:
                store.update_travels(server, party["name"], forget)
        _tell_the_bible(store, server, key, {**place, "changes": []}, now)
        return place, [p for p in (place["picture"], *(c["picture"] for c in place["changes"])) if p]


# --- what's around -----------------------------------------------------------------------------------------
def _far(steps: int) -> str:
    return next(d for d, n in DISTANCES.items() if n == steps)


def around(store, server: str, party: str) -> str:
    """Where the party is and what they know lies nearby, in words. Empty when no place is recorded yet."""
    travels = store.load_travels(server, party)
    places = store.places(server)
    here = travels["here"]
    if here not in places:
        return ""
    place, known = places[here], travels["known"]
    outer = holder_known(places, known, here)
    inside = f", inside {places[outer]['name']}" if outer else ""
    lines = [f"{place['name']} ({place['kind']}){inside}: {place['look']}"]
    if place["changes"]:
        lines.append(f"What happened here: {place['changes'][-1]['what']}")
    lines += [f"What happened to {text}" for text in overtaken(places, here, known)]
    lines += [f"{places[k]['name']} lies {direction}, {_far(steps)}."
              for k, direction, steps in neighbors(places, here) if k in known]
    within = [p["name"] for k, p in places.items() if p["inside"] == here and k in known]
    if within:
        lines.append(f"Inside it: {', '.join(within)}.")
    return "\n".join(lines)


def other_names(store, server: str, party: str, most: int = 20) -> list[str]:
    """Known places that `around` doesn't mention, the last recorded first: so the DM keeps calling them the same."""
    travels, places = store.load_travels(server, party), store.places(server)
    here = travels["here"]
    named = {here, *holders(places, here)[:2], *(n[0] for n in neighbors(places, here)),
             *(k for k, p in places.items() if p["inside"] == here)} if here in places else set()
    return [p["name"] for k, p in reversed(places.items()) if k in travels["known"] and k not in named][:most]


def overtaken_here(store, server: str, party: str) -> str | None:
    """The name of the party's place, if what it stands in has changed since it was described."""
    travels, places = store.load_travels(server, party), store.places(server)
    here = travels["here"]
    return places[here]["name"] if here in places and overtaken(places, here, travels["known"]) else None
