"""The buttons under "What can I do?": a turn built by pressing instead of typing."""
import random
import re
from dataclasses import replace

import pytest
from test_bot_abilities import fight_with
from test_bot_fights import SPEC, party
from test_bot_kits import _skills
from test_quest_rules import leveled

from isekai_dm.bot import action_buttons as ab
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.fights import (
    Fight,
    FightError,
    _fighter_turn,
    castable,
    check_steps,
    load_fight,
    save_fight,
    start_fight,
)
from isekai_dm.bot.kits import ARRANGEMENTS, build_from_choices, suggested_increase
from isekai_dm.combat.board import Square
from isekai_dm.rules.spellcasting import class_spells, max_slots
from isekai_dm.srd import load_srd

SRD = load_srd()
CAN = "isekai:fight:g:Lanterns:can"


class Table:
    """A fight at the table, and one player's private messages in it."""
    def __init__(self, players=(("u1", "kaito"), ("u2", "rin")), grace=0.0, spec=SPEC):
        self.store, self.now = party(players=players), 2.0
        start_fight(SRD, self.store, "g", "Lanterns", spec, random.Random(5), 1.0)
        self.core = BotCore(self.store, SRD, Settings(), clock=lambda: self.now, rng=random.Random(1), senpai=(),
                            command_grace=grace)
        self.replies = []
        self.change(lambda f: setattr(f, "thread", "t1"))

    @property
    def fight(self):
        return load_fight(self.store, "g", "Lanterns")

    def change(self, do):
        f = self.fight
        do(f)
        save_fight(self.store, "g", f)

    def plan(self, player="u1"):
        f = self.fight
        return f.plans.get(f.fighters[player])

    def send(self, custom_id, player="u1"):
        self.replies = self.core.button("g", player, custom_id)
        return self.replies

    def open(self, player="u1"):
        return self.send(CAN, player)

    @property
    def private(self):
        """The message the presser sees with buttons on it."""
        return next(r for r in self.replies if not r.channel and (r.ephemeral or r.edit) and r.buttons)

    @property
    def labels(self):
        return [b.label for b in self.private.buttons]

    def press(self, *starts, player="u1"):
        for start in starts:
            found = [b for b in self.private.buttons if b.label.startswith(start)]
            assert found, f"no button {start!r} in {self.labels}"
            self.send(found[0].custom_id, player)
        return self.replies


@pytest.fixture
def table():
    return Table()


def test_the_card_has_a_button_for_each_kind_of_action(table):
    table.open("u2")
    assert table.labels == ["Move", "Attack", "Cast a spell", "Something else"]
    assert table.replies[-1].buttons and not any(r.buttons for r in table.replies[:-1])


def test_a_fighter_gets_no_spell_button(table):
    table.open()
    assert "Cast a spell" not in table.labels


def test_the_card_stays_and_the_choices_open_beside_it(table):
    table.open()
    [r] = table.press("Attack")
    assert r.ephemeral and not r.edit
    [r] = table.press("Unarmed Strike")
    assert r.edit


def test_an_attack_is_a_weapon_then_an_enemy(table):
    table.open()
    table.press("Attack", "Unarmed Strike", "Goblin Warrior 2")
    [step] = table.plan()
    assert step["kind"] == "attack" and step["target"] == "goblin-warrior-2"
    thread = next(r for r in table.replies if r.channel)
    assert "attack Goblin Warrior 2" in thread.text                       # the thread hears of it, as with /attack
    assert "attack Goblin Warrior 2" in table.private.text and "Move" in table.labels      # and there's more to add


def test_a_button_adds_what_the_command_adds():
    a, b = Table(), Table()
    a.open()
    a.press("Attack", "Unarmed Strike", "Goblin Warrior 1")
    b.core.command("g", "u1", "attack", target="Goblin Warrior 1", weapon="Unarmed Strike")
    assert a.plan() == b.plan()


