"""Male, female or non-binary: asked in the White Void, changed with /portrait, and told to the artist and the DM."""
import random

import pytest
from test_bot_portraits import Table

from isekai_dm.ai.painter import portrait_prompt
from isekai_dm.ai.prompt import MemberView, party_lines
from isekai_dm.bot import BotError
from isekai_dm.bot.profiles import PREGEN_LOOKS, change_profile, default_profile, load_profile
from isekai_dm.bot.store import SqliteStore
from isekai_dm.bot.void import PASSED, open_void, press
from isekai_dm.bot.void_text import screen
from isekai_dm.srd import load_srd

SRD = load_srd()


@pytest.fixture
def t(srd, tmp_path):
    return Table(srd, tmp_path)


def _at_gender(store):
    open_void(store, "g", "u1", 0.0)
    for step, value in (("class", "Rogue"), ("background", "Criminal"), ("species", "Elf")):
        c = press(SRD, store, "g", "u1", step, value, random.Random(1))
    return c


def test_the_void_asks_after_the_species():
    store = SqliteStore()
    c = _at_gender(store)
    assert c["step"] == "gender"
    assert [b.label for b in screen(SRD, c).buttons] == ["Male", "Female", "Non-binary", "← Back"]
    c = press(SRD, store, "g", "u1", "gender", "Non-binary", random.Random(1))
    assert c["gender"] == "Non-binary" and c["step"] == "scores"


def test_only_the_three_choices():
    store = SqliteStore()
    _at_gender(store)
    with pytest.raises(BotError, match=PASSED):
        press(SRD, store, "g", "u1", "gender", "Dragon", random.Random(1))


def test_a_void_opened_before_the_question_can_go_back_to_it():
    store = SqliteStore()
    c = _at_gender(store)
    del c["gender"]
    store.save_creation("g", "u1", {**c, "step": "scores"})
    c = press(SRD, store, "g", "u1", "scores", "back", random.Random(1))
    assert c["step"] == "gender" and len(screen(SRD, c).buttons) == 4


@pytest.mark.parametrize("gender,words", [("Male", "masculine"), ("Female", "feminine"), ("Non-binary", "androgynous")])
def test_the_artist_is_told(gender, words):
    text = portrait_prompt("Tall, with a scar.", "Elf", "Monk", gender)
    assert words in text.split("<look>")[0]
    others = {"masculine", "feminine", "androgynous"} - {words}
    assert not any(f" {w}" in text for w in others)


def test_without_an_answer_the_artist_is_told_nothing():
    text = portrait_prompt("Tall, with a scar.", "Elf", "Monk")
    assert not any(w in text for w in ("masculine", "feminine", "androgynous"))


@pytest.mark.parametrize("gender,line", [("Male", "  Gender: male (he/him)"), ("Female", "  Gender: female (she/her)"),
                                         ("Non-binary", "  Gender: non-binary (they/them)")])
def test_the_dm_is_told(gender, line):
    assert line in party_lines([MemberView("Haru", "Rogue", 1, 9, 9, True, gender=gender)])


def test_the_dm_is_told_nothing_without_an_answer():
    assert not any("Gender" in x for x in party_lines([MemberView("Haru", "Rogue", 1, 9, 9, True)]))


def test_the_ready_made_characters_have_theirs():
    assert {n: default_profile(n)["gender"] for n in PREGEN_LOOKS} == {
        "kaito": "Male", "mira": "Female", "rin": "Female", "sora": "Female", "mei": "Female", "goro": "Male"}
    assert default_profile("Haru")["gender"] == ""


def test_portrait_sets_it_and_the_next_painting_uses_it(t):
    replies = t.portrait(gender="Female")
    assert "Kept" in replies[0].text and load_profile(t.store, "g", "Kaito")["gender"] == "Female"
    t.painted()
    assert "feminine" in t.painter.prompts[0]


def test_portrait_takes_only_the_three(t):
    [r] = t.portrait(gender="Dragon")
    assert r.ephemeral and "Non-binary" in r.text and load_profile(t.store, "g", "Kaito")["gender"] == "Male"


def test_a_character_who_was_never_asked_is_reminded(t):
    change_profile(t.store, "g", "Kaito", lambda p: p.update(gender=""))
    assert "/portrait gender" in t.portrait()[0].text
    t.painted()
    assert "/portrait gender" in t.portrait()[0].text                # before a reroll is spent
    assert "/portrait gender" not in t.portrait(gender="Male")[-1].text
