"""Going back in the White Void: one step at a time, keeping what still fits, with the same three Gifts and no extra
drafts. The Gift is the last choice."""
import random

import pytest

from isekai_dm.ai.client import ScriptedClient, Usage, json_result
from isekai_dm.bot import BotError
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.store import SqliteStore
from isekai_dm.bot.void import PASSED, STEPS, answer, finish, open_void, press, set_draft, skill_choice
from isekai_dm.bot.void_text import screen
from isekai_dm.srd import load_srd

SRD = load_srd()
DRAFT = {"backstory": "A clerk.", "goal": "Be remembered.", "unfinished": "A call."}
TYPED_ANSWERS = ("Haru", "Tall, with a scar.", "A clerk.", "A truck.", "My brother.")


@pytest.fixture
def store():
    return SqliteStore()


@pytest.fixture
def rng():
    return random.Random(3)


def p(store, rng, step, value):
    return press(SRD, store, "g", "u1", step, value, rng)


def back(store, rng, times=1):
    for _ in range(times):
        c = p(store, rng, store.load_creation("g", "u1")["step"], "back")
    return c


def walk(store, rng, until="status"):
    """A Rogue, pressed and typed through up to the step `until`."""
    c = open_void(store, "g", "u1", 0.0)
    while c["step"] != until:
        step = c["step"]
        if step in ("class", "background", "species", "gender"):
            c = p(store, rng, step, {"class": "Rogue", "background": "Criminal", "species": "Human",
                                      "gender": "Female"}[step])
        elif step == "skills":
            count, options, _ = skill_choice(SRD, c)
            for s in options[:count]:
                p(store, rng, step, f"toggle:{s}")
            c = p(store, rng, step, "done")
        elif step in ("scores", "kit"):
            c = p(store, rng, step, {"scores": "use", "kit": "take"}[step])
        elif step == "gift":
            c = p(store, rng, step, c["offers"][1])
        elif step == "draft":
            set_draft(store, "g", "u1", DRAFT)
            c = p(store, rng, step, "keep")
        else:
            c = answer(store, "g", "u1", TYPED_ANSWERS[STEPS.index(step) - STEPS.index("name")])
    return c


def test_every_step_but_the_first_goes_back_one(store, rng):
    walk(store, rng, "gift")
    for step in reversed(STEPS[:STEPS.index("gift")]):
        shown = screen(SRD, store.load_creation("g", "u1"))
        assert shown.buttons[-1].value == "back" and len(shown.buttons) <= 25
        assert back(store, rng)["step"] == step
    c = store.load_creation("g", "u1")
    assert c["step"] == "class" and "back" not in [b.value for b in screen(SRD, c).buttons]
    with pytest.raises(BotError, match=PASSED):
        p(store, rng, "class", "back")


def test_an_old_back_button_does_nothing(store, rng):
    walk(store, rng, "scores")
    with pytest.raises(BotError, match=PASSED):
        p(store, rng, "background", "back")


def test_the_same_choices_again_keep_everything(store, rng):
    c = walk(store, rng, "kit")
    skills = list(c["skills"])
    back(store, rng, 2)
    c = p(store, rng, "scores", "swap:str")
    c = p(store, rng, "scores", "swap:cha")
    scores = dict(c["scores"])
    back(store, rng, 4)
    for step, value in (("class", "Rogue"), ("background", "Criminal"), ("species", "Elf"), ("gender", "Male"),
                        ("scores", "use")):
        c = p(store, rng, step, value)
    assert c["scores"] == scores and c["skills"] == skills and c["species"] == "Elf"
    assert p(store, rng, "skills", "done")["step"] == "kit"


@pytest.mark.parametrize(("cls", "background"), [("Wizard", "Criminal"), ("Rogue", "Sage")])
def test_a_new_class_or_background_resets_what_hangs_on_it(store, rng, cls, background):
    walk(store, rng, "kit")
    back(store, rng, 6)
    for step, value in (("class", cls), ("background", background), ("species", "Human")):
        c = p(store, rng, step, value)
    fresh = SqliteStore()
    open_void(fresh, "g", "u1", 0.0)
    for step, value in (("class", cls), ("background", background), ("species", "Human")):
        new = p(fresh, rng, step, value)
    assert c["skills"] == [] and (c["scores"], c["increase"]) == (new["scores"], new["increase"])


