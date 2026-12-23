"""The ten Senpai (Plan 15): the cast, who looks after which party, and what the DM hears of them."""
import random

import pytest

from isekai_dm.ai.client import OfflineClient
from isekai_dm.bot import BotError
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.parties import create_party, invite, join, leave, roster_lines, set_thread
from isekai_dm.bot.pregens import take_pregen
from isekai_dm.bot.profiles import change_profile
from isekai_dm.bot.senpai import SenpaiError, assigned, load_cast, look_after, newcomers, swap
from isekai_dm.bot.store import SqliteStore
from isekai_dm.srd import load_srd

SRD = load_srd()
CAST = load_cast("lore/senpai.md", SRD)
ONE = "## Hayate\n- Style: Scout\n- Monster: Scout\n- Personality: Naps.\n- Voice: Yawns.\n"


def graduate(store, name, on=True):
    change_profile(store, "g", name, lambda p: p.update(graduated=on))


def member(store, player, key):
    return take_pregen(SRD, store, "g", player, key, random.Random(1))[0]


def lanterns(*players):
    """A party called Lanterns: u1 leads. Everyone is a newcomer."""
    store = SqliteStore()
    players = players or (("u1", "kaito"), ("u2", "mira"))
    for p, key in players:
        member(store, p, key)
    create_party(store, "g", players[0][0], "Lanterns")
    for p, _ in players[1:]:
        invite(store, "g", players[0][0], p)
        join(store, "g", p, "Lanterns")
    return store


def party(store, name="Lanterns"):
    return store.load_party("g", name)


# --- the cast ------------------------------------------------------------------------------------------
def test_the_ten():
    assert len(CAST) == 10 and len({s.name for s in CAST}) == 10
    for s in CAST:
        m = SRD.monster(s.monster)
        assert m["challenge_rating"] <= 2 and any("attack_bonus" in a for a in m["actions"])
        assert s.personality and s.voice and s.style
        assert s.title == f"{s.name}-senpai"


@pytest.mark.parametrize("text, problem", [
    ("", "no Senpai"),
    (ONE + ONE, "two called Hayate"),
    (ONE.replace("- Voice: Yawns.\n", ""), "Voice"),
    (ONE.replace("Hayate", "H" * 41), "40"),
    (ONE.replace("Monster: Scout", "Monster: Gloomfang"), "Gloomfang"),
    (ONE.replace("Monster: Scout", "Monster: Knight"), "rating"),
])
def test_a_broken_file(tmp_path, text, problem):
    f = tmp_path / "cast.md"
    f.write_text(text, encoding="utf-8")
    with pytest.raises(SenpaiError, match=problem) as e:
        load_cast(f, SRD)
    assert "cast.md" in str(e.value)


def test_a_missing_file(tmp_path):
    with pytest.raises(SenpaiError, match="SENPAI_FILE"):
        load_cast(tmp_path / "none.md", SRD)


# --- who looks after whom ------------------------------------------------------------------------------
def test_each_party_gets_its_own():
    store = SqliteStore()
    ch = member(store, "p0", "kaito")
    given = []
    for i in range(11):
        if i:
            from dataclasses import replace
            store.save_character("g", f"p{i}", replace(ch, name=f"Kaito{i}"))
        create_party(store, "g", f"p{i}", f"Party {i}")
        lines = look_after(store, "g", f"Party {i}", CAST)
        given.append(party(store, f"Party {i}")["senpai"]["name"])
        assert f"{given[-1]}-senpai" in lines[0]
    assert len(set(given[:10])) == 10
    assert given[10] in given[:10]


def test_kept_between_sessions():
    store = lanterns()
    assert len(look_after(store, "g", "Lanterns", CAST)) == 1
    first = party(store)["senpai"]
    assert look_after(store, "g", "Lanterns", CAST) == []
    assert party(store)["senpai"] == first


def test_graduates_have_none():
    store = lanterns()
    for n in ("Kaito", "Mira"):
        graduate(store, n)
    assert newcomers(store, "g", party(store)) == []
    assert look_after(store, "g", "Lanterns", CAST) == []
    assert "senpai" not in party(store)


def test_a_late_newcomer_brings_one():
    store = lanterns()
    graduate(store, "Kaito")
    assert newcomers(store, "g", party(store)) == ["u2"]
    assert look_after(store, "g", "Lanterns", CAST)
    leave(store, "g", "u2")                      # only graduates are left: the Senpai moves on
    lines = look_after(store, "g", "Lanterns", CAST)
    assert len(lines) == 1 and "-senpai" in lines[0]
    assert "senpai" not in party(store)


def test_gone_from_the_file():
    store = lanterns()
    look_after(store, "g", "Lanterns", CAST)
    gone = party(store)["senpai"]["name"]
    rest = tuple(s for s in CAST if s.name != gone)
    assert assigned(party(store), rest) is None
    assert look_after(store, "g", "Lanterns", rest)
    assert party(store)["senpai"]["name"] != gone
    assert look_after(store, "g", "Lanterns", ()) == [] and "senpai" not in party(store)


