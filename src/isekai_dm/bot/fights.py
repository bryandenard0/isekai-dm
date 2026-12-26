"""Fights in a party's thread: setup from the DM's layout, storage, plans, rounds and the end. Pure over the store:
no Discord and no AI. The whole `Encounter` is pickled into the party's fight document after every change, so a
fight survives a restart."""
from __future__ import annotations

import base64
import logging
import pickle
import random
import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from isekai_dm.bot import BotError, sessions
from isekai_dm.combat import ActionError
from isekai_dm.combat.abilities import (
    NEXT_ATTACK,
    NEXT_SPELL,
    ON_HIT,
    change_attack,
    check_ability,
    check_timing,
    find_ability,
    fold,
    hide_lines,
    metamagic_of,
    run_ability,
    same_name,
)
from isekai_dm.combat.blessings import _names
from isekai_dm.combat.board import BoardError, board_from_layout, shortest_path
from isekai_dm.combat.boss import boss_moment, make_boss
from isekai_dm.combat.combatant import Combatant, from_character, from_monster, sync_to_character
from isekai_dm.combat.conditions import effective_speed
from isekai_dm.combat.encounter import Encounter
from isekai_dm.combat.grapple import one_handed, two_handed
from isekai_dm.combat.holding import ASLEEP, DROWSY, GROVELING, HYPNOTIZED, why_idle
from isekai_dm.combat.hound import HOUND, from_hound, has_hound, place_hound
from isekai_dm.combat.hp import check_revivify, revivify, stabilize
from isekai_dm.combat.item_use import find_usable, usable_items
from isekai_dm.combat.lasting import diamond_of
from isekai_dm.combat.reactions import start_reactions
from isekai_dm.combat.senpai import SENPAI, from_senpai, senpai_turn, stir
from isekai_dm.combat.tactics import attack_text, auto_opportunities, beast_attacks, enemy_turn
from isekai_dm.gifts.library import holds
from isekai_dm.gifts.tricks.hooks import FROZEN
from isekai_dm.present.board_text import render_board_text
from isekai_dm.present.combat_explain import explain_initiative
from isekai_dm.present.spell_explain import explain_spell
from isekai_dm.rules import gear
from isekai_dm.rules.character import Character
from isekai_dm.rules.features import free_cast, uses_left
from isekai_dm.rules.gear import weapon_in_hand
from isekai_dm.rules.gift_uses import gift_uses_left
from isekai_dm.rules.items import item_name
from isekai_dm.rules.quests import PAIR_XP, limits, protects
from isekai_dm.rules.raids import FOLLOWERS, boss_for, boss_numbers, boss_speed, followers
from isekai_dm.rules.spellcasting import SpellError, always_prepared, expend_slot, slots_left
from isekai_dm.rules.words import a_or_an
from isekai_dm.srd import Srd, load_srd
from isekai_dm.srd.loader import SrdLookupError
from isekai_dm.srd.spell_profiles import SpellProfile, spell_profile

FORMAT = 1
ROUND_SECONDS = 120.0
EXTEND_SECONDS = 120.0
XP_PER_FIGHTER = {1: 75, 2: 150, 3: 225, 4: 375, 5: 750}     # house rule: the enemies' total XP for each fighter, by their own level
LIGHT = {"bright": "bright", "dim": "dim", "dark": "darkness"}
MAX_PER_MONSTER = 8
REMIND_AT = 30.0             # a raid's round: seconds before its end when those without a plan are called
AWAY_AFTER = 2               # rounds missed in a row before a raid stops waiting for someone
BOSS, BOSS_BOARD = "boss", [12, 12]                   # a raid's boss, and the board it's fought on
LAST_STAND = 3               # rounds a Senpai fights on once every character is down
LOST = "The fight was lost to a change in the world's rules; the story goes on."
FIGHT_WON = "🏁 The fight is over: the party wins."
FIGHT_LOST = "🏁 The fight is over: the party falls."


log = logging.getLogger("isekai_dm.bot")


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
    saved: set[str] = field(default_factory=set)      # fighters who rolled a saving throw
    used: dict[str, list[str]] = field(default_factory=dict)     # fighter -> ability and reaction keys used
    hinted: dict[str, list[str]] = field(default_factory=dict)   # fighter -> abilities suggested this fight
    ready_at: float = 0.0    # after a command adds a step, the round waits until then for more steps
    building: dict[str, bool] = field(default_factory=dict)      # fighter -> they're building a turn with buttons, and
    #                          the round waits for End turn; True once the thread has heard of a plan of theirs
    notes: list[str] = field(default_factory=list)               # what happened as initiative was rolled (not saved)
    kind: str = "tutorial"   # tutorial: characters fall and wake, monsters die; tournament: everyone is knocked out;
    #                          duel: players against each other; practice: one player against a monster (/practice)
    duel: str | None = None  # the duel this fight belongs to; its id then stands where the party's name would
    practice: bool = False   # fresh copies fight, and the real characters never change
    last_stand: int = 0      # rounds the Senpai has ended as the only one of the party still up
    firm: bool = False       # a raid's: no more time, a reminder, and no waiting for those who have gone
    missed: dict[str, int] = field(default_factory=dict)         # fighter -> rounds in a row without a plan
    reminded: bool = False   # this round's reminder has been posted
    lost: bool = False       # a raid's: everyone fell and has rolled for their life; only the ending is left

    @property
    def secret(self) -> bool:
        """Players against each other: their plans are private, and what they type is only talk."""
        return (self.duel is not None or self.practice) and self.kind != "practice"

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
                "hurt": sorted(self.hurt), "saved": sorted(self.saved), "kind": self.kind, "used": self.used, "hinted": self.hinted,
                "ready_at": self.ready_at, "building": self.building, "duel": self.duel, "practice": self.practice,
                "last_stand": self.last_stand, "firm": self.firm, "missed": self.missed, "reminded": self.reminded,
                "lost": self.lost}

    @classmethod
    def from_doc(cls, doc: dict) -> Fight:
        if doc.get("format") != FORMAT:
            raise ValueError("Another fight format.")
        enc = pickle.loads(base64.b64decode(doc["encounter"]))
        return cls(doc["party"], doc["thread"], enc, doc["fighters"], doc["reason"], doc["round"], doc["announced"],
                   doc["deadline"], doc["extended"], doc["plans"], set(doc["attacked"]), set(doc["hurt"]),
                   saved=set(doc.get("saved", ())), used=doc.get("used", {}), hinted=doc.get("hinted", {}),
                   ready_at=doc.get("ready_at", 0.0), building=doc.get("building", {}), kind=doc.get("kind", "tutorial"),
                   duel=doc.get("duel"), practice=doc.get("practice", False), last_stand=doc.get("last_stand", 0),
                   firm=doc.get("firm", False), missed=doc.get("missed", {}), reminded=doc.get("reminded", False),
                   lost=doc.get("lost", False))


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


def fights_for(store, server: str, fighters: dict[str, str], party_name: str, player: str, duel: str | None = None) -> bool:
    """Whether this fight still has a say over the player's character: not once they have retired, or left the party
    (a duel needs no party)."""
    ch = store.character_of(server, player)
    if ch is None or fighters.get(player) != ch.name:
        return False
    party = None if duel else store.load_party(server, party_name)
    return duel is not None or (party is not None and player in party["members"])


def fighting(store, server: str, player: str) -> bool:
    """In a fight that will save their character, as it knows them, when it ends."""
    return any(not doc.get("practice") and _has_say(store, server, doc, player) for doc in store.fights(server))


def _has_say(store, server: str, doc: dict, player: str) -> bool:
    return fights_for(store, server, doc["fighters"], doc["party"], player, doc.get("duel"))


def to_the_death(store, server: str, player: str) -> bool:
    """In a fight to the death that is on. Until it is over nothing else may change the character."""
    return any(doc.get("duel") and not doc.get("practice") and _has_say(store, server, doc, player)
               for doc in store.fights(server))


def fight_of(store, server: str, player: str, now: float) -> Fight | None:
    """The fight this player is in: a duel that is on, else their party's."""
    docs = [doc for doc in store.fights(server) if player in doc["fighters"] and _has_say(store, server, doc, player)]
    doc = min(docs, key=lambda d: d.get("duel") is None, default=None)
    return load_fight(store, server, doc["party"], now) if doc else None


def step_out(store, server: str, player: str, party_name: str, now: float) -> None:
    """The player is leaving the party in the middle of its fight: their character is saved as it stands. Call it under
    the store's lock, just before they leave; from then on the fight has no say over them. Raises FightError."""
    fight = load_fight(store, server, party_name, now)
    if fight is None or fight.practice or not fights_for(store, server, fight.fighters, party_name, player):
        return
    c = fight.enc.combatants[fight.fighters[player]]
    if c.dead or fight.enc.dying(c) or (fight.firm and c.down):          # a raid's fallen share its fate
        raise FightError(f"{c.name} is {'dead' if c.dead else 'dying' if fight.enc.dying(c) else 'down'}. "
                         "Stay until the fight is over.")
    store.save_character(server, player, _as_the_fight_leaves(fight, c))