def test_who_is_out_of_reach_is_marked_from_where_the_plan_leaves_you(table):
    table.open()
    table.press("Attack", "Unarmed Strike")
    assert any(x.startswith("Goblin Warrior 1") and "out of reach" in x for x in table.labels)
    table.press("← Back", "← Back", "Move", "Next to Goblin Warrior 1")
    assert table.plan()[0]["kind"] == "move"
    table.press("Attack", "Unarmed Strike")
    assert any(x.startswith("Goblin Warrior 1") and "out of reach" not in x for x in table.labels)


def test_a_move_offered_can_be_made(table):
    table.open()
    table.press("Move")
    for label in [x for x in table.labels if re.search(r": [A-L]\d+$", x)]:
        f = table.fight
        me = f.enc.combatants["Kaito"]
        f.enc.current_index = f.enc.order.index(me.id) if hasattr(f.enc, "order") and me.id in f.enc.order else 0
        f.enc._plan_move(me, label.rpartition(": ")[2])


def test_a_square_can_be_typed(table):
    table.open()
    table.press("Move")
    [ask] = table.press("Pick a square")
    assert ask.ask and not ask.text
    table.replies = table.core.typed("g", "u1", ask.ask, " b4 ")
    assert table.plan() == [{"kind": "move", "square": "B4"}]


def test_a_square_that_is_not_one_can_be_tried_again(table):
    table.open()
    table.press("Move")
    [ask] = table.press("Pick a square")
    table.replies = table.core.typed("g", "u1", ask.ask, "Z99: no.")
    assert "isn't a square" in table.private.text and "Pick a square…" in table.labels and table.plan() is None


def test_a_cone_is_aimed_at_who_it_would_catch(table):
    def close(f):
        f.enc.board.positions["Rin"], f.enc.board.positions["goblin-warrior-1"] = Square(1, 5), Square(2, 5)
    table.change(close)
    table.open("u2")
    table.press("Cast a spell", "Burning Hands", player="u2")
    assert table.labels[0].startswith("East: Goblin Warrior 1") and len([x for x in table.labels if ":" in x]) >= 8
    table.press("East", player="u2")
    [step] = table.plan("u2")
    assert (step["spell"], step["aim"]) == ("Burning Hands", "E")


def test_a_bigger_slot_is_offered_only_when_it_changes_something(table):
    def grow(f):
        ch = f.enc.combatants["Rin"].character
        ch.level = 3
        ch.prepared_spells = ["magic-missile", "mage-armor"]
    table.change(grow)
    table.open("u2")
    table.press("Cast a spell", "Magic Missile", player="u2")
    assert table.labels[:2] == ["Level 1 slot", "Level 2 slot"]
    table.press("Level 2 slot", "Goblin Warrior 1", player="u2")
    assert table.plan("u2")[0]["slot"] == 2
    table.press("Cast a spell", "Mage Armor", player="u2")
    assert "Level 1 slot" not in table.labels


def test_no_slots_left_says_so(table):
    table.change(lambda f: setattr(f.enc.combatants["Rin"].character, "slots_expended", {1: 2}))
    table.open("u2")
    table.press("Cast a spell", "Burning Hands", player="u2")
    assert "no spell slots left" in table.private.text and table.plan("u2") is None and "Move" in table.labels


def test_dash_is_one_press_away(table):
    table.open()
    table.press("Something else", "Dash")
    assert table.plan() == [{"kind": "dash"}]


def test_break_free_and_let_go_only_when_they_mean_something(table):
    table.open()
    table.press("Something else")
    assert "Break free" not in table.labels and "Let go" not in table.labels

    def grab(f):
        f.enc.combatants["goblin-warrior-1"].grappling = "Kaito"
    table.change(grab)
    table.open()
    table.press("Something else")
    assert "Break free" in table.labels


def test_a_refusal_keeps_the_buttons(table):
    for _ in range(6):
        table.core.command("g", "u1", "do", action="dodge")
    table.open()
    table.press("Something else", "Dash")
    assert "At most 6 steps" in table.private.text and len(table.plan()) == 6 and "Move" in table.labels


