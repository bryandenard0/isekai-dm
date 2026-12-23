"""The tutorial's tournament: a bracket of 16 entrants per division (8 in one opened before
Plan 12), NPC challengers chosen to teach one thing each,
matches the rules engine plays as nonlethal fights, and the Hall of Champions. Matches that don't involve the party
are settled by a seeded roll."""
from __future__ import annotations

import random
from dataclasses import asdict, dataclass, field

from isekai_dm.bot import BotError

SEATS = 16
LATE_ROUNDS = ("The quarterfinal", "The semifinal", "The final")
FORMATS = ("team", "alone")
FORMAT_NAMES = {"team": "As a team", "alone": "Each of us alone"}
DECIDED = "The format is decided."
NO_TOURNAMENT = "There's no tournament on."


class TournamentError(BotError):
    """A tournament step that can't happen now."""


@dataclass(frozen=True)
class Challenger:
    monster: str
    lesson: str
    names: tuple[str, ...]


ROSTER = (
    Challenger("Guard", "Armor Class: the number an attack must reach to hit.",
               ("Brannoc the Gate-Warden", "Hesk of the Iron Door", "Old Tamber Shieldwall")),
    Challenger("Scout", "Range and cover: fighting someone who shoots from far away.",
               ("Wren Farsight", "Ilka of the Long Reeds", "Corvin Swiftstring")),
    Challenger("Dryad", "Saving throws: some attacks don't roll to hit. You roll instead, to resist.",
               ("Briar of the Old Grove", "Thornmother Ysa", "Fennel Greenhand")),
    Challenger("Spy", "Finding a hidden foe: the Search action and passive Perception.",
               ("Masked Vey", "Sable Quill", "Whisper of Lowmarket")),
)
FILLERS = ("Ysolde Brightmoor", "Tamsin Rook", "Garrick Ashvale", "Odile Fenn", "Bram Kettleworth",
           "Senna Marlow", "Pell Dunmore", "Ivo Hartgrave", "Maren Coalbrook", "Dace Wintermere",
           "Orla Pennick", "Tobin Marsh", "Hale Stonebridge", "Mirelle Vance", "Quill Harrowgate",
           "Anselm Drury", "Petra Lowe", "Corin Blackwater", "Sylvie Thatcher", "Rusk Oldfield",
           "Linnea Cray", "Barnaby Holt", "Etta Ravenscar", "Joss Underhay", "Wilhelmina Tarn",
           "Kestrel Moody", "Hollis Greave", "Nell Copperpot", "Lucan Freyne", "Dorrit Sedge",
           "Emmeric Vale", "Philippa Stroud", "Osric Tallow")
# Seats 0..15: the party's entry sits at 0; the roster's challengers at 1, 2, 4 and 8, one to a round, and they win the
# matches that lead them to the party. With 8 seats there are three of them, and no Dryad.
FAVOURITES = {2: 0, 4: 1, 8: 2}      # seat -> the last round it is sure to win before meeting the party
ARENA = {"size": [10, 8], "terrain": [{"kind": "wall", "squares": ["E3", "F6"]},
                                      {"kind": "rubble", "squares": ["E5", "F4"]}],
         "light": "bright", "surprise": "none"}
PARTY_SQUARES = ("A4", "A5", "A3", "A6", "B4", "B5", "A2", "A7")
FOE_SQUARES = ("J4", "J5", "J3", "J6", "I4", "I5", "J2", "J7")


@dataclass
class Division:
    """One bracket. `seats[0]` is the party's entry (the party, or one member)."""
    entry: str                          # the entry's name: the party or a character
    players: list[str]                  # who fights for the entry
    seats: list[str]                    # the entrants' names, 16 of them (8 in an old one)
    winners: list[list[int]] = field(default_factory=list)   # per round, the seats that won, in bracket order
    out: bool = False                   # the entry lost

    def alive(self, rnd: int) -> list[int]:
        return list(range(len(self.seats))) if rnd == 0 else self.winners[rnd - 1]

    def opponent(self, rnd: int) -> int:
        alive = self.alive(rnd)
        return alive[alive.index(0) ^ 1]

    @property
    def champion(self) -> int | None:
        return self.winners[-1][0] if len(self.winners) == rounds(self) else None


@dataclass
class Tournament:
    party: str
    name: str
    place: str
    fmt: str | None = None
    votes: dict[str, str] = field(default_factory=dict)
    divisions: list[Division] = field(default_factory=list)
    round: int = 0
    current: int = 0                    # the division whose match is next
    seed: int = 0
    done: bool = False
    announced: bool = False             # the format vote is posted
    revealed: bool = False              # the bracket is posted

    def to_doc(self) -> dict:
        return asdict(self)

    @classmethod
    def from_doc(cls, doc: dict) -> Tournament:
        doc = dict(doc)
        doc["divisions"] = [Division(**d) for d in doc.get("divisions", [])]
        return cls(**doc)


