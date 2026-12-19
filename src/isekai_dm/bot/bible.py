"""The world bible: one per Discord server, holding what play has established (places, people and how they feel
about each character, factions, events, items) and what admins add from Discord.

The first session to finish sets the record: a wrap-up never overwrites an entry. Only admins edit."""
from __future__ import annotations

import difflib

from isekai_dm.bot import BotError

KINDS = ("place", "person", "faction", "event", "item")
NAME_MAX = 60
TEXT_WORDS = 60


class LoreError(BotError):
    pass


def name_key(name: str) -> str:
    return " ".join(name.split()).casefold()


def validate(kind: str, name: str, text: str) -> tuple[str, str, str]:
    kind, name, text = kind.strip().lower(), " ".join(name.split()), text.strip()
    if kind not in KINDS:
        raise LoreError(f"Kind must be one of: {', '.join(KINDS)}.")
    if not name:
        raise LoreError("Give the entry a name.")
    if len(name) > NAME_MAX:
        raise LoreError(f"Keep names under {NAME_MAX} characters.")
    if not text:
        raise LoreError("Give the entry some text.")
    if len(text.split()) > TEXT_WORDS:
        raise LoreError(f"Keep the text under {TEXT_WORDS} words.")
    return kind, name, text


def _entry(kind: str, name: str, text: str, source: str, at: float) -> dict:
    return {"kind": kind, "name": name, "text": text, "source": source, "at": at}


def find_entry(store, server: str, name: str) -> dict:
    entry = store.load_entry(server, name)
    if entry is not None:
        return entry
    names = [e["name"] for e in store.entries(server)]
    close = difflib.get_close_matches(name_key(name), [name_key(n) for n in names], n=1, cutoff=0.6)
    if close:
        match = next(n for n in names if name_key(n) == close[0])
        raise LoreError(f"There's no entry called {name.strip()}. Did you mean {match}?")
    raise LoreError(f"There's no entry called {name.strip()}. See /admin lore list.")


def record_fact(store, server: str, kind: str, name: str, text: str, source: str, at: float) -> bool:
    """Write a fact from a wrap-up. False, and nothing written, when the name is already in the bible."""
    kind, name, text = validate(kind, name, text)
    if store.load_entry(server, name) is not None:
        return False
    store.save_entry(server, _entry(kind, name, text, source, at))
    return True


def admin_add(store, server: str, admin: str, kind: str, name: str, text: str, at: float) -> dict:
    kind, name, text = validate(kind, name, text)
    existing = store.load_entry(server, name)
    if existing is not None:
        raise LoreError(f"{existing['name']} already exists; use /admin lore edit.")
    entry = _entry(kind, name, text, f"admin:{admin}", at)
    store.save_entry(server, entry)
    return entry


def admin_edit(store, server: str, admin: str, name: str, text: str, at: float) -> dict:
    entry = find_entry(store, server, name)
    kind, name, text = validate(entry["kind"], entry["name"], text)
    entry = _entry(kind, name, text, f"admin:{admin}", at)
    store.save_entry(server, entry)
    return entry


def admin_remove(store, server: str, name: str) -> dict:
    entry = find_entry(store, server, name)
    store.delete_entry(server, entry["name"])
    return entry