def test_a_double_press_adds_one_step(table):
    table.open()
    table.press("Something else")
    dash = next(b for b in table.private.buttons if b.label == "Dash").custom_id
    table.send(dash)
    table.send(dash)
    assert table.plan() == [{"kind": "dash"}] and "changed" in table.private.text


def test_a_button_from_an_earlier_round_does_nothing(table):
    table.open()
    table.press("Something else")
    dash = next(b for b in table.private.buttons if b.label == "Dash").custom_id
    table.change(lambda f: setattr(f, "round", 2))
    table.send(dash)
    assert "earlier round" in table.private.text and table.plan() is None


def test_start_over_clears_the_plan(table):
    table.open()
    table.press("Something else", "Dash")
    table.press("Start over")
    assert table.plan() is None and "Start over" not in table.labels
    assert any(r.channel and "Kaito" in r.text for r in table.replies)


def test_a_duelist_is_not_given_away():
    """Between duelists the thread hears of a plan once a round, so there is no starting over; and the steps stay private."""
    table = Table()
    table.change(lambda f: setattr(f, "practice", True))
    table.open()
    table.press("Something else", "Hide")
    assert [r.text for r in table.replies if r.channel] == ["📝 Kaito has a plan."]
    assert "Start over" not in table.labels
    table.press("Something else", "Dash")
    assert not [r for r in table.replies if r.channel]


def test_a_hidden_enemy_is_not_a_button(table):
    table.change(lambda f: f.enc.hide_totals.update({"goblin-warrior-1": 18}))
    table.open()
    table.press("Attack", "Unarmed Strike")
    assert not any("Goblin Warrior 1" in x for x in table.labels) and any("Goblin Warrior 2" in x for x in table.labels)
    table.press("← Back", "← Back", "Move")
    assert not any("Goblin Warrior 1" in x for x in table.labels)


def test_the_fallen_get_no_buttons(table):
    def fall(f):
        f.enc.combatants["Kaito"].hp = 0
        f.enc.combatants["Kaito"].conditions.add("unconscious")
    table.change(fall)
    table.open()
    assert not any(r.buttons for r in table.replies)


def test_someone_elses_buttons_and_a_finished_fight(table):
    table.open()
    attack = next(b for b in table.private.buttons if b.label == "Attack").custom_id
    [r] = table.send(attack, player="u9")
    assert r.ephemeral and "not in a fight" in r.text
    table.store.delete_fight("g", "Lanterns")
    [r] = table.send(attack)
    assert r.ephemeral and not r.buttons


@pytest.mark.parametrize("bad", ["isekai:act:g", "isekai:act:g:x:y", "isekai:act:g:x:y:zz.zz", "isekai:act:other:x:y:n.m", "isekai:act:g:::"])
def test_a_garbled_button_is_harmless(table, bad):
    assert all(r.ephemeral or r.edit for r in table.send(bad)) and table.plan() is None


def test_the_round_waits_while_you_choose():
    table = Table(players=(("u1", "kaito"),), grace=15.0,
                  spec={**SPEC, "enemies": [{"monster": "Goblin Warrior", "count": 1, "squares": ["F3"]}]})
    table.open()
    table.press("Something else")
    assert table.fight.ready_at == 0                       # no plan yet: the round waits anyway
    table.press("Dash")
    first = table.fight.ready_at
    table.now += 10
    table.press("Attack")
    assert table.fight.ready_at > first
    assert table.fight.deadline == 121.0                   # never past the round's own end


def every_view(table, player, limit=4000):
    """Every message the buttons can lead to, without adding anything to the plan."""
    f = table.fight
    todo, seen = [()], 0
    while todo:
        path = todo.pop()
        try:
            found = ab.follow(f, SRD, player, path)
        except FightError:
            continue
        if isinstance(found, dict):
            yield path, found, None
            continue
        seen += 1
        assert seen < limit
        yield path, None, found
        todo += [(*path, ab.token(c)) for c in found.choices]