def drop_leavers(store, server: str, fight: Fight) -> None:
    """In a raid, those who have left walk off the board, so that the others don't wait for them, nor win or lose by
    them. The caller saves the fight."""
    for player, name in list(fight.fighters.items()) if fight.firm else []:
        if not fights_for(store, server, fight.fighters, fight.party, player):
            del fight.fighters[player]
            fight.plans.pop(name, None)
            fight.enc.leave(name)


def _as_the_fight_leaves(fight: Fight, c: Combatant) -> Character:
    """HP and everything used; anyone knocked out wakes at 1 HP. The dead stay dead: the core records it
    (bot/death.py)."""
    ch = replace(sync_to_character(c), hound=hound_after(fight.enc, c))
    return ch if c.dead or c.in_fight else replace(ch, current_hp=max(1, ch.current_hp))


def _cr(value) -> float:
    return float(value)


def full_budget(characters) -> int:
    """The most XP a campaign fight's enemies may be worth for these characters."""
    return sum(XP_PER_FIGHTER[min(ch.level, max(XP_PER_FIGHTER))] for ch in characters)


def cr_cap(level: int) -> float:
    return {4: 1, 5: 2}.get(level, max(0.25, level / 4))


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


# Two of these in one fight cost a party far more than their XP says (tests/test_caster_balance.py)
LONE_CASTERS = frozenset({"priest-acolyte", "dryad", "imp", "cultist-fanatic", "druid", "priest"})


def _check_casters(enemies: list[Combatant]) -> None:
    found = [c for c in enemies if c.monster_index in LONE_CASTERS]
    if len(found) > 1:
        raise FightError(f"Only one of these casters fits in a fight, not {len(found)}: Priest Acolyte, Dryad, Imp, "
                         "Cultist Fanatic, Druid or Priest. Give it guards that don't cast; Sprites, Dust Mephits and "
                         "Quasits may come in groups.")


def _check_alone(level: int, enemies: int, xp: int) -> None:
    """One newcomer and their Senpai: two enemies at the full budget beat most classes (tests/test_solo_balance.py)."""
    if level < 2 and enemies > 1:
        raise FightError(f"One player alone at level 1 can face only one enemy, not {enemies}.")
    if enemies > 2 or (enemies == 2 and xp > PAIR_XP):
        raise FightError(f"One player alone can face one enemy, or two worth {PAIR_XP} XP or less together; these "
                         f"{enemies} are worth {xp}.")


def start_fight(srd: Srd, store, server: str, party_name: str, spec: dict, rng: random.Random,
                now: float, players=None, kind: str = "tutorial") -> Fight:
    """Check the DM's layout against the rules and the budget, then roll initiative. Fighters are `players` (the
    session's) or, without it, the members marked here. Raises FightError."""
    with store.locked():                     # no one changes their gear while the fight copies it
        return _start_fight(srd, store, server, party_name, spec, rng, now, players, kind)


def _start_fight(srd: Srd, store, server: str, party_name: str, spec: dict, rng: random.Random, now: float, players,
                 kind: str) -> Fight:
    if store.load_fight(server, party_name) is not None:
        raise FightError("A fight is already on.")
    party = store.load_party(server, party_name)
    if party is None:
        raise FightError(f"There's no party called {party_name}.")
    fighters = _present_fighters(store, server, party, now, players)
    if not fighters:
        raise FightError("No one in the party is here to fight.")
    characters = {p: store.character_of(server, p) for p in fighters}
    level = min(max(XP_PER_FIGHTER), max(ch.level for ch in characters.values()))
    budget = full_budget(characters.values())
    quest = store.load_quest(server, party["quest"]) if party.get("quest") else None
    allowed = limits(quest, budget, len(fighters)) if quest else None
    if allowed:
        budget = allowed.budget
        if not allowed.fights:
            raise FightError("This quest has no more fights in it: the rest is decided another way.")
    from isekai_dm.bot.profiles import load_profile
    graduated = {p: bool(load_profile(store, server, characters[p].name).get("graduated")) for p in fighters}
    if kind == "tutorial" and any(graduated.values()):
        kind = "adventure"

    enemies, positions, xp = [], {}, 0
    for group in spec.get("enemies") or []:
        try:
            m = srd.monster(str(group.get("monster", "")))
        except SrdLookupError as e:
            raise FightError(str(e)) from e
        if m["index"] == HOUND:
            raise FightError(f"{m['name']} isn't an enemy.")
        count, squares = group.get("count"), list(group.get("squares") or [])
        if not isinstance(count, int) or not 1 <= count <= MAX_PER_MONSTER:
            raise FightError(f"Between 1 and {MAX_PER_MONSTER} of each monster, not {count}.")
        if len(squares) != count:
            raise FightError(f"{count} {m['name']} need {count} squares; the layout gives {len(squares)}.")
        if kind in ("tutorial", "adventure") and _cr(m["challenge_rating"]) > cr_cap(level):   # code builds tournament matches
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
    if allowed and allowed.enemies and len(enemies) > allowed.enemies:
        raise FightError("Someone alone can only face one enemy at a time." if allowed.enemies == 1 else
                         f"At most {allowed.enemies} enemies here, one for each raider, not {len(enemies)}.")
    if kind == "tutorial" and not quest and len(fighters) < sessions.FEWEST:
        _check_alone(level, len(enemies), xp)
    if kind in ("tutorial", "adventure") and xp > budget:
        raise FightError(f"Those enemies are worth {xp} XP; this party can face {budget} at most.")
    if kind in ("tutorial", "adventure"):
        _check_casters(enemies)
    light = LIGHT.get(spec.get("light", "bright"))
    if light is None:
        raise FightError(f"Light is bright, dim or dark, not {spec.get('light')}.")
    safe = bool(quest) and protects(quest)
    # Protection belongs to the character: only graduates can be dying, or die (Plan 10)
    party_side = [from_character(srd, characters[p], protected=safe or kind == "tournament" or not graduated[p]) for p in fighters]
    layout = {"size": spec.get("size"), "terrain": _terrain(spec.get("terrain")), "positions": positions,
              "party_start": list(spec.get("party_start") or [])}
    senpai = None
    if party.get("senpai") and kind != "tournament" and not all(graduated.values()):
        from isekai_dm.bot.senpai import title
        senpai = from_senpai(srd, party["senpai"]["monster"], title(party["senpai"]["name"]))
    surprise = spec.get("surprise", "none")
    surprised = ({c.id for c in party_side} | {SENPAI} if surprise == "party"
                 else {c.id for c in enemies} if surprise == "enemies" else set())
    fight = open_fight(srd, store, server, party_name, party.get("thread") or "", party_side, enemies, layout, light,
                       fighters, str(spec.get("reason", "")), rng, now, kind=kind, nonlethal=kind == "tournament",
                       surprised=surprised, senpai=senpai, firm=bool(quest) and quest["kind"] == "raid")
    store.update_session(server, party_name, lambda s: s.pop("shop", None))
    if quest:
        store.save_quest(server, {**quest, "fights": quest["fights"] + 1})
    return fight


def start_boss_fight(srd: Srd, store, server: str, party_name: str, spec: dict, rng: random.Random, now: float,
                     players=None) -> Fight:
    """A raid meets its boss. The DM's `spec` says where everyone stands; the monsters and their numbers are fixed by
    the raid's kind, levels and size. Raises FightError."""
    with store.locked():
        if store.load_fight(server, party_name) is not None:
            raise FightError("A fight is already on.")
        party = store.load_party(server, party_name) or {}
        quest = store.load_quest(server, party["quest"]) if party.get("quest") else None
        if quest is None or quest["kind"] != "raid":
            raise FightError("Only a raid has a boss.")
        if quest.get("boss_fight") == "won":      # one that was lost with an update may begin again
            raise FightError("The raid has already met its boss.")
        fighters = _present_fighters(store, server, party, now, players)
        if not fighters:
            raise FightError("No one in the raid is here to fight.")
        light = LIGHT.get(spec.get("light", "bright"))
        if light is None:
            raise FightError(f"Light is bright, dim or dark, not {spec.get('light')}.")
        characters = {p: store.character_of(server, p) for p in fighters}
        people = [from_character(srd, ch, protected=protects(quest)) for ch in characters.values()]
        uses, hp = boss_numbers(len(people))
        monster = boss_for(quest["boss"], [ch.level for ch in characters.values()])
        boss, quick = from_monster(srd, monster, combatant_id=BOSS), boss_speed(srd, monster)
        name, tough = quest["boss_name"], round(boss.max_hp * hp)
        if any(name.casefold() == c.name.casefold() for c in people):
            name = f"{name} the Boss"
        kind = FOLLOWERS[quest["boss"]]
        count = followers(srd, quest["boss"], full_budget(characters.values()), len(people))
        squares = list(spec.get("follower_squares") or [])[:count]
        if len(squares) < count:
            raise FightError(f"{count} {kind} need {count} squares; follower_squares gives {len(squares)}.")
        band = [from_monster(srd, kind, combatant_id=f"{srd.monster(kind)['index']}-{i}") for i in range(1, count + 1)]
        band = [replace(c, name=f"{kind} {i}") for i, c in enumerate(band, 1)]
        layout = {"size": BOSS_BOARD, "terrain": _terrain(spec.get("terrain")),
                  "positions": {BOSS: spec.get("boss_square"),
                                **{c.id: sq for c, sq in zip(band, squares, strict=True)}},
                  "party_start": list(spec.get("party_start") or [])}
        fight = open_fight(srd, store, server, party_name, party.get("thread") or "", people,
                           [replace(boss, name=name, max_hp=tough, hp=tough, speed=quick), *band], layout, light,
                           fighters, str(spec.get("reason", "")), rng, now, kind="adventure", nonlethal=False,
                           firm=True)
        make_boss(fight.enc, BOSS, uses)
        save_fight(store, server, fight)
        store.update_session(server, party_name, lambda s: s.pop("shop", None))
        store.save_quest(server, {**quest, "boss_fight": "on"})
        return fight