def save_tournament(store, server: str, t: Tournament) -> None:
    store.save_tournament(server, t.party, t.to_doc())


def load_tournament(store, server: str, party: str) -> Tournament | None:
    doc = store.load_tournament(server, party)
    return Tournament.from_doc(doc) if doc else None


def rounds(d: Division) -> int:
    return len(d.seats).bit_length() - 1


def round_name(rnd: int, total: int) -> str:
    return "Round 1" if rnd == 0 else LATE_ROUNDS[rnd - total]


def challenger(rnd: int, total: int) -> Challenger:
    who = ROSTER if total == len(ROSTER) else tuple(c for c in ROSTER if c.monster != "Dryad")
    return who[rnd]


class _Draw:
    """Names without repeats across divisions while each pool lasts."""
    def __init__(self, rng: random.Random) -> None:
        self.rng, self.left = rng, {}

    def take(self, pool: tuple[str, ...], taken: list[str] = ()) -> str:
        """A name from the pool, never one of `taken`; a pool that has none left starts over."""
        left = self.left.get(pool, [])
        if not set(left) - set(taken):
            left = left + self.rng.sample([n for n in pool if n not in left], len(pool) - len(left))
        name = next(n for n in left if n not in taken)
        self.left[pool] = [n for n in left if n != name]
        return name


def _division(entry: str, players: list[str], draw: _Draw) -> Division:
    seats = [entry, *[""] * (SEATS - 1)]
    for rnd, c in enumerate(ROSTER):
        seats[2 ** rnd] = draw.take(c.names, seats)
    for i in range(SEATS):
        seats[i] = seats[i] or draw.take(FILLERS, seats)
    return Division(entry, list(players), seats)


def make_divisions(t: Tournament, members: list[tuple[str, str]]) -> None:
    """`members`: (player, character name). Team: one division for the party; alone: one per member."""
    draw = _Draw(random.Random(t.seed))
    if t.fmt == "team":
        t.divisions = [_division(t.party, [p for p, _ in members], draw)]
    else:
        t.divisions = [_division(name, [p], draw) for p, name in members]


def vote_format(t: Tournament, player: str, choice: str, present: list[str]) -> str | None:
    """Record a vote; returns the decided format once a majority of the present members agree (a tie after all have
    voted goes to the team). Raises TournamentError after the format is decided or for an absent member."""
    if t.fmt is not None:
        raise TournamentError(DECIDED)
    if player not in present:
        raise TournamentError("Only members who are here can vote.")
    if choice not in FORMATS:
        raise TournamentError("That isn't a format.")
    t.votes[player] = choice
    counts = {f: sum(1 for p, v in t.votes.items() if v == f and p in present) for f in FORMATS}
    need = len(present) // 2 + 1
    for f in FORMATS:
        if counts[f] >= need:
            t.fmt = f
    if t.fmt is None and all(p in t.votes for p in present):
        t.fmt = "team"
    return t.fmt


def match_spec(t: Tournament) -> dict:
    """The fight layout for the current division's next match."""
    d = t.divisions[t.current]
    c = challenger(t.round, rounds(d))
    count = len(d.players) if t.fmt == "team" else 1
    them = d.seats[d.opponent(t.round)]
    vs = "the party" if t.fmt == "team" else d.entry
    reason = f"{round_name(t.round, rounds(d))} of {t.name}: {vs} against {them}."
    return {**ARENA, "enemies": [{"monster": c.monster, "count": count, "squares": list(FOE_SQUARES[:count])}],
            "party_start": list(PARTY_SQUARES[:len(d.players)]), "reason": reason}


def _settle(d: Division, rnd: int, party_won: bool | None, rng: random.Random) -> list[tuple[int, int]]:
    """The round's winners in bracket order; returns the (winner, loser) of the matches not involving the party."""
    alive = d.alive(rnd)
    winners, others = [], []
    for i in range(0, len(alive), 2):
        a, b = alive[i], alive[i + 1]
        if 0 in (a, b) and party_won is not None:
            w = 0 if party_won else (b if a == 0 else a)
        elif FAVOURITES.get(a, -1) >= rnd and not d.out:
            w = a
        elif FAVOURITES.get(b, -1) >= rnd and not d.out:
            w = b
        else:
            w = rng.choice((a, b))
        winners.append(w)
        if 0 not in (a, b) or party_won is None:
            others.append((w, b if w == a else a))
    d.winners.append(winners)
    return others