def test_a_new_stat_block_in_the_file_is_used():
    from dataclasses import replace
    store = lanterns()
    look_after(store, "g", "Lanterns", CAST)
    assert look_after(store, "g", "Lanterns", tuple(replace(s, monster="Guard") for s in CAST)) == []
    assert party(store)["senpai"]["monster"] == "Guard"


def test_swap():
    store = lanterns()
    with pytest.raises(BotError, match="session"):
        swap(store, "g", "u1", CAST)
    look_after(store, "g", "Lanterns", CAST)
    before = party(store)["senpai"]["name"]
    with pytest.raises(BotError, match="leader"):
        swap(store, "g", "u2", CAST)
    store.save_fight("g", "Lanterns", {"party": "Lanterns", "fighters": {}})
    with pytest.raises(BotError, match="fight"):
        swap(store, "g", "u1", CAST)
    store.delete_fight("g", "Lanterns")
    new = swap(store, "g", "u1", CAST)
    assert new.name != before and party(store)["senpai"]["name"] == new.name
    with pytest.raises(BotError, match="once"):
        swap(store, "g", "u1", CAST)


def test_swap_needs_someone_else():
    store = lanterns()
    look_after(store, "g", "Lanterns", CAST[:1])
    with pytest.raises(BotError, match="no one else"):
        swap(store, "g", "u1", CAST[:1])
    assert not party(store).get("senpai_swapped")


# --- in Discord ----------------------------------------------------------------------------------------
def make_core(store, **kw):
    return BotCore(store, SRD, Settings(), clock=lambda: 10.0, rng=random.Random(5), client=OfflineClient(),
                   primer="", **kw)


def start(core):
    core.command("g", "u2", "here")
    return core.command("g", "u1", "session_start")


def test_session_start_introduces_them():
    store = lanterns()
    set_thread(store, "g", "Lanterns", "t1")
    core = make_core(store)
    out = start(core)
    title = assigned(party(store), CAST).title
    assert [r.channel for r in out if title in r.text] == ["t1"]
    assert any(e.kind == "note" and title in e.text for e in store.read_log("g", "Lanterns"))
    core.command("g", "u1", "session_end")
    assert not any("-senpai" in r.text for r in start(core))


def test_without_a_cast_nothing_changes():
    store = lanterns()
    assert not any("-senpai" in r.text for r in start(make_core(store, senpai=())))
    assert "senpai" not in party(store)


def test_the_command():
    store = lanterns()
    core = make_core(store)
    member(store, "u9", "rin")
    assert "not in a party" in core.command("g", "u9", "senpai")[0].text
    assert "next session" in core.command("g", "u1", "senpai")[0].text
    start(core)
    s = assigned(party(store), CAST)
    [r] = core.command("g", "u2", "senpai")
    assert r.ephemeral and s.title in r.text and s.style in r.text and s.personality in r.text
    [r] = core.command("g", "u1", "senpai", swap=True)
    now = assigned(party(store), CAST)
    assert now != s and now.title in r.text and not r.ephemeral
    assert any(now.title in line for line in roster_lines(store, "g", party(store)))
    for n in ("Kaito", "Mira"):
        graduate(store, n)
    store.save_party("g", {k: v for k, v in party(store).items() if k != "senpai"})
    assert "graduated" in core.command("g", "u1", "senpai")[0].text


def test_the_setting():
    assert Settings().senpai_file == "lore/senpai.md"
    assert Settings.from_env({"SENPAI_FILE": "x.md"}).senpai_file == "x.md"


# --- in the story --------------------------------------------------------------------------------------
class Listening:
    """A DM client that keeps what it was asked."""
    offline = False

    def __init__(self):
        self.asked = []

    def respond(self, request):
        from isekai_dm.ai.client import Usage, text_result
        self.asked.append(request)
        return text_result("The road bends north.", Usage(10, 5))


def told(store, **kw):
    """The opening's request, as the DM model gets it."""
    client = Listening()
    set_thread(store, "g", "Lanterns", "t1")
    core = BotCore(store, SRD, Settings(), clock=lambda: 10.0, rng=random.Random(5), client=client, primer="A world.",
                   **kw)
    start(core)
    core.tick(["g"])
    return client.asked[0]


def test_the_dm_hears_of_them():
    store = lanterns()
    text = told(store).messages[0]["content"]
    s = assigned(party(store), CAST)
    section = text.split("## The Senpai\n")[1].split("\n## ")[0]
    for part in (s.title, s.style, s.personality, s.voice):
        assert part in section


def test_they_teach_the_missing_lesson():
    store = lanterns()
    text = told(store).messages[0]["content"]
    lesson = text.split("## Lessons still to learn\n")[1].split("\n\n## ")[0]
    assert lesson.endswith(f"{assigned(party(store), CAST).title} can explain the rule, in character.")


def test_no_senpai_no_section():
    text = told(lanterns(), senpai=()).messages[0]["content"]
    assert "## The Senpai" not in text and "senpai" not in text.lower()


def test_the_cache_holds():
    assert told(lanterns()).system == told(lanterns(), senpai=()).system


def test_the_rules_say_how_to_play_them():
    from isekai_dm.ai.primer import dm_rules
    rules = dm_rules().split("## The Senpai\n")[1].split("\n## ")[0]
    assert "never" in rules and "engine" in rules
