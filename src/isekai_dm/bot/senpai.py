"""The Senpai (Plan 15): ten mentors the AI plays, one for each party that still has someone in the tutorial. The cast is
the owner's file (lore/senpai.md). A party's record keeps who looks after it: {"name", "monster"}."""
from __future__ import annotations

import random
import re
from dataclasses import dataclass
from pathlib import Path

from isekai_dm.bot import BotError
from isekai_dm.bot.bible import TEXT_WORDS, record_fact
from isekai_dm.bot.parties import party_of
from isekai_dm.bot.profiles import load_profile
from isekai_dm.srd import Srd
from isekai_dm.srd.loader import SrdLookupError

MAX_CR = 2
NAME_MAX = 40
FIELDS = ("Style", "Monster", "Personality", "Voice")


class SenpaiError(RuntimeError):
    """The cast file can't be used: the bot says why as it starts."""


@dataclass(frozen=True)
class Senpai:
    name: str
    style: str
    monster: str            # the SRD stat block they fight with
    personality: str
    voice: str
    look: str = ""          # for the artist; optional

    @property
    def title(self) -> str:
        """What everyone calls them; a player's character may share the bare name."""
        return title(self.name)


def title(name: str) -> str:
    return f"{name}-senpai"


# --- the cast ------------------------------------------------------------------------------------------
def load_cast(path: str | Path, srd: Srd) -> tuple[Senpai, ...]:
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise SenpaiError(f"The Senpai file {path} is missing. Set SENPAI_FILE to yours.") from None
    cast: list[Senpai] = []
    for part in re.split(r"^## ", text, flags=re.MULTILINE)[1:]:
        name, _, body = part.partition("\n")
        s = _senpai(path, srd, " ".join(name.split()), body)
        if any(s.name.casefold() == x.name.casefold() for x in cast):
            raise SenpaiError(f"{path} has two called {s.name}.")
        cast.append(s)
    if not cast:
        raise SenpaiError(f"{path} has no Senpai in it: each starts with a line like '## Hayate'.")
    return tuple(cast)


def _senpai(path: Path, srd: Srd, name: str, body: str) -> Senpai:
    found = {k.casefold(): v.strip() for k, v in re.findall(r"^- (\w+):(.*)$", body, flags=re.MULTILINE)}
    for key in FIELDS:
        if not found.get(key.casefold()):
            raise SenpaiError(f"{path}: {name or 'someone without a name'} needs a '- {key}:' line.")
    if len(name) > NAME_MAX:
        raise SenpaiError(f"{path}: {name} is too long a name; the most is {NAME_MAX} characters.")
    s = Senpai(name, *(found[k.casefold()] for k in FIELDS), look=found.get("look", ""))
    try:
        m = srd.monster(s.monster)
    except SrdLookupError as e:
        raise SenpaiError(f"{path}: {name}'s Monster: {e}") from None
    if float(m["challenge_rating"]) > MAX_CR:
        raise SenpaiError(f"{path}: {name}'s Monster, {m['name']}, has challenge rating {m['challenge_rating']}; "
                          f"the most is {MAX_CR}.")
    if not any("attack_bonus" in a for a in m.get("actions", [])):
        raise SenpaiError(f"{path}: {name}'s Monster, {m['name']}, has no attack.")
    return s


# --- who looks after whom ------------------------------------------------------------------------------
def newcomers(store, server: str, party: dict) -> list[str]:
    """The members whose character is still in the tutorial."""
    out = []
    for p in party["members"]:
        ch = store.character_of(server, p)
        if ch is not None and not ch.dead and not load_profile(store, server, ch.name).get("graduated"):
            out.append(p)
    return out


def assigned(party: dict, cast: tuple[Senpai, ...]) -> Senpai | None:
    name = (party.get("senpai") or {}).get("name")
    return next((s for s in cast if s.name == name), None)


def _least_busy(store, server: str, party: dict, cast: tuple[Senpai, ...], without: str | None = None) -> Senpai | None:
    """Someone no other party has, or else one of those with the fewest. The choice between equals is the party's own, so
    it doesn't touch the bot's dice."""
    busy = [(p.get("senpai") or {}).get("name") for p in store.parties(server) if p["name"] != party["name"]]
    free = [s for s in cast if s.name != without]
    if not free:
        return None
    least = min(busy.count(s.name) for s in free)
    return random.Random(f"{server}/{party['name']}").choice([s for s in free if busy.count(s.name) == least])