def match_over(t: Tournament, won: bool) -> list[str]:
    """Record the current match; settle the division's other matches of the round; move on. Returns the results."""
    rng = random.Random(t.seed * 1000 + t.round * 10 + t.current)
    d = t.divisions[t.current]
    them = d.seats[d.opponent(t.round)]
    lines = [f"🏆 {d.entry} beat {them}." if won else f"💫 {them} beat {d.entry}: {d.entry} is out of {t.name}."]
    others = _settle(d, t.round, won, rng)
    if not won:
        d.out = True
        while len(d.winners) < rounds(d):          # the rest of the bracket plays out without the entry
            others += _settle(d, len(d.winners), None, rng)
    lines += [f"   {d.seats[w]} beat {d.seats[lo]}." for w, lo in others]
    _advance(t)
    return lines


def _advance(t: Tournament) -> None:
    """The next division with a match this round, else the next round; done when no entry is left to play."""
    for i in range(t.current + 1, len(t.divisions)):
        if not t.divisions[i].out and len(t.divisions[i].winners) == t.round:
            t.current = i
            return
    t.round += 1
    live = [i for i, d in enumerate(t.divisions) if not d.out and len(d.winners) == t.round]
    if t.round >= rounds(t.divisions[0]) or not live:
        t.done = True
        return
    t.current = live[0]


def champions(t: Tournament) -> list[str]:
    return [d.entry for d in t.divisions if d.champion == 0]


def bracket_text(t: Tournament) -> str:
    lines = [f"🏟️ {t.name}, {t.place}"]
    if t.fmt is None:
        return "\n".join([*lines, "The format is still being decided."])
    for d in t.divisions:
        lines.append(f"— {d.entry}'s bracket —" if t.fmt == "alone" else "— The bracket —")
        for rnd in range(rounds(d)):
            alive = d.alive(rnd) if rnd <= len(d.winners) else []
            if not alive:
                lines.append(f"{round_name(rnd, rounds(d))}: to come")
                continue
            done = rnd < len(d.winners)
            pairs = []
            for i in range(0, len(alive), 2):
                a, b = d.seats[alive[i]], d.seats[alive[i + 1]]
                if done:
                    w = d.winners[rnd][i // 2]
                    pairs.append(f"**{d.seats[w]}** beat {b if d.seats[w] == a else a}")
                else:
                    pairs.append(f"{a} vs {b}")
            lines.append(f"{round_name(rnd, rounds(d))}: " + " · ".join(pairs))
        if d.champion is not None:
            lines.append(f"Champion: {d.seats[d.champion]}")
    return "\n".join(lines)


def tournament_refusal(store, server: str, party_name: str) -> str | None:
    """Why the party can't open its tournament now, or None."""
    if store.load_tournament(server, party_name) is not None:
        return "This party has had its tournament."
    if store.load_fight(server, party_name) is not None:
        return "Not during a fight."
    party = store.load_party(server, party_name)
    chars = [store.character_of(server, p) for p in party["members"]] if party else []
    if not chars or any(ch is None or ch.level < 3 for ch in chars):
        return "The tournament is for level 3: the whole party has to reach it first."
    return None


def open_tournament(store, server: str, party_name: str, name: str, place: str, seed: int) -> Tournament:
    """A new tournament; a party of one has its format decided at once. Raises TournamentError."""
    refusal = tournament_refusal(store, server, party_name)
    if refusal:
        raise TournamentError(refusal)
    name, place = " ".join(str(name).split())[:60], " ".join(str(place).split())[:80]
    if not name or not place:
        raise TournamentError("A tournament needs a name and a place.")
    t = Tournament(party_name, name, place, seed=seed)
    members = store.load_party(server, party_name)["members"]
    if len(members) == 1:
        t.fmt = "alone"
        make_divisions(t, [(members[0], store.character_of(server, members[0]).name)])
    save_tournament(store, server, t)
    return t


VOTE_TEXT = ("🏟️ How does the party enter {name}? Each member here votes; the first choice with a majority wins "
             "(a tie goes to the team).\n• **As a team:** you fight side by side against teams of challengers.\n"
             "• **Each of us alone:** each of you has your own bracket and fights your duels one by one.")


def hall_entry(t: Tournament) -> tuple[str, str] | None:
    """The Hall of Champions entry (name, text) for a finished tournament with a champion from the party; the core adds
    the prizes."""
    won = champions(t)
    if not won:
        return None
    who = " and ".join(won)
    return f"Hall of Champions: {t.name}", f"{who} won {t.name} at {t.place}."


def graduates(t: Tournament) -> list[str]:
    """The players who finished the tutorial: everyone who entered, once the tournament is over."""
    return [p for d in t.divisions for p in d.players] if t.done else []
