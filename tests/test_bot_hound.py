"""The hound and the Hand of Dread in Discord: /hound, /status, the DM's notes, picks and the board (Plan 11c, Task 7)."""
import random
from dataclasses import replace

import pytest
from test_bot_abilities import ability, attack, now_fight, planned, play_round, say
from test_bot_kits import BACKGROUNDS
from test_bot_levelups import SRD, again, hero, kit, world
from test_bot_picks import change, me

from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.fights import FightError, check_steps, save_fight, start_fight
from isekai_dm.bot.hound import DEFAULT_NAMES, fallen_line
from isekai_dm.bot.levelups import apply_level_up, milestone, suggested_choices
from isekai_dm.bot.parties import create_party, invite, join
from isekai_dm.bot.picks import options_text
from isekai_dm.bot.sessions import here, start_session
from isekai_dm.bot.store import SqliteStore
from isekai_dm.combat.hp import apply_damage
from isekai_dm.present.board_text import token_labels
from isekai_dm.rules.features import uses_left
from isekai_dm.rules.hound import hound_max_hp
from isekai_dm.rules.levelup import level_up


@pytest.fixture
def owner(rocco):
    return rocco(3, "Dog and Hound")


def table(*party, client=None, fight=False, **kw):
    """A core with these characters in one party, in a session; with `fight`, a goblin fight on round 1."""
    store = SqliteStore()
    for i, ch in enumerate(party, 1):
        store.save_character("g", f"u{i}", ch)
        if i == 1:
            create_party(store, "g", "u1", "Lanterns")
        else:
            invite(store, "g", "u1", f"u{i}")
            join(store, "g", f"u{i}", "Lanterns")
        here(store, "g", f"u{i}", 0.0)
    core = BotCore(store, SRD, Settings(), clock=lambda: 10.0, rng=random.Random(5), client=client, primer="")
    core.thread_created("g", "Lanterns", "t9")
    start_session(store, "g", "u1", 5.0)
    if fight:
        spec = {"enemies": [{"monster": "Goblin Warrior", "count": 1, "squares": ["C4"]}], "size": [8, 8], "terrain": {},
                "party_start": ["B4", "A6"], "light": "bright", "surprise": "none", "reason": "!", **kw}
        f = start_fight(SRD, store, "g", "Lanterns", spec, random.Random(5), 1.0)
        f.announced, f.deadline, f.thread = True, 1000.0, "t9"
        save_fight(store, "g", f)
    return core


def hound(core, player="u1", **kw):
    return core.command("g", player, "hound", **kw)


def dog_of(core, player="u1"):
    return core.store.character_of("g", player).hound


# --- choosing ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["Dog and Hound", "Hand of Dread"])
@pytest.mark.parametrize("background", BACKGROUNDS)
def test_both_subclasses_can_be_chosen(name, background):
    ch, _ = apply_level_up(SRD, kit("Pugilist", background))
    assert suggested_choices(SRD, ch).kwargs["subclass"] == "Sweet Science"
    ch = level_up(SRD, ch, **suggested_choices(SRD, ch, {"subclass": name}).kwargs)
    for level in (4, 5):
        ch, _ = apply_level_up(SRD, ch)
        assert ch.level == level
    assert (ch.hound["hp"] == hound_max_hp(ch) == 30) if name == "Dog and Hound" else len(ch.dark_spells) == 3


def at_three(name="Rocco", *others):
    store = world(("u1", hero(name, 2, "Pugilist"), True), *others)
    milestone(SRD, store, "g", "Lanterns")
    return store


def test_the_choice_lists_all_six():
    text = options_text(SRD, at_three(), "g", "u1", "subclass")
    assert all(s["name"] in text for s in SRD.subclasses() if s["class"]["index"] == "pugilist")
    assert sum(s["class"]["index"] == "pugilist" for s in SRD.subclasses()) == 6


def test_picking_the_hound_later_brings_it_and_leaving_it_lets_it_go():
    store = at_three()
    after, lines = change(store, "subclass", "Dog and Hound")
    assert after.hound == {"name": "Biscuit", "hp": 20, "dice_spent": 0, "fallen": False}
    assert any("Biscuit" in x and "/hound" in x for x in lines)
    assert change(store, "subclass", "Street Saint")[0].hound is None