def open_fight(srd: Srd, store, server: str, key: str, thread: str, people: list[Combatant], enemies: list[Combatant],
               layout: dict, light: str, fighters: dict[str, str], reason: str, rng: random.Random, now: float, *,
               kind: str, nonlethal: bool, surprised=(), duel: str | None = None, practice: bool = False,
               senpai: Combatant | None = None, firm: bool = False) -> Fight:
    """Set the board, roll initiative and save the fight under `key`: a party's name, or a duel's id. `senpai` stands
    near the first of `people`, or sits it out if there's no room. Raises FightError."""
    combatants = [*people, *enemies]
    try:
        board = board_from_layout(layout, combatants, ambient=light)
    except BoardError as e:
        raise FightError(str(e)) from e
    for c in people:                         # each hound beside its owner
        if has_hound(c.character):
            dog = from_hound(srd, c.character, protected=c.protected, side=c.side)
            if any(dog.name.casefold() == x.name.casefold() for x in combatants):      # two owners, one name
                dog = replace(dog, name=f"{c.name}'s {dog.name}")
            if place_hound(board, combatants, c, dog):
                combatants.append(dog)
    if senpai is not None and place_hound(board, combatants, people[0], senpai):
        combatants.append(senpai)
    # Tutorial fights: the characters are protected (they fall, stable, and wake after the fight); monsters die.
    # Adventure fights (any graduate): graduates are dying at 0 HP; newcomers stay protected. Tournament matches
    # knock everyone out.
    enc = Encounter(combatants, random.Random(rng.getrandbits(32)), surprised=frozenset(surprised), board=board,
                    nonlethal=nonlethal)
    fight = Fight(key, thread, enc, dict(fighters), reason, deadline=now + ROUND_SECONDS, kind=kind, duel=duel,
                  practice=practice, firm=firm)
    from isekai_dm.bot.profiles import load_profile
    off = {n: load_profile(store, server, n).get("reactions_off", []) for n in fighters.values()}
    fight.notes = start_reactions(enc, srd, off)
    _note_reactions(fight)
    save_fight(store, server, fight)
    return fight


# --- what the thread sees --------------------------------------------------------------------------
def board_text(fight: Fight, viewer: str | None = None) -> str:
    return "```\n" + render_board_text(fight.enc, fight.names, viewer) + "\n```"


def waiting(fight: Fight) -> list[str]:
    """Fighters who can act and have no plan this round: they glow on the board."""
    return [n for n in planners(fight) if n not in fight.plans]


def board_image(fight: Fight, viewer: str | None = None, *, glow: bool = True, overlay=None,
                faces: dict[str, bytes] | None = None) -> bytes | None:
    """The board as a PNG, on painted ground where there is any, or None when Pillow isn't installed (the posts then use the text board)."""
    try:
        from isekai_dm.present.board_image import TILE_OF, render_board_image
        from isekai_dm.present.house_art import house
    except ImportError:
        return None
    tiles = {k: png for k in set(TILE_OF.values()) if (png := house(f"tile/{k}"))}
    return render_board_image(fight.enc, fight.names, viewer=viewer, waiting=waiting(fight) if glow else (),
                              overlay=overlay, faces=faces, tiles=tiles)


def opening_text(fight: Fight) -> str:
    """The fight's first post: the board comes with the round's prompt."""
    boss = getattr(fight.enc, "boss", None)
    rules = (f"\n👑 House rules for a raid's boss: {fight.enc.combatants[boss.id].name} also acts between your turns, "
             "can turn two failed saves into successes (Resolve), and has Hit Points to match the raid's size."
             if boss else "")
    return f"⚔️ A fight! {fight.reason}\nInitiative:\n{explain_initiative(fight.enc, fight.names)}{rules}" + "".join(
        f"\n{n}" for n in fight.notes)


def fight_note(fight: Fight) -> str:
    """For a story turn that comes while the fight is on (a session that opens in the middle of one)."""
    ours = {fight.enc.combatants[n].side for n in fight.fighters.values() if n in fight.enc.combatants}
    foes = [c.name for c in fight.enc.combatants.values() if c.side not in ours and c.in_fight]
    return (f"It is round {fight.round}, and the players are choosing their moves. Still up against them: "
            f"{_names(foes) if foes else 'nobody'}. The rules engine plays every move: show the moment as it stands, but "
            "don't narrate an attack, a wound or a death, and never say the fight is over.")


def round_prompt(fight: Fight) -> str:
    idle = [why for n in fight.fighters.values() if (why := why_idle(fight.enc.combatants[n]))]
    if idle and not planners(fight):
        return "\n".join([f"Round {fight.round}.", *idle, "Nobody can act, so the round plays out now."])
    senpai = fight.enc.combatants.get(SENPAI)
    if senpai is not None and senpai.in_fight and not planners(fight):
        return f"Round {fight.round}. {senpai.name} fights on alone. Nobody else can act, so the round plays out now."
    held = [c.name for c in (fight.enc.combatants[n] for n in fight.fighters.values())
            if why_idle(c) and GROVELING not in c.effects]
    if held:
        idle.append(f"{_names(held)} can still post a plan, in case someone frees them first.")
    if fight.firm and (gone := [n for n in planners(fight) if away(fight, n)]):
        idle.append(f"No one is waiting for {_names(gone)} any more; a plan brings them back.")
    if fight.secret:
        return "".join(f"{why}\n" for why in idle) + (
            f"Round {fight.round}. Plan in secret: /move, /attack, /cast, /ability, /item use and /do, or /plan in your own "
            "words. What you type here is only talk. The round plays out when everyone has a plan, or "
            f"<t:{int(fight.deadline)}:R>.")
    return "".join(f"{why}\n" for why in idle) + (f"Round {fight.round}. Post what you do, in any order: move, attack, cast, hide… (A message starting with "
            f"( is table talk.) The round plays out when everyone has posted, or <t:{int(fight.deadline)}:R>.")


def hound_after(enc: Encounter, owner: Combatant) -> dict | None:
    """The hound as the fight leaves it: with the HP it has left, awake again, or fallen."""
    before = owner.character.hound
    dog = next((c for c in enc.combatants.values() if c.owner == owner.id), None)
    if dog is None:
        return before
    fallen = dog.dead and not dog.left
    return {**before, "hp": 0 if fallen else max(1, dog.hp), "fallen": fallen}


def end_fight(store, server: str, fight: Fight,
              spoils: Callable[[dict[str, Character]], dict[str, Character]] | None = None) -> list[str]:
    """Write each fighter's HP and resources back to their character; knocked-out fighters wake at 1 HP. `spoils` adds
    what they won, to be saved with the rest. Returns the names of those who were knocked out."""
    with store.locked():
        return _end_fight(store, server, fight, spoils)


def _end_fight(store, server: str, fight: Fight, spoils) -> list[str]:
    knocked, after = [], {}
    if fight.practice:                       # the copies go, and nothing is written back
        store.delete_fight(server, fight.party)
        return [n for n in fight.fighters.values() if not fight.enc.combatants[n].in_fight]
    for player, name in fight.fighters.items():
        if not fights_for(store, server, fight.fighters, fight.party, player, fight.duel):
            continue
        c = fight.enc.combatants[name]
        if not c.dead and not c.in_fight:
            knocked.append(name)
        after[name] = _as_the_fight_leaves(fight, c)
    if spoils is not None:
        after = spoils(after)
    for name, ch in after.items():
        store.save_character(server, fight.player_of(name), ch)
    store.delete_fight(server, fight.party)
    return knocked


# --- plans -------------------------------------------------------------------------------------------
REVIVIFY = "revivify"
TABLE_TALK = "("
UNREADABLE = "I couldn't turn that into an action. Try again, or use /move and /attack."
OFFLINE = "The DM can't read plans right now. Use /move, /attack, /cast, /ability and /do."


def fighter_of(fight: Fight, player: str) -> Combatant:
    name = fight.fighters.get(player)
    if name is None:
        raise FightError("You're not in this fight.")
    c = fight.enc.combatants[name]
    if GROVELING in c.effects:               # nothing gives this turn back; anyone else held may be freed in time
        raise FightError(why_idle(c))
    if not c.in_fight:
        raise FightError(f"{c.name} is out of the fight for now.")
    return c


