"""Plan 13, Task 5: the pack in Discord."""
import random
import threading
from dataclasses import replace

import pytest
from test_bot_fights import SPEC, party
from test_bot_fights import fight as bot_fight

from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.fights import load_fight
from isekai_dm.bot.pregens import build_pregen
from isekai_dm.bot.rests import party_rest, rest_between_sessions
from isekai_dm.rules import gear
from isekai_dm.rules.items import GP, Item
from isekai_dm.srd import load_srd

SRD = load_srd()


@pytest.fixture
def core():
    store = party(players=(("u1", "kaito"), ("u2", "mira")))
    store.save_character("g", "u9", build_pregen(SRD, "goro"))            # in no party
    p = store.load_party("g", "Lanterns")
    store.save_party("g", {**p, "thread": "t1"})
    return BotCore(store, SRD, Settings(), clock=lambda: 10.0, rng=random.Random(5), client=None, primer="")


def give(core, player, *keys, **kw):
    def change(ch):
        for k in keys:
            ch = gear.add(SRD, ch, Item("", k, **kw))
        return ch
    return core.store.update_character("g", player, change)


def keys(core, player):
    return [i.key for i in gear.items_of(SRD, core.store.character_of("g", player))]


def say(core, player, command, **kw):
    return core.command("g", player, command, **kw)


def test_updating_is_one_step(core):
    s = core.store

    def spoil(ch):
        raise ValueError("no")
    before = s.character_of("g", "u1")
    with pytest.raises(ValueError):
        s.update_character("g", "u1", spoil)
    with pytest.raises(ValueError):
        s.update_two("g", "u1", "u2", lambda a, b: spoil(a))
    assert s.character_of("g", "u1") == before
    a, b = s.update_two("g", "u2", "u1", lambda a, b: (replace(a, copper=1), replace(b, copper=2)))
    assert (a.name, b.name) == ("Mira", "Kaito")
    assert (s.character_of("g", "u2").copper, s.character_of("g", "u1").copper) == (1, 2)
    with pytest.raises(LookupError):
        s.update_character("g", "nobody", lambda ch: ch)


def test_inventory(core):
    give(core, "u1", "potion-of-healing", "potion-of-healing", "cloak-of-protection", "diamond")
    [r] = say(core, "u1", "inventory")
    assert r.ephemeral
    at = [r.text.index(x) for x in ("Gold", "In use", "Attuned (0 of 3)", "Carried")]
    assert at == sorted(at)
    assert "Potion of Healing ×2" in r.text and "50 gp" in r.text and "Katana" in r.text
    core.store.save_character("g", "u1", replace(core.store.character_of("g", "u1"), pack=(), armor=None, shield=False,
                                                 weapons=()))
    [r] = say(core, "u1", "inventory")
    assert "Your pack is empty" in r.text and "treasure" in r.text


def test_wearing(core):
    give(core, "u1", "boots-of-elvenkind")
    [r] = say(core, "u1", "item_wear", item="boots of elvenkind")
    assert "Boots of Elvenkind" in r.text and "boots-of-elvenkind" in gear.active(core.store.character_of("g", "u1"))
    [r] = say(core, "u1", "item_remove", item="boots")
    assert not gear.active(core.store.character_of("g", "u1"))
    give(core, "u1", "potion-of-heroism", "potion-of-invisibility")
    [r] = say(core, "u1", "item_give", item="potion", to="Mira")
    assert "Potion of Heroism" in r.text and "Potion of Invisibility" in r.text and "Which" in r.text
    [r] = say(core, "u1", "item_wear", item="crown")
    assert "crown" in r.text
    assert core.item_choices("g", "u1", "hero") == ["Potion of Heroism"]


def test_giving(core):
    give(core, "u1", "cloak-of-protection", worn=True)
    core.store.update_character("g", "u1", lambda ch: gear.finish_focus(SRD, gear.set_focus(
        SRD, ch, gear.items_of(SRD, ch)[-1].id))[0])
    replies = say(core, "u1", "item_give", item="cloak of protection", to="mira")
    assert any(r.channel == "t1" and "Kaito gives Mira a Cloak of Protection" in r.text for r in replies)
    [got] = [i for i in gear.items_of(SRD, core.store.character_of("g", "u2")) if i.key == "cloak-of-protection"]
    assert not got.attuned and not got.worn and "cloak-of-protection" not in keys(core, "u1")
    assert any("Kaito gives Mira" in e.text for e in core.store.read_log("g", "Lanterns"))
    give(core, "u1", "potion-of-healing")
    for to, why in (("Goro", "isn't in your party"), ("Kaito", "yourself"), ("Nobody", "isn't in your party")):
        [r] = say(core, "u1", "item_give", item="potion of healing", to=to)
        assert why in r.text and r.ephemeral
    assert "potion-of-healing" in keys(core, "u1")