def test_a_half_made_swap_is_forgotten(store, rng):
    walk(store, rng, "scores")
    p(store, rng, "scores", "swap:str")
    back(store, rng)
    assert p(store, rng, "gender", "Female")["swap"] == []


def test_the_three_gifts_stay_the_same(store, rng):
    c = walk(store, rng, "gift")
    offers = list(c["offers"])
    assert len(offers) == 3
    back(store, rng, 13)
    for step, value in (("class", "Fighter"), ("background", "Soldier"), ("species", "Dwarf"), ("gender", "Female"),
                        ("scores", "use")):
        c = p(store, rng, step, value)
    count, options, _ = skill_choice(SRD, c)
    for s in options[:count]:
        p(store, rng, "skills", f"toggle:{s}")
    p(store, rng, "skills", "done")
    p(store, rng, "kit", "take")
    for step in ("name", "appearance", "old_life", "death", "longing", "draft"):
        c = p(store, rng, step, "keep")
    assert c["step"] == "gift" and c["offers"] == offers and list(store.load_pool("g").offers["u1"]) == offers
    assert p(store, rng, "gift", offers[2])["gift"] == offers[2]


def test_the_last_choice_is_marked(store, rng):
    walk(store, rng, "species")
    c = back(store, rng)
    assert [b.label for b in screen(SRD, c).buttons if b.style == "success"] == ["Criminal"]


def test_a_typed_answer_can_be_kept_or_changed(store, rng):
    walk(store, rng, "death")
    c = back(store, rng, 3)
    shown = screen(SRD, c)
    assert c["step"] == "name" and "So far: Haru" in shown.text
    assert [b.label for b in shown.buttons] == ["Keep it", "← Back"]
    assert p(store, rng, "name", "keep")["name"] == "Haru"
    p(store, rng, "appearance", "keep")
    c = answer(store, "g", "u1", "A baker.")
    assert c["answers"] == ["A baker."] and c["step"] == "death"
    assert [b.value for b in screen(SRD, c).buttons] == ["back"]              # nothing to keep yet
    with pytest.raises(BotError, match=PASSED):
        p(store, rng, "death", "keep")
    answer(store, "g", "u1", "A truck.")
    back(store, rng, 2)
    c = answer(store, "g", "u1", "A cook.")
    assert c["answers"] == ["A cook.", "A truck."]


def test_no_way_back_while_the_goddess_writes(store, rng):
    c = walk(store, rng, "draft")
    assert screen(SRD, c).buttons == ()
    with pytest.raises(BotError, match="still writing"):
        p(store, rng, "draft", "back")


def test_the_same_answers_keep_the_draft(store, rng):
    walk(store, rng, "draft")
    set_draft(store, "g", "u1", DRAFT)
    back(store, rng)
    c = p(store, rng, "longing", "keep")
    assert c["draft"] == DRAFT and not c["redrafted"]


def test_new_answers_spend_the_one_redraft_then_stand_as_written(store, rng):
    walk(store, rng, "draft")
    set_draft(store, "g", "u1", DRAFT)
    assert "uses your one redraft" in screen(SRD, back(store, rng)).text
    c = answer(store, "g", "u1", "My sister.")
    assert c["draft"] is None and c["redrafted"]                              # the goddess writes again
    set_draft(store, "g", "u1", DRAFT)
    assert "in your own words" in screen(SRD, back(store, rng)).text
    c = answer(store, "g", "u1", "My cat.")
    assert c["draft"] == {"backstory": "A clerk. Death: A truck.", "goal": "My cat.", "unfinished": ""}
    assert "redraft" not in [b.value for b in screen(SRD, c).buttons]
    c = p(store, rng, "draft", "keep")
    p(store, rng, "gift", c["offers"][0])
    assert finish(SRD, store, "g", "u1").name == "Haru"