@pytest.mark.parametrize("key", ["goro", "kaito", "mei", "mira", "rin", "sora"])
def test_every_choice_fits_discord_and_leads_somewhere(key):
    table = Table(players=(("u1", key), ("u2", "kaito" if key != "kaito" else "rin")))
    steps = 0
    for path, step, question in every_view(table, "u1"):
        if step is not None:
            steps += 1
            continue
        tokens = [ab.token(c) for c in question.choices]
        assert len(set(tokens)) == len(tokens), question
        assert question.text and len(question.text) <= 2000
        for page in range(ab.pages(question)):
            buttons = table.core._act_buttons("1" * 20, table.fight, "u1", path, question, page)
            assert len(buttons) <= 25 and all(0 < len(b.label) <= 80 and len(b.custom_id) <= 100 for b in buttons)
            assert len({b.custom_id for b in buttons}) == len(buttons)
    assert steps > 10


def test_more_than_a_page_of_choices():
    q = ab.Question("Pick.", tuple(ab.Choice(f"Thing {n}", n) for n in range(60)))
    assert ab.pages(q) == 3 and sum((ab.page_of(q, n) for n in range(3)), ()) == q.choices


def test_an_ability_that_changes_an_attack_says_to_add_it_first():
    table = Table(players=(("u1", "kaito"), ("u2", "rin")))

    def grow(f):
        f.enc.combatants["Kaito"].character = leveled(SRD, table.store.character_of("g", "u1"), 5)
    table.change(grow)
    table.open()
    table.press("Use an ability", "Cunning Strike")
    assert "Add the attack first" in table.private.text and "/attack" not in table.private.text


def level_5(cls):
    """A class at level 5; a caster knows its whole list."""
    scores = ARRANGEMENTS[cls]
    ch = build_from_choices(SRD, "Tester", cls=cls, background="Soldier", species="Human", scores=scores,
                            increase=suggested_increase(SRD, "Soldier", scores), skills=_skills(cls, "Soldier"))
    ch = leveled(SRD, ch, 5)
    top = max(max_slots(SRD, ch), default=0)
    names = [s["index"] for s in class_spells(SRD, ch.class_index, top)] if top else []
    return replace(ch, cantrips=tuple(i for i in names if not SRD.spell(i)["level"]),
                   prepared_spells=tuple(i for i in names if SRD.spell(i)["level"])) if names else ch


@pytest.mark.parametrize("cls", sorted(ARRANGEMENTS))
def test_every_class_at_level_5_can_press_its_way_to_every_spell(cls):
    """What the buttons offer to cast is never refused for a target, square or aim they didn't ask for."""
    _, f, _ = fight_with(level_5(cls), "B4")
    doc, played = f.to_doc(), set()
    core = BotCore(party(), SRD, Settings(), senpai=())
    todo = [()]
    while todo:
        path = todo.pop()
        try:
            found = ab.follow(f, SRD, "u1", path)
        except FightError:
            continue
        if not isinstance(found, dict):
            for page in range(ab.pages(found)):
                buttons = core._act_buttons("1" * 20, f, "u1", path, found, page)
                assert len(buttons) <= 25 and len({b.custom_id for b in buttons}) == len(buttons)
                assert all(0 < len(b.label) <= 80 and len(b.custom_id) <= 100 for b in buttons)
            todo += [(*path, ab.token(c)) for c in found.choices]
        elif found["kind"] == "cast" and found["spell"] not in played:
            played.add(found["spell"])
            again = Fight.from_doc(doc)
            again.plans["Tester"] = check_steps(again, "u1", [found])
            lines = _fighter_turn(again, SRD, again.enc.combatants["Tester"])
            assert not [x for x in lines if x.startswith("⛔")], found
    assert played or not castable(SRD, f.enc.combatants["Tester"].character)
