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
FORMATS = ("team", "alone", "rivals")
FORMAT_NAMES = {"team": "As a team", "alone": "Each of us alone", "rivals": "Against each other"}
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
RIVAL_SEATS = (0, 8, 4, 12, 2, 10, 6, 14)       # friends meet as late as they can
PARTY_SQUARES = ("A4", "A5", "A3", "A6", "B4", "B5", "A2", "A7")
FOE_SQUARES = ("J4", "J5", "J3", "J6", "I4", "I5", "J2", "J7")


@dataclass
class Division:
    """One bracket. The party's entry (the party, or one member) sits at 0, unless `entries` says who sits where."""
    entry: str                          # the entry's name: the party or a character
    players: list[str]                  # who fights for the entry
    seats: list[str]                    # the entrants' names, 16 of them (8 in an old one)
    winners: list[list[int]] = field(default_factory=list)   # per round, the seats that won, in bracket order
    out: bool = False                   # the entry lost (every one of them, with `entries`)
    entries: dict[str, str] = field(default_factory=dict)    # rivals: a seat's number -> the player in it
    names: dict[str, str] = field(default_factory=dict)      # a team's players -> the characters they entered with
    results: dict[str, int] = field(default_factory=dict)    # the round so far: a match's first seat -> who won

    def alive(self, rnd: int) -> list[int]:
        return list(range(len(self.seats))) if rnd == 0 else self.winners[rnd - 1]

    def entrants(self) -> dict[int, tuple[str, ...]]:
        """The party's seats, and who fights for each."""
        return {int(s): (p,) for s, p in self.entries.items()} or {0: tuple(self.players)}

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
    draws: int = 0                      # rivals: how often the current match has ended in a draw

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


def _shared_division(party: str, members: list[tuple[str, str]], draw: _Draw) -> Division:
    """Everyone in one bracket, among challengers with a name each."""
    seats = [""] * SEATS
    entries = {}
    for (player, name), seat in zip(members, RIVAL_SEATS, strict=False):
        seats[seat], entries[str(seat)] = name, player
    for i in range(SEATS):
        seats[i] = seats[i] or draw.take(FILLERS, seats)
    return Division(party, [p for p, _ in members], seats, entries=entries)


def make_divisions(t: Tournament, members: list[tuple[str, str]]) -> None:
    """`members`: (player, character name). Team: one division for the party; alone: one per member; rivals: one they
    share."""
    draw = _Draw(random.Random(t.seed))
    if t.fmt == "team":
        t.divisions = [_division(t.party, [p for p, _ in members], draw)]
        t.divisions[0].names = dict(members)
    elif t.fmt == "rivals":
        t.divisions = [_shared_division(t.party, members, draw)]
    else:
        t.divisions = [_division(name, [p], draw) for p, name in members]


def vote_format(t: Tournament, player: str, choice: str, present: list[str]) -> str | None:
    """Record a vote; returns the decided format once a majority of the present members agree (the team, if all have
    voted without one). Raises TournamentError after the format is decided or for an absent member."""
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


@dataclass(frozen=True)
class Match:
    seats: tuple[int, int]              # in bracket order
    players: tuple[str, ...]            # who fights in it: two in `rivals` means each other


def next_match(t: Tournament) -> Match:
    """The current division's next match with a player in it."""
    d = t.divisions[t.current]
    alive, mine = d.alive(t.round), d.entrants()
    for a, b in zip(alive[::2], alive[1::2], strict=True):
        players = tuple(p for s in (a, b) for p in mine.get(s, ()))
        if players and str(a) not in d.results:
            return Match((a, b), players)
    raise TournamentError("There's no match left to play.")


def entry_and_foe(t: Tournament) -> tuple[int, int]:
    """The seats of the next match, a player's first."""
    a, b = next_match(t).seats
    return (a, b) if a in t.divisions[t.current].entrants() else (b, a)


