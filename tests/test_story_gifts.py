"""Story Gifts: the DM knows who holds what, and use_gift checks, spends and applies the price (Plan 11d)."""
import random
from dataclasses import replace

import pytest

from isekai_dm.ai.client import DMClientError, ScriptedClient, Usage, text_result, tool_result
from isekai_dm.bot.abilities import abilities_text
from isekai_dm.bot.config import Settings
from isekai_dm.bot.dm import DM
from isekai_dm.bot.parties import create_party, invite, join
from isekai_dm.bot.pregens import take_pregen
from isekai_dm.bot.rests import party_rest
from isekai_dm.bot.sessions import here, start_session
from isekai_dm.bot.store import SqliteStore
from isekai_dm.combat import ActionError
from isekai_dm.combat.abilities import find_ability
from isekai_dm.gifts.library import find
from isekai_dm.rules.gift_uses import gift_uses_left
from isekai_dm.srd import load_srd

NOW = 1_800_000_000.0
SRD = load_srd()
ASK = "Kaito: I ask the dead guard whether he knew the thief."


@pytest.fixture
def store():
    s, rng = SqliteStore(), random.Random(1)
    for player, name in (("u1", "kaito"), ("u2", "mira"), ("u3", "goro")):
        take_pregen(SRD, s, "g", player, name, rng)
    create_party(s, "g", "u1", "Lanterns")
    for p in ("u2", "u3"):
        invite(s, "g", "u1", p)
        join(s, "g", p, "Lanterns")
    here(s, "g", "u2", NOW)
    start_session(s, "g", "u1", NOW)
    _give(s, "u1", "Lantern Tongue")
    return s


def _give(s, player, name, **kw):
    s.save_character("g", player, replace(s.character_of("g", player), gift_id=find(name).id, resources_spent={}, **kw))


def _use(character="Kaito", refused=False, reason=""):
    return {"character": character, "purpose": "ask the guard", "refused": refused, "reason": reason}


def _run(store, *calls, batch=(ASK,), opening=False):
    client = ScriptedClient([tool_result("", *((f"t{i}", c, "use_gift") for i, c in enumerate(calls))),
                             text_result("The guard's jaw moves. No.", Usage(10, 10))])
    dm = DM(client=client, srd=SRD, store=store, settings=Settings(), rules="RULES", primer="PRIMER",
            clock=lambda: NOW + 60, rng=random.Random(7))
    posts = dm.opening("g", "Lanterns") if opening else dm.turn("g", "Lanterns", list(batch), since=NOW + 30)
    answers = client.requests[1].messages[-1]["content"] if len(client.requests) > 1 else []
    return posts, answers, client


def _left(store, player="u1"):
    return gift_uses_left(store.character_of("g", player))


def test_the_dm_is_told_who_holds_what(store):
    _give(store, "u2", "Ember Veins")
    _, _, client = _run(store, _use())
    text = client.requests[0].messages[0]["content"]
    assert ("  Gift, for the story (1 left until a Long Rest): Lantern Tongue. A dead creature truthfully answers one "
            "yes-or-no question about its own life.") in text
    assert "  Gift, for fights (the engine runs it): Ember Veins. When you hit" in text
    assert "use_gift" in [t["name"] for t in client.requests[0].tools]


def test_a_use_is_spent_posted_and_saved(store):
    posts, [answer], _ = _run(store, _use())
    assert posts[0] == "🌀 Kaito uses Lantern Tongue (0 left until a Long Rest)."
    assert not answer["is_error"] and "truthfully answers one yes-or-no question" in answer["content"]
    assert _left(store) == 0
    assert any(posts[0] in e.text for e in store.read_log("g", "Lanterns"))


def test_the_price_is_paid_in_the_thread(store):
    _give(store, "u1", "Paper Road")
    posts, _, _ = _run(store, _use())
    assert posts[0].endswith("Drawback: Kaito gains a level of Exhaustion (now 1).")
    assert store.character_of("g", "u1").exhaustion == 1


def test_a_refused_use_is_not_spent(store):
    posts, [answer], _ = _run(store, _use(refused=True, reason="The guard was burned to ash."))
    assert _left(store) == 1 and not answer["is_error"] and "Nothing was spent" in answer["content"]
    assert posts == ["The guard's jaw moves. No."]


@pytest.mark.parametrize(("call", "batch", "why"), [
    (_use("Nobody"), (ASK,), "not in this party"),
    (_use("Goro"), (ASK,), "away"),
    (_use("Kaito"), ("Mira: Kaito, use your Gift!",), "didn't ask"),
    (_use("Kaito"), ("Mira: hm\nKaito: I use my Gift",), "didn't ask"),
    ({"character": "Kaito"}, (ASK,), "missing"),
])
def test_what_the_code_refuses(store, call, batch, why):
    _, [answer], _ = _run(store, call, batch=batch)
    assert answer["is_error"] and why in answer["content"] and _left(store) == 1


def test_no_uses_left(store):
    _run(store, _use())
    _, [answer], _ = _run(store, _use())
    assert answer["is_error"] and "no uses left until a Long Rest" in answer["content"]


