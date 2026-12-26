"""Players against each other (Plan 14): a duel's life, from the challenge to the result. The fight itself is an ordinary
Fight, stored under the duel's id where a party's fight uses the party's name.

A friendly duel is practice (a house rule): fresh copies fight, and the real characters never change."""
from __future__ import annotations

import random
from dataclasses import replace

from isekai_dm.bot import BotError
from isekai_dm.bot.fights import LIGHT, Fight, end_fight, fight_of, open_fight, settle_dying
from isekai_dm.bot.parties import bound_to_quest, on_quest, party_of, title_of
from isekai_dm.bot.profiles import change_profile, load_profile
from isekai_dm.bot.store import DUEL_MARK
from isekai_dm.bot.tournament import ARENA
from isekai_dm.combat.combatant import from_character
from isekai_dm.combat.encounter import DRAW
from isekai_dm.combat.hp import stabilize
from isekai_dm.combat.stealth import SIDES
from isekai_dm.rules.character import Character
from isekai_dm.rules.gear import items_of, with_items
from isekai_dm.rules.rest import long_rest
from isekai_dm.srd import Srd

SQUARES = ("A4", "J5", "E8", "F1")
ASKED_FOR = 600                 # seconds a challenge stays open
THREAD_WAIT = 60                # seconds between the last Accept and the duel's thread; past that, it never came
APPROVAL_LASTS = 7 * 86400      # seconds: a request, and then an approval, stays open this long
READY_WITHIN = 600              # seconds between the two presses of Ready
CHOICE_LASTS = 300              # seconds the winner has to spare or finish the loser
MAX_ROUNDS = 20                 # then nobody wins
MISSES = 2                      # this many rounds in a row without a plan is a yield
OVER = "That challenge is over."
NOT_YOURS = "Only the players who were challenged can answer."


def plain(text: str, limit: int = 200) -> str:
    """A player's words on one line, cut to length, with every @ broken so that nobody is pinged."""
    return " ".join(text.split()).replace("@", "@\u200b")[:limit].strip()


