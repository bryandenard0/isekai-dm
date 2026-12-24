import random

import pytest

from isekai_dm.bot import BotError
from isekai_dm.bot.pregens import take_pregen
from isekai_dm.bot.profiles import load_profile
from isekai_dm.bot.store import SqliteStore
from isekai_dm.bot.void import (
    PASSED,
    VoidOpen,
    answer,
    by_thread,
    cancel,
    finish,
    open_void,
    press,
    set_draft,
    set_thread,
    skill_choice,
)
from isekai_dm.gifts.library import gift
from isekai_dm.srd import load_srd

SRD = load_srd()
DRAFT = {"backstory": "A clerk.", "goal": "Be remembered.", "unfinished": "A call."}


@pytest.fixture
def store():
    return SqliteStore()


@pytest.fixture
def rng():
    return random.Random(3)


def _p(store, rng, step, value):
    return press(SRD, store, "g", "u1", step, value, rng)


def _to_skills(store, rng):
    open_void(store, "g", "u1", 0.0)
    _p(store, rng, "class", "Rogue")
    _p(store, rng, "background", "Criminal")
    _p(store, rng, "species", "Human")
    c = _p(store, rng, "gender", "Female")
    assert c["scores"]["dex"] == 15 and c["increase"] == {"dex": 2, "con": 1}
    return _p(store, rng, "scores", "use")


def _walk(store, rng, name="Haru"):
    c = _to_skills(store, rng)
    count, options, _ = skill_choice(SRD, c)
    for s in options[:count]:
        _p(store, rng, "skills", f"toggle:{s}")
    _p(store, rng, "skills", "done")
    _p(store, rng, "kit", "take")
    for text in (name, "Tall, with a scar.", "A clerk.", "A truck.", "My brother."):
        c = answer(store, "g", "u1", text)
    assert c["step"] == "draft" and c["answers"] == ["A clerk.", "A truck.", "My brother."]
    set_draft(store, "g", "u1", DRAFT)
    c = _p(store, rng, "draft", "keep")
    assert len(c["offers"]) == 3
    return _p(store, rng, "gift", c["offers"][1])


def test_a_whole_creation(store, rng):
    c = _walk(store, rng)
    chosen, others = c["gift"], [g for g in c["offers"] if g != c["gift"]]
    ch = finish(SRD, store, "g", "u1")
    assert ch.name == "Haru" and ch.class_index == "rogue" and ch.gift_id == chosen
    assert store.character_of("g", "u1") == ch
    assert ch.expertise                                                # the kit's Expertise went on
    pool = store.load_pool("g")
    assert pool.gift_of("Haru") == chosen and all(pool.is_free(g) for g in others)
    p = load_profile(store, "g", "Haru")
    assert (p["backstory"], p["goal"], p["unfinished"], p["appearance"]) == (
        "A clerk.", "Be remembered.", "A call.", "Tall, with a scar.")
    assert p["gender"] == "Female"
    assert store.load_creation("g", "u1") is None
    assert gift(chosen).name


def test_presses_for_another_step_have_passed(store, rng):
    open_void(store, "g", "u1", 0.0)
    with pytest.raises(BotError, match=PASSED):
        _p(store, rng, "background", "Sage")
    with pytest.raises(BotError, match=PASSED):
        _p(store, rng, "class", "Necromancer")
    with pytest.raises(BotError, match=PASSED):
        answer(store, "g", "u1", "Haru")


def test_swap_two_and_spread(store, rng):
    open_void(store, "g", "u1", 0.0)
    _p(store, rng, "class", "Rogue")
    _p(store, rng, "background", "Criminal")
    _p(store, rng, "species", "Human")
    _p(store, rng, "gender", "Male")
    _p(store, rng, "scores", "swap:str")
    c = _p(store, rng, "scores", "swap:dex")
    assert (c["scores"]["str"], c["scores"]["dex"]) == (15, 10) and c["swap"] == []
    c = _p(store, rng, "scores", "spread")
    assert c["increase"] == {"dex": 1, "con": 1, "int": 1}
    c = _p(store, rng, "scores", "focus")
    assert sorted(c["increase"].values()) == [1, 2]


def test_skill_toggles(store, rng):
    c = _to_skills(store, rng)
    count, options, known = skill_choice(SRD, c)
    assert "stealth" in known and "stealth" not in options          # Criminal already gives Stealth
    with pytest.raises(BotError, match=f"Pick exactly {count} skills."):
        _p(store, rng, "skills", "done")
    for s in options[:count]:
        _p(store, rng, "skills", f"toggle:{s}")
    with pytest.raises(BotError, match="tap one you've picked"):
        _p(store, rng, "skills", f"toggle:{options[count]}")
    c = _p(store, rng, "skills", f"toggle:{options[0]}")
    assert options[0] not in c["skills"]