def _give(store, server: str, party: dict, s: Senpai) -> None:
    party["senpai"] = {"name": s.name, "monster": s.monster}
    store.save_party(server, party)


def look_after(store, server: str, name: str, cast: tuple[Senpai, ...]) -> list[str]:
    """As a session starts: a party with a newcomer has a Senpai, and one without lets theirs go. Returns the lines that
    say what changed."""
    with store.locked():
        party = store.load_party(server, name)
        if party is None:
            return []
        old, young = party.get("senpai"), newcomers(store, server, party)
        mine = assigned(party, cast)
        if mine is not None and young:
            if old["monster"] != mine.monster:
                _give(store, server, party, mine)
            return []
        new = _least_busy(store, server, party, cast) if young else None
        if new is not None:
            _give(store, server, party, new)
            return [(f"🌸 {new.title} will look after {party['name']} until everyone has graduated. {new.personality} "
                    "(/senpai)")]
        if old is None:
            return []
        _let_go(store, server, party)
        return [] if young else [f"🌸 {title(old['name'])} takes their leave: no one here needs a Senpai any more."]


def _let_go(store, server: str, party: dict) -> None:
    party.pop("senpai", None)
    party.pop("senpai_swapped", None)
    store.save_party(server, party)


def goodbye(store, server: str, name: str, cast: tuple[Senpai, ...], now: float) -> tuple[list[str], str]:
    """Once everyone has graduated: the Senpai's farewell, and a note for the DM. They're free for another party, and in
    the world bible for this one. Nothing while a newcomer is left."""
    with store.locked():
        party = store.load_party(server, name)
        if party is None or not party.get("senpai") or newcomers(store, server, party):
            return [], ""
        who, s = title(party["senpai"]["name"]), assigned(party, cast)
        _let_go(store, server, party)
    about = f"The Senpai who looked after {party['name']} until they graduated. {s.personality if s else ''}"
    record_fact(store, server, "person", who, " ".join(about.split()[:TEXT_WORDS]), "senpai", now)
    return ([f"🌸 {who} says goodbye: {party['name']} can stand on their own now."],
            (f" {who} watched from the stands, and leaves the party now that everyone has graduated: give them a short "
            "farewell. They may turn up again one day."))


def swap(store, server: str, player: str, cast: tuple[Senpai, ...]) -> Senpai:
    """The leader asks for someone else, once. Raises BotError."""
    with store.locked():
        party = party_of(store, server, player)
        if party is None:
            raise BotError("You're not in a party.")
        if party["leader"] != player:
            raise BotError("Only the leader can ask for another Senpai.")
        if not party.get("senpai"):
            raise BotError("Your party has no Senpai to swap. One comes when a session starts.")
        if party.get("senpai_swapped"):
            raise BotError("Your party has swapped already: it can only be done once.")
        if store.load_fight(server, party["name"]) is not None:
            raise BotError("Not during a fight.")
        new = _least_busy(store, server, party, cast, without=party["senpai"]["name"])
        if new is None:
            raise BotError("There's no one else to swap with.")
        party["senpai_swapped"] = True
        _give(store, server, party, new)
        return new


def prompt_text(s: Senpai) -> str:
    """The Senpai as the DM reads of them."""
    return (f"{s.title} ({s.style}) looks after this party until everyone in it has graduated.\n"
            f"  Personality: {s.personality}\n  Voice: {s.voice}")


def teaching(s: Senpai | None, lesson: str | None) -> str | None:
    """The DM's nudge toward a missing lesson, with the Senpai to explain it."""
    return f"{lesson} {s.title} can explain the rule, in character." if s and lesson else lesson


def senpai_text(store, server: str, player: str, cast: tuple[Senpai, ...]) -> str:
    party = party_of(store, server, player)
    if party is None:
        raise BotError("You're not in a party.")
    s = assigned(party, cast)
    if s is not None:
        more = "" if party.get("senpai_swapped") else "\nThe leader can ask for someone else, once: /senpai swap:True."
        return (f"🌸 {s.title} · {s.style}\n{s.personality}\nThey explain the rules, and in a fight they hold back until "
                f"one of you falls.{more}")
    if newcomers(store, server, party):
        return f"{party['name']} has no Senpai yet. One comes when your next session starts."
    return f"Everyone in {party['name']} has graduated, so you have no Senpai. One comes when a newcomer joins."