def test_paying(core):
    core.store.update_character("g", "u1", lambda ch: replace(ch, copper=10 * GP))
    replies = say(core, "u1", "item_pay", amount="4", to="Mira")
    assert any(r.channel == "t1" and "4 gp" in r.text for r in replies)
    say(core, "u1", "item_pay", amount="5 sp", to="Mira")
    assert core.store.character_of("g", "u1").copper == 550 and core.store.character_of("g", "u2").copper == 450
    for amount, why in (("6", "only has 5 gp 5 sp"), ("0", "How much"), ("-3", "How much"), ("lots", "How much")):
        [r] = say(core, "u1", "item_pay", amount=amount, to="Mira")
        assert why in r.text
    assert core.store.character_of("g", "u1").copper == 550


def test_nothing_is_copied(core):
    give(core, "u1", "potion-of-healing")
    core.store.update_character("g", "u1", lambda ch: replace(ch, copper=GP))
    start = threading.Barrier(20)

    def go(n):
        start.wait()
        if n % 2:
            say(core, "u1", "item_give", item="potion of healing", to="Mira")
        else:
            say(core, "u1", "item_pay", amount="1", to="Mira")
    threads = [threading.Thread(target=go, args=(n,)) for n in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert keys(core, "u2").count("potion-of-healing") == 1 and "potion-of-healing" not in keys(core, "u1")
    assert core.store.character_of("g", "u1").copper == 0 and core.store.character_of("g", "u2").copper == GP


def test_a_dm_check_doesnt_undo_a_trade(core):
    """The check read Kaito before the trade; what it saves is only what it spent."""
    from types import SimpleNamespace
    old = core.store.character_of("g", "u1")
    give(core, "u1", "potion-of-healing")
    after = replace(old, gift_unsteady=not old.gift_unsteady)
    core.dm._keep_spent("g", "Lanterns", {"kaito": (old, True)}, SimpleNamespace(character=after))
    now = core.store.character_of("g", "u1")
    assert "potion-of-healing" in keys(core, "u1") and now.gift_unsteady == after.gift_unsteady


def test_not_during_a_fight(core):
    give(core, "u1", "potion-of-healing", "boots-of-elvenkind")
    core.store.update_character("g", "u1", lambda ch: replace(ch, copper=GP, current_hp=1))
    bot_fight(core.store, SPEC)
    for command, kw in (("item_wear", {"item": "boots"}), ("item_remove", {"item": "katana"}),
                        ("item_attune", {"item": "boots"}), ("item_give", {"item": "boots", "to": "Mira"}),
                        ("item_pay", {"amount": "1", "to": "Mira"})):
        [r] = say(core, "u1", command, **kw)
        assert "fight" in r.text, command
    assert core.store.character_of("g", "u1").copper == GP
    replies = say(core, "u1", "item_use", item="potion of healing")
    assert "drink a Potion of Healing" in replies[0].text
    f = load_fight(core.store, "g", "Lanterns")
    assert f.plans["Kaito"][0]["kind"] == "use"
    assert "Potion of Healing" in say(core, "u1", "inventory")[0].text


def test_using_items_outside_a_fight(core):
    give(core, "u1", "potion-of-healing", "potion-of-healing", "potion-of-invisibility", "wand-of-magic-missiles",
         "potion-of-heroism")
    core.store.update_character("g", "u1", lambda ch: replace(ch, current_hp=1))
    core.store.update_character("g", "u2", lambda ch: replace(ch, current_hp=1))
    replies = say(core, "u1", "item_use", item="potion of healing")
    assert core.store.character_of("g", "u1").current_hp > 1 and any("🧪" in r.text for r in replies)
    say(core, "u1", "item_use", item="potion of healing", target="Mira")
    assert core.store.character_of("g", "u2").current_hp > 1 and "potion-of-healing" not in keys(core, "u1")
    say(core, "u1", "item_use", item="potion of invisibility")
    assert "potion-of-invisibility" not in keys(core, "u1")
    assert any(e.kind == "note" and "Invisible" in e.text for e in core.store.read_log("g", "Lanterns"))
    for item in ("wand of magic missiles", "potion of heroism"):
        [r] = say(core, "u1", "item_use", item=item)
        assert "fight" in r.text
    assert {"wand-of-magic-missiles", "potion-of-heroism"} <= set(keys(core, "u1"))


def test_scrolls_outside_a_fight(core):
    sora = replace(build_pregen(SRD, "sora"), name="Kaito", current_hp=1)
    core.store.save_character("g", "u1", sora)
    give(core, "u1", "spell-scroll", spell="cure-wounds")
    replies = say(core, "u1", "item_use", item="cure wounds")
    assert core.store.character_of("g", "u1").current_hp > 1 and any("Cure Wounds" in r.text for r in replies)
    give(core, "u1", "spell-scroll", spell="command")
    say(core, "u1", "item_use", item="scroll of command")
    assert "spell-scroll" not in keys(core, "u1")
    assert any(e.kind == "note" and "Command" in e.text for e in core.store.read_log("g", "Lanterns"))
    give(core, "u1", "spell-scroll", spell="fireball")
    [r] = say(core, "u1", "item_use", item="fireball")
    assert "spell list" in r.text and "spell-scroll" in keys(core, "u1")


def test_attuning_at_a_rest(core):
    give(core, "u1", "cloak-of-protection", "stone-of-good-luck")
    [r] = say(core, "u1", "item_attune", item="cloak of protection")
    assert "next rest" in r.text
    [line] = party_rest(SRD, core.store, "g", "Lanterns", "short", random.Random(3))
    assert "Kaito is attuned to the Cloak of Protection" in line
    say(core, "u1", "item_attune", item="stone")
    lines = rest_between_sessions(core.store, "g", "Lanterns", random.Random(3))
    assert any("Kaito is attuned to the Stone of Good Luck" in x for x in lines)
    [r] = say(core, "u1", "item_attune", item="stone")
    assert "let" in r.text
    assert "Attuned (2 of 3)" in say(core, "u1", "inventory")[0].text


def _in_the_fight(core, player, **changes):
    """Change the fighter's combatant in the stored fight."""
    from isekai_dm.bot.fights import load_fight, save_fight
    fight = load_fight(core.store, "g", "Lanterns")
    c = fight.enc.combatants[fight.fighters[player]]
    for k, v in changes.items():
        setattr(c, k, v)
    save_fight(core.store, "g", fight)
    return fight


def test_leaving_the_party_mid_fight(core):
    """They step out with what they have left, and the fight they left never touches their character again."""
    from isekai_dm.bot.fights import load_fight
    give(core, "u2", "potion-of-healing", "cloak-of-protection")
    bot_fight(core.store, SPEC)
    ch = core.store.character_of("g", "u2")
    drank, _ = gear.remove(SRD, ch, next(i.id for i in gear.items_of(SRD, ch) if i.key == "potion-of-healing"))
    _in_the_fight(core, "u2", hp=3, character=drank)
    say(core, "u2", "party_leave")
    assert core.store.character_of("g", "u2").current_hp == 3 and "potion-of-healing" not in keys(core, "u2")
    say(core, "u2", "party_create", name="Strays")
    say(core, "u2", "party_invite", invitee="u9")
    say(core, "u9", "party_join", name="Strays")
    say(core, "u2", "item_give", item="cloak of protection", to="Goro")
    core.store.update_character("g", "u2", lambda ch: replace(ch, copper=700))
    _in_the_fight(core, "u2", dead=True, hp=0)
    core._fight_over("g", load_fight(core.store, "g", "Lanterns"), "party")
    after = core.store.character_of("g", "u2")
    assert (after.current_hp, after.copper, after.dead, after.name) == (3, 700, False, "Mira")
    assert "cloak-of-protection" not in keys(core, "u2") and "cloak-of-protection" in keys(core, "u9")


def test_the_dying_cant_leave(core):
    from isekai_dm.bot.profiles import change_profile
    change_profile(core.store, "g", "Mira", lambda p: p.update(graduated=True))
    bot_fight(core.store, SPEC)
    _in_the_fight(core, "u2", hp=0)
    [r] = say(core, "u2", "party_leave")
    assert "dying" in r.text and "u2" in core.store.load_party("g", "Lanterns")["members"]
    _in_the_fight(core, "u2", dead=True)
    [r] = say(core, "u2", "party_leave")
    assert "u2" in core.store.load_party("g", "Lanterns")["members"]


def test_no_way_back_into_the_same_fight(core):
    bot_fight(core.store, SPEC)
    say(core, "u2", "party_leave")
    say(core, "u1", "party_invite", invitee="u2")
    [r] = say(core, "u2", "party_join", name="Lanterns")
    assert "over" in r.text and "u2" not in core.store.load_party("g", "Lanterns")["members"]
    core.store.delete_fight("g", "Lanterns")
    say(core, "u2", "party_join", name="Lanterns")
    assert "u2" in core.store.load_party("g", "Lanterns")["members"]


def test_a_disbanded_partys_fight_is_over(core):
    bot_fight(core.store, SPEC)
    for p in ("u1", "u2"):
        say(core, p, "party_leave")
    assert core.store.fights("g") == []
    give(core, "u1", "boots-of-elvenkind")
    [r] = say(core, "u1", "item_wear", item="boots")
    assert r.text.startswith("✅")


def test_it_says_when_magic_isnt_worn(core):
    """Attuned but still in the pack, a cloak does nothing: the player is told."""
    give(core, "u1", "cloak-of-protection", "stone-of-good-luck", "eyes-of-the-eagle")
    [r] = say(core, "u1", "item_attune", item="cloak of protection")
    assert "/item wear" in r.text
    text = say(core, "u1", "inventory")[0].text
    line = {n: next(x for x in text.split("\n") if x.startswith(f"• **{n}")) for n in
            ("Cloak of Protection", "Stone of Good Luck", "Eyes of the Eagle")}
    assert "not in use" in line["Cloak of Protection"] and "not in use" in line["Eyes of the Eagle"]
    assert "not in use" not in line["Stone of Good Luck"]
    say(core, "u1", "item_wear", item="cloak of protection")
    text = say(core, "u1", "inventory")[0].text
    assert "not in use" not in next(x for x in text.split("\n") if x.startswith("• **Cloak of Protection"))
    [r] = say(core, "u1", "item_attune", item="cloak of protection")
    assert "/item wear" not in r.text