def test_one_use_a_turn(store):
    _give(store, "u1", "Honest Coin")
    _, answers, _ = _run(store, _use(), _use())
    assert [a["is_error"] for a in answers] == [False, True] and _left(store) == 1


def test_a_fight_gift_and_an_always_on_one(store):
    _give(store, "u1", "Ember Veins")
    _give(store, "u2", "Map Itch")
    batch = (ASK, "Mira: which way is home?")
    _, answers, _ = _run(store, _use(), _use("Mira"), batch=batch)
    assert "for fights" in answers[0]["content"] and "always on" in answers[1]["content"]
    assert all(a["is_error"] for a in answers)


def test_the_tool_is_offered_only_where_it_helps(store):
    _give(store, "u1", "Ember Veins")
    _give(store, "u2", "Paper Double")
    _, _, client = _run(store, _use())
    assert "use_gift" not in [t["name"] for t in client.requests[0].tools]


def test_never_at_an_opening(store):
    _, [answer], _ = _run(store, _use(), opening=True)
    assert answer["is_error"] and _left(store) == 1


def test_iron_supper_feeds_everyone_here(store):
    _give(store, "u1", "Iron Supper")
    party_rest(SRD, store, "g", "Lanterns", "short", random.Random(1))
    _run(store, _use())
    fed = [store.character_of("g", p).temp_hp for p in ("u1", "u2", "u3")]
    assert fed[0] == fed[1] and 3 <= fed[0] <= 8 and fed[2] == 0


def test_the_player_is_told_where_a_story_gift_works(store):
    ch = store.character_of("g", "u1")
    with pytest.raises(ActionError, match="works in the story, not in a fight"):
        find_ability(SRD, ch, "Lantern Tongue")
    card = abilities_text(SRD, ch, [])
    assert "YOUR GIFT (outside fights)" in card and "Lantern Tongue · 1 left" in card


# --- found in review -------------------------------------------------------------------------------------------------
def _script(store, *results, batch=(ASK,), at=60):
    class Client(ScriptedClient):
        def respond(self, request):
            result = super().respond(request)
            if isinstance(result, Exception):
                raise result
            return result
    client = Client(list(results))
    dm = DM(client=client, srd=SRD, store=store, settings=Settings(), rules="RULES", primer="PRIMER",
            clock=lambda: NOW + at, rng=random.Random(7))
    return dm.turn("g", "Lanterns", list(batch), since=NOW + at - 30), client


def test_a_use_the_dm_never_told_is_still_owed(store):
    _give(store, "u1", "Paper Road")
    call = tool_result("", ("t0", _use(), "use_gift"))
    posts, _ = _script(store, call, DMClientError("down"))
    assert "lost the thread" in posts[-1] and store.character_of("g", "u1").exhaustion == 1
    _, client = _script(store, call, text_result("The road unrolls.", Usage(1, 1)), at=120)
    [answer] = client.requests[1].messages[-1]["content"]
    assert not answer["is_error"]                                          # neither the use nor the price twice
    assert store.character_of("g", "u1").exhaustion == 1
    _, client = _script(store, call, text_result("No.", Usage(1, 1)), at=180)     # told now: nothing is owed any more
    [answer] = client.requests[1].messages[-1]["content"]
    assert answer["is_error"] and "no uses left" in answer["content"]


def test_kind_word_does_not_spoil_the_try_it_gives():
    assert find("Kind Word").price == "quirk" and find("Kind Word").price_arg != "persuasion"


def test_a_price_felt_as_a_fight_starts_is_not_felt_again(store):
    from isekai_dm.bot.fights import end_fight, load_fight, start_fight
    _give(store, "u1", "Honest Coin", gift_unsteady=True)
    start_fight(SRD, store, "g", "Lanterns", {
        "enemies": [{"monster": "Goblin Minion", "count": 1, "squares": ["H1"]}], "size": [8, 8], "light": "bright",
        "party_start": ["A1", "A2", "A3"], "terrain": [], "reason": "r", "surprise": "none"}, random.Random(1), NOW,
        players={"u1", "u2"})
    check = {"character": "Kaito", "kind": "check", "ability": "wis", "skill": "perception", "dc": 10, "reason": "r"}
    posts, _ = _script(store, tool_result("", ("t0", check)), text_result("ok", Usage(1, 1)))
    assert "their Gift's price" in posts[0]
    end_fight(store, "g", load_fight(store, "g", "Lanterns"))
    assert not store.character_of("g", "u1").gift_unsteady


def test_iron_supper_needs_a_short_rest_first(store):
    _give(store, "u1", "Iron Supper")
    _, [answer], _ = _run(store, _use())
    assert answer["is_error"] and "Short Rest" in answer["content"] and _left(store) == 1
    party_rest(SRD, store, "g", "Lanterns", "short", random.Random(1))
    _, [answer], _ = _run(store, _use())
    assert not answer["is_error"] and store.character_of("g", "u2").temp_hp > 0