def _target(fight: Fight, text: str | None, *, side: str | None = None, me: Combatant | None = None) -> str:
    if not text:
        raise FightError("That needs a target.")
    want = text.strip().lower()
    if me is not None and want in ("me", "myself", "self"):
        return me.id
    for cid, c in fight.enc.combatants.items():
        if want in (cid.lower(), c.name.lower()) and c.id in fight.enc.board.positions:
            if side is not None and c.side != side:
                break
            return cid
    raise FightError(f"There's no {text} on the board.")


def _square(fight: Fight, text: str | None) -> str:
    try:
        return str(fight.enc.board.square(str(text or "")))
    except BoardError as e:
        raise FightError(str(e)) from e


def check_steps(fight: Fight, player: str, raw: list[dict]) -> list[dict]:
    """The steps as the engine will take them (targets as ids, squares checked). Raises FightError."""
    from isekai_dm.ai.fight_ai import MAX_STEPS, STEP_KINDS
    me = fighter_of(fight, player)
    ch, enc, srd = me.character, fight.enc, load_srd()
    if not raw:
        raise FightError(UNREADABLE)
    if len(raw) > MAX_STEPS:
        raise FightError(f"At most {MAX_STEPS} steps a turn.")
    out = []
    for step in raw:
        kind = step.get("kind")
        if kind == "attack" and _names_the_hound(enc, me, step.get("weapon")):       # "attack the goblin with Biscuit"
            kind, step = "ability", {"kind": "ability", "name": "hounds-bite", "target": step.get("target")}
        if kind not in STEP_KINDS:
            raise FightError(UNREADABLE)
        s = {"kind": kind}
        if kind == "move":
            s["square"] = _square(fight, step.get("square"))
        elif kind == "attack":
            s["target"] = _target(fight, step.get("target"))
            if step.get("square"):
                s["square"] = _square(fight, step.get("square"))     # a guess at a hidden target
            weapons = attack_names(fight, me, out)
            holding = _holding(me, out) and me.id not in enc.wild_forms
            weapon = step.get("weapon") or (one_handed(srd, me) if holding else weapons[0])
            found = next((w for w in weapons if w.lower() == weapon.lower()), None)
            if found is None and me.id not in enc.wild_forms:
                held = weapon_in_hand(srd, ch, weapon)              # "my longsword" is the Longsword +1 they hold
                found = held if held in weapons else None
            if found is None:
                raise FightError(f"{me.name} has no {weapon}. Weapons: {', '.join(weapons)}.")
            if holding and me.grappling and two_handed(srd, found):
                raise FightError(f"The {found} needs two hands, and {me.name} is holding "
                                 f"{fight.names[me.grappling]}. Let go first, or attack with the {one_handed(srd, me)}.")
            s["weapon"] = found
        elif kind == "cast":
            spells = castable(srd, ch)
            conc = enc.concentration.get(me.id)
            if conc is not None and conc.item_level is not None:       # a scroll's spell that strikes again
                spells.append(srd.spell(conc.spell)["name"])
            spell = next((x for x in spells if fold(x) == fold(step.get("spell") or "")), None)
            scroll = None if spell else _scroll_of(srd, me, step.get("spell"), out)
            if scroll is not None:
                out.append(_use_step(fight, me, {**step, "item": scroll}, out))
                continue
            if spell is None:
                raise FightError(f"{me.name} can't cast {step.get('spell')}."
                                 + (f" Spells: {', '.join(spells)}." if spells else ""))
            s["spell"] = spell
            if step.get("target"):
                s["target"] = _target(fight, step.get("target"))
            if step.get("square"):
                s["square"] = _square(fight, step.get("square"))
            if step.get("aim"):
                s["aim"] = str(step["aim"])
            slot = step.get("slot") or step.get("amount")
            level = srd.spell(spell)["level"]
            if slot is not None and level:
                if slot < level:
                    raise FightError(f"{spell} is a level {level} spell; it needs a slot of that level or higher.")
                if not slots_left(srd, ch).get(slot):
                    raise FightError(f"{me.name} has no level {slot} spell slots left.")
                s["slot"] = slot
        elif kind == "ability":
            try:
                s = check_ability(enc, srd, me, step, lambda t: _target(fight, t, me=me), out)
            except ActionError as e:
                raise FightError(str(e)) from e
        elif kind == "shove":
            s["target"] = _target(fight, step.get("target"))
            s["option"] = "prone" if fold(step.get("option") or "") in ("prone", "down", "knockdown") else "push"
        elif kind == "use":
            s = _use_step(fight, me, step, out)
        elif kind in ("search", "help", "grapple"):
            s["target"] = _target(fight, step.get("target"))
        if kind in ("attack", *GRIPS) and enc.combatants[s["target"]].owner == me.id:
            raise FightError(f"{enc.combatants[s['target']].name} is your own hound.")
        try:
            spare_allies(fight, srd, me, s, moved=any(x["kind"] == "move" for x in out))
        except ActionError as e:
            raise FightError(str(e)) from e
        out.append(s)
    try:
        check_timing(srd, ch, out)
    except ActionError as e:
        raise FightError(str(e)) from e
    return out


KIND_TO_ALLIES = {"bardic-inspiration", "divine-spark", "preserve-life", "lay-on-hands", "healing-hands", "careful",
                  "gift"}           # a Gift checks for itself whom it works on
KIND_SPELLS = {"calm-emotions", "magic-circle", "zone-of-truth", "enlarge-reduce", "levitate", "sanctuary",
               "detect-thoughts", "wind-wall"}       # they ask for a save, but friends cast them on friends
CURSES = {"hex", "hunters-mark", "bestow-curse", "heat-metal", "phantasmal-force", "ensnaring-strike"}


def _harmful(p: SpellProfile) -> bool:
    return p.index in CURSES or (p.kind in ("attack", "save", "auto_damage") and p.index not in KIND_SPELLS)


def _is_missiles(srd: Srd, me: Combatant, item_id: str) -> bool:
    return any(i.id == item_id and i.key == gear.MISSILES for i in gear.items_of(srd, me.character))


def spare_allies(fight: Fight, srd: Srd, me: Combatant, s: dict, *, moved: bool = False) -> None:
    """Raise ActionError for a step that would turn on an ally: a harmful one aimed at them, or a harmful area that
    catches them and no enemy. `moved`: the plan moves first, so where an area lands isn't known yet. Duelists have no
    allies, so nothing is refused there."""
    enc, k = fight.enc, s["kind"]
    t = enc.combatants.get(s.get("target") or "")
    p = spell_profile(srd, s["spell"]) if s.get("spell") else None
    hostile = (k in ("attack", "grapple") or (k == "shove" and s.get("option") == "prone")
               or (k == "ability" and (s["name"] not in KIND_TO_ALLIES or s.get("option") in ("harm", "necrotic")))
               or (p is not None and _harmful(p)) or (k == "use" and _is_missiles(srd, me, s["item"])))
    if hostile and t is not None and t.side == me.side and t.id != me.id:
        raise ActionError(f"{fight.names[t.id]} is your ally. To fight a friend, use /duel.")
    if p is None or p.area is None or p.of_choice or not _harmful(p) or moved:
        return
    try:
        squares, origin, aim = enc._place_area(srd, me, p, at=s.get("square"), aim=s.get("aim"))
    except (SpellError, BoardError):
        return                                     # the spell itself says what's wrong
    caught = [enc.combatants[c] for c in enc._area_catch(me, p, squares, origin, aim).caught]
    friends = [c for c in caught if c.side == me.side and c.id != me.id]
    heard = enc.known.get(me.side, {}).values()
    if friends and not any(c.side != me.side and not enc._hidden_from(me, c) for c in caught) \
            and not any(sq in squares for sq in heard):
        raise ActionError(f"That would catch {' and '.join(fight.names[c.id] for c in friends)} and no enemy. "
                          "To fight a friend, use /duel.")


def _scroll_of(srd: Srd, me: Combatant, spell: str | None, before: list[dict]) -> str | None:
    """The id of a scroll of this spell, for a "cast" step whose spell isn't one of the character's own."""
    gone = {x["item"] for x in before if x.get("one_use")}
    return next((i.id for i in usable_items(srd, me.character) if i.spell and i.id not in gone
                 and fold(srd.spell(i.spell)["name"]) == fold(spell or "")), None)


def _use_step(fight: Fight, me: Combatant, step: dict, before: list[dict]) -> dict:
    srd = load_srd()
    try:
        item = find_usable(srd, me, step.get("item") or "item", {x["item"] for x in before if x.get("one_use")})
    except ActionError as e:
        raise FightError(str(e)) from e
    s = {"kind": "use", "item": item.id, "name": item_name(srd, item)}
    if item.magic.consumable:
        s["one_use"] = True
    if step.get("target"):
        s["target"] = _target(fight, step.get("target"), me=me)
    if item.spell:
        s["spell"] = srd.spell(item.spell)["name"]
        if step.get("square"):
            s["square"] = _square(fight, step.get("square"))
        if step.get("aim"):
            s["aim"] = str(step["aim"])
    elif step.get("amount"):
        s["amount"] = step["amount"]
    return s