def test_a_wounded_hound_isnt_healed_by_another_pick():
    store = at_three()
    change(store, "subclass", "Dog and Hound")
    again(store)
    milestone(SRD, store, "g", "Lanterns")
    ch = me(store)
    assert ch.level == 4 and ch.hound["hp"] == 25
    store.save_character("g", "u1", replace(ch, hound={**ch.hound, "name": "Rex", "hp": 7, "dice_spent": 2}))
    change(store, "ability", "str 1, con 1")
    assert me(store).hound == {"name": "Rex", "hp": 7, "dice_spent": 2, "fallen": False}


def test_the_first_free_name_is_taken(owner):
    second = replace(hero("Bruno", 2, "Pugilist"), gift_id=None)
    store = world(("u1", second, True), ("u2", replace(owner, name="Rusty", gift_id=None), True))
    milestone(SRD, store, "g", "Lanterns")
    assert change(store, "subclass", "Dog and Hound")[0].hound["name"] == "Pepper"
    assert DEFAULT_NAMES == ("Biscuit", "Rusty", "Pepper", "Bruno", "Maple")


def test_suggested_dark_spells():
    ch, _ = apply_level_up(SRD, kit("Pugilist"))
    picks = suggested_choices(SRD, ch, {"subclass": "Hand of Dread"})
    assert picks.kwargs["dark_spells"] == ["Eldritch Blast", "Chill Touch", "Hex"]
    assert any(r.startswith("Black Magic") for r in picks.reasons)


# --- /hound --------------------------------------------------------------------------------------------------------
def test_hound_command(owner, rocco):
    core = table(owner, replace(rocco(3), name="Nell"))
    [r] = hound(core)
    assert r.ephemeral and "Biscuit" in r.text and "20/20" in r.text and "/ability" in r.text and "bite" in r.text
    [r] = hound(core, "u2")
    assert r.ephemeral and "Nell has no hound" in r.text
    ch = core.store.character_of("g", "u1")
    core.store.save_character("g", "u1", replace(ch, hound={**ch.hound, "hp": 0, "fallen": True}))
    [r] = hound(core)
    assert "fallen" in r.text and "revive" in r.text and "2 Moxie" in r.text
    core.store.save_character("g", "u1", replace(ch, hound={**ch.hound, "hp": 0, "fallen": True, "gone": True}))
    [r] = hound(core)
    assert "revive" not in r.text and "Long Rest" in r.text
    [r] = core.command("g", "u9", "hound")
    assert r.ephemeral and "character" in r.text


@pytest.mark.parametrize("name", ["Rex", "Old Tom", "Mary-Jane", "O'Dell", "  Sir   Barks  ", "É"])
def test_renaming(owner, name):
    core = table(owner)
    [r] = hound(core, name=name)
    want = " ".join(name.split())
    assert r.ephemeral and want in r.text and dog_of(core)["name"] == want


@pytest.mark.parametrize("name", ["", "   ", "R2D2", "x" * 21, "**Rex**", "-Rex", "@everyone", "Nell", "nell", "ROCCO",
                                  "pepper", "goblin warrior", "Wolf", "me", "Pugilist's Hound"])
def test_names_that_are_refused(owner, name):
    core = table(owner, replace(owner, name="Nell", hound={**owner.hound, "name": "Pepper"}))
    [r] = hound(core, name=name)
    assert r.ephemeral and dog_of(core)["name"] == "Biscuit" and "✅" not in r.text


def test_keeping_its_own_name_in_other_capitals_is_fine(owner):
    core = table(owner)
    hound(core, name="BISCUIT")
    assert dog_of(core)["name"] == "BISCUIT"


def test_no_renaming_in_a_fight(owner):
    core = table(owner, fight=True)
    [r] = hound(core, name="Rex")
    assert "fight" in r.text and dog_of(core)["name"] == "Biscuit"


def test_two_hounds_with_one_name_are_told_apart(owner):
    core = table(owner, replace(owner, name="Nell"), fight=True)
    names = [c.name for c in now_fight(core).enc.combatants.values()]
    assert len(names) == len({n.lower() for n in names}) == 5 and "Biscuit" in names and "Nell's Biscuit" in names


