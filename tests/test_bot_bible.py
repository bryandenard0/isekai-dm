import pytest

from isekai_dm.bot.bible import (
    KINDS,
    LoreError,
    admin_add,
    admin_edit,
    admin_remove,
    find_entry,
    name_key,
    record_fact,
)
from isekai_dm.bot.store import SqliteStore


@pytest.fixture
def store():
    return SqliteStore()


def test_name_key_folds_case_and_spaces():
    assert name_key("  Kaela   VOSS ") == name_key("kaela voss") == "kaela voss"


def test_kinds():
    assert KINDS == ("place", "person", "faction", "event", "item")


def test_first_to_finish_sets_the_record(store):
    assert record_fact(store, "g", "person", "The Ferryman", "Takes coins, never words.", "party:Lanterns", 1.0)
    assert not record_fact(store, "g", "person", "the  ferryman", "A kind old man.", "party:Embers", 2.0)
    e = find_entry(store, "g", "The Ferryman")
    assert e["text"] == "Takes coins, never words." and e["source"] == "party:Lanterns" and e["at"] == 1.0
    assert record_fact(store, "other", "person", "The Ferryman", "Different world.", "party:X", 3.0)


def test_admin_add_edit_remove(store):
    e = admin_add(store, "g", "a1", "place", "Lantern Quay", "Fog and old storehouses.", 5.0)
    assert e == {"kind": "place", "name": "Lantern Quay", "text": "Fog and old storehouses.", "source": "admin:a1",
                 "at": 5.0}
    with pytest.raises(LoreError, match="Lantern Quay already exists; use /admin lore edit."):
        admin_add(store, "g", "a1", "place", "lantern quay", "x", 6.0)
    e = admin_edit(store, "g", "a1", "LANTERN QUAY", "Rebuilt after the fire.", 7.0)
    assert e["text"] == "Rebuilt after the fire." and e["name"] == "Lantern Quay" and e["source"] == "admin:a1"
    with pytest.raises(LoreError, match=r"There's no entry called Lanter Qay\. Did you mean Lantern Quay\?"):
        admin_edit(store, "g", "a1", "Lanter Qay", "x", 8.0)
    assert admin_remove(store, "g", "lantern quay")["name"] == "Lantern Quay"
    with pytest.raises(LoreError, match="There's no entry called Lantern Quay. See /admin lore list."):
        admin_remove(store, "g", "Lantern Quay")


@pytest.mark.parametrize(("kind", "name", "text", "message"), [
    ("monster", "X", "y", "Kind must be one of: place, person, faction, event, item."),
    ("place", "", "y", "Give the entry a name."),
    ("place", "N" * 61, "y", "Keep names under 60 characters."),
    ("place", "X", "", "Give the entry some text."),
    ("place", "X", "word " * 61, "Keep the text under 60 words."),
])
def test_admin_limits(store, kind, name, text, message):
    with pytest.raises(LoreError, match=message.replace(".", r"\.")):
        admin_add(store, "g", "a1", kind, name, text, 1.0)


def _e(kind, name, text, at):
    return {"kind": kind, "name": name, "text": text, "source": "party:L", "at": at}


def test_bible_text_groups_and_sorts():
    from isekai_dm.bot.bible import bible_text
    entries = [_e("person", "Zed", "A smith.", 1), _e("place", "Lantern Quay", "Fog.", 2), _e("person", "Aya", "Guide.", 3)]
    text = bible_text(entries, 10_000)
    assert text == ("# World bible\n\nWhat play has established on this server. Keep to it.\n\n"
                    "## Places\n- Lantern Quay: Fog.\n\n## People\n- Aya: Guide.\n- Zed: A smith.")
    assert bible_text([], 10_000) == ""
    assert bible_text(list(reversed(entries)), 10_000) == text


def test_bible_text_keeps_the_newest_when_too_long():
    from isekai_dm.bot.bible import bible_text
    entries = [_e("event", f"Event {i:02d}", "x" * 80, i) for i in range(30)]
    text = bible_text(entries, 1_000)
    assert len(text) <= 1_000
    assert "Event 29" in text and "Event 00" not in text
    shown = text.count("- Event")
    assert text.endswith(f"({30 - shown} older entries not shown)")
