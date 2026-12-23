import json
import threading

import pytest

from isekai_dm.bot import BotError
from isekai_dm.bot.backup import export_all, import_all
from isekai_dm.bot.bible import admin_add
from isekai_dm.bot.places import (
    KINDS,
    LOOK_WORDS,
    around,
    arrive,
    change,
    find_place,
    place_key,
    undo_change,
)
from isekai_dm.bot.store import SqliteStore

LOOK = "A walled harbor town of grey stone. Gulls circle over tar-black docks."


@pytest.fixture
def store():
    return SqliteStore()


def call(name="Saltmere", kind="settlement", look=LOOK, **more):
    return {"name": name, "kind": kind, "look": look, "inside": "", "from": "", "direction": "", "distance": "",
            "nearby": [], "show": False, **more}


def near(name, direction="north", kind="building", distance="near"):
    return {"name": name, "kind": kind, "direction": direction, "distance": distance}


def burn(name="Saltmere", what="Raiders burned it to the ground.", kind="ruin", look="Black timbers over cold ash.",
         **more):
    return {"name": name, "what": what, "kind": kind, "look": look, "show": False, **more}


def go(store, now=1.0, party="Lanterns", **c):
    out = arrive(store, "g", party, call(**c), now)
    assert not out.error, out.error
    return out


# --- arriving ------------------------------------------------------------------------------------------
def test_arrive(store):
    out = go(store)
    assert out.new and not out.news
    assert (out.place["name"], out.place["kind"], out.place["look"]) == ("Saltmere", "settlement", LOOK)
    t = store.load_travels("g", "Lanterns")
    assert t["here"] == "saltmere" and t["known"] == {"saltmere": "been"}
    assert store.load_place("g", "saltmere") == out.place


def test_again(store):
    go(store)
    go(store, 2.0, name="Old Mill", kind="building", look="A mill with one sail.")
    before = store.load_place("g", "saltmere")
    out = go(store, 3.0, look="Something else entirely.", kind="forest")
    assert not out.new and out.place["look"] == LOOK and out.place["kind"] == "settlement"
    assert store.load_place("g", "saltmere") == before
    assert store.load_travels("g", "Lanterns")["here"] == "saltmere"


def test_one_place_two_names(store):
    go(store)
    for name in ("the town of Saltmere", "SALTMERE", " The  Saltmere "):
        assert not go(store, name=name).new
    assert go(store, name="Saltmere Docks").new
    assert len(store.places("g")) == 2
    assert place_key("The City of the Moon") == "moon"
    assert place_key("The") == "the"                  # never an empty key


def test_links(store):
    go(store)
    out = go(store, 2.0, name="Old Mill", **{"from": "Saltmere", "direction": "north", "distance": "far"})
    assert out.place["links"] == [{"to": "saltmere", "direction": "north", "steps": 2}]
    go(store, 3.0, **{"from": "Old Mill", "direction": "east", "distance": "near"})      # the first record stands
    assert store.load_place("g", "saltmere")["links"] == []
    assert len(store.load_place("g", "old mill")["links"]) == 1


def test_nearby(store):
    go(store, nearby=[near("Old Mill"), near("Drowned Chapel", "east", "ruin", "far")])
    t = store.load_travels("g", "Lanterns")
    assert t["known"] == {"saltmere": "been", "old mill": "heard", "drowned chapel": "heard"}
    chapel = store.load_place("g", "drowned chapel")
    assert chapel["look"] == "" and chapel["links"] == [{"to": "saltmere", "direction": "east", "steps": 2}]
    out = go(store, 2.0, name="Old Mill", kind="building", look="A mill with one sail.",
             nearby=[near("Saltmere", "south", "settlement")])
    assert out.new and out.place["look"] == "A mill with one sail."
    known = store.load_travels("g", "Lanterns")["known"]
    assert known["old mill"] == "been" and known["saltmere"] == "been"          # never back to "heard"
    assert store.load_place("g", "saltmere")["links"] == []                    # they were linked already


