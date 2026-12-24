"""Storage for the bot: characters, parties, sessions, the party log and the Gift pool, scoped by server.

One schema in portable SQL, two drivers: SqliteStore (tests and Docker-less local runs) and PostgresStore
(production). Records are JSON documents; every query names a server, so servers never see each other's data."""
from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace

from isekai_dm.gifts.pool import GiftPool
from isekai_dm.rules.character import Character

SCHEMA = """
CREATE TABLE IF NOT EXISTS characters (
    server TEXT NOT NULL, name_key TEXT NOT NULL, player TEXT NOT NULL, data TEXT NOT NULL, alive INTEGER NOT NULL,
    PRIMARY KEY (server, name_key));
CREATE TABLE IF NOT EXISTS parties (
    server TEXT NOT NULL, name_key TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, name_key));
CREATE TABLE IF NOT EXISTS sessions (
    server TEXT NOT NULL, party_key TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, party_key));
CREATE TABLE IF NOT EXISTS party_log (
    id {serial}, server TEXT NOT NULL, party_key TEXT NOT NULL, at DOUBLE PRECISION NOT NULL,
    kind TEXT NOT NULL, author TEXT NOT NULL, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gift_pools (server TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS spend (
    id {serial}, server TEXT NOT NULL, at DOUBLE PRECISION NOT NULL, kind TEXT NOT NULL, cents INTEGER NOT NULL,
    note TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS admin_requests (
    server TEXT NOT NULL, request_id TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, request_id));
CREATE TABLE IF NOT EXISTS world_bible (
    server TEXT NOT NULL, name_key TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, name_key));
CREATE TABLE IF NOT EXISTS journals (
    server TEXT NOT NULL, name_key TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, name_key));
CREATE TABLE IF NOT EXISTS profiles (
    server TEXT NOT NULL, name_key TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, name_key));
CREATE TABLE IF NOT EXISTS fights (
    server TEXT NOT NULL, party_key TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, party_key));
CREATE TABLE IF NOT EXISTS tournaments (
    server TEXT NOT NULL, party_key TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, party_key));
CREATE TABLE IF NOT EXISTS duels (
    server TEXT NOT NULL, duel_id TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, duel_id));
CREATE TABLE IF NOT EXISTS creations (
    server TEXT NOT NULL, player TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, player));
CREATE TABLE IF NOT EXISTS players (
    server TEXT NOT NULL, player TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, player));
CREATE TABLE IF NOT EXISTS places (
    server TEXT NOT NULL, name_key TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, name_key));
CREATE TABLE IF NOT EXISTS travels (
    server TEXT NOT NULL, party_key TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, party_key));
CREATE TABLE IF NOT EXISTS quests (
    server TEXT NOT NULL, quest_id TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, quest_id));
CREATE TABLE IF NOT EXISTS notices (
    server TEXT NOT NULL, notice_key TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, notice_key));
CREATE TABLE IF NOT EXISTS tickets (
    server TEXT NOT NULL, ticket_id TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, ticket_id));
CREATE TABLE IF NOT EXISTS wrapups (
    server TEXT NOT NULL, party_key TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (server, party_key));
"""
DUEL_MARK = "⚔"                    # starts a duel's id, and so never a party's name
QUEST_MARK = "❖"                   # starts the name of a quest's group, and is in no party's name
TABLES = ("characters", "parties", "sessions", "party_log", "gift_pools", "spend", "admin_requests", "world_bible",
          "journals", "wrapups", "profiles", "creations", "fights", "tournaments", "duels", "players",
          "places", "travels", "quests", "notices", "tickets")


@dataclass(frozen=True)
class LogEntry:
    at: float
    kind: str      # "chat" | "dm" | "session" | ...
    author: str
    text: str


@dataclass(frozen=True)
class SpendEntry:
    at: float
    kind: str      # "ai" | "image"
    cents: int
    note: str


def _key(name: str) -> str:
    return name.strip().lower()


def _name_key(name: str) -> str:
    """World-bible and journal names: case folded, runs of spaces collapsed."""
    return " ".join(name.split()).casefold()


