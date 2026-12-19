"""Fights in a party's thread: setup from the DM's layout, storage, plans, rounds and the end. Pure over the store:
no Discord and no AI. The whole `Encounter` is pickled into the party's fight document after every change, so a
fight survives a restart."""
from __future__ import annotations

import base64
import pickle
import random
from dataclasses import dataclass, field, replace

from isekai_dm.bot import BotError
from isekai_dm.combat.board import BoardError, board_from_layout
from isekai_dm.combat.combatant import from_character, from_monster, sync_to_character
from isekai_dm.combat.encounter import Encounter
from isekai_dm.present.board_text import render_board_text
from isekai_dm.present.combat_explain import explain_initiative
from isekai_dm.srd import Srd
from isekai_dm.srd.loader import SrdLookupError

FORMAT = 1
ROUND_SECONDS = 120.0
EXTEND_SECONDS = 120.0
XP_PER_FIGHTER = {1: 75, 2: 150, 3: 225}     # house rule: the enemies' total XP per fighter, by the top level
LIGHT = {"bright": "bright", "dim": "dim", "dark": "darkness"}
MAX_PER_MONSTER = 8
LOST = "The fight was lost to a change in the world's rules; the story goes on."


class FightError(BotError):
    """A layout or action the engine refuses; the text says why."""


@dataclass
class Fight:
    party: str
    thread: str
    enc: Encounter
    fighters: dict[str, str]                 # player -> character name (its combatant id)
    reason: str = ""
    round: int = 1
    announced: bool = False                  # the round's prompt has been posted
    deadline: float = 0.0
    extended: bool = False
    plans: dict[str, list[dict]] = field(default_factory=dict)   # character name -> planned steps this round
    attacked: set[str] = field(default_factory=set)   # fighters who attacked or were attacked
    hurt: set[str] = field(default_factory=set)       # fighters who dealt or took damage

    @property
    def names(self) -> dict[str, str]:
        return {cid: c.name for cid, c in self.enc.combatants.items()}

    def player_of(self, name: str) -> str | None:
        return next((p for p, n in self.fighters.items() if n == name), None)

    def to_doc(self) -> dict:
        blob = base64.b64encode(pickle.dumps(self.enc)).decode("ascii")
        return {"format": FORMAT, "party": self.party, "thread": self.thread, "encounter": blob,
                "fighters": self.fighters, "reason": self.reason, "round": self.round,
                "announced": self.announced, "deadline": self.deadline,
                "extended": self.extended, "plans": self.plans, "attacked": sorted(self.attacked),
                "hurt": sorted(self.hurt)}

    @classmethod
    def from_doc(cls, doc: dict) -> Fight:
        if doc.get("format") != FORMAT:
            raise ValueError("Another fight format.")
        enc = pickle.loads(base64.b64decode(doc["encounter"]))
        return cls(doc["party"], doc["thread"], enc, doc["fighters"], doc["reason"], doc["round"], doc["announced"],
                   doc["deadline"], doc["extended"], doc["plans"], set(doc["attacked"]), set(doc["hurt"]))


def save_fight(store, server: str, fight: Fight) -> None:
    store.save_fight(server, fight.party, fight.to_doc())


def load_fight(store, server: str, party: str, now: float = 0.0) -> Fight | None:
    """The party's fight, or None. A fight that can't be loaded (the code changed under it) ends with a note."""
    doc = store.load_fight(server, party)
    if doc is None:
        return None
    try:
        return Fight.from_doc(doc)
    except Exception:  # noqa: BLE001 - any unpickling problem means the same thing: the fight is gone
        store.delete_fight(server, party)
        store.append_log(server, party, now, "note", "bot", LOST)
        return None


def _cr(value) -> float:
    return float(value)


def cr_cap(level: int) -> float:
    return max(0.25, level / 4)


def _present_fighters(store, server: str, party: dict, now: float, players=None) -> dict[str, str]:
    from isekai_dm.bot.sessions import HERE_WINDOW
    marks = party.get("here", {})
    out = {}
    for p in party["members"]:
        ch = store.character_of(server, p)
        here = p in players if players is not None else p in marks and now - marks[p] <= HERE_WINDOW
        if ch is not None and not ch.dead and here:
            out[p] = ch.name
    return out


def _terrain(spec_terrain) -> dict[str, list[str]]:
    """The tool sends [{"kind", "squares"}]; a dict of kind -> squares is taken too."""
    if isinstance(spec_terrain, dict):
        return spec_terrain
    out: dict[str, list[str]] = {}
    for t in spec_terrain or []:
        out.setdefault(str(t.get("kind")), []).extend(t.get("squares") or [])
    return out