def test_revive_command(owner):
    fallen = replace(owner, hound={**owner.hound, "hp": 0, "fallen": True})
    core = table(fallen)
    out = hound(core, action="revive")
    assert any(r.channel == "t9" and "Biscuit" in r.text for r in out)
    ch = core.store.character_of("g", "u1")
    assert ch.hound["hp"] == 20 and not ch.hound["fallen"] and uses_left(SRD, ch)["moxie"] == 0
    assert any("Biscuit" in e.text for e in core.store.read_log("g", "Lanterns"))
    [r] = hound(core, action="revive")
    assert r.ephemeral and "alive" in r.text
    core = table(fallen, fight=True)
    [r] = hound(core, action="revive")
    assert "it takes a minute" in r.text and dog_of(core)["fallen"]


def test_revive_without_a_party(owner):
    store = SqliteStore()
    store.save_character("g", "u1", replace(owner, hound={**owner.hound, "hp": 0, "fallen": True}))
    core = BotCore(store, SRD, Settings(), clock=lambda: 10.0, rng=random.Random(5), primer="")
    [r] = hound(core, action="revive")
    assert r.ephemeral and "Biscuit" in r.text and not dog_of(core)["fallen"]


# --- what everyone sees ------------------------------------------------------------------------------------------
def test_status_and_the_dms_notes(owner):
    from isekai_dm.ai.prompt import party_lines
    core = table(owner)
    text = "".join(r.text for r in core.command("g", "u1", "status"))
    assert text.count("Hound:") == 1 and "Biscuit" in text and "20/20" in text
    from isekai_dm.ai.prompt import MemberView
    from isekai_dm.bot.hound import hound_note
    lines = party_lines([MemberView("Rocco", "Pugilist", 3, 9, 30, True, companion=hound_note(owner))])
    assert any("Biscuit" in x and "20/20" in x for x in lines)
    assert "fallen" in hound_note(replace(owner, hound={**owner.hound, "hp": 0, "fallen": True}))


def test_the_dm_reads_the_hound(owner):

    from isekai_dm.ai.client import ScriptedClient, Usage, text_result
    core = table(owner, client=ScriptedClient([text_result("It wags its tail.", Usage(10, 5))]))
    core.dm.turn("g", "Lanterns", ["Rocco: I scratch the dog's ears."], since=9.0)
    assert "Hound: Biscuit 20/20 HP" in core.dm.client.requests[0].messages[0]["content"]


def test_status_in_a_fight_shows_the_hounds_hp_now(owner):
    core = table(owner, fight=True)
    f = now_fight(core)
    apply_damage(f.enc.hound_of("Rocco"), 6, "fire")
    save_fight(core.store, "g", f)
    text = "".join(r.text for r in core.command("g", "u1", "status"))
    assert "14/20" in text and "14/20" in hound(core)[0].text


def test_the_board_labels_the_hound(owner):
    core = table(owner, fight=True)
    f = now_fight(core)
    dog = f.enc.hound_of("Rocco")
    assert token_labels(f.enc)[dog.id] == "Bi"
    from isekai_dm.bot.fights import board_image, board_text
    text = board_text(f)
    assert "Bi" in text and "Biscuit" in text
    pytest.importorskip("PIL")
    import io

    from PIL import Image

    from isekai_dm.present.board_image import GOLD, RADIUS, token_center
    img = Image.open(io.BytesIO(board_image(f))).convert("RGB")
    x, y = token_center(f.enc.board.positions[dog.id])
    assert img.getpixel((x, y - RADIUS + 2)) == GOLD[:3]


def test_attacks_name_the_hound(owner):
    step = {"kind": "ability", "ability": "Hound's Bite", "target": "Goblin Warrior 1"}
    core = table(owner, client=planned(step), fight=True)
    client = core.dm.client
    [r] = say(core, "attack the goblin with Biscuit")
    assert "Hound's Bite on Goblin Warrior 1" in r.text
    content = client.requests[0].messages[0]["content"]
    assert "Biscuit" in content.split("## Everyone else")[0] and "Hound's Bite (one attack)" in content
    core = table(owner, client=planned({"kind": "attack", "target": "Goblin Warrior 1", "weapon": "Biscuit"}), fight=True)
    [r] = say(core, "attack the goblin with Biscuit")
    assert "Hound's Bite on Goblin Warrior 1" in r.text
    [r] = table(owner, fight=True).command("g", "u1", "attack", target="Goblin Warrior 1", weapon="biscuit")
    assert "Hound's Bite" in r.text