def test_a_creation_saved_before_back_existed(store, rng):
    c = walk(store, rng, "draft")
    set_draft(store, "g", "u1", DRAFT)
    c = store.load_creation("g", "u1")
    c.pop("drafted_from", None)
    store.save_creation("g", "u1", c)
    back(store, rng)
    assert p(store, rng, "longing", "keep")["step"] == "draft"


def test_back_in_discord():
    core = BotCore(SqliteStore(), SRD, Settings(), clock=lambda: 10.0, rng=random.Random(3), client=None, primer="")
    core.command("g", "u5", "reincarnate", display="Haru")
    core.void_thread_created("g", "u5", "v1")
    out = core.button("g", "u5", "isekai:void:g:u5:class:Rogue")
    assert out[-1].buttons[-1].label == "← Back"
    out = core.button("g", "u5", out[-1].buttons[-1].custom_id)
    assert out[0].edit and out[0].text.endswith("↩️ You went back.") and not out[0].buttons
    assert len(out) == 2 and out[1].text.startswith("✨ Welcome, traveler.")       # no "Rogue it is" again
    assert out[1].channel == "v1" and len(out[1].buttons) == 14


def test_back_never_buys_a_third_draft():
    """However often someone goes back and changes an answer, the AI writes at most two drafts."""
    core = BotCore(SqliteStore(), SRD, Settings(), clock=lambda: 10.0, rng=random.Random(3), client=None, primer="")
    client = core.dm.client = ScriptedClient([json_result(DRAFT, Usage(100, 50), model="claude-haiku-5-5")
                                              for _ in range(5)])
    walk(core.store, core.rng, "draft")
    c = core.store.load_creation("g", "u1")
    core.store.save_creation("g", "u1", {**c, "thread": "v1"})
    for i in range(4):
        for turn in core.due(["g"])[0]:
            core.run(turn)
        core.button("g", "u1", "isekai:void:g:u1:draft:back")
        core.message("g", "u1", "v1", f"Wish {i}.")
    assert len(client.requests) == 2


# --- the Gift comes last -------------------------------------------------------------------------------------------
def test_the_gift_is_the_last_choice(store, rng):
    assert STEPS[-3:] == ("draft", "gift", "status") and STEPS[STEPS.index("kit") + 1] == "name"
    c = walk(store, rng, "draft")
    assert c["offers"] == [] and "u1" not in store.load_pool("g").offers       # none are held until they are shown
    set_draft(store, "g", "u1", DRAFT)
    c = p(store, rng, "draft", "keep")
    assert c["step"] == "gift" and len(c["offers"]) == 3
    assert p(store, rng, "gift", c["offers"][0])["step"] == "status"


def test_a_gift_switched_off_meanwhile_can_be_swapped_for_another(store, rng):
    c = walk(store, rng, "gift")
    pool = store.load_pool("g")
    pool.disable(c["offers"][0])
    store.save_pool("g", pool)
    with pytest.raises(BotError, match="switched off"):
        p(store, rng, "gift", c["offers"][0])
    p(store, rng, "gift", c["offers"][1])
    assert finish(SRD, store, "g", "u1").gift_id == c["offers"][1]


def test_someone_at_the_gift_under_the_old_order_still_gets_a_name(store, rng):
    c = walk(store, rng, "name")                       # saved before the Gift moved: offers shown right after the kit
    pool = store.load_pool("g")
    offers = [g.id for g in pool.roll_offers("u1", rng)]
    store.save_pool("g", pool)
    store.save_creation("g", "u1", {**c, "step": "gift", "offers": offers})
    assert back(store, rng)["step"] == "kit"
    store.save_creation("g", "u1", {**c, "step": "gift", "offers": offers})
    c = p(store, rng, "gift", offers[0])
    assert c["step"] == "name" and c["gift"] == offers[0]
    for text in TYPED_ANSWERS:
        answer(store, "g", "u1", text)
    set_draft(store, "g", "u1", DRAFT)
    c = p(store, rng, "draft", "keep")
    assert c["step"] == "gift" and c["offers"] == offers
