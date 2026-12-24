"""Rests for a whole party: a Long Rest when a session starts (time has passed), and the DM's rests during one. The
rules are in rules/rest.py; this decides who rests, when it's allowed, and what the thread is told."""
from __future__ import annotations

import random
from dataclasses import replace

from isekai_dm.bot.profiles import change_profile
from isekai_dm.rules.character import Character
from isekai_dm.rules.features import uses_left
from isekai_dm.rules.rest import RestResult, long_rest, short_rest
from isekai_dm.rules.spellcasting import arcane_recovery
from isekai_dm.srd import Srd

REST_LIMITS = {"short": 2, "long": 1}      # a session; the Long Rest of /session start isn't counted
LONG_REST = "🌙 Long Rest: everyone is back to full strength."


def rest_refusal(store, server: str, party_name: str, kind: str) -> str | None:
    """Why the party can't take this rest now, or None."""
    if kind not in REST_LIMITS:
        return f"A rest is short or long, not {kind}."
    session = store.load_session(server, party_name)
    if session is None:
        return "The party rests during a session."
    if store.load_fight(server, party_name) is not None:
        return "Not during a fight."
    if (session.get("rests") or {}).get(kind, 0) >= REST_LIMITS[kind]:
        most = "two Short Rests" if kind == "short" else "one Long Rest"
        return f"The party has already had {most} this session, the most there is time for."
    return None


def _members(store, server: str, party_name: str) -> list[tuple[str, Character]]:
    party = store.load_party(server, party_name)
    found = [(p, store.character_of(server, p)) for p in (party or {}).get("members", [])]
    return [(p, ch) for p, ch in found if ch is not None and not ch.dead]


def _learn(store, server: str, name: str) -> None:
    change_profile(store, server, name,
                   lambda p: p["learned"].append("resting") if "resting" not in p["learned"] else None)


def _short_line(before: Character, r: RestResult) -> str:
    dice = len(r.rolls)
    if dice:
        said = f"{before.name} +{r.healed} HP ({dice} {'die' if dice == 1 else 'dice'})"
    elif before.current_hp >= before.max_hp:
        said = f"{before.name} is unhurt"
    elif before.hit_dice_spent >= before.level:
        said = f"{before.name} has no Hit Point Dice left"
    else:
        said = f"{before.name} saves their Hit Point Dice"
    back = [n.removesuffix(".") for n in r.notes[1:]]
    return f"{said} [{'; '.join(back)}]" if back else said


def _worth_saying(r: RestResult) -> list[str]:
    """What the thread hears of one character's Long Rest."""
    return [f"🐕 {n}" if n.startswith("A new dog") else n for n in r.notes
            if n.startswith("A new dog") or "attuned" in n]


def _arcane_recovery(srd: Srd, r: RestResult) -> tuple[RestResult, str]:
    """A Wizard's Arcane Recovery needs no choice worth asking about: the biggest spent slots that fit."""
    ch = r.character
    if not uses_left(srd, ch).get("arcane-recovery"):
        return r, ""
    room, back = -(-ch.level // 2), {}
    for level, spent in sorted(ch.slots_expended.items(), reverse=True):
        n = min(spent, room // level)
        if n:
            back[level] = n
            room -= n * level
    if not back:
        return r, ""
    slots = ", ".join(f"{n} level {level} slot{'' if n == 1 else 's'}" for level, n in sorted(back.items()))
    return replace(r, character=arcane_recovery(srd, ch, back)), f" [Arcane Recovery: {slots}]"


def party_rest(srd: Srd, store, server: str, party_name: str, kind: str, rng: random.Random) -> list[str]:
    """Every living member rests, present or not, and is saved. The lines for the thread. Check rest_refusal first."""
    said = []
    with store.locked():                         # nothing changes hands while they rest
        for player, ch in _members(store, server, party_name):
            if kind == "long":
                r = long_rest(ch, rng)
                said += _worth_saying(r)
            else:                                    # spend a die only when it won't mostly go to waste
                r = short_rest(srd, ch, ch.level, rng, keep_below=srd.cls(ch.class_index)["hit_die"] // 2)
                r, note = _arcane_recovery(srd, r)
                said.append(_short_line(ch, r) + note)
            store.update_character(server, player, lambda _, r=r: r.character)
            _learn(store, server, ch.name)

    def count(session: dict) -> None:
        rests = session.setdefault("rests", {})
        rests[kind] = rests.get(kind, 0) + 1
    store.update_session(server, party_name, count)
    return [LONG_REST, *said] if kind == "long" else [f"🏕️ Short Rest: {'; '.join(said)}."]


def breather(srd: Srd, store, server: str, party_name: str, rng: random.Random) -> list[str]:
    """A raid's Short Rest just before its boss, if one is left and would heal someone. The bot sees to it: straight
    from the guards, five raiders can lose half of the boss fights, and a raid that is lost can kill them all."""
    if rest_refusal(store, server, party_name, "short") is not None:
        return []
    if not any(ch.max_hp - ch.current_hp >= srd.cls(ch.class_index)["hit_die"] // 2 and ch.hit_dice_spent < ch.level
               for _, ch in _members(store, server, party_name)):
        return []
    return party_rest(srd, store, server, party_name, "short", rng)


def rest_between_sessions(store, server: str, party_name: str, rng: random.Random | None = None) -> list[str]:
    """Time passes between sessions: everyone takes a Long Rest, unless a fight is still on. Silent if no one needed
    it."""
    if store.load_fight(server, party_name) is not None:
        return []
    rested, said = False, []
    with store.locked():                         # nothing changes hands while they rest
        for player, ch in _members(store, server, party_name):
            r = long_rest(ch, rng)
            if r.character != ch:
                store.update_character(server, player, lambda _, r=r: r.character)
                said += [n for n in _worth_saying(r) if not n.startswith("🐕")]
                _learn(store, server, ch.name)
                rested = True
    return [LONG_REST, *said] if rested else []
