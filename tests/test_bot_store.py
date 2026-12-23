"""Store contract tests: always against SQLite, and against Postgres when ISEKAI_TEST_DATABASE_URL is set."""
import os
from dataclasses import replace

import pytest

from isekai_dm.bot.store import PostgresStore, SqliteStore, open_store
from isekai_dm.gifts.library import find

PG_URL = os.environ.get("ISEKAI_TEST_DATABASE_URL")


@pytest.fixture(params=["sqlite", "postgres"])
def store(request):
    if request.param == "sqlite":
        s = SqliteStore(":memory:")
    else:
        if not PG_URL:
            pytest.skip("Set ISEKAI_TEST_DATABASE_URL to run the Postgres contract tests.")
        s = PostgresStore(PG_URL)
        s.wipe()
    yield s
    s.close()


def test_characters(store, kaito, mira):
    assert store.character_of("s1", "u1") is None
    store.save_character("s1", "u1", kaito)
    assert store.character_of("s1", "u1") == kaito
    assert store.character_named("s1", "kaito") == ("u1", kaito)
    gifted = replace(kaito, gift_id=find("Ember Veins").id, current_hp=3)
    store.save_character("s1", "u1", gifted)
    assert store.character_of("s1", "u1") == gifted
    store.mark_dead("s1", "u1")
    assert store.character_of("s1", "u1") is None
    assert store.character_named("s1", "Kaito") is None
    store.save_character("s1", "u1", mira)
    assert store.character_of("s1", "u1") == mira


def test_parties_and_sessions(store):
    store.save_party("s1", {"name": "Lanterns", "leader": "u1", "members": ["u1"]})
    store.save_party("s1", {"name": "Ravens", "leader": "u2", "members": ["u2"]})
    assert store.load_party("s1", "lanterns")["leader"] == "u1"
    store.save_party("s1", {"name": "Lanterns", "leader": "u3", "members": ["u3"]})
    assert store.load_party("s1", "Lanterns")["leader"] == "u3"
    assert [p["name"] for p in store.parties("s1")] == ["Lanterns", "Ravens"]
    store.delete_party("s1", "Ravens")
    assert store.load_party("s1", "Ravens") is None
    assert store.load_session("s1", "Lanterns") is None
    store.save_session("s1", "Lanterns", {"started": 10.0})
    assert store.load_session("s1", "Lanterns") == {"started": 10.0}
    store.delete_session("s1", "Lanterns")
    assert store.load_session("s1", "Lanterns") is None


def test_party_log(store):
    for i, text in enumerate(("hello", "we go north", "a goblin!")):
        store.append_log("s1", "Lanterns", 100.0 + i, "chat", f"u{i}", text)
    entries = store.read_log("s1", "Lanterns")
    assert [e.text for e in entries] == ["hello", "we go north", "a goblin!"]
    assert [e.text for e in store.read_log("s1", "Lanterns", since=101.0)] == ["we go north", "a goblin!"]
    assert entries[0].kind == "chat" and entries[0].author == "u0" and entries[0].at == 100.0


def test_gift_pool(store):
    pool = store.load_pool("s1")
    assert pool.to_dict()["holders"] == {}
    pool.holders[find("Ember Veins").id] = ["Kaito"]
    store.save_pool("s1", pool)
    assert store.load_pool("s1").gift_of("Kaito") == find("Ember Veins").id


def test_servers_are_isolated(store, kaito):
    store.save_character("s1", "u1", kaito)
    store.save_party("s1", {"name": "Lanterns", "leader": "u1", "members": ["u1"]})
    store.append_log("s1", "Lanterns", 1.0, "chat", "u1", "hi")
    pool = store.load_pool("s1")
    pool.disable(find("Ember Veins").id)
    store.save_pool("s1", pool)
    assert store.character_of("s2", "u1") is None and store.character_named("s2", "Kaito") is None
    assert store.load_party("s2", "Lanterns") is None and store.parties("s2") == []
    assert store.read_log("s2", "Lanterns") == []
    assert store.load_pool("s2").disabled == set()


def test_open_store(tmp_path):
    s = open_store(f"sqlite:///{tmp_path / 'x.db'}")
    assert isinstance(s, SqliteStore)
    s.close()
    with pytest.raises(ValueError, match="DATABASE_URL"):
        open_store("mysql://nope")


def test_spend(store):
    store.record_spend("s1", 100.0, "ai", 12, "narration")
    store.record_spend("s1", 200.0, "image", 4, "portrait")
    store.record_spend("s2", 150.0, "ai", 99, "other server")
    assert [(e.kind, e.cents, e.note) for e in store.spend_since("s1", 0.0)] == [("ai", 12, "narration"),
                                                                                ("image", 4, "portrait")]
    assert [e.cents for e in store.spend_since("s1", 150.0)] == [4]


def test_admin_requests(store):
    store.save_request("s1", {"id": "claim-1", "kind": "sibling", "status": "pending"})
    store.save_request("s1", {"id": "claim-2", "kind": "sibling", "status": "approved"})
    store.save_request("s2", {"id": "claim-1", "kind": "sibling", "status": "denied"})
    assert store.load_request("s1", "claim-1")["status"] == "pending"
    store.save_request("s1", {"id": "claim-1", "kind": "sibling", "status": "withdrawn"})
    assert store.load_request("s1", "claim-1")["status"] == "withdrawn"
    assert [r["id"] for r in store.requests("s1")] == ["claim-1", "claim-2"]
    assert store.load_request("s3", "claim-1") is None