def match_spec(t: Tournament) -> dict:
    """The fight layout for the current division's next match, against a challenger."""
    d, m = t.divisions[t.current], next_match(t)
    c = challenger(t.round, rounds(d))
    count = len(m.players) if t.fmt == "team" else 1
    me, them = (d.seats[s] for s in entry_and_foe(t))
    return {**ARENA, "enemies": [{"monster": c.monster, "count": count, "squares": list(FOE_SQUARES[:count])}],
            "party_start": list(PARTY_SQUARES[:len(m.players)]),
            "reason": match_reason(t, "the party" if t.fmt == "team" else me, them)}


def match_reason(t: Tournament, me: str, them: str) -> str:
    return f"{round_name(t.round, rounds(t.divisions[t.current]))} of {t.name}: {me} against {them}."


def _settle(d: Division, rnd: int, rng: random.Random) -> list[tuple[int, int]]:
    """The round's winners in bracket order, the played matches as they went; returns the (winner, loser) of the others."""
    alive = d.alive(rnd)
    winners, others = [], []
    for a, b in zip(alive[::2], alive[1::2], strict=True):
        if str(a) in d.results:
            winners.append(d.results[str(a)])
            continue
        if FAVOURITES.get(a, -1) >= rnd and not d.out and not d.entries:
            w = a
        elif FAVOURITES.get(b, -1) >= rnd and not d.out and not d.entries:
            w = b
        else:
            w = rng.choice((a, b))
        winners.append(w)
        others.append((w, b if w == a else a))
    d.winners.append(winners)
    d.results = {}
    return others


def match_over(t: Tournament, won: bool = False, *, winner: int | None = None) -> list[str]:
    """Record the current match: `won` against a challenger, or the `winner`'s seat between friends. Once the division has
    played all its matches of the round, the rest are settled. Moves on, and returns the results."""
    rng = random.Random(t.seed * 1000 + t.round * 10 + t.current)
    d, m = t.divisions[t.current], next_match(t)
    me, them = entry_and_foe(t)
    if winner is None:
        winner = me if won else them
    loser = them if winner == me else me
    first, last = d.seats[winner], d.seats[loser]
    if loser in d.entrants():
        lines = [f"{'🏆' if winner in d.entrants() else '💫'} {first} beat {last}: {last} is out of {t.name}."]
    else:
        lines = [f"🏆 {first} beat {last}."]
    d.results[str(m.seats[0])] = winner
    t.draws = 0
    try:
        next_match(t)
        return lines                               # another of the party fights in this round
    except TournamentError:
        pass
    others = _settle(d, t.round, rng)
    if not d.entrants().keys() & set(d.winners[-1]):
        d.out = True
        while len(d.winners) < rounds(d):          # the rest of the bracket plays out without the entry
            others += _settle(d, len(d.winners), rng)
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
    """The names that won a bracket: the party's, or a character's."""
    return [d.seats[d.champion] for d in t.divisions if d.champion in d.entrants()]