def test_straight_into_an_inn(store):
    go(store, name="Gull Inn", kind="building", look="Low beams and a smoky hearth.", inside="Saltmere")
    town = store.load_place("g", "saltmere")
    assert (town["name"], town["kind"], town["look"]) == ("Saltmere", "other", "")
    assert store.load_travels("g", "Lanterns")["known"]["saltmere"] == "been"
    out = go(store, 2.0)
    assert out.new and out.place["kind"] == "settlement" and out.place["look"] == LOOK


def test_leaving_the_inn(store):
    go(store)
    go(store, 2.0, name="Gull Inn", inside="Saltmere", **{"from": "Saltmere"})
    assert store.load_place("g", "gull inn")["links"] == []
    out = go(store, 3.0, name="Old Mill", **{"from": "Gull Inn", "direction": "north", "distance": "near"})
    assert out.place["links"] == [{"to": "saltmere", "direction": "north", "steps": 1}]


def test_a_heard_place_turns_out_to_be_inside(store):
    go(store, nearby=[near("Gull Inn")])
    go(store, 2.0, name="Gull Inn", kind="building", look="Low beams.", inside="Saltmere")
    assert store.load_place("g", "gull inn")["inside"] == "saltmere"


def test_two_parties(store):
    go(store, nearby=[near("Old Mill")])
    out = go(store, 2.0, party="Ravens", look="Not this.")
    assert not out.new and out.place["look"] == LOOK
    assert store.load_travels("g", "Ravens")["known"] == {"saltmere": "been"}
    assert "Old Mill" not in around(store, "g", "Ravens")
    assert store.places("another") == {}


def test_inside_itself(store):
    assert go(store, inside="the town of Saltmere").place["inside"] is None
    go(store, 2.0, name="Undercroft", kind="room", inside="Gull Inn")
    out = go(store, 3.0, name="Gull Inn", inside="Undercroft")
    assert out.place["inside"] is None and out.place["look"] == LOOK


def test_unknown_from(store):
    go(store)
    out = arrive(store, "g", "Lanterns", call(name="Old Mill", **{"from": "Saltmarsh", "direction": "north"}), 2.0)
    assert "Saltmere" in out.error and out.place is None
    assert store.load_place("g", "old mill") is None


@pytest.mark.parametrize("bad", [
    {}, {"name": "Saltmere"}, call(name=""), call(name="x" * 200), call(kind="palace"), call(name=7),
    call(nearby="none"), call(nearby=[{"name": "Mill"}]), call(nearby=[near("Mill", "up")]),
    call(nearby=[near(f"Mill {n}") for n in range(4)]), call(inside="y" * 200), call(look=""), call(inside=[]),
    call(nearby=["Mill"])])
def test_bad_input(store, bad):
    out = arrive(store, "g", "Lanterns", bad, 1.0)
    assert out.error and out.place is None
    assert store.places("g") == {} and store.load_travels("g", "Lanterns")["here"] is None


def test_a_direction_is_needed_with_from(store):
    go(store)
    assert "direction" in arrive(store, "g", "Lanterns", call(name="Mill", **{"from": "Saltmere"}), 2.0).error


def test_a_long_look_is_cut_at_a_sentence(store):
    out = go(store, look="Grey walls stand here. " + "word " * 80)
    assert out.place["look"] == "Grey walls stand here."
    assert LOOK_WORDS == 40 and "settlement" in KINDS