def _names_the_hound(enc: Encounter, me: Combatant, weapon: str | None) -> bool:
    dog = next((c for c in enc.combatants.values() if c.owner == me.id), None)
    if not weapon or dog is None or fold(weapon) in {fold(w) for w in me.character.weapons} | {"unarmedstrike"}:
        return False                                   # a real weapon's name comes first
    return any(same_name(weapon, n) for n in (dog.name, me.character.hound["name"], "hound", "hound's bite"))


def attack_names(fight: Fight, me: Combatant, before: list[dict]) -> list[str]:
    """What this fighter can attack with after the plan's earlier steps: a Beast's attacks in Wild Shape, else the
    weapons carried and an Unarmed Strike."""
    srd = load_srd()
    form = fight.enc.wild_forms.get(me.id)
    beast = form.beast if form else None
    for s in before:
        if s.get("name") == "wild-shape":
            beast = next(f for f in me.character.wild_forms if srd.monster(f)["name"] == s["option"])
        elif s.get("name") == "leave-wild-shape":
            beast = None
    if beast:
        return beast_attacks(srd, beast)
    grabs = ["Improvised Weapon"] if "pugilist-fisticuffs" in me.features else []
    return [*me.character.weapons, "Unarmed Strike", *grabs]


def castable(srd: Srd, ch) -> list[str]:
    """The names of the spells this character can cast in a fight (Divine Smite is an ability, after a hit)."""
    known = dict.fromkeys([*ch.cantrips, *ch.prepared_spells, *always_prepared(srd, ch)])
    return [srd.spell(x)["name"] for x in known if x != "divine-smite"]


PLAIN = {"escape": "break free", "release": "let go"}
GRIPS = ("grapple", "shove")            # they take the place of an attack


def plan_text(fight: Fight, steps: list[dict]) -> str:
    names = fight.names
    parts = []
    for s in steps:
        k = s["kind"]
        if k == "move":
            parts.append(f"move to {s['square']}")
        elif k == "attack":
            parts.append(f"attack {names[s['target']]} with the {s['weapon']}")
        elif k == "cast":
            at = names.get(s.get("target", ""), s.get("square") or s.get("aim") or "")
            parts.append(f"cast {s['spell']}" + (f" at {at}" if at else "")
                         + (f" with a level {s['slot']} slot" if s.get("slot") else ""))
        elif k == "ability":
            parts.append(ability_text(s, names))
        elif k == "use":
            parts.append(use_text(s, names))
        elif k == "shove":
            name = names[s["target"]]
            parts.append(f"knock {name} down" if s["option"] == "prone" else f"shove {name} back")
        elif k in PLAIN:
            parts.append(PLAIN[k])
        elif k in ("search", "help", "grapple"):
            parts.append(f"{k} {names[s['target']]}")
        else:
            parts.append(k)
    return ", then ".join(parts)


def plan_tree(fight: Fight, steps: list[dict]) -> str:
    """The turn as a branch that grows by a step at a time."""
    return "\n".join(f"{chr(0x2003) * n}└ {plan_text(fight, [s])}" for n, s in enumerate(steps))


def ability_text(s: dict, names: dict[str, str]) -> str:
    extra = " ".join(str(s[k]) for k in ("option", "amount") if s.get(k))
    return (s.get("label") or ability_name(s["name"])) + (f" ({extra})" if extra else "") + (f" on {names[s['target']]}" if s.get("target") else "")


def use_text(s: dict, names: dict[str, str]) -> str:
    who = names.get(s.get("target") or "")
    if s["name"].startswith("Potion"):
        return f"give {who} {a_or_an(s['name'])}" if who else f"drink {a_or_an(s['name'])}"
    if s.get("spell"):
        at = who or s.get("square") or s.get("aim")
        return f"read a {s['name']}" + (f" at {at}" if at else "")
    n = s.get("amount")
    return (f"use the {s['name']}" + (f" on {who}" if who else "")
            + (f" with {n} charge{'' if n == 1 else 's'}" if n else ""))


def disengages(s: dict) -> bool:
    """Whether this step lets the fighter leave reach safely."""
    return (s["kind"] == "disengage" or s.get("name") == "patient-defense"
            or (s.get("name"), s.get("option")) in (("cunning-action", "disengage"), ("step-of-the-wind", "focus"),
                                                       ("stick-and-move", "disengage"))
            or s.get("label") == "Wall Walker")


def warning(fight: Fight, srd: Srd, player: str, steps: list[dict]) -> str:
    """The opportunity-attack warning for the plan's first move, as the board stands now."""
    enc = fight.enc
    me = fighter_of(fight, player)
    kinds = [s["kind"] for s in steps]
    move = next((i for i, k in enumerate(kinds) if k == "move"), None)
    if move is None or any(disengages(s) for s in steps[:move]):
        return ""
    board = enc.board
    found = shortest_path(board, board.positions[me.id], board.square(steps[move]["square"]),
                          blocked=enc._enemy_squares(me))
    if found is None:
        return ""
    saved = enc.turns[me.id].disengaged
    enc.turns[me.id].disengaged = False
    shift = "fighter-tactical-shift" in me.features and any(s.get("name") == "second-wind" for s in steps[:move])
    free = effective_speed(me, me.speed) // 2 if shift else 0
    provoked = enc._provocations(srd, me, board.positions[me.id], found[1], free)
    enc.turns[me.id].disengaged = saved
    if not provoked:
        return ""
    names = " and ".join(f"{enc.combatants[cid].name}'s" for _, cid in provoked)
    return (f"⚠️ Moving out of {names} reach provokes an opportunity attack. Add disengage to your plan to avoid "
            "it.")


def set_plan(store, server: str, fight: Fight, player: str, steps: list[dict]) -> None:
    """A newer plan replaces the older one until the round plays out."""
    fight.plans[fight.fighters[player]] = steps
    fight.missed.pop(fight.fighters[player], None)
    save_fight(store, server, fight)


def add_step(store, server: str, fight: Fight, player: str, step: dict, ready_at: float = 0.0) -> list[dict]:
    """A slash command adds one step to the player's plan this round, which waits until `ready_at` for more."""
    name = fight.fighters[player]
    plan = [*fight.plans.get(name, []), step]
    if step["kind"] == "ability":
        plan = _in_place(fighter_of(fight, player), plan)
    steps = check_steps(fight, player, plan)
    fight.ready_at = max(fight.ready_at, ready_at)
    set_plan(store, server, fight, player, steps)
    return steps


def _in_place(me: Combatant, plan: list[dict]) -> list[dict]:
    """An ability added last, moved in front of the attack or spell it changes when that is already planned."""
    *plan, step = plan
    try:
        timing = find_ability(load_srd(), me.character, step.get("name") or "").timing
    except ActionError:
        return [*plan, step]                 # check_steps explains
    kind = {NEXT_ATTACK: "attack", NEXT_SPELL: "cast"}.get(timing)
    at = next((i for i in reversed(range(len(plan))) if plan[i]["kind"] == kind), len(plan))
    return [*plan[:at], step, *plan[at:]]


def plan_digest(steps: list[dict]) -> str:
    """A short fingerprint of a plan, so a button pressed after the plan changed can tell."""
    import hashlib
    import json
    return hashlib.sha1(json.dumps(steps, sort_keys=True).encode()).hexdigest()[:6]


def disengage_first(steps: list[dict]) -> list[dict]:
    """The plan with a Disengage before its first move."""
    move = next(i for i, s in enumerate(steps) if s["kind"] == "move")
    return [*steps[:move], {"kind": "disengage"}, *steps[move:]]


def echo(fight: Fight, srd: Srd, player: str, steps: list[dict]) -> str:
    name = fight.fighters[player]
    text = f"📝 {name}: {plan_text(fight, steps)}."
    warn = warning(fight, srd, player, steps)
    return f"{text}\n{warn}" if warn else text


def fighter_line(c: Combatant) -> str:
    """A fighter as the narrator hears of them: asleep or held isn't down."""
    from isekai_dm.present.board_text import state_words
    return f"{c.name}: {c.hp}/{c.max_hp} HP" + (" (down)" if c.down else state_words(c))


# --- the round timer ---------------------------------------------------------------------------------
ALREADY_EXTENDED = "Someone already asked for more time this round."


def can_plan(fight: Fight, name: str) -> bool:
    """In the fight, and able to act: the round waits for these."""
    c = fight.enc.combatants[name]
    return c.conscious and why_idle(c) is None


def planners(fight: Fight) -> list[str]:
    return [n for n in fight.fighters.values() if can_plan(fight, n)]


def round_due(fight: Fight, now: float) -> bool:
    """Once the prompt is up: every fighter who can act has a plan, or the deadline has passed."""
    if not fight.announced:
        return False
    return now >= fight.deadline or (now >= fight.ready_at and everyone_planned(fight))


def everyone_planned(fight: Fight) -> bool:
    """A raid waits only for those who are still there; if that is no one, the deadline ends the round."""
    able = planners(fight)
    there = [n for n in able if not away(fight, n)]
    return (bool(there) or not able) and all(n in fight.plans and n not in fight.building for n in there)