def test_nobody_hits_their_own_hound(owner):
    core = table(owner, fight=True)
    [r] = core.command("g", "u1", "attack", target="Biscuit")
    assert r.ephemeral and "your own hound" in r.text
    for kind in ("attack", "grapple", "shove"):
        with pytest.raises(FightError, match="your own hound"):
            check_steps(now_fight(core), "u1", [{"kind": kind, "target": "Biscuit"}])


def test_ability_by_the_hounds_name(owner):
    f = now_fight(table(owner, fight=True))
    [s] = check_steps(f, "u1", [ability("Biscuit", target="Goblin Warrior 1")])
    assert s["name"] == "hound"


def test_a_fall_is_told_with_the_way_back(owner):
    core = table(owner, fight=True)
    from isekai_dm.bot.profiles import change_profile
    change_profile(core.store, "g", "Rocco", lambda p: p.update(graduated=True))
    f = now_fight(core)
    f.enc.combatants["Rocco"].protected = f.enc.hound_of("Rocco").protected = False
    apply_damage(f.enc.hound_of("Rocco"), 99, "fire")
    foe = f.enc.combatants["goblin-warrior-1"]
    foe.hp = foe.ac = 1
    save_fight(core.store, "g", f)
    text = ""
    for _ in range(6):
        if now_fight(core) is None:
            break
        text += "\n".join(r.text for r in play_round(core, attack()))
    assert now_fight(core) is None and "/hound" in text and "2 Moxie" in text and dog_of(core)["fallen"]


def test_a_new_dog_after_a_long_rest_is_told(owner):
    from isekai_dm.bot.rests import party_rest
    core = table(replace(owner, hound={**owner.hound, "hp": 0, "fallen": True}))
    lines = party_rest(SRD, core.store, "g", "Lanterns", "long", random.Random(1))
    assert any("Biscuit" in x for x in lines) and not dog_of(core)["fallen"]


# --- from the review ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["Club", "club", "Dagger", "Unarmed Strike", "Haymaker", "Brace Up", "Cross Counter",
                                  "Gift", "Bite", "Hound's Bite", "Push", "Two-Bites", "Rage", "Hex"])
def test_a_hound_cant_be_named_after_something_a_plan_says(owner, name):
    core = table(owner)
    [r] = hound(core, name=name)
    assert r.ephemeral and dog_of(core)["name"] == "Biscuit" and "✅" not in r.text


def strike(weapon):
    return {"kind": "attack", "target": "Goblin Warrior 1", "weapon": weapon}


@pytest.mark.parametrize(("name", "step", "kind", "ability_key"), [
    ("Club", strike("Club"), "attack", None), ("Unarmed Strike", strike("unarmed strike"), "attack", None),
    ("Brace Up", ability("Brace Up"), "ability", "brace-up")])
def test_weapons_and_abilities_win_over_a_hounds_name(owner, name, step, kind, ability_key):
    f = now_fight(table(replace(owner, hound={**owner.hound, "name": name}), fight=True))
    [s] = check_steps(f, "u1", [step])
    assert s["kind"] == kind and s.get("name") == ability_key


def test_a_name_in_another_alphabet_matches_only_itself(owner):
    f = now_fight(table(replace(owner, hound={**owner.hound, "name": "Шарик"}), fight=True))
    [s] = check_steps(f, "u1", [strike("шарик")])
    assert s["name"] == "hounds-bite"
    with pytest.raises(FightError):
        check_steps(f, "u1", [ability("???", target="Goblin Warrior 1")])


def test_no_way_back_is_offered_once_its_too_late(owner):
    ch = replace(owner, hound={**owner.hound, "hp": 0, "fallen": True})
    assert "action:revive" in fallen_line(ch)
    assert fallen_line(replace(ch, hound={**ch.hound, "gone": True})) is None