def names_text(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def practice_copy(srd: Srd, ch: Character) -> Character:
    """The character at their best: full HP, every slot, use and charge back, no Exhaustion."""
    ready = with_items(srd, ch, [replace(i, spent=0) for i in items_of(srd, ch)])
    return long_rest(replace(ready, exhaustion=0, focus=None)).character


def side_of(name: str) -> str:
    """A duelist's side is their name, unless the engine uses that word for something else."""
    return f"{name}'s side" if name in (*SIDES, DRAW) else name


def start_bout(srd: Srd, store, server: str, key: str, thread: str, fighters: dict[str, str], reason: str,
               rng: random.Random, now: float, *, practice: bool, kind: str = "duel", duel: str | None = None) -> Fight:
    """These players, each on their own side, in the arena. Raises FightError."""
    real = {p: store.character_of(server, p) for p in fighters}
    sides = [from_character(srd, practice_copy(srd, ch) if practice else ch, side=side_of(ch.name), protected=practice)
             for ch in real.values()]
    places = dict(zip(fighters.values(), SQUARES, strict=False))
    layout = {"size": ARENA["size"], "positions": places,
              "terrain": {t["kind"]: t["squares"] for t in ARENA["terrain"]}}
    return open_fight(srd, store, server, key, thread, sides, [], layout, LIGHT[ARENA["light"]], fighters, reason, rng,
                      now, kind=kind, nonlethal=practice, duel=duel, practice=practice)


def start_duel(srd: Srd, store, server: str, duel: dict, rng: random.Random, now: float) -> Fight:
    """The duel's fight begins in its thread."""
    names = list(duel["players"].values())
    how = f"to the death: {duel['reason'].rstrip('.')}" if duel["lethal"] else "for practice"
    with store.locked():
        return start_bout(srd, store, server, duel["id"], duel["thread"], duel["players"], f"{names_text(names)} fight {how}.", rng, now,
                          practice=not duel["lethal"], duel=duel["id"])


# --- the challenge ------------------------------------------------------------------------------------
def duel_of(store, server: str, player: str) -> dict | None:
    """The open duel this player still has a part in."""
    return next((d for d in store.duels(server) if player in d["players"] and player not in d.get("out", [])), None)


def _changed(store, server: str, duel: dict, player: str) -> bool:
    """Whether the character who took up the duel is no longer this player's."""
    ch = store.character_of(server, player)
    return ch is None or ch.name != duel["players"][player]


def check_free(store, server: str, player: str, now: float, *, me: bool) -> str:
    """The name of the player's character, who can be challenged now. Raises BotError saying why not."""
    ch = store.character_of(server, player)
    if ch is None:
        raise BotError("You don't have a character yet. Make one with /reincarnate, or take a ready-made one with "
                       "/character pregen." if me else f"<@{player}> has no character here to duel.")
    duel = duel_of(store, server, player)
    if duel is not None and duel.get("foe"):
        raise BotError("You're already in a practice fight. Finish it, or end it with /practice and stop." if me
                       else f"{ch.name} is in a practice fight.")
    if duel is not None:
        raise BotError("You already have a duel open. Finish it, or end it with /duel yield." if me
                       else f"{ch.name} already has a duel open.")
    if fight_of(store, server, player, now) is not None:
        raise BotError("You're in a fight. Finish it first." if me else f"{ch.name} is in a fight.")
    return ch.name


def challenge(store, server: str, player: str, others: list[str], now: float) -> dict:
    """A friendly duel asked for; the challenger has already accepted."""
    if player in others:
        raise BotError("You can't challenge yourself.")
    if len(set(others)) < len(others):
        raise BotError("You named the same player twice.")
    with store.locked():
        players = {p: check_free(store, server, p, now, me=p == player) for p in (player, *others)}
        duel = {"id": store.next_duel_id(server), "lethal": False, "status": "asked", "players": players,
                "ready": {player: now}, "missed": {}, "asked_by": player, "reason": "", "answer": "", "thread": "",
                "channel": "", "at": now, "yielding": [], "out": []}
        store.save_duel(server, duel)
    return duel


def described(srd: Srd, store, server: str, player: str) -> str:
    ch = store.character_of(server, player)
    return f"{ch.name} (level {ch.level} {srd.cls(ch.class_index)['name']})"


def challenge_text(srd: Srd, store, server: str, duel: dict) -> str:
    def who(p: str) -> str:
        return described(srd, store, server, p)
    others = [p for p in duel["players"] if p != duel["asked_by"]]
    yes = [duel["players"][p] for p in others if p in duel["ready"]]
    text = (f"⚔️ {who(duel['asked_by'])} challenges {names_text([who(p) for p in others])} to a friendly duel.\n"
            "Nothing is at stake: rested copies of you fight for practice, and your real HP, spells and things don't "
            "change (a house rule).\n"
            f"{' '.join(f'<@{p}>' for p in others)}, do you accept? The challenge ends <t:{int(duel['at']) + ASKED_FOR}:R>.")
    return text + (f"\n✅ {names_text(yes)}" if yes else "")


def lapsed(duel: dict, now: float) -> bool:
    waits = {"asked": APPROVAL_LASTS, "approved": APPROVAL_LASTS} if duel["lethal"] else {
        "asked": ASKED_FOR, "waiting": THREAD_WAIT}
    wait = waits.get(duel["status"])
    return wait is not None and now - duel["at"] > wait


def answer(store, server: str, duel_id: str, player: str, accept: bool, now: float) -> tuple[dict | None, str]:
    """A press on a challenge. Returns the duel and what happened: over (no duel then), declined, accepted, or begin when
    that was the last answer. Raises BotError when it isn't this player's to give."""
    with store.locked():
        duel = store.load_duel(server, duel_id)
        if duel is not None and duel["status"] == "asked" and (
                lapsed(duel, now) or any(_changed(store, server, duel, p) for p in duel["players"])):
            store.delete_duel(server, duel_id)
            duel = None
        if duel is None or duel["status"] != "asked" or duel["lethal"]:
            return None, "over"
        if player not in duel["players"] or player == duel["asked_by"]:
            raise BotError(NOT_YOURS)
        if not accept:
            store.delete_duel(server, duel_id)
            return duel, "declined"
        if player in duel["ready"]:
            raise BotError("You've already accepted.")
        last = len(duel["ready"]) + 1 == len(duel["players"])
        for p in duel["players"] if last else (player,):
            if fight_of(store, server, p, now) is not None:
                who = "You're" if p == player else f"{duel['players'][p]} is"
                raise BotError(f"{who} in a fight. Accept once it's over.")
        duel["ready"][player] = now
        if last:
            duel.update(status="waiting", at=now)
        store.save_duel(server, duel)
        return duel, "begin" if last else "accepted"


# --- a fight to the death: asking, and Ready ------------------------------------------------------------
def _graduated(store, server: str, name: str) -> bool:
    return bool(load_profile(store, server, name).get("graduated"))


def ask_lethal(srd: Srd, store, server: str, player: str, target: str, reason: str, now: float) -> dict:
    """The request an admin will see. Nothing begins without their approval and both players' Ready."""
    reason = plain(reason)
    if player == target:
        raise BotError("You can't challenge yourself.")
    if not reason:
        raise BotError("Give a reason: the admins and the other player will read it.")
    with store.locked():
        players = {p: check_free(store, server, p, now, me=p == player) for p in (player, target)}
        for p, name in players.items():
            if not _graduated(store, server, name):
                raise BotError(f"{'You haven' if p == player else name + ' hasn'}'t finished the tutorial. Only graduates "
                               "can fight to the death.")
        duel_id = store.next_duel_id(server)
        request = {"id": f"pvp-{duel_id.removeprefix(DUEL_MARK)}", "kind": "pvp", "status": "pending", "player": player,
                   "target": target, "target_name": players[target], "asker": described(srd, store, server, player),
                   "against": described(srd, store, server, target), "reason": reason, "answer": "", "duel": duel_id,
                   "message": None, "by": None}
        store.save_request(server, request)
        store.save_duel(server, {"id": duel_id, "lethal": True, "status": "asked", "players": players, "ready": {},
                                 "missed": {}, "asked_by": player, "reason": reason, "answer": "", "thread": "",
                                 "channel": "", "at": now, "yielding": [], "out": [], "request": request["id"]})
    return request


def told_text(request: dict) -> str:
    """What the other player is told."""
    return (f"☠️ {request['asker']} asks to fight {request['target_name']} to the death.\nWhy: {request['reason']}\n"
            f"If it happens, the loser can die for good. An admin decides first. Nothing happens unless you press Ready "
            "yourself.\nBack in the server: /duel answer adds your words to the request, and /duel withdraw refuses it.")


def answer_request(store, server: str, player: str, text: str) -> dict:
    """The other player's words, for the admins. Returns the request."""
    text = plain(text)
    with store.locked():
        duel = duel_of(store, server, player)
        if duel is None or not duel["lethal"] or duel["status"] != "asked" or duel["asked_by"] == player:
            raise BotError("Nobody has asked you for a fight to the death, or it's already decided.")
        if not text:
            raise BotError("What do you say to it?")
        store.save_duel(server, {**duel, "answer": text})
        request = {**store.load_request(server, duel["request"]), "answer": text}
        store.save_request(server, request)
    return request


def unfit(store, server: str, duel: dict) -> str | None:
    """Why this fight to the death can't happen any more."""
    for p, name in duel["players"].items():
        if _changed(store, server, duel, p):
            return f"{name} is gone."
        if not _graduated(store, server, name):
            return f"{name} hasn't graduated from the tutorial."
    return None


def close_lethal(store, server: str, duel: dict, status: str, by: str = "", why: str = "") -> dict:
    """It won't happen: the duel goes, and its request is settled. Returns the request."""
    with store.locked():
        store.delete_duel(server, duel["id"])
        request = store.load_request(server, duel["request"])
        request.update(status=status, by=by, why=why)
        store.save_request(server, request)
    return request


def approve(store, server: str, admin: str, request: dict, now: float) -> dict:
    """An admin says yes; the caller has checked `unfit` under the same lock. Returns the duel."""
    duel = store.load_duel(server, request["duel"])
    duel.update(status="approved", at=now, ready={})
    store.save_duel(server, duel)
    request.update(status="approved", by=admin)
    store.save_request(server, request)
    return duel


def ready_text(duel: dict, now: float) -> str:
    waiting = [f"✅ {duel['players'][p]} is ready, until <t:{int(at) + READY_WITHIN}:R>." for p, at in duel["ready"].items()
               if now - at <= READY_WITHIN]
    return "\n".join([f"☠️ {names_text(list(duel['players'].values()))} may fight to the death. The loser can die for good.",
                      f"Why: {duel['reason']}",
                      ("It begins when you have both pressed Ready within 10 minutes of each other. Until then either of you "
                      f"can end it with /duel withdraw. The approval runs out <t:{int(duel['at']) + APPROVAL_LASTS}:R>."),
                      *waiting])


def _groups(store, server: str, player: str) -> list[dict]:
    """The player's campaign party and the group of the quest they are on."""
    return [g for g in (party_of(store, server, player), on_quest(store, server, player)) if g is not None]


def press_ready(store, server: str, duel_id: str, player: str, now: float) -> tuple[dict | None, str]:
    """Returns the duel and what happened: over, unfit (the duel is still there to close), waiting, or begin."""
    with store.locked():
        duel = store.load_duel(server, duel_id)
        if duel is None or duel["status"] != "approved" or lapsed(duel, now):
            return None, "over"
        if player not in duel["players"]:
            raise BotError("This fight isn't yours.")
        if unfit(store, server, duel):
            return duel, "unfit"
        for p, name in duel["players"].items():
            if bound_to_quest(store, server, p):
                raise BotError(f"{name} is on a quest. Press Ready when it's over.")
            for party in _groups(store, server, p):
                if store.load_session(server, party["name"]) is not None:
                    raise BotError(f"{title_of(party)} has a session running. Press Ready when it's over.")
                if store.load_fight(server, party["name"]):
                    raise BotError(f"{name}'s party is in a fight. Press Ready when it's over.")
            if fight_of(store, server, p, now) is not None:
                raise BotError(f"{name}'s party is in a fight. Press Ready when it's over.")
        duel["ready"] = {p: at for p, at in duel["ready"].items() if now - at <= READY_WITHIN} | {player: now}
        begin = len(duel["ready"]) == len(duel["players"])
        if begin:
            duel.update(status="on", at=now)
        store.save_duel(server, duel)
        return duel, "begin" if begin else "waiting"


# --- the duel's end -----------------------------------------------------------------------------------
def give_up(store, server: str, player: str) -> dict:
    """The player yields, or takes back a challenge. Returns the duel as it was; the core ends their part in it when no
    round is being played."""
    with store.locked():
        duel = duel_of(store, server, player)
        if duel is None or player in duel.get("yielding", []):
            raise BotError("You're not in a duel." if duel is None else "You've already yielded.")
        if duel["status"] == "choice":
            raise BotError("You've won: it's yours to decide." if duel["players"][player] == duel["winner"]
                           else "It's too late to yield: you're dying.")
        if duel["lethal"] and duel["status"] != "on":
            return duel                          # the core closes it, and its request with it
        if duel["status"] == "on":
            store.save_duel(server, {**duel, "yielding": [*duel.get("yielding", []), player]})
        else:
            store.delete_duel(server, duel["id"])
    return duel


def note_misses(store, server: str, duel_id: str, planned: list[str], missed: list[str]) -> None:
    """Count the rounds in a row each player let go by."""
    with store.locked():
        duel = store.load_duel(server, duel_id)
        if duel is not None:
            duel["missed"].update({p: 0 for p in planned} | {p: duel["missed"].get(p, 0) + 1 for p in missed})
            store.save_duel(server, duel)


def leavers(store, server: str, duel: dict, fight: Fight) -> dict[str, str]:
    """Who gives up the duel now, and the line that says so."""
    out = {}
    for p, name in fight.fighters.items():
        if _changed(store, server, duel, p):
            out[p] = f"🏳️ {name} is gone, and yields."
        elif p in duel.get("yielding", []):
            out[p] = f"🏳️ {name} yields."
        elif duel["missed"].get(p, 0) >= MISSES:
            out[p] = f"⌛ {name} has missed two rounds in a row, and yields."
    return out


def _count(store, server: str, duel: dict, player: str, result: str) -> None:
    if not _changed(store, server, duel, player):
        change_profile(store, server, duel["players"][player],
                       lambda p: p["duels"].__setitem__(result, p["duels"][result] + 1))


def offer_choice(store, server: str, fight: Fight, winner: str, now: float) -> None:
    """The loser is dying, and the winner has CHOICE_LASTS seconds to say what happens."""
    duel = store.load_duel(server, fight.duel)
    duel.update(status="choice", winner=winner, at=now)
    store.save_duel(server, duel)


def settle(fight: Fight, winner: str, choice: str | None) -> list[str]:
    """What becomes of the dying loser: spared, finished, or, when nobody chose, left to the engine's death saves. The
    winner never tends to them."""
    enc = fight.enc
    loser = next(n for n in fight.fighters.values() if n != winner)
    if choice == "spare":
        stabilize(enc.combatants[loser])
        return [f"🤝 {winner} spares {loser}, who is stable and wakes with 1 HP."]
    if choice == "finish":
        enc.finish_off(loser)
        return [f"✝ {winner} finishes {loser}."]
    return [f"⌛ {winner} doesn't choose. {loser} is left to fate.", *settle_dying(fight)]


def let_go(store, server: str, duel: dict, fight: Fight, player: str) -> None:
    """This duelist leaves the board and has lost; the others fight on. The caller saves the fight."""
    name = fight.fighters.pop(player)
    fight.plans.pop(name, None)
    fight.enc.leave(name)
    duel["out"] = [*duel.get("out", []), player]
    store.save_duel(server, duel)
    _count(store, server, duel, player, "lost")


def called_off(store, server: str, fight: Fight) -> str | None:
    """Why a friendly duel can't go on: a duelist's party is in a fight that needs them."""
    for p, name in fight.fighters.items():
        for party in _groups(store, server, p):
            doc = store.load_fight(server, party["name"])
            if doc is not None and p in doc["fighters"]:
                what = "practice fight" if fight.kind == "practice" else "duel"
                return f"The {what} is called off: {name}'s party is in a fight."
    return None


def winner_of(fight: Fight, side: str) -> str | None:
    """The duelist whose side this is; None for a draw."""
    return next((n for n in fight.fighters.values() if side_of(n) == side), None)


def drop_duel(store, server: str, fight: Fight) -> None:
    with store.locked():
        end_fight(store, server, fight)
        store.delete_duel(server, fight.duel)


def finish_duel(store, server: str, fight: Fight, winner: str | None) -> list[str]:
    """The duel is decided: the count of duels won and lost, and the result's lines. No winner is a draw, counted for no
    one still in it."""
    with store.locked():
        duel = store.load_duel(server, fight.duel)
        if winner is not None:
            for p, name in duel["players"].items():
                if p not in duel.get("out", []):
                    _count(store, server, duel, p, "won" if name == winner else "lost")
        drop_duel(store, server, fight)
    lines = [f"🏁 {winner} wins the duel!" if winner else "🏁 The duel ends in a draw: nobody wins."]
    for p, name in duel["players"].items():
        if winner and not _changed(store, server, duel, p):
            n = load_profile(store, server, name)["duels"]
            lines.append(f"{name}: {n['won']} duel{'' if n['won'] == 1 else 's'} won, {n['lost']} lost.")
    return lines