def away(fight: Fight, name: str) -> bool:
    return fight.firm and fight.missed.get(name, 0) >= AWAY_AFTER


def abandoned(fight: Fight) -> bool:
    """Everyone still up in a raid's fight has been away for rounds, and this one has run out as well."""
    able = planners(fight)
    return not fight.lost and bool(able) and all(away(fight, n) and n not in fight.plans for n in able)


def to_remind(fight: Fight, now: float) -> list[str]:
    """The players to call before a raid's round ends without them: once a round, and only those who can still plan."""
    if not fight.firm or not fight.announced or fight.reminded or not 0 < fight.deadline - now <= REMIND_AT:
        return []
    names = {n for n in planners(fight) if n not in fight.plans}
    return [p for p, n in fight.fighters.items() if n in names]


def extend(store, server: str, fight: Fight, player: str) -> str:
    """Need more time: once per round, by any fighter; 2 more minutes."""
    if player not in fight.fighters:
        raise FightError("Only the fighters can ask for more time.")
    if fight.firm:
        raise FightError("A raid's rounds don't wait.")
    if fight.extended:
        raise FightError(ALREADY_EXTENDED)
    fight.extended = True
    fight.deadline += EXTEND_SECONDS
    save_fight(store, server, fight)
    return f"⏳ {fight.fighters[player]} asked for more time: {EXTEND_SECONDS / 60:.0f} more minutes."


def fill_timeouts(fight: Fight) -> list[str]:
    """A fighter with no plan when the round plays out hesitates and Dodges."""
    lines = []
    for name in planners(fight):
        if name not in fight.plans:
            fight.plans[name] = [{"kind": "dodge"}]
            fight.missed[name] = fight.missed.get(name, 0) + 1
            lines.append(f"⌛ {name} hesitates and takes the Dodge action.")
    return lines


# --- playing out a round -----------------------------------------------------------------------------
@dataclass
class RoundResult:
    lines: list[str]
    private: dict[str, str]          # player -> their fighter, still hidden: they get their own board
    over: str | None                 # "party" | "enemy" when a side has won
    dying: list[str] = field(default_factory=list)   # graduates at 0 HP and rolling death saves


def cast_targets(enc: Encounter, srd: Srd, me: Combatant, s: dict) -> list[str] | None:
    """Who a planned spell is for: the target named, and for a group heal the most hurt allies in range as well."""
    named = [s["target"]] if s.get("target") else []
    p = spell_profile(srd, s["spell"])
    if p.kind == "heal" and (p.max_targets or 1) > 1:
        hurt = [c for c in enc.combatants.values()
                if c.side == me.side and not c.dead and c.hp < c.max_hp and c.id not in named
                and enc.board.distance_between(me.id, c.id) <= (p.range_ft or 0)
                and (c.id == me.id or enc._cover(me, c).level != "total")]
        named += [c.id for c in sorted(hurt, key=lambda c: (c.hp / c.max_hp, c.name))]
        if not named:
            raise ActionError("No one in range is hurt.")
        return named[:p.max_targets]
    if p.index == "bless" and named and enc.combatants[named[0]].side == me.side:      # a step names one: the rest go near
        most = enc._boon_targets(me, p, [], s.get("slot") or p.level)
        return [*named, *(n for n in most if n not in named)][:max(len(most), 1)]
    return named or None


def _step(fight: Fight, srd: Srd, me: Combatant, s: dict, changes: list[dict] | None = None) -> list[str]:
    """One step through the engine; its refusals propagate with the reason. `changes`: planned abilities that wait for
    the next attack or spell; the ones used here are taken off it."""
    changes = [] if changes is None else changes
    enc, names = fight.enc, fight.names
    spare_allies(fight, srd, me, s)                    # people have moved since the plan was made
    k = s["kind"]
    if k == "move":
        r = enc.move(srd, s["square"], confirm=True)
        lines = list(r.notes)
        if me.id in enc.hide_totals:          # still hidden after the move: the thread doesn't learn where
            lines = [f"🏃 {me.name} moves, unseen." if line.startswith("🏃") else line for line in lines]
        for a in r.attacks:
            lines += attack_text(enc, a)
            fight.attacked.add(me.id)
            if a.damage and a.damage.taken:
                fight.hurt.add(me.id)
        return lines
    if k == "attack":
        flags, used, refused = change_attack(enc, srd, me, s["weapon"], changes, s["target"])
        before = gift_uses_left(me.character) if flags.get("gift") else None
        a = enc.attack(srd, s["target"], s["weapon"], at=s.get("square"), **flags)
        if before is not None and gift_uses_left(me.character) == before:       # it wasn't needed: the next attack may
            used = [x for x in used if x["name"] != "gift"]
        _spent(fight, me, changes, used)
        fight.attacked.add(me.id)
        if a.damage and a.damage.taken:
            fight.hurt.add(me.id)
        lines = [f"⛔ {me.name} can't use {ability_text(x, names)}: {why}" for x, why in refused]
        for x, _ in refused:
            changes.remove(x)
        return lines + attack_text(enc, a)
    if k == "cast":
        _, resource = free_cast(srd, me.character, srd.spell(s["spell"])["index"]) or ("", "")     # pays before a slot
        free = bool(resource) and not s.get("slot") and uses_left(srd, me.character).get(resource, 0) > 0
        meta = metamagic_of(changes, s)
        r = enc.cast(srd, s["spell"], targets=cast_targets(enc, srd, me, s), at=s.get("square"),
                     aim=s.get("aim"), slot_level=s.get("slot"), free=free, metamagic=meta or None)
        _spent(fight, me, changes, [x for x in changes if x["name"] in meta])
        if free and resource == "favored-enemy":
            _tried(fight, me.id, "move-hunters-mark")          # the same feature: Favored Enemy
        if any(o.damage and o.damage.taken for o in r.outcomes):
            fight.hurt.add(me.id)
        if any(o.hit is not None for o in r.outcomes):
            fight.attacked.add(me.id)
        return [f"✨ {me.name} casts {s['spell']}.", explain_spell(r, names)]
    if k == "use":
        r = enc.use_item(srd, s["item"], target=s.get("target"), amount=s.get("amount"), at=s.get("square"),
                         aim=s.get("aim"), targets=cast_targets(enc, srd, me, s) if s.get("spell") else None)
        if r.spell is None:
            return [r.line, *r.notes]
        if any(o.damage and o.damage.taken for o in r.spell.outcomes):
            fight.hurt.add(me.id)
        if any(o.hit is not None for o in r.spell.outcomes):
            fight.attacked.add(me.id)
        return [r.line, *r.notes, explain_spell(r.spell, names)]
    if k == "dash":
        enc.dash()
        return [f"💨 {me.name} dashes."]
    if k == "disengage":
        enc.disengage()
        return [f"🦶 {me.name} disengages."]
    if k == "dodge":
        enc.dodge()
        return [f"🛡️ {me.name} takes the Dodge action."]
    if k == "hide":
        return hide_lines(enc, me, enc.hide(srd))
    if k == "ability":
        a = find_ability(srd, me.character, s["name"])
        if a.timing in (NEXT_ATTACK, NEXT_SPELL):
            changes.append(s)
            return []
        foes = [c for c in enc.combatants.values() if c.side != me.side]
        hp = sum(c.hp for c in foes)
        lines = run_ability(enc, srd, s)
        if not any(line.endswith("so nothing was spent.") for line in lines):
            _spent(fight, me, [s], [s])
        else:
            fight.hinted.setdefault(me.id, []).append(a.key)       # they know it: no hint for it
        dog = enc.hound_of(me.id)
        mine = (me.name, dog.name) if dog is not None else (me.name,)
        if any(line.startswith(f"⚔️ {n} attacks ") for n in mine for line in lines):
            fight.attacked.add(me.id)
        if sum(c.hp for c in foes) < hp:
            fight.hurt.add(me.id)
        return lines
    if k == "search":
        r = enc.search(srd, s["target"])
        found = "and finds them" if r.success else "but finds no one"
        return [*r.notes, f"🔎 {me.name} searches for {names[s['target']]} (Perception {r.total}) {found}."]
    if k in GRIPS:
        fight.attacked.add(me.id)
        return enc.grapple(srd, s["target"]) if k == "grapple" else enc.shove(srd, s["target"], s["option"])
    if k == "escape" and not enc.grapplers_of(me.id) and enc._vines_on(me) is None:
        return [f"🌿 {me.name} is already free."]            # it ended before their turn; the action isn't spent
    if k == "escape":
        return enc.escape_grapple(srd)[1]
    if k == "release":
        return [enc.let_go()]
    if k == "help" and s["target"] != me.id and enc.combatants[s["target"]].side == me.side and \
            enc.combatants[s["target"]].effects & {ASLEEP, DROWSY, HYPNOTIZED}:
        return [enc.shake_awake(s["target"])]
    if k == "help":
        if enc.combatants[s["target"]].side == me.side:      # a dying ally: the Help action with Medicine
            _result, note = enc.stabilize_ally(s["target"])
            return [f"🩹 {note}"]
        enc.help_attack(s["target"])
        return [f"🤝 {me.name} helps against {names[s['target']]}."]
    raise ActionError(f"{k} isn't an action.")