def champion_players(t: Tournament) -> list[str]:
    """The players who won a bracket."""
    return [p for d in t.divisions for p in d.entrants().get(d.champion, ())]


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
            played = d.winners[rnd] if rnd < len(d.winners) else [d.results.get(str(a)) for a in alive[::2]]
            pairs = []
            for i in range(0, len(alive), 2):
                a, b = d.seats[alive[i]], d.seats[alive[i + 1]]
                w = played[i // 2]
                if w is not None:
                    pairs.append(f"**{d.seats[w]}** beat {b if d.seats[w] == a else a}")
                else:
                    pairs.append(f"{a} vs {b}")
            lines.append(f"{round_name(rnd, rounds(d))}: " + " · ".join(pairs))
        if d.champion is not None:
            lines.append(f"Champion: {d.seats[d.champion]}")
    return "\n".join(lines)


def _past(party_name: str, n: int) -> str:
    """Where a party's nth finished tournament is kept once another opens: no party's name can start with this."""
    return f"⚔ past {party_name} {n}"


def _over(t: Tournament, members: list[str]) -> bool:
    """Finished, or given up: everyone who entered has left the party."""
    return t.done or (bool(t.divisions) and not any(p in members for d in t.divisions for p in d.players))


def entrants(store, server: str, party_name: str) -> list[tuple[str, str]]:
    """Who the party's tournament is for, as (player, character): its newcomers. Without any, everyone, unless the party
    has had one."""
    from isekai_dm.bot.senpai import newcomers
    party = store.load_party(server, party_name)
    if party is None:
        return []
    players, t = newcomers(store, server, party), load_tournament(store, server, party_name)
    had = store.load_tournament(server, _past(party_name, 1)) is not None or (t is not None and t.done)
    if not players and not had:
        players = party["members"]
    return [(p, ch.name) for p in players if (ch := store.character_of(server, p))]


def tournament_refusal(store, server: str, party_name: str) -> str | None:
    """Why the party can't open its tournament now, or None."""
    party, t = store.load_party(server, party_name), load_tournament(store, server, party_name)
    members = party["members"] if party else []
    if party and "quest" in party:
        return "There are no tournaments on a quest."
    entering = [p for p, _ in entrants(store, server, party_name)]
    if t is not None and not (entering and _over(t, members)):
        return "This party has had its tournament."
    if store.load_fight(server, party_name) is not None:
        return "Not during a fight."
    chars = [store.character_of(server, p) for p in members]
    if not entering or None in chars or any(store.character_of(server, p).level < 3 for p in entering):
        return "The tournament is for level 3: everyone who enters has to reach it first."
    return None


def open_tournament(store, server: str, party_name: str, name: str, place: str, seed: int) -> Tournament:
    """A new tournament; a party of one has its format decided at once. Raises TournamentError."""
    refusal = tournament_refusal(store, server, party_name)
    if refusal:
        raise TournamentError(refusal)
    name, place = " ".join(str(name).split())[:60], " ".join(str(place).split())[:80]
    if not name or not place:
        raise TournamentError("A tournament needs a name and a place.")
    if any(" ".join(d["name"].split()).casefold() == name.casefold() for d in store.tournaments(server)):
        raise TournamentError(f"There has been a tournament called {name} already: give this one a new name.")
    t = Tournament(party_name, name, place, seed=seed)
    entering = entrants(store, server, party_name)
    if len(entering) == 1:
        t.fmt = "alone"
        make_divisions(t, entering)
    with store.locked():
        old = store.load_tournament(server, party_name)
        if old is not None:                         # a champion of it may still be owed their prize
            n = 1
            while store.load_tournament(server, _past(party_name, n)) is not None:
                n += 1
            store.save_tournament(server, _past(party_name, n), old)
        save_tournament(store, server, t)
    return t


VOTE_TEXT = ("🏟️ How does the party enter {name}? Each member here votes; the first choice with a majority wins "
             "(no majority: the team).\n• **As a team:** you fight side by side against teams of challengers.\n"
             "• **Each of us alone:** each of you has your own bracket and fights your duels one by one.\n"
             "• **Against each other:** you all share one bracket, where you may meet. It has only one champion, so at most "
             "one of you wins the prize.")


def hall_entry(t: Tournament) -> tuple[str, str] | None:
    """The Hall of Champions entry (name, text) for a finished tournament with a champion from the party; the core adds
    the prizes."""
    won = champions(t)
    if not won:
        return None
    who = " and ".join(won)
    return f"Hall of Champions: {t.name}", f"{who} won {t.name} at {t.place}."


def entered_as(t: Tournament, player: str) -> str | None:
    """The character this player entered with; None for a team from before names were kept."""
    for d in t.divisions:
        if player in d.players:
            seat = next((int(s) for s, p in d.entries.items() if p == player), 0)
            return d.names.get(player) if t.fmt == "team" else d.seats[seat]
    return None


def graduates(t: Tournament) -> list[tuple[str, str | None]]:
    """Who finished the tutorial, as (player, character): everyone who entered, once the tournament is over."""
    return [(p, entered_as(t, p)) for d in t.divisions for p in d.players] if t.done else []