def test_two_at_once(store):
    ready = threading.Barrier(2)

    def visit(party):
        ready.wait()
        arrive(store, "g", party, call(look=f"As {party} saw it."), 1.0)
    threads = [threading.Thread(target=visit, args=(p,)) for p in ("Lanterns", "Ravens")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert list(store.places("g")) == ["saltmere"]
    assert all(store.load_travels("g", p)["here"] == "saltmere" for p in ("Lanterns", "Ravens"))


# --- places change ----------------------------------------------------------------------------------------
def test_change(store):
    place = go(store).place
    store.save_place("g", "saltmere", {**place, "picture": "pic-1", "painting": "pic-2"})
    out = change(store, "g", "Lanterns", burn(), 5.0)
    assert not out.error and out.line == "🗺️ Saltmere has changed: Raiders burned it to the ground."
    now = store.load_place("g", "saltmere")
    assert (now["kind"], now["look"], now["picture"], now["painting"]) == ("ruin", "Black timbers over cold ash.", None,
                                                                           None)
    assert now["changes"] == [{"at": 5.0, "party": "Lanterns", "what": "Raiders burned it to the ground.",
                               "kind": "settlement", "look": LOOK, "picture": "pic-1"}]
    entry = store.load_entry("g", "What became of Saltmere")
    assert entry["kind"] == "event" and "burned" in entry["text"] and "ash" in entry["text"]
    change(store, "g", "Lanterns", burn(what="The guild rebuilt it.", kind="settlement", look="New pine houses."), 6.0)
    assert "rebuilt" in store.load_entry("g", "What became of Saltmere")["text"]
    assert len(store.entries("g")) == 1 and len(store.load_place("g", "saltmere")["changes"]) == 2


def test_a_change_outlives_the_next_visit(store):
    go(store)
    change(store, "g", "Lanterns", burn(), 5.0)
    assert go(store, 6.0).place["look"] == "Black timbers over cold ash."


def test_change_far_away(store):
    go(store, nearby=[near("Old Mill")])
    assert not change(store, "g", "Lanterns", burn("Old Mill"), 2.0).error
    go(store, 3.0, party="Ravens", name="Glass Tower")
    out = change(store, "g", "Lanterns", burn("Glass Tower"), 4.0)
    assert out.error and store.load_place("g", "glass tower")["changes"] == []
    assert "Glass Tower" not in out.error.replace("Glass Tower isn't", "")       # not in the list of what they know


@pytest.mark.parametrize("bad", [{}, burn(what=""), burn(look=""), burn(kind="palace"), burn(name=3)])
def test_bad_change(store, bad):
    go(store)
    assert change(store, "g", "Lanterns", bad, 2.0).error
    assert store.load_place("g", "saltmere")["changes"] == []


def test_news(store):
    go(store, party="Ravens")
    go(store, 2.0, party="Ravens", name="Glass Tower")
    go(store, 3.0)
    change(store, "g", "Lanterns", burn(), 5.0)
    assert go(store, 6.0).news == []                                   # they were there
    assert go(store, 7.0, party="Ravens").news == ["Raiders burned it to the ground."]
    assert go(store, 8.0, party="Ravens").news == []


def test_no_news_for_strangers(store):
    go(store)
    change(store, "g", "Lanterns", burn(), 5.0)
    assert go(store, 6.0, party="Ravens").news == []


def test_undo(store):
    place = go(store).place
    store.save_place("g", "saltmere", {**place, "picture": "pic-1"})
    change(store, "g", "Lanterns", burn(), 5.0)
    change(store, "g", "Lanterns", burn(what="It was rebuilt.", kind="settlement", look="New pine houses."), 6.0)
    store.save_place("g", "saltmere", {**store.load_place("g", "saltmere"), "picture": "pic-3", "painting": "pic-4"})
    back, dropped = undo_change(store, "g", "the town of saltmere", 7.0)
    assert (back["kind"], back["picture"], back["painting"], dropped) == ("ruin", None, None, "pic-3")
    assert "burned" in store.load_entry("g", "What became of Saltmere")["text"]
    back, dropped = undo_change(store, "g", "Saltmere", 8.0)
    assert (back["kind"], back["look"], back["picture"], back["changes"], dropped) == ("settlement", LOOK, "pic-1", [],
                                                                                       None)
    assert store.load_entry("g", "What became of Saltmere") is None
    with pytest.raises(BotError, match="hasn't changed"):
        undo_change(store, "g", "Saltmere", 9.0)


def test_news_after_an_undo(store):
    go(store, party="Ravens")
    go(store)
    change(store, "g", "Lanterns", burn(), 5.0)
    go(store, 6.0, party="Ravens")
    undo_change(store, "g", "Saltmere", 7.0)
    change(store, "g", "Lanterns", burn(what="The sea took it."), 8.0)
    assert go(store, 9.0, party="Ravens").news == ["The sea took it."]


def test_the_bible_is_safe(store):
    go(store)
    admin_add(store, "g", "u1", "event", "What became of Saltmere", "The owner's own words.", 2.0)
    change(store, "g", "Lanterns", burn(), 5.0)
    undo_change(store, "g", "Saltmere", 6.0)
    assert store.load_entry("g", "What became of Saltmere")["text"] == "The owner's own words."


# --- reading them back ------------------------------------------------------------------------------------
def test_find_place(store):
    go(store)
    assert find_place(store, "g", "the town of saltmere")["name"] == "Saltmere"
    assert find_place(store, "g", "Nowhere") is None and find_place(store, "g", "") is None


def test_around(store):
    assert around(store, "g", "Lanterns") == ""
    go(store, nearby=[near("Old Mill"), near("Drowned Chapel", "east", "ruin", "far")])
    go(store, 2.0, name="Gull Inn", kind="building", look="Low beams.", inside="Saltmere")
    text = around(store, "g", "Lanterns")
    assert "Gull Inn (building), inside Saltmere: Low beams." in text
    go(store, 3.0)
    text = around(store, "g", "Lanterns")
    assert LOOK in text and "Old Mill lies north, near" in text and "Drowned Chapel lies east, far" in text
    assert "Gull Inn" in text
    change(store, "g", "Lanterns", burn(), 5.0)
    text = around(store, "g", "Lanterns")
    assert "Raiders burned it to the ground." in text and LOOK not in text
    go(store, 6.0, name="Old Mill", look="One sail.")
    assert "Saltmere lies south, near" in around(store, "g", "Lanterns")          # read backwards


# --- keeping them -----------------------------------------------------------------------------------------
def test_old_backup(store):
    go(store)
    data = json.loads(json.dumps(export_all(store, 1.0)))
    copy = SqliteStore()
    import_all(copy, data)
    assert copy.places("g") == store.places("g") and copy.load_travels("g", "Lanterns")["here"] == "saltmere"
    for table in ("places", "travels"):
        del data["tables"][table]
    old = SqliteStore()
    import_all(old, data)
    assert old.places("g") == {} and old.load_travels("g", "Lanterns") == {"here": None, "known": {}, "seen": {}}


def test_party_disbands(store):
    go(store)
    store.delete_party("g", "Lanterns")
    assert store.load_travels("g", "Lanterns")["here"] is None and store.load_place("g", "saltmere")


def test_what_stands_inside_a_changed_place(store):
    go(store)
    go(store, 2.0, name="Gull Inn", kind="building", look="Low beams.", inside="Saltmere")
    go(store, 2.5, nearby=[near("Shrine")])
    store.save_place("g", "shrine", {**store.load_place("g", "shrine"), "inside": "saltmere"})
    go(store, 3.0)
    assert go(store, 4.0, name="Gull Inn").outside == []
    change(store, "g", "Lanterns", burn(), 5.0)
    assert go(store, 6.0, name="Gull Inn").outside == ["Saltmere: Raiders burned it to the ground."]
    assert "Raiders burned it to the ground." in around(store, "g", "Lanterns")
    assert go(store, 7.0, name="Shrine", look="An altar among the ashes.").outside == []      # first seen afterwards
    change(store, "g", "Lanterns", burn("Gull Inn", "It burned with the town."), 8.0)
    assert go(store, 9.0, name="Gull Inn").outside == []


# --- found in review --------------------------------------------------------------------------------------
def test_two_temples(store):
    go(store)
    go(store, 2.0, name="The Temple", kind="building", look="A black salt altar.", inside="Saltmere")
    for party, inside in (("Ravens", "Riverton"), ("Ravens", ""), ("Lanterns", "Riverton")):
        out = arrive(store, "g", party, call(name="The Temple", look="A white dome.", inside=inside), 3.0)
        assert "Saltmere" in out.error and "name of its own" in out.error
    assert store.load_travels("g", "Ravens")["known"] == {} and store.load_place("g", "riverton") is None
    assert not go(store, 4.0, party="Ravens", name="The Temple", inside="Saltmere").new      # the very same one
    assert not go(store, 5.0, name="The Temple").new                                        # known: no need to say where


def test_two_temples_heard_of(store):
    go(store, name="Gull Inn", inside="Saltmere", nearby=[near("The Temple")])
    out = arrive(store, "g", "Ravens", call(name="White Hart", inside="Riverton", nearby=[near("The Temple")]), 2.0)
    assert "The Temple" in out.error and store.load_travels("g", "Ravens")["here"] is None
    assert arrive(store, "g", "Ravens", call(name="The Temple", inside="Riverton"), 3.0).error


def test_a_nested_place_is_the_same_place(store):
    go(store, name="Keep", inside="Saltmere")
    go(store, 2.0, name="Vault", kind="room", inside="Keep")
    assert not go(store, 3.0, name="Vault", inside="Saltmere").new


def test_a_dungeon_heard_of_in_a_tavern(store):
    go(store)
    go(store, 2.0, name="Gull Inn", inside="Saltmere", nearby=[near("Sunken Vale", "north", "cave", "very far")])
    assert store.load_place("g", "sunken vale")["inside"] == "saltmere"        # nobody said otherwise
    go(store, 3.0, name="Sunken Vale", kind="cave", look="A drowned stair.")
    vale = store.load_place("g", "sunken vale")
    assert vale["inside"] is None and vale["links"] == [{"to": "saltmere", "direction": "north", "steps": 3}]


def test_nearby_says_what_it_is_inside(store):
    go(store, name="Gull Inn", inside="Saltmere", nearby=[{**near("Sunken Vale", "north", "cave", "far"), "inside": ""},
                                                          {**near("Fish Hall"), "inside": "Saltmere"}])
    vale, hall = store.load_place("g", "sunken vale"), store.load_place("g", "fish hall")
    assert vale["inside"] is None and vale["links"] == [{"to": "saltmere", "direction": "north", "steps": 2}]
    assert hall["inside"] == "saltmere" and hall["links"] == [{"to": "gull inn", "direction": "north", "steps": 1}]


def test_from_must_be_theirs(store):
    go(store, name="Glass Tower", party="Ravens")
    assert arrive(store, "g", "Lanterns", call(**{"from": "Glass Tower", "direction": "north"}), 2.0).error


def test_what_holds_a_place_stays_secret(store):
    go(store, name="Gull Inn", inside="Saltmere")
    go(store, 2.0, party="Ravens", inside="Hidden Vale")
    change(store, "g", "Ravens", burn("Hidden Vale", "The sleeping god woke."), 3.0)
    assert "Hidden Vale" not in around(store, "g", "Lanterns")
    go(store, 4.0, name="Glass Tower")
    travels = store.load_travels("g", "Lanterns")
    store.update_travels("g", "Lanterns", lambda t: t.update(here="saltmere"))
    assert "hidden vale" not in travels["known"] and "Hidden Vale" not in around(store, "g", "Lanterns")


@pytest.mark.parametrize("bad", [None, [], "Saltmere", 3])
def test_not_even_a_call(store, bad):
    assert arrive(store, "g", "Lanterns", bad, 1.0).error and change(store, "g", "Lanterns", bad, 1.0).error


def test_a_look_has_a_length(store):
    assert len(go(store, look=" ".join(["w" * 200] * 30)).place["look"]) <= 400