def ability_name(key: str) -> str:
    from isekai_dm.combat.abilities import ABILITY_NAMES
    return ABILITY_NAMES.get(key, key)


def _spent(fight: Fight, me: Combatant, changes: list[dict], used: list[dict]) -> None:
    """Take the used changes off the list and remember what this fighter has tried."""
    for s in used:
        if s in changes:
            changes.remove(s)
        _tried(fight, me.id, s["name"])


def _tried(fight: Fight, name: str, key: str) -> None:
    mine = fight.used.setdefault(name, [])
    if key not in mine:
        mine.append(key)


def _note_reactions(fight: Fight) -> None:
    for name, key in getattr(fight.enc, "reacted", ()):
        _tried(fight, name, key)
    fight.enc.reacted = []


def _fighter_turn(fight: Fight, srd: Srd, me: Combatant, gripped: str | None = None) -> list[str]:
    """`gripped`: whom they held as the turn began. That grip may have felled them already (Bone Bender)."""
    if GROVELING in me.effects:             # the turn's opening lines said so
        return []
    if why_idle(me):
        return [why_idle(me)]
    lines = fight.enc.stand_up()
    if me.name not in fight.plans:          # freed since the round began
        fight.enc.dodge()
        return [*lines, f"🛡️ {me.name} comes to and takes the Dodge action."]
    changes: list[dict] = []
    swing: dict | None = None            # the attack whose extra attack the plan leaves to the engine
    plan = _this_turn(fight, me, fight.plans.get(me.id, []))
    for i, s in enumerate(plan):
        if swing is not None and not (_waits_for_hit(srd, me, s) and _landed(fight, me)):
            lines += _extra_attacks(fight, srd, me, swing, changes)
            swing = None
        if not me.conscious or why_idle(me):
            break
        if s["kind"] == "attack":
            s = _still_standing(fight, srd, me, s, plan[:i], gripped)
            if s is None:
                continue
            if s["target"] == gripped and fight.enc.combatants[gripped].down:
                lines.append(_refusal(fight, me, s, f"{fight.names[s['target']]} is already down."))
                continue
        target = fight.enc.combatants.get(s["target"]) if isinstance(s.get("target"), str) else None
        if target is not None and target.left:
            lines.append(_refusal(fight, me, s, f"{target.name} has left the fight."))
            continue
        try:
            lines += _step(fight, srd, me, s, changes)
        except (ActionError, BoardError, SpellError, SrdLookupError) as e:
            lines.append(_refusal(fight, me, s, str(e)))
        except (ValueError, LookupError):
            log.exception("A step failed in %s's fight: %s", fight.party, s)
            lines.append(_refusal(fight, me, s, "something went wrong."))
        else:
            if s["kind"] == "attack" and fight.enc.turns[me.id].extra_attacks > _attacks_ahead(plan[i + 1:]):
                swing = s
        if (s["kind"] in GRIPS or s.get("name") == "hounds-bite") and fight.enc.turns[me.id].extra_attacks > _attacks_ahead(plan[i + 1:]):
            swing = {"kind": "attack", "target": s["target"], "weapon": one_handed(srd, me)}
        lines += _opportunities(fight, srd)
    return lines + (_extra_attacks(fight, srd, me, swing, changes) if swing is not None else [])


def _this_turn(fight: Fight, me: Combatant, plan: list[dict]) -> list[dict]:
    """Stopped Clock: what the plan says after it belongs to the extra turn."""
    if not holds(me.character, "stopped-clock"):
        return plan
    cut = next((i + 1 for i, s in enumerate(plan) if s.get("name") == "gift"), None)
    if cut is None:
        return plan
    return plan[cut:] if FROZEN in me.effects else plan[:cut]


def _opportunities(fight: Fight, srd: Srd) -> list[str]:
    try:
        return auto_opportunities(fight.enc, srd)
    except (ValueError, LookupError):
        log.exception("An opportunity attack failed in %s's fight", fight.party)
        return []


# --- Extra Attack: a plan with one attack still makes both ------------------------------------------------------
def _attacks_ahead(steps: list[dict]) -> int:
    """Attacks the plan still makes with the action already taken (Action Surge starts a new one)."""
    n = 0
    for s in steps:
        if s.get("name") == "action-surge":
            break
        n += s["kind"] in ("attack", *GRIPS) or s.get("name") == "hounds-bite"
    return n


def _holding(me: Combatant, before: list[dict]) -> bool:
    """Whether the fighter has, or is about to have, someone in their grip after the plan's earlier steps."""
    grip = me.grappling is not None
    for s in before:
        grip = s["kind"] == "grapple" or (grip and s["kind"] != "release")
    return grip


def _waits_for_hit(srd: Srd, me: Combatant, s: dict) -> bool:
    return s["kind"] == "ability" and find_ability(srd, me.character, s["name"]).timing == ON_HIT


def _landed(fight: Fight, me: Combatant) -> bool:
    """The latest attack hit, and its target is still up."""
    last = fight.enc._turn_attacks.get(me.id, [])[-1:]
    return bool(last) and last[0][2] and not fight.enc.combatants[last[0][0]].down


def next_target(enc, srd: Srd, me: Combatant, weapon: str, last: str) -> str | None:
    """Whom an extra attack goes to: the same target while it's up, else the nearest foe the weapon can reach from
    here (then the most hurt), leaving alone those a blow would wake or free. None: no one."""
    def reachable(c: Combatant) -> bool:
        if c.side == me.side or c.down or enc._hidden_from(me, c):
            return False
        if c.id != last and (not c.conscious or HYPNOTIZED in c.effects or c.id in enc.turned):
            return False
        try:
            enc._geometry(srd, me, c, weapon, None)
        except (ActionError, BoardError):
            return False
        return True
    foes = [c for c in enc.combatants.values() if reachable(c)]
    if not foes:
        return None
    return min(foes, key=lambda c: (c.id != last, enc.board.distance_between(me.id, c.id), c.hp, c.name)).id


def _extra_attacks(fight: Fight, srd: Srd, me: Combatant, s: dict, changes: list[dict]) -> list[str]:
    lines: list[str] = []
    while me.conscious and fight.enc.turns[me.id].extra_attacks > 0:
        target = next_target(fight.enc, srd, me, s["weapon"], s["target"])
        if target is None:
            break
        try:
            lines += _step(fight, srd, me, {"kind": "attack", "target": target, "weapon": s["weapon"]}, changes)
        except (ValueError, LookupError):               # nothing the player asked for: no refusal to show
            break
        lines += _opportunities(fight, srd)
    return lines


def _still_standing(fight: Fight, srd: Srd, me: Combatant, s: dict, before: list[dict],
                    gripped: str | None) -> dict | None:
    """A planned attack on a foe this turn's own grip or first attack felled goes to the next one in reach. With none,
    a second attack is let go (None) and a first one comes back as it is."""
    enc = fight.enc
    second = (enc.turns[me.id].extra_attacks > 0
              and any(x["kind"] == "attack" and x["target"] == s["target"] for x in before))
    if not enc.combatants[s["target"]].down or not (second or s["target"] == gripped):
        return s
    target = next_target(enc, srd, me, s["weapon"], s["target"])
    if target is None:
        return None if second else s
    return {"kind": "attack", "target": target, "weapon": s["weapon"]}


def _refusal(fight: Fight, me: Combatant, s: dict, why: str) -> str:
    use = "use " if s["kind"] == "ability" else ""
    return f"⛔ {me.name} can't {use}{plan_text(fight, [s])}: {why}"


def _enemy_turn(fight: Fight, srd: Srd, me: Combatant) -> list[str]:
    """An enemy's turn. An engine error costs it the turn, never the round: a round that can't finish would be
    replayed, and fail, forever."""
    try:
        return enemy_turn(fight.enc, srd)
    except (ValueError, LookupError):
        log.exception("An enemy's turn failed in %s's fight", fight.party)
        return [f"{me.name} hesitates."]


def _senpai_turn(fight: Fight, srd: Srd, me: Combatant) -> list[str]:
    """As with an enemy, an engine error costs only the turn."""
    try:
        return senpai_turn(fight.enc, srd)
    except (ValueError, LookupError):
        log.exception("A Senpai's turn failed in %s's fight", fight.party)
        return [f"{me.name} hesitates."]


def _hound_turn(fight: Fight, srd: Srd) -> list[str]:
    """The current fighter's hound, if they have one; as with an enemy, an engine error costs only its turn."""
    try:
        return fight.enc.hound_turn(srd)
    except (ValueError, LookupError):
        log.exception("A hound's turn failed in %s's fight", fight.party)
        return ["🐕 The hound hesitates."]