def start_fight(srd: Srd, store, server: str, party_name: str, spec: dict, rng: random.Random,
                now: float, players=None) -> Fight:
    """Check the DM's layout against the rules and the budget, then roll initiative. Fighters are `players` (the
    session's) or, without it, the members marked here. Raises FightError."""
    if store.load_fight(server, party_name) is not None:
        raise FightError("A fight is already on.")
    party = store.load_party(server, party_name)
    if party is None:
        raise FightError(f"There's no party called {party_name}.")
    fighters = _present_fighters(store, server, party, now, players)
    if not fighters:
        raise FightError("No one in the party is here to fight.")
    characters = {p: store.character_of(server, p) for p in fighters}
    level = min(3, max(ch.level for ch in characters.values()))

    enemies, positions, xp = [], {}, 0
    for group in spec.get("enemies") or []:
        try:
            m = srd.monster(str(group.get("monster", "")))
        except SrdLookupError as e:
            raise FightError(str(e)) from e
        count, squares = group.get("count"), list(group.get("squares") or [])
        if not isinstance(count, int) or not 1 <= count <= MAX_PER_MONSTER:
            raise FightError(f"Between 1 and {MAX_PER_MONSTER} of each monster, not {count}.")
        if len(squares) != count:
            raise FightError(f"{count} {m['name']} need {count} squares; the layout gives {len(squares)}.")
        if _cr(m["challenge_rating"]) > cr_cap(level):
            raise FightError(f"A {m['name']} (CR {m['challenge_rating']}) is too strong for level {level}; "
                             f"the most is CR {cr_cap(level):g}.")
        taken = sum(1 for c in enemies if c.monster_index == m["index"])
        for i, sq in enumerate(squares, taken + 1):
            c = from_monster(srd, m["name"], combatant_id=f"{m['index']}-{i}")
            enemies.append(replace(c, name=f"{m['name']} {i}"))
            positions[c.id] = sq
        xp += m["xp"] * count
    if not enemies:
        raise FightError("A fight needs at least one enemy.")
    budget = XP_PER_FIGHTER[level] * len(fighters)
    if xp > budget:
        raise FightError(f"Those enemies are worth {xp} XP; {len(fighters)} level-{level} fighter(s) can face "
                         f"{budget} at most.")
    light = LIGHT.get(spec.get("light", "bright"))
    if light is None:
        raise FightError(f"Light is bright, dim or dark, not {spec.get('light')}.")
    party_side = [from_character(srd, characters[p], protected=True) for p in fighters]
    combatants = [*party_side, *enemies]
    layout = {"size": spec.get("size"), "terrain": _terrain(spec.get("terrain")), "positions": positions,
              "party_start": list(spec.get("party_start") or [])}
    try:
        board = board_from_layout(layout, combatants, ambient=light)
    except BoardError as e:
        raise FightError(str(e)) from e
    surprise = spec.get("surprise", "none")
    surprised = ({c.id for c in party_side} if surprise == "party"
                 else {c.id for c in enemies} if surprise == "enemies" else set())
    enc = Encounter(combatants, random.Random(rng.getrandbits(32)), surprised=frozenset(surprised), board=board)
    fight = Fight(party_name, party.get("thread") or "", enc, fighters, str(spec.get("reason", "")),
                  deadline=now + ROUND_SECONDS)
    save_fight(store, server, fight)
    return fight


# --- what the thread sees --------------------------------------------------------------------------
def board_text(fight: Fight, viewer: str | None = None) -> str:
    return "```\n" + render_board_text(fight.enc, fight.names, viewer) + "\n```"


def opening_text(fight: Fight) -> str:
    return (f"⚔️ A fight! {fight.reason}\nInitiative:\n{explain_initiative(fight.enc, fight.names)}\n"
            f"{board_text(fight)}")


def round_prompt(fight: Fight) -> str:
    return (f"Round {fight.round}. Post what you do, in any order: move, attack, cast, hide… (A message starting with "
            f"( is table talk.) The round plays out when everyone has posted, or <t:{int(fight.deadline)}:R>.")


def end_fight(store, server: str, fight: Fight) -> list[str]:
    """Write each fighter's HP and resources back to their character; knocked-out fighters wake at 1 HP. Returns
    the names of those who were knocked out."""
    knocked = []
    for player, name in fight.fighters.items():
        c = fight.enc.combatants[name]
        ch = sync_to_character(c)
        if c.hp <= 0 or c.knocked_out or "unconscious" in c.conditions:
            knocked.append(name)
            ch = replace(ch, current_hp=max(1, ch.current_hp))
        store.save_character(server, player, ch)
    store.delete_fight(server, fight.party)
    return knocked