class SqlStore:
    """The shared queries. Subclasses set `_ph` (the placeholder) and provide `_conn`."""
    _ph = "?"
    _serial = "INTEGER PRIMARY KEY AUTOINCREMENT"
    _row_lock = ""                    # what a SELECT adds to hold its rows until the commit
    _lock: threading.RLock

    def locked(self) -> threading.RLock:
        """Hold this (`with store.locked():`) to check something and act on it with no other thread in between."""
        return self._lock

    def _sql(self, sql: str) -> str:
        return sql.replace("?", self._ph)

    def _exec(self, sql: str, args: tuple = ()) -> list[tuple]:
        """One statement, committed. The lock lets the DM's worker thread share the store with the event loop."""
        with self._lock:
            cur = self._conn.cursor()
            cur.execute(self._sql(sql), args)
            rows = cur.fetchall() if cur.description else []
            self._conn.commit()
            return rows

    def _init_schema(self) -> None:
        for statement in SCHEMA.format(serial=self._serial).split(";"):
            if statement.strip():
                self._exec(statement)

    def close(self) -> None:
        self._conn.close()

    # --- backups (Plan 9) ---------------------------------------------------------------------
    def all_rows(self, table: str) -> tuple[list[str], list[list]]:
        """Every row of one of TABLES, with its column names, in a stable order."""
        if table not in TABLES:
            raise ValueError(f"Unknown table {table}")
        with self._lock:
            cur = self._conn.cursor()
            cur.execute(f"SELECT * FROM {table}")
            columns = [d[0] for d in cur.description]
            rows = [list(r) for r in cur.fetchall()]
            self._conn.commit()
        rows.sort(key=lambda r: [str(v) for v in r])
        return columns, rows

    def put_rows(self, table: str, columns: list[str], rows: list[list]) -> None:
        """Insert rows as they are (ids included), in one transaction."""
        if table not in TABLES:
            raise ValueError(f"Unknown table {table}")
        if not rows:
            return
        sql = self._sql(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})")
        with self._lock:
            cur = self._conn.cursor()
            try:
                for row in rows:
                    cur.execute(sql, tuple(row))
                self._after_import(cur, table, columns)
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def _after_import(self, cur, table: str, columns: list[str]) -> None:
        """SQLite's AUTOINCREMENT follows explicit ids by itself; Postgres needs its sequence moved."""

    def is_empty(self) -> bool:
        return all(not self._exec(f"SELECT 1 FROM {t} LIMIT 1") for t in TABLES)

    def wipe(self) -> None:
        """Empty every table (test databases only)."""
        for table in TABLES:
            self._exec(f"DELETE FROM {table}")

    # --- characters -----------------------------------------------------------------
    def save_character(self, server: str, player: str, ch: Character) -> None:
        self._exec("INSERT INTO characters (server, name_key, player, data, alive) VALUES (?, ?, ?, ?, 1) "
                   "ON CONFLICT (server, name_key) DO UPDATE SET player = excluded.player, data = excluded.data, "
                   "alive = excluded.alive", (server, _key(ch.name), player, json.dumps(ch.to_dict())))

    def update_character(self, server: str, player: str, change: Callable[[Character], Character]) -> Character:
        """Load, change and save the player's living character as one step. If `change` raises, nothing is saved."""
        return self._change_characters(server, (player,), lambda ch: (change(ch),))[0]

    def update_two(self, server: str, a: str, b: str,
                   change: Callable[[Character, Character], tuple[Character, Character]]) -> tuple[Character, Character]:
        """The same for two players' characters: both are saved, or neither."""
        return self._change_characters(server, (a, b), change)

    def _change_characters(self, server: str, players: tuple[str, ...], change) -> tuple[Character, ...]:
        """`change` works on the characters alone: it must not use the store, or rename anyone."""
        marks = ", ".join("?" for _ in players)
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute(self._sql(f"SELECT player, data FROM characters WHERE server = ? AND alive = 1 AND player "
                                      f"IN ({marks}) ORDER BY name_key{self._row_lock}"), (server, *players))
                found = {p: Character.from_dict(json.loads(data)) for p, data in cur.fetchall()}
                missing = [p for p in players if p not in found]
                if missing:
                    raise LookupError(f"No living character for {', '.join(missing)}.")
                new = tuple(change(*(found[p] for p in players)))
                for p, ch in zip(players, new, strict=True):
                    if ch != found[p]:
                        cur.execute(self._sql("UPDATE characters SET data = ? WHERE server = ? AND player = ? AND "
                                              "alive = 1"), (json.dumps(ch.to_dict()), server, p))
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise
            return new

    def character_of(self, server: str, player: str) -> Character | None:
        """The player's living character on this server."""
        rows = self._exec("SELECT data FROM characters WHERE server = ? AND player = ? AND alive = 1", (server, player))
        return Character.from_dict(json.loads(rows[0][0])) if rows else None

    def adventurers(self, server: str) -> dict[str, str | None]:
        """Everyone who has or had a character here, or is making one: their living character's class, or None."""
        rows = self._exec("SELECT player, alive, data FROM characters WHERE server = ? ORDER BY player", (server,))
        found: dict[str, str | None] = {c["player"]: None for c in self.creations(server)}
        for player, alive, data in rows:
            found[player] = json.loads(data)["class_index"] if alive else found.get(player)
        return found

    def character_named(self, server: str, name: str) -> tuple[str, Character] | None:
        rows = self._exec("SELECT player, data FROM characters WHERE server = ? AND name_key = ? AND alive = 1",
                          (server, _key(name)))
        return (rows[0][0], Character.from_dict(json.loads(rows[0][1]))) if rows else None

    def display_name(self, server: str, key: str) -> str:
        """A character's name as it's written, from the key of its profile. The fallen's too."""
        rows = self._exec("SELECT data FROM characters WHERE server = ? AND name_key = ?", (server, _key(key)))
        return Character.from_dict(json.loads(rows[0][0])).name if rows else key.title()

    def fallen_named(self, server: str, name: str) -> tuple[str, Character] | None:
        """A character who has left the story, by its resting name ("Kaito (fallen)"), or by its old name."""
        for key in (_key(name), _key(f"{name} (fallen)"), _key(f"{name} (retired)")):
            rows = self._exec("SELECT player, data FROM characters WHERE server = ? AND name_key = ? AND alive = 0",
                              (server, key))
            if rows:
                return rows[0][0], Character.from_dict(json.loads(rows[0][1]))
        return None

    def fallen_of(self, server: str, player: str) -> list[Character]:
        """Every character this player has had that has left the story."""
        rows = self._exec("SELECT data FROM characters WHERE server = ? AND player = ? AND alive = 0 ORDER BY name_key",
                          (server, player))
        return [Character.from_dict(json.loads(r[0])) for r in rows]

    def lay_to_rest(self, server: str, player: str, why: str = "fallen") -> str | None:
        """The player's living character leaves the story: it, its profile and its journal move to a resting name,
        "Kaito (fallen)" ("Kaito (fallen 2)" if taken), so its name is free for someone new. Returns that name."""
        ch = self.character_of(server, player)
        if ch is None:
            return None
        label, n = f"{ch.name} ({why})", 2
        while self._exec("SELECT 1 FROM characters WHERE server = ? AND name_key = ?", (server, _key(label))):
            label, n = f"{ch.name} ({why} {n})", n + 1
        rested = replace(ch, name=label)
        self._exec("UPDATE characters SET name_key = ?, alive = 0, data = ? WHERE server = ? AND player = ? AND alive = 1",
                   (_key(label), json.dumps(rested.to_dict()), server, player))
        for table in ("profiles", "journals"):
            self._exec(f"UPDATE {table} SET name_key = ? WHERE server = ? AND name_key = ?",
                       (_name_key(label), server, _name_key(ch.name)))
        return label

    def mark_dead(self, server: str, player: str) -> None:
        self._exec("UPDATE characters SET alive = 0 WHERE server = ? AND player = ?", (server, player))

    # --- parties and sessions ---------------------------------------------------------
    def save_party(self, server: str, party: dict) -> None:
        self._exec("INSERT INTO parties (server, name_key, data) VALUES (?, ?, ?) "
                   "ON CONFLICT (server, name_key) DO UPDATE SET data = excluded.data",
                   (server, _key(party["name"]), json.dumps(party)))

    def load_party(self, server: str, name: str) -> dict | None:
        rows = self._exec("SELECT data FROM parties WHERE server = ? AND name_key = ?", (server, _key(name)))
        return json.loads(rows[0][0]) if rows else None

    def parties(self, server: str) -> list[dict]:
        rows = self._exec("SELECT data FROM parties WHERE server = ? ORDER BY name_key", (server,))
        return [json.loads(r[0]) for r in rows]

    def delete_party(self, server: str, name: str) -> None:
        self._exec("DELETE FROM parties WHERE server = ? AND name_key = ?", (server, _key(name)))
        self._exec("DELETE FROM travels WHERE server = ? AND party_key = ?", (server, _key(name)))

    def save_session(self, server: str, party: str, data: dict) -> None:
        self._exec("INSERT INTO sessions (server, party_key, data) VALUES (?, ?, ?) "
                   "ON CONFLICT (server, party_key) DO UPDATE SET data = excluded.data",
                   (server, _key(party), json.dumps(data)))

    def load_session(self, server: str, party: str) -> dict | None:
        rows = self._exec("SELECT data FROM sessions WHERE server = ? AND party_key = ?", (server, _key(party)))
        return json.loads(rows[0][0]) if rows else None

    def update_session(self, server: str, party: str, change: Callable[[dict], None]) -> dict | None:
        """Load, change and save a session as one step, so two threads never undo each other's changes."""
        with self._lock:
            session = self.load_session(server, party)
            if session is not None:
                change(session)
                self.save_session(server, party, session)
            return session

    def delete_session(self, server: str, party: str) -> None:
        self._exec("DELETE FROM sessions WHERE server = ? AND party_key = ?", (server, _key(party)))

    # --- the party log -------------------------------------------------------------------
    def append_log(self, server: str, party: str, at: float, kind: str, author: str, text: str) -> None:
        self._exec("INSERT INTO party_log (server, party_key, at, kind, author, text) VALUES (?, ?, ?, ?, ?, ?)",
                   (server, _key(party), at, kind, author, text))

    def read_log(self, server: str, party: str, since: float | None = None) -> list[LogEntry]:
        rows = self._exec("SELECT at, kind, author, text FROM party_log WHERE server = ? AND party_key = ? "
                          "AND at >= ? ORDER BY at, id", (server, _key(party), -1.0 if since is None else since))
        return [LogEntry(float(a), k, au, t) for a, k, au, t in rows]

    # --- the Gift pool ----------------------------------------------------------------------
    def load_pool(self, server: str) -> GiftPool:
        rows = self._exec("SELECT data FROM gift_pools WHERE server = ?", (server,))
        return GiftPool.from_dict(json.loads(rows[0][0])) if rows else GiftPool()

    def save_pool(self, server: str, pool: GiftPool) -> None:
        self._exec("INSERT INTO gift_pools (server, data) VALUES (?, ?) "
                   "ON CONFLICT (server) DO UPDATE SET data = excluded.data", (server, json.dumps(pool.to_dict())))


    # --- admin requests (sibling claims now; lethal PvP in Phase 2) ---------------------------
    def save_request(self, server: str, request: dict) -> None:
        self._exec("INSERT INTO admin_requests (server, request_id, data) VALUES (?, ?, ?) "
                   "ON CONFLICT (server, request_id) DO UPDATE SET data = excluded.data",
                   (server, request["id"], json.dumps(request)))

    def load_request(self, server: str, request_id: str) -> dict | None:
        rows = self._exec("SELECT data FROM admin_requests WHERE server = ? AND request_id = ?", (server, request_id))
        return json.loads(rows[0][0]) if rows else None

    def requests(self, server: str) -> list[dict]:
        rows = self._exec("SELECT data FROM admin_requests WHERE server = ? ORDER BY request_id", (server,))
        return [json.loads(r[0]) for r in rows]

    # --- the world bible and journals -------------------------------------------------------
    def save_entry(self, server: str, entry: dict) -> None:
        self._exec("INSERT INTO world_bible (server, name_key, data) VALUES (?, ?, ?) "
                   "ON CONFLICT (server, name_key) DO UPDATE SET data = excluded.data",
                   (server, _name_key(entry["name"]), json.dumps(entry)))

    def load_entry(self, server: str, name: str) -> dict | None:
        rows = self._exec("SELECT data FROM world_bible WHERE server = ? AND name_key = ?", (server, _name_key(name)))
        return json.loads(rows[0][0]) if rows else None

    def entries(self, server: str) -> list[dict]:
        rows = self._exec("SELECT data FROM world_bible WHERE server = ? ORDER BY name_key", (server,))
        return [json.loads(r[0]) for r in rows]

    def delete_entry(self, server: str, name: str) -> None:
        self._exec("DELETE FROM world_bible WHERE server = ? AND name_key = ?", (server, _name_key(name)))

    # --- places (Plan 16b): keys come from places.place_key ------------------------------------
    def save_place(self, server: str, key: str, place: dict) -> None:
        self._exec("INSERT INTO places (server, name_key, data) VALUES (?, ?, ?) "
                   "ON CONFLICT (server, name_key) DO UPDATE SET data = excluded.data", (server, key, json.dumps(place)))

    def load_place(self, server: str, key: str) -> dict | None:
        rows = self._exec("SELECT data FROM places WHERE server = ? AND name_key = ?", (server, key))
        return json.loads(rows[0][0]) if rows else None

    def places(self, server: str) -> dict[str, dict]:
        """Every place on a server by its key, the first recorded first."""
        rows = self._exec("SELECT name_key, data FROM places WHERE server = ? ORDER BY name_key", (server,))
        return dict(sorted(((k, json.loads(d)) for k, d in rows), key=lambda kp: (kp[1]["at"], kp[0])))

    def delete_place(self, server: str, key: str) -> None:
        self._exec("DELETE FROM places WHERE server = ? AND name_key = ?", (server, key))

    def load_travels(self, server: str, party: str) -> dict:
        """`here`: the place a party is at. `known`: the places it has "been" to or "heard" of. `seen`: when it last
        knew how each one stands."""
        rows = self._exec("SELECT data FROM travels WHERE server = ? AND party_key = ?", (server, _key(party)))
        return {"here": None, "known": {}, "seen": {}, **(json.loads(rows[0][0]) if rows else {})}

    def update_travels(self, server: str, party: str, change: Callable[[dict], None]) -> dict:
        """Load, change and save a party's travels as one step."""
        with self._lock:
            travels = self.load_travels(server, party)
            change(travels)
            self._exec("INSERT INTO travels (server, party_key, data) VALUES (?, ?, ?) "
                       "ON CONFLICT (server, party_key) DO UPDATE SET data = excluded.data",
                       (server, _key(party), json.dumps(travels)))
            return travels

    def save_journal(self, server: str, character: str, data: dict) -> None:
        self._exec("INSERT INTO journals (server, name_key, data) VALUES (?, ?, ?) "
                   "ON CONFLICT (server, name_key) DO UPDATE SET data = excluded.data",
                   (server, _name_key(character), json.dumps(data)))

    def load_journal(self, server: str, character: str) -> dict | None:
        rows = self._exec("SELECT data FROM journals WHERE server = ? AND name_key = ?", (server, _name_key(character)))
        return json.loads(rows[0][0]) if rows else None

    # --- story profiles (Plan 6c) -------------------------------------------------------------
    def save_profile(self, server: str, name: str, data: dict) -> None:
        self._exec("INSERT INTO profiles (server, name_key, data) VALUES (?, ?, ?) "
                   "ON CONFLICT (server, name_key) DO UPDATE SET data = excluded.data",
                   (server, _name_key(name), json.dumps(data)))

    def load_profile(self, server: str, name: str) -> dict | None:
        rows = self._exec("SELECT data FROM profiles WHERE server = ? AND name_key = ?", (server, _name_key(name)))
        return json.loads(rows[0][0]) if rows else None

    def update_profile(self, server: str, name: str, change: Callable[[dict], None], default: dict) -> dict:
        """Load (or start from `default`), change and save a profile as one step."""
        with self._lock:
            profile = self.load_profile(server, name)
            profile = dict(default) if profile is None else profile
            change(profile)
            self.save_profile(server, name, profile)
            return profile

    def profiles(self, server: str) -> list[tuple[str, dict]]:
        """Every profile, the fallen's too, with the key load_profile takes."""
        rows = self._exec("SELECT name_key, data FROM profiles WHERE server = ? ORDER BY name_key", (server,))
        return [(k, json.loads(d)) for k, d in rows]

    # --- players: what belongs to the person, not the character (Plan 16) -------------------
    def load_player(self, server: str, player: str) -> dict:
        """`agreed`: to being painted. `rerolls`: of the first two, how many are left. `rerolled`: when they last did.
        `painting`: the picture under way, and what to give back if it fails."""
        rows = self._exec("SELECT data FROM players WHERE server = ? AND player = ?", (server, player))
        return {"agreed": False, "rerolls": 2, "rerolled": None, "painting": None,
                **(json.loads(rows[0][0]) if rows else {})}

    def update_player(self, server: str, player: str, change: Callable[[dict], None]) -> dict:
        """Load, change and save a player's record as one step."""
        with self._lock:
            record = self.load_player(server, player)
            change(record)
            self._exec("INSERT INTO players (server, player, data) VALUES (?, ?, ?) "
                       "ON CONFLICT (server, player) DO UPDATE SET data = excluded.data",
                       (server, player, json.dumps(record)))
            return record

    def players(self, server: str) -> list[str]:
        return [r[0] for r in self._exec("SELECT player FROM players WHERE server = ? ORDER BY player", (server,))]

    # --- fights (Plan 8a) -------------------------------------------------------------------
    def save_fight(self, server: str, party: str, data: dict) -> None:
        self._exec("INSERT INTO fights (server, party_key, data) VALUES (?, ?, ?) "
                   "ON CONFLICT (server, party_key) DO UPDATE SET data = excluded.data",
                   (server, _key(party), json.dumps(data)))

    def load_fight(self, server: str, party: str) -> dict | None:
        rows = self._exec("SELECT data FROM fights WHERE server = ? AND party_key = ?", (server, _key(party)))
        return json.loads(rows[0][0]) if rows else None

    def fights(self, server: str) -> list[dict]:
        rows = self._exec("SELECT data FROM fights WHERE server = ? ORDER BY party_key", (server,))
        return [json.loads(r[0]) for r in rows]

    def delete_fight(self, server: str, party: str) -> None:
        self._exec("DELETE FROM fights WHERE server = ? AND party_key = ?", (server, _key(party)))

    # --- duels (Plan 14) --------------------------------------------------------------------
    _DUEL_COUNT = "#"                 # the row that remembers the last number given out

    def save_duel(self, server: str, duel: dict) -> None:
        self._put_duel(server, duel["id"], duel)

    def _put_duel(self, server: str, duel_id: str, data: dict) -> None:
        self._exec("INSERT INTO duels (server, duel_id, data) VALUES (?, ?, ?) "
                   "ON CONFLICT (server, duel_id) DO UPDATE SET data = excluded.data",
                   (server, duel_id, json.dumps(data)))

    def load_duel(self, server: str, duel_id: str) -> dict | None:
        rows = self._exec("SELECT data FROM duels WHERE server = ? AND duel_id = ?", (server, duel_id))
        return json.loads(rows[0][0]) if rows else None

    def duels(self, server: str) -> list[dict]:
        rows = self._exec("SELECT data FROM duels WHERE server = ? AND duel_id <> ? ORDER BY duel_id",
                          (server, self._DUEL_COUNT))
        return [json.loads(r[0]) for r in rows]

    def delete_duel(self, server: str, duel_id: str) -> None:
        self._exec("DELETE FROM duels WHERE server = ? AND duel_id = ?", (server, duel_id))

    def next_duel_id(self, server: str) -> str:
        """⚔1, ⚔2, …: a number is never given out twice, so an old button can't reach a new duel."""
        with self._lock:
            n = (self.load_duel(server, self._DUEL_COUNT) or {"last": 0})["last"] + 1
            self._put_duel(server, self._DUEL_COUNT, {"last": n})
            return f"{DUEL_MARK}{n}"

    # --- quests (Plan 17) -------------------------------------------------------------------
    _QUEST_BOARD = "#"                # the row that remembers the last number given out, and when the board was filled

    def save_quest(self, server: str, quest: dict) -> None:
        self._put_quest(server, quest["id"], quest)

    def _put_quest(self, server: str, quest_id: str, data: dict) -> None:
        self._exec("INSERT INTO quests (server, quest_id, data) VALUES (?, ?, ?) "
                   "ON CONFLICT (server, quest_id) DO UPDATE SET data = excluded.data",
                   (server, quest_id, json.dumps(data)))

    def load_quest(self, server: str, quest_id: str) -> dict | None:
        rows = self._exec("SELECT data FROM quests WHERE server = ? AND quest_id = ?", (server, quest_id))
        return json.loads(rows[0][0]) if rows else None

    def quests(self, server: str) -> list[dict]:
        """Every quest still remembered, oldest first."""
        rows = self._exec("SELECT data FROM quests WHERE server = ? AND quest_id <> ?", (server, self._QUEST_BOARD))
        return sorted((json.loads(r[0]) for r in rows), key=lambda q: int(q["id"]))

    def delete_quest(self, server: str, quest_id: str) -> None:
        self._exec("DELETE FROM quests WHERE server = ? AND quest_id = ?", (server, quest_id))

    def load_board(self, server: str) -> dict:
        """{"last": the last quest's number, "next": when the board may be filled again}."""
        return self.load_quest(server, self._QUEST_BOARD) or {"last": 0, "next": 0.0}

    def update_board(self, server: str, change: Callable[[dict], None]) -> dict:
        with self._lock:
            board = self.load_board(server)
            change(board)
            self._put_quest(server, self._QUEST_BOARD, board)
            return board

    def next_quest_id(self, server: str) -> str:
        """1, 2, …: a number is never given out twice, so an old button can't reach a new quest."""
        return str(self.update_board(server, lambda b: b.update(last=b["last"] + 1))["last"])

    # --- the welcome's posts and tickets (Plan 17b) --------------------------------------------
    def save_notice(self, server: str, key: str, data: dict) -> None:
        self._exec("INSERT INTO notices (server, notice_key, data) VALUES (?, ?, ?) "
                   "ON CONFLICT (server, notice_key) DO UPDATE SET data = excluded.data", (server, key, json.dumps(data)))

    def notices(self, server: str) -> dict[str, dict]:
        """Which message holds each post, by its key: "faq:1"."""
        rows = self._exec("SELECT notice_key, data FROM notices WHERE server = ?", (server,))
        return {key: json.loads(data) for key, data in rows}

    def delete_notice(self, server: str, key: str) -> None:
        self._exec("DELETE FROM notices WHERE server = ? AND notice_key = ?", (server, key))

    _TICKET_COUNT = "#"               # the row that remembers the last number given out

    def save_ticket(self, server: str, ticket: dict) -> None:
        self._put_ticket(server, ticket["id"], ticket)

    def _put_ticket(self, server: str, ticket_id: str, data: dict) -> None:
        self._exec("INSERT INTO tickets (server, ticket_id, data) VALUES (?, ?, ?) "
                   "ON CONFLICT (server, ticket_id) DO UPDATE SET data = excluded.data",
                   (server, ticket_id, json.dumps(data)))

    def load_ticket(self, server: str, ticket_id: str) -> dict | None:
        rows = self._exec("SELECT data FROM tickets WHERE server = ? AND ticket_id = ?", (server, ticket_id))
        return json.loads(rows[0][0]) if rows else None

    def tickets(self, server: str) -> list[dict]:
        """Every ticket still remembered, oldest first."""
        rows = self._exec("SELECT data FROM tickets WHERE server = ? AND ticket_id <> ?", (server, self._TICKET_COUNT))
        return sorted((json.loads(r[0]) for r in rows), key=lambda t: int(t["id"]))

    def delete_ticket(self, server: str, ticket_id: str) -> None:
        self._exec("DELETE FROM tickets WHERE server = ? AND ticket_id = ?", (server, ticket_id))

    def next_ticket_id(self, server: str) -> str:
        """1, 2, …: a number is never given out twice, so an old button can't close a new ticket."""
        with self._lock:
            n = (self.load_ticket(server, self._TICKET_COUNT) or {"last": 0})["last"] + 1
            self._put_ticket(server, self._TICKET_COUNT, {"last": n})
            return str(n)

    # --- tournaments (Plan 8c) --------------------------------------------------------------
    def save_tournament(self, server: str, party: str, data: dict) -> None:
        self._exec("INSERT INTO tournaments (server, party_key, data) VALUES (?, ?, ?) "
                   "ON CONFLICT (server, party_key) DO UPDATE SET data = excluded.data",
                   (server, _key(party), json.dumps(data)))

    def tournaments(self, server: str) -> list[dict]:
        rows = self._exec("SELECT data FROM tournaments WHERE server = ? ORDER BY party_key", (server,))
        return [json.loads(r[0]) for r in rows]

    def load_tournament(self, server: str, party: str) -> dict | None:
        rows = self._exec("SELECT data FROM tournaments WHERE server = ? AND party_key = ?", (server, _key(party)))
        return json.loads(rows[0][0]) if rows else None

    # --- the White Void (Plan 7) -----------------------------------------------------------
    def save_creation(self, server: str, player: str, data: dict) -> None:
        self._exec("INSERT INTO creations (server, player, data) VALUES (?, ?, ?) "
                   "ON CONFLICT (server, player) DO UPDATE SET data = excluded.data", (server, player, json.dumps(data)))

    def load_creation(self, server: str, player: str) -> dict | None:
        rows = self._exec("SELECT data FROM creations WHERE server = ? AND player = ?", (server, player))
        return json.loads(rows[0][0]) if rows else None

    def creations(self, server: str) -> list[dict]:
        rows = self._exec("SELECT data FROM creations WHERE server = ? ORDER BY player", (server,))
        return [json.loads(r[0]) for r in rows]

    def delete_creation(self, server: str, player: str) -> None:
        self._exec("DELETE FROM creations WHERE server = ? AND player = ?", (server, player))

    # --- session wrap-ups waiting to run (own table: the DM's worker thread owns them) -----------
    def save_wrapup(self, server: str, party: str, data: dict) -> None:
        self._exec("INSERT INTO wrapups (server, party_key, data) VALUES (?, ?, ?) "
                   "ON CONFLICT (server, party_key) DO UPDATE SET data = excluded.data",
                   (server, _key(party), json.dumps(data)))

    def load_wrapup(self, server: str, party: str) -> dict | None:
        rows = self._exec("SELECT data FROM wrapups WHERE server = ? AND party_key = ?", (server, _key(party)))
        return json.loads(rows[0][0]) if rows else None

    def wrapups(self, server: str) -> list[dict]:
        rows = self._exec("SELECT data FROM wrapups WHERE server = ? ORDER BY party_key", (server,))
        return [json.loads(r[0]) for r in rows]

    def delete_wrapup(self, server: str, party: str) -> None:
        self._exec("DELETE FROM wrapups WHERE server = ? AND party_key = ?", (server, _key(party)))

    # --- spend --------------------------------------------------------------------------------
    def record_spend(self, server: str, at: float, kind: str, cents: int, note: str) -> None:
        self._exec("INSERT INTO spend (server, at, kind, cents, note) VALUES (?, ?, ?, ?, ?)",
                   (server, at, kind, cents, note))

    def spend_since(self, server: str, since: float) -> list[SpendEntry]:
        rows = self._exec("SELECT at, kind, cents, note FROM spend WHERE server = ? AND at >= ? ORDER BY at, id",
                          (server, since))
        return [SpendEntry(float(a), k, int(c), n) for a, k, c, n in rows]


class SqliteStore(SqlStore):
    def __init__(self, path: str = ":memory:") -> None:
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._init_schema()


class PostgresStore(SqlStore):
    _ph = "%s"
    _row_lock = " FOR UPDATE"
    _serial = "BIGSERIAL PRIMARY KEY"

    def _after_import(self, cur, table: str, columns: list[str]) -> None:
        if "id" in columns:
            cur.execute(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                        f"COALESCE((SELECT MAX(id) FROM {table}), 1))")

    def __init__(self, url: str) -> None:
        import psycopg  # the bot extra; imported only here

        self._lock = threading.RLock()
        self._conn = psycopg.connect(url)
        self._init_schema()


def open_store(database_url: str) -> SqlStore:
    """sqlite:///path (or sqlite:///:memory:) or postgresql://... ."""
    if database_url.startswith("sqlite:///"):
        return SqliteStore(database_url.removeprefix("sqlite:///"))
    if database_url.startswith(("postgresql://", "postgres://")):
        return PostgresStore(database_url)
    raise ValueError(f"DATABASE_URL must start with sqlite:/// or postgresql://, not '{database_url}'.")