def test_update_session_is_one_step_across_threads():
    import threading

    from isekai_dm.bot.store import SqliteStore
    store = SqliteStore()
    store.save_session("g", "P", {"messages": 0, "tokens": 0})

    def bump(key):
        for _ in range(200):
            store.update_session("g", "P", lambda s: s.__setitem__(key, s[key] + 1))

    threads = [threading.Thread(target=bump, args=(k,)) for k in ("messages", "tokens", "messages")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert store.load_session("g", "P") == {"messages": 400, "tokens": 200}
    assert store.update_session("g", "missing", lambda s: None) is None


def test_world_bible_and_journals(store):
    assert store.entries("s1") == [] and store.load_entry("s1", "Kaela") is None
    entry = {"kind": "person", "name": "Kaela  Voss", "text": "A ferrywoman.", "source": "party:Lanterns", "at": 1.0}
    store.save_entry("s1", entry)
    assert store.load_entry("s1", "kaela voss") == entry
    store.save_entry("s1", {**entry, "text": "Owes Kaito a favor."})
    assert [e["text"] for e in store.entries("s1")] == ["Owes Kaito a favor."]
    store.save_entry("s1", {**entry, "name": "Aldmere", "kind": "place"})
    assert [e["name"] for e in store.entries("s1")] == ["Aldmere", "Kaela  Voss"]
    assert store.entries("s2") == []
    store.delete_entry("s1", "KAELA VOSS")
    assert [e["name"] for e in store.entries("s1")] == ["Aldmere"]
    assert store.load_journal("s1", "Kaito") is None
    store.save_journal("s1", "Kaito", {"text": "Kaito arrived.", "sessions": 1})
    assert store.load_journal("s1", "kaito") == {"text": "Kaito arrived.", "sessions": 1}
    assert store.load_journal("s2", "Kaito") is None


def test_profiles(store):
    assert store.load_profile("s1", "Kaito") is None
    store.save_profile("s1", "Kaito", {"goal": "x"})
    assert store.load_profile("s1", "  KAITO ") == {"goal": "x"}
    assert store.load_profile("s2", "Kaito") is None
    out = store.update_profile("s1", "Mira", lambda p: p.__setitem__("n", p["n"] + 1), default={"n": 0})
    assert out == {"n": 1} == store.load_profile("s1", "mira")


def test_update_profile_is_one_step_across_threads():
    import threading

    from isekai_dm.bot.store import SqliteStore
    store = SqliteStore()

    def bump():
        for _ in range(100):
            store.update_profile("g", "Kaito", lambda p: p.__setitem__("n", p["n"] + 1), default={"n": 0})

    threads = [threading.Thread(target=bump) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert store.load_profile("g", "kaito") == {"n": 200}


def test_creations(store):
    assert store.load_creation("s1", "u1") is None and store.creations("s1") == []
    store.save_creation("s1", "u1", {"step": "class"})
    store.save_creation("s2", "u1", {"step": "name"})
    assert store.load_creation("s1", "u1") == {"step": "class"}
    assert store.creations("s1") == [{"step": "class"}]
    store.delete_creation("s1", "u1")
    assert store.load_creation("s1", "u1") is None and store.load_creation("s2", "u1") == {"step": "name"}


def test_fights(store):
    assert store.load_fight("s1", "Lanterns") is None
    store.save_fight("s1", "Lanterns", {"round": 1})
    assert store.load_fight("s1", "lanterns") == {"round": 1} and store.fights("s1") == [{"round": 1}]
    store.delete_fight("s1", "Lanterns")
    assert store.fights("s1") == []



def test_tournaments(store):
    assert store.load_tournament("s1", "Lanterns") is None
    store.save_tournament("s1", "Lanterns", {"round": 0})
    store.save_tournament("s1", "Lanterns", {"round": 1})
    assert store.load_tournament("s1", "lanterns") == {"round": 1}


def test_laid_to_rest_the_fallen_move_aside_and_free_their_name(store, kaito, mira):
    store.save_character("g", "u1", kaito)
    store.save_profile("g", "Kaito", {"graduated": True})
    store.save_journal("g", "Kaito", {"text": "The shrine.", "sessions": 1})
    assert store.lay_to_rest("g", "u1") == "Kaito (fallen)"
    assert store.character_of("g", "u1") is None and store.character_named("g", "Kaito") is None
    player, ch = store.fallen_named("g", "kaito")             # the plain name finds the fallen while it's free
    assert player == "u1" and ch.name == "Kaito (fallen)"
    assert store.load_profile("g", "Kaito (fallen)") == {"graduated": True} and store.load_profile("g", "Kaito") is None
    assert store.load_journal("g", "Kaito (fallen)")["text"] == "The shrine."
    store.save_character("g", "u2", kaito)                    # someone else may be Kaito now, from scratch
    assert store.character_named("g", "Kaito")[0] == "u2"
    assert store.fallen_named("g", "Kaito (fallen)")[0] == "u1"
    assert store.lay_to_rest("g", "u2") == "Kaito (fallen 2)"
    assert [c.name for c in store.fallen_of("g", "u1")] == ["Kaito (fallen)"]
    store.save_character("g", "u1", mira)
    assert store.lay_to_rest("g", "u3") is None              # no living character: nothing to do


def test_changing_two_characters(store, kaito, mira):
    """Plan 13: both are saved or neither, whichever driver."""
    store.save_character("s1", "u1", kaito)
    store.save_character("s1", "u2", mira)

    def pay(a, b):
        return replace(a, copper=1), replace(b, copper=2)
    store.update_two("s1", "u1", "u2", pay)
    assert (store.character_of("s1", "u1").copper, store.character_of("s1", "u2").copper) == (1, 2)

    def spoil(a, b):
        raise ValueError("no")
    with pytest.raises(ValueError):
        store.update_two("s1", "u1", "u2", spoil)
    with pytest.raises(LookupError):
        store.update_character("s2", "u1", lambda ch: ch)
    assert store.character_of("s1", "u1").copper == 1