def test_names_and_answers(store, rng):
    take_pregen(SRD, store, "g", "u2", "mira", rng)
    c = _to_skills(store, rng)
    count, options, _ = skill_choice(SRD, c)
    for s in options[:count]:
        _p(store, rng, "skills", f"toggle:{s}")
    _p(store, rng, "skills", "done")
    _p(store, rng, "kit", "take")
    for bad in ("X", "R2-D2", "a" * 25):
        with pytest.raises(BotError, match="Names are 2 to 24 letters"):
            answer(store, "g", "u1", bad)
    with pytest.raises(BotError, match="mentors"):
        answer(store, "g", "u1", "Hayate-Senpai")
    with pytest.raises(BotError, match="Someone on this server already plays mira."):
        answer(store, "g", "u1", "mira")
    answer(store, "g", "u1", "Haru O'Dell")
    answer(store, "g", "u1", "Short.")
    with pytest.raises(BotError, match="Keep it under 120 words"):
        answer(store, "g", "u1", "word " * 121)


def test_refusals(store, rng):
    take_pregen(SRD, store, "g", "u2", "mira", rng)
    with pytest.raises(BotError, match="You already play Mira. One character per player per server. To start over"):
        open_void(store, "g", "u2", 0.0)
    open_void(store, "g", "u1", 0.0)
    set_thread(store, "g", "u1", "t5")
    with pytest.raises(VoidOpen, match="<#t5>"):
        open_void(store, "g", "u1", 1.0)
    assert by_thread(store, "g", "t5")["player"] == "u1"


def test_cancel_returns_the_offers(store, rng):
    c = _to_skills(store, rng)
    count, options, _ = skill_choice(SRD, c)
    for s in options[:count]:
        _p(store, rng, "skills", f"toggle:{s}")
    _p(store, rng, "skills", "done")
    _p(store, rng, "kit", "take")
    for text in ("Haru", "Tall.", "A clerk.", "A truck.", "My brother."):
        answer(store, "g", "u1", text)
    set_draft(store, "g", "u1", DRAFT)
    offers = _p(store, rng, "draft", "keep")["offers"]
    assert len(offers) == 3 and not any(store.load_pool("g").is_free(g) for g in offers)
    cancel(store, "g", "u1")
    pool = store.load_pool("g")
    assert all(pool.is_free(g) for g in offers) and store.load_creation("g", "u1") is None


def test_redraft_once(store, rng):
    _to_skills(store, rng)
    c = store.load_creation("g", "u1")
    c.update(step="draft", draft=DRAFT)
    store.save_creation("g", "u1", c)
    c = _p(store, rng, "draft", "redraft")
    assert c["redrafted"] and c["draft"] is None
    set_draft(store, "g", "u1", DRAFT)
    with pytest.raises(BotError, match=PASSED):
        _p(store, rng, "draft", "redraft")


# --- beginning again (Plan 10) ---------------------------------------------------------------------------------
VETERAN = "You've done this before: teaching tips start off. /tips on brings them back."


def _lose(store, rng, *, graduated, died=True):
    """u1 takes Kaito, who then dies (or retires); `graduated` says whether Kaito had left the tutorial."""
    from isekai_dm.bot.death import fall
    from isekai_dm.bot.profiles import change_profile
    from isekai_dm.bot.void import retire
    take_pregen(SRD, store, "g", "u1", "Kaito", rng)
    if graduated:
        change_profile(store, "g", "Kaito", lambda p: p.update(graduated=True))
    if died:
        fall(store, "g", "u1", "Kaito", "A goblin leaps.", 3, 5.0)
    else:
        retire(store, "g", "u1", "Kaito", 5.0)


@pytest.mark.parametrize("died", [True, False])
def test_after_losing_a_graduate_the_next_character_starts_with_tips_off(store, rng, died):
    from isekai_dm.bot.void_text import screen
    _lose(store, rng, graduated=True, died=died)
    assert VETERAN in screen(SRD, open_void(store, "g", "u1", 10.0)).text
    cancel(store, "g", "u1")
    _walk(store, rng)
    ch = finish(SRD, store, "g", "u1")
    assert load_profile(store, "g", ch.name)["tips"] is False


def test_after_retiring_a_tutorial_character_tips_stay_on(store, rng):
    from isekai_dm.bot.profiles import tips_on
    from isekai_dm.bot.void_text import screen
    _lose(store, rng, graduated=False, died=False)
    assert VETERAN not in screen(SRD, open_void(store, "g", "u1", 10.0)).text
    cancel(store, "g", "u1")
    _walk(store, rng)
    assert tips_on(load_profile(store, "g", finish(SRD, store, "g", "u1").name))


def test_a_pregen_after_losing_a_graduate_starts_with_tips_off(store, rng):
    _lose(store, rng, graduated=True)
    take_pregen(SRD, store, "g", "u1", "Mira", rng)
    assert load_profile(store, "g", "Mira")["tips"] is False