def resolve_round(fight: Fight, srd: Srd) -> RoundResult:
    """Every turn of the round in initiative order: fighters' plans, then enemies by the engine's tactics."""
    enc = fight.enc
    if fight.lost:                                       # the bot stopped after the death saves: nobody rolls twice
        fallen = [f"✝ {n} has died." for n in fight.fighters.values() if enc.combatants[n].dead]
        return RoundResult(["💀 The whole raid has fallen.", *fallen], {}, "enemy", [])
    lines = fill_timeouts(fight)
    hp = {n: enc.combatants[n].hp for n in fight.fighters.values()}
    dead = {n for n in fight.fighters.values() if enc.combatants[n].dead}
    start = enc.round
    lines += stir(enc)
    while enc.round == start and enc.is_over() is None:
        me = enc.actor
        gripped = me.grappling
        for n in enc.start_turn():
            if n:
                lines += _death_lines(me, n) if n.startswith(f"{me.name} makes a death saving throw:") else [n]
        dead |= {me.name} if me.dead else set()
        if me.in_fight and enc.is_over() is None:            # the start of a turn can end the fight
            lines += (_enemy_turn(fight, srd, me) if me.side == "enemy" else _senpai_turn(fight, srd, me)
                      if me.id == SENPAI else _fighter_turn(fight, srd, me, gripped))
        if me.side != "enemy" and enc.is_over() is None:
            lines += _hound_turn(fight, srd)
        lines += enc._drain_gifts()
        enc.end_turn()
        lines += [n for n in getattr(enc, "end_turn_notes", ()) if n]
        if me.side != "enemy":
            lines += boss_moment(enc, srd)
        dead -= {n for n in dead if not enc.combatants[n].dead}          # Revivify
        for n in fight.fighters.values():                  # killed outright, or by a hit while dying
            if enc.combatants[n].dead and n not in dead:
                dead.add(n)
                lines.append(f"✝ {n} has died.")
        lines += enc._drain_gifts()
        if enc.is_over() is None:
            lines += stir(enc)
    for name in fight.fighters.values():   # who was swung at (hit or miss) and who took damage this round
        if any(f" attacks {name} with " in line for line in lines):
            fight.attacked.add(name)
        if enc.combatants[name].hp < hp[name] or enc.combatants[name].knocked_out:
            fight.hurt.add(name)
        if enc.combatants[name].made_save:
            fight.saved.add(name)
    _note_reactions(fight)
    private = {p: n for p, n in fight.fighters.items() if n in enc.hide_totals}
    dying = [n for n in fight.fighters.values() if enc.dying(enc.combatants[n])]
    over = enc.is_over()
    if over is None and SENPAI in enc.combatants and not any(enc.combatants[n].in_fight for n in fight.fighters.values()):
        fight.last_stand += 1                               # they can't hold on for ever, nor the party wait for ever
        if fight.last_stand >= LAST_STAND:
            over = "enemy"
            lines.append(f"🌸 {enc.combatants[SENPAI].name} can't win this alone, and gets everyone out.")
    if fight.firm and over == "enemy":
        dying = [n for n in fight.fighters.values() if enc.combatants[n].hp == 0 and not enc.combatants[n].dead]
        lines += all_fall(fight)
        fight.lost = True
    if over is not None and dying and not fight.duel:      # a duel's winner chooses first
        lines += settle_dying(fight)
    return RoundResult(lines, private, over, dying)


def all_fall(fight: Fight) -> list[str]:
    """The whole raid lies at 0 HP: now it can cost them their lives. Each rolls until they are stable or dead."""
    lost = [c for n in fight.fighters.values() if (c := fight.enc.combatants[n]).hp == 0 and not c.dead]
    for c in lost:
        c.protected = c.stable = False
    said = "💀 The whole raid has fallen. Now each of them fights for their life."
    return [said, *settle_dying(fight)] if lost else []


def _tender(fight: Fight) -> Combatant | None:
    """After a win, the standing fighter best at saving the dying: one who knows Spare the Dying, else the best
    Medicine bonus (ties go to the earlier fighter)."""
    from isekai_dm.combat.encounter import knows_spare_the_dying
    from isekai_dm.rules.derived import skill_bonus
    standing = [fight.enc.combatants[n] for n in fight.fighters.values() if fight.enc.combatants[n].conscious]
    if not standing:
        return None
    srd = load_srd()
    return max(standing, key=lambda c: (knows_spare_the_dying(c), skill_bonus(srd, c.character, "medicine")))


def last_revivify(fight: Fight, srd: Srd) -> list[str]:
    """The party has won and someone lies dead: a standing ally who can still cast Revivify does, before the death
    becomes final. A scroll goes before a slot and a Diamond."""
    enc, lines = fight.enc, []
    if enc.is_over() != "party":
        return lines
    party = [enc.combatants[n] for n in fight.fighters.values()]
    for lost in (c for c in party if c.dead):
        for c in (c for c in party if c.conscious):
            try:
                check_revivify(lost, enc.round, diamond=True)
            except ActionError:
                break
            line = _revive_after(srd, enc, c, lost)
            lines += line
            if not lost.dead:
                break
    return lines


def _revive_after(srd: Srd, enc: Encounter, c: Combatant, lost: Combatant) -> list[str]:
    lines = []
    for item in [i for i in usable_items(srd, c.character) if i.spell == REVIVIFY]:
        ok, said = enc.master_scroll(srd, c, item)
        if ok:
            revivify(lost, enc.round, diamond=True)
            return [*lines, (f"💫 {c.name} reads a {item_name(srd, item)} over {lost.name}.{said} {lost.name} is alive, "
                            "with 1 HP.")]
        lines.append(f"📜 {c.name} reads a {item_name(srd, item)} over {lost.name}.{said}")
    level = srd.spell(REVIVIFY)["level"]
    slot = min((n for n, left in slots_left(srd, c.character).items() if left and n >= level), default=None)
    diamond = diamond_of(c)
    if slot and diamond and REVIVIFY in (*c.character.prepared_spells, *always_prepared(srd, c.character)):
        c.character = gear.remove(srd, expend_slot(srd, c.character, slot), diamond.id)[0]
        revivify(lost, enc.round, diamond=True)
        lines.append(f"💫 {c.name} casts Revivify on {lost.name} (a level {slot} slot and a Diamond). {lost.name} is alive, "
                     "with 1 HP.")
    return lines


def settle_dying(fight: Fight) -> list[str]:
    """The fight is over and someone is dying: the engine rolls on until each is stable or dead, with the best
    tender helping when the party won. Nobody is left in limbo."""
    enc, senpai = fight.enc, fight.enc.combatants.get(SENPAI)
    if senpai is not None and senpai.conscious:        # nobody they look after bleeds out beside them
        lost = [c for c in enc.combatants.values() if enc.dying(c)]
        for c in lost:
            stabilize(c)
        return [f"🩹 {senpai.name} tends {c.name}, who is stable." for c in lost]
    tender = _tender(fight) if enc.is_over() == "party" else None
    counts = {c.name: [c.death_successes, c.death_failures] for c in enc.combatants.values() if enc.dying(c)}
    notes = enc.finish_dying(tender_id=tender.id if tender else None)
    out: list[str] = []
    for i, note in enumerate(notes):
        name, sep, _ = note.partition(" makes a death saving throw:")
        if sep and name in counts:
            m = re.search(r": (\d+) \((success|failure)\)", note)
            roll, outcome = int(m.group(1)), m.group(2)
            tally = counts[name]
            if outcome == "success":
                tally[0] += 1
            else:
                tally[1] += 2 if roll == 1 else 1
            nxt = notes[i + 1] if i + 1 < len(notes) else ""
            ends = nxt.startswith(name) and nxt.endswith(("is stable.", "has died.", "regains 1 hit point."))
            sc, fl = tally
            tail = "." if ends else (f" ({sc} success{'es' if sc != 1 else ''}, "
                                     f"{fl} failure{'s' if fl != 1 else ''}).")
            out.append(f"💀 {name}'s death saving throw: {roll}, a {outcome}{tail}")
        elif note.endswith(" has died."):
            out.append(f"✝ {note}")
        elif tender is not None and note.startswith(tender.name):
            out.append(f"🩹 {note}")
        else:
            out.append(note)
    return out


def _death_lines(c: Combatant, engine_line: str) -> list[str]:
    """The engine's death save, as the thread sees it: the roll and the running count, then the outcome."""
    m = re.search(r": (\d+) \((success|failure)\)", engine_line)
    roll, outcome = (m.group(1), m.group(2)) if m else ("?", "failure")
    head = f"💀 {c.name}'s death saving throw: {roll}, a {outcome}"
    if c.dead:
        return [head + ".", f"✝ {c.name} has died."]
    if c.hp > 0:
        return [head + f"! {c.name} regains 1 hit point and wakes."]
    if c.stable:
        return [head + f". {c.name} is stable."]
    s, f = c.death_successes, c.death_failures
    return [head + f" ({s} success{'es' if s != 1 else ''}, {f} failure{'s' if f != 1 else ''})."]


def next_round(store, server: str, fight: Fight, now: float) -> None:
    fight.round = fight.enc.round
    fight.plans, fight.building = {}, {}
    fight.extended = False
    fight.announced = fight.reminded = False
    fight.deadline = now + ROUND_SECONDS
    save_fight(store, server, fight)


def hidden(fight: Fight, player: str) -> bool:
    return fight.fighters.get(player) in fight.enc.hide_totals
