"""The buttons under "What can I do?": a turn built by pressing instead of typing."""
import random
import re
from dataclasses import replace

import pytest
from test_bot_abilities import fight_with
from test_bot_fights import SPEC, party
from test_bot_kits import _skills
from test_quest_rules import leveled

from isekai_dm.ai.client import ScriptedClient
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
    next_round,
    round_due,
    save_fight,
    start_fight,
)
from isekai_dm.bot.kits import ARRANGEMENTS, build_from_choices, suggested_increase
from isekai_dm.bot.options import fight_options
from isekai_dm.combat.abilities import abilities_for
from isekai_dm.combat.board import Square, neighbors
from isekai_dm.combat.item_use import usable_items
from isekai_dm.rules.spellcasting import class_spells, max_slots
from isekai_dm.srd import load_srd
from tests.test_bot_core import _steps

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
    assert table.labels == ["Move", "Main action"]
    assert table.replies[-1].buttons and not any(r.buttons for r in table.replies[:-1])


def test_a_fighter_gets_no_spell_button(table):
    table.open()
    table.press("Main action")
    assert "Cast a spell" not in table.labels and "Attack" in table.labels


def test_the_card_stays_and_the_choices_open_beside_it(table):
    table.open()
    [r] = table.press("Main action")
    assert r.ephemeral and not r.edit
    [r] = table.press("Attack")
    assert r.edit


def test_an_attack_is_a_weapon_then_an_enemy(table):
    table.open()
    table.press("Main action", "Attack", "Unarmed Strike", "Goblin Warrior 2")
    [step] = table.plan()
    assert step["kind"] == "attack" and step["target"] == "goblin-warrior-2"
    assert "attack Goblin Warrior 2" in table.private.text and "Move" in table.labels      # and there's more to add
    assert not [r for r in table.replies if r.channel]                    # the thread hears of it when the turn ends


def test_a_button_adds_what_the_command_adds():
    a, b = Table(), Table()
    a.open()
    a.press("Main action", "Attack", "Unarmed Strike", "Goblin Warrior 1")
    b.core.command("g", "u1", "attack", target="Goblin Warrior 1", weapon="Unarmed Strike")
    assert a.plan() == b.plan()


def test_who_is_out_of_reach_is_marked_from_where_the_plan_leaves_you(table):
    table.open()
    table.press("Main action", "Attack", "Unarmed Strike")
    assert any(x.startswith("Goblin Warrior 1") and "out of reach" in x for x in table.labels)
    table.press("← Back", "← Back", "← Back", "Move", "Next to Goblin Warrior 1")
    assert table.plan()[0]["kind"] == "move"
    table.press("Main action", "Attack", "Unarmed Strike")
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
    table.press("Main action", "Cast a spell", "Burning Hands", player="u2")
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
    table.press("Main action", "Cast a spell", "Magic Missile", player="u2")
    assert table.labels[:2] == ["Level 1 slot", "Level 2 slot"]
    table.press("Level 2 slot", "Goblin Warrior 1", player="u2")
    assert table.plan("u2")[0]["slot"] == 2
    table.press("Start over", "Main action", "Cast a spell", "Mage Armor", player="u2")
    assert "Level 1 slot" not in table.labels


def test_no_slots_left_says_so(table):
    table.change(lambda f: setattr(f.enc.combatants["Rin"].character, "slots_expended", {1: 2}))
    table.open("u2")
    table.press("Main action", "Cast a spell", "Burning Hands", player="u2")
    assert "no spell slots left" in table.private.text and table.plan("u2") is None and "Move" in table.labels


def test_dash_is_one_press_away(table):
    table.open()
    table.press("Main action", "Dash")
    assert table.plan() == [{"kind": "dash"}]


def test_break_free_and_let_go_only_when_they_mean_something(table):
    table.open()
    table.press("Main action")
    assert "Break free" not in table.labels and "Let go" not in table.labels

    def grab(f):
        f.enc.combatants["goblin-warrior-1"].grappling = "Kaito"
    table.change(grab)
    table.open()
    table.press("Main action")
    assert "Break free" in table.labels


def test_a_refusal_keeps_the_buttons(table):
    table.change(lambda f: f.plans.update(Kaito=[{"kind": "release"}] * 6))
    table.open()
    table.press("Main action", "Dash")
    assert "At most 6 steps" in table.private.text and len(table.plan()) == 6 and "Move" in table.labels


def test_a_double_press_adds_one_step(table):
    table.open()
    table.press("Main action")
    dash = next(b for b in table.private.buttons if b.label == "Dash").custom_id
    table.send(dash)
    table.send(dash)
    assert table.plan() == [{"kind": "dash"}] and "changed" in table.private.text


def test_a_button_from_an_earlier_round_does_nothing(table):
    table.open()
    table.press("Main action")
    dash = next(b for b in table.private.buttons if b.label == "Dash").custom_id
    table.change(lambda f: setattr(f, "round", 2))
    table.send(dash)
    assert "earlier round" in table.private.text and table.plan() is None


def test_start_over_clears_the_plan(table):
    table.open()
    table.press("Main action", "Dash")
    table.press("Start over")
    assert table.plan() is None and "Start over" not in table.labels and "End turn" not in table.labels
    assert not [r for r in table.replies if r.channel]                    # the thread hadn't heard of it
    table.press("Main action", "Dash", "End turn")
    table.open()
    table.press("Move", "Next to", "Start over")
    assert [r.text for r in table.replies if r.channel] == ["📝 Kaito starts over."]


def test_a_duelist_is_not_given_away():
    """Between duelists the thread hears of a plan once a round, so there is no starting over; and the steps stay private."""
    table = Table()
    table.change(lambda f: setattr(f, "practice", True))
    table.open()
    table.press("Main action", "Hide")
    assert not [r for r in table.replies if r.channel] and "Start over" not in table.labels
    table.press("Move", "Next to", "End turn")
    assert [r.text for r in table.replies if r.channel] == ["📝 Kaito has a plan."]
    table.change(lambda f: f.plans.update(Kaito=f.plans["Kaito"][:1]))
    table.open()
    table.press("Move", "Next to", "End turn")
    assert not [r for r in table.replies if r.channel]


def test_a_hidden_enemy_is_not_a_button(table):
    table.change(lambda f: f.enc.hide_totals.update({"goblin-warrior-1": 18}))
    table.open()
    table.press("Main action", "Attack", "Unarmed Strike")
    assert not any("Goblin Warrior 1" in x for x in table.labels) and any("Goblin Warrior 2" in x for x in table.labels)
    table.press("← Back", "← Back", "← Back", "Move")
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
    attack = next(b for b in table.private.buttons if b.label == "Main action").custom_id
    [r] = table.send(attack, player="u9")
    assert r.ephemeral and "not in a fight" in r.text
    table.store.delete_fight("g", "Lanterns")
    [r] = table.send(attack)
    assert r.ephemeral and not r.buttons


@pytest.mark.parametrize("bad", ["isekai:act:g", "isekai:act:g:x:y", "isekai:act:g:x:y:zz.zz", "isekai:act:other:x:y:n.m", "isekai:act:g:::"])
def test_a_garbled_button_is_harmless(table, bad):
    assert all(r.ephemeral or r.edit for r in table.send(bad)) and table.plan() is None


ONE = {**SPEC, "enemies": [{"monster": "Goblin Warrior", "count": 1, "squares": ["F3"]}]}


def alone(grace=15.0):
    table = Table(players=(("u1", "kaito"),), grace=grace, spec=ONE)
    table.change(lambda f: setattr(f, "announced", True))
    return table


def due(table):
    return round_due(table.fight, table.now)


def test_each_step_leads_to_the_next_until_you_end_your_turn():
    """No countdown: however long you take, the round waits for End turn, or for its own time limit."""
    table = alone()
    table.open()
    table.press("Move", "Next to")
    first = table.private.text
    assert "└ move to" in first and "What next?" in first and "<t:" not in first and "End turn" in table.labels
    table.now += 100
    assert not due(table)
    table.press("Main action", "Attack", "Unarmed Strike", "Goblin Warrior 1")
    assert re.search(r"└ move to \w+\n.+└ attack Goblin Warrior 1", table.private.text)
    table.send(next(b for b in table.private.buttons if b.label == "End turn").custom_id)
    edited, heard = table.replies
    assert edited.edit and not edited.buttons and "What can I do?" in edited.text and "<t:" not in edited.text
    assert heard.channel == "t1" and "move to" in heard.text and "attack Goblin Warrior 1" in heard.text and "<t:" not in heard.text
    assert due(table)


def test_the_rounds_own_end_still_comes():
    table = alone()
    table.open()
    table.press("Move", "Next to")
    table.now = table.fight.deadline
    assert due(table)
    assert table.fight.plans["Kaito"]                       # and what they had chosen is played


def test_words_in_the_thread_replace_a_turn_half_built():
    table = alone()
    table.open()
    table.press("Move", "Next to")
    table.core.dm.client = ScriptedClient([_steps({"kind": "dodge"})])
    table.core.command("g", "u1", "plan", text="I hold my ground")
    table.core.run(table.core._plans.pop())
    assert table.plan() == [{"kind": "dodge"}] and due(table)


def test_a_turn_half_built_ends_with_the_round():
    table = alone()
    table.open()
    table.press("Move", "Next to")
    f = table.fight
    next_round(table.store, "g", f, 5.0)
    assert table.fight.building == {}


def test_disengaging_first_stays_in_the_tree():
    table = alone()
    table.change(lambda f: f.enc.board.positions.update({"Kaito": Square(4, 2)}))
    table.open()
    table.press("Move", "Away")
    assert "⚠️" in table.private.text and "Move anyway" not in table.labels and "Disengage first" in table.labels
    table.press("Disengage first")
    assert [s["kind"] for s in table.plan()] == ["disengage", "move"] and "End turn" in table.labels


def test_a_spent_action_is_no_longer_a_branch(table):
    table.open("u2")
    table.press("Main action", "Dodge", player="u2")
    assert table.labels == ["Move", "End turn", "Start over"]


def plays(f, player, *steps):
    again = Fight.from_doc(f.to_doc())
    name = again.fighters[player]
    again.plans[name] = check_steps(again, player, list(steps))
    return _fighter_turn(again, SRD, again.enc.combatants[name])


@pytest.mark.parametrize("cls", sorted(ARRANGEMENTS))
def test_only_what_the_rules_would_refuse_is_hidden(cls):
    """Whenever Attack or Dodge is gone from the tree, the engine really does refuse one more."""
    _, f, _ = fight_with(level_5(cls), "B4")
    foe = next(c for c in f.enc.combatants.values() if c.side == "enemy")
    foe.hp = foe.max_hp = 500
    f.enc.board.positions[foe.id] = next(s for s in neighbors(f.enc.board, f.enc.board.positions["Tester"])
                                         if f.enc.board.in_bounds(s) and s not in f.enc.board.positions.values())
    hit = {"kind": "attack", "target": foe.name, "weapon": None}
    surge = [{"kind": "ability", "name": "action-surge"}] if cls == "Fighter" else []
    hidden = 0
    for plan in ([hit], [hit, hit], [{"kind": "dodge"}], [hit, {"kind": "dash"}], [hit, *surge], [hit, *surge, hit, hit],
                 [hit, hit, *surge, hit, hit], [{"kind": "shove", "target": foe.name, "option": "push"}], [{"kind": "dash"}, *surge]):
        steps = check_steps(f, "u1", plan)
        f.plans["Tester"] = steps
        shown = [c.label for c in ab.follow(f, SRD, "u1", ()).choices]
        for label, more in (("Attack", hit), ("Dodge", {"kind": "dodge"})):
            if "Main action" in shown:
                shown = [c.label for c in ab.follow(f, SRD, "u1", (ab.token(ab.Choice("", "Main action")),)).choices]
            if label not in shown:
                hidden += 1
                assert any(x.startswith("⛔") for x in plays(f, "u1", *plan, more)), (plan, label)
    assert hidden


def test_the_round_waits_while_you_choose():
    table = Table(players=(("u1", "kaito"),), grace=15.0,
                  spec={**SPEC, "enemies": [{"monster": "Goblin Warrior", "count": 1, "squares": ["F3"]}]})
    table.open()
    table.press("Main action")
    assert table.fight.ready_at == 0                       # no plan yet: the round waits anyway
    table.press("Dash", "End turn")
    table.open()                                           # they think again
    table.press("Move")
    assert table.now < table.fight.ready_at <= table.now + 30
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


def labels_at(f, *path):
    """The buttons under these choices, by their words, for the player u1."""
    tokens = ()
    for start in path:
        q = ab.follow(f, SRD, "u1", tokens)
        tokens += (ab.token(next(c for c in q.choices if c.label.startswith(start))),)
    return [c.label for c in ab.follow(f, SRD, "u1", tokens).choices]


def grown(cls, *plan):
    _, f, _ = fight_with(level_5(cls), "B4")
    f.plans["Tester"] = check_steps(f, "u1", list(plan)) if plan else []
    return f


def test_a_bonus_action_has_a_branch_of_its_own():
    f = grown("Rogue")
    assert labels_at(f) == ["Move", "Main action", "Bonus action"]
    assert any(x.startswith("Cunning Action") for x in labels_at(f, "Bonus action"))
    assert not any("Cunning Action" in x for x in labels_at(f, "Main action"))
    f = grown("Cleric")
    bonus = labels_at(f, "Bonus action")
    assert any(x.startswith("Healing Word") for x in bonus) and not any(x.startswith("Healing Word") for x in labels_at(f, "Main", "Cast"))
    assert any(x.startswith("Turn Undead") for x in labels_at(f, "Main action", "Use an ability"))


def test_each_is_used_up_on_its_own():
    f = grown("Fighter", {"kind": "ability", "name": "second-wind"})
    assert "Bonus action" not in labels_at(f) and "Main action" in labels_at(f)
    f = grown("Fighter", {"kind": "dodge"})
    assert "Bonus action" in labels_at(f) and "Main action" not in labels_at(f)
    assert any(x.startswith("Action Surge") for x in labels_at(f, "Extras"))
    f = grown("Fighter", {"kind": "dodge"}, {"kind": "ability", "name": "action-surge"})
    assert "Main action" in labels_at(f)


def test_a_potion_is_a_bonus_action():
    from isekai_dm.rules.gear import add
    from isekai_dm.rules.items import Item
    ch = add(SRD, level_5("Fighter"), Item("1", "potion-of-healing"))
    _, f, _ = fight_with(ch, "B4")
    assert any("Potion of Healing" in x for x in labels_at(f, "Bonus action")) and "Use an item" not in labels_at(f, "Main action")
    [potion] = [s for s in [{"kind": "use", "item": i.id} for i in usable_items(SRD, ch)]]
    f.plans["Tester"] = check_steps(f, "u1", [potion])
    assert "Bonus action" not in labels_at(f)


@pytest.mark.parametrize("cls", sorted(ARRANGEMENTS))
def test_the_card_names_what_the_buttons_offer(cls):
    """The card's bonus actions and the Bonus action button come and go together."""
    f = grown(cls)
    text = fight_options(SRD, f, "u1")
    assert ("**Bonus action**" in text) == ("Bonus action" in labels_at(f)) and "Bonus Action)" not in text


def test_what_rides_on_an_attack_waits_for_one():
    hit = {"kind": "attack", "target": "Goblin Warrior 1", "weapon": None}
    assert "Extras" not in labels_at(grown("Barbarian"))
    assert any(x.startswith("Reckless Attack") for x in labels_at(grown("Barbarian", hit), "Extras"))
    assert not any(x.startswith("Divine Smite") for x in labels_at(grown("Paladin"), "Bonus action"))
    assert any(x.startswith("Divine Smite") for x in labels_at(grown("Paladin", hit), "Bonus action"))


def test_a_sorcerer_can_still_quicken_a_second_spell():
    f = grown("Sorcerer", {"kind": "dodge"})
    assert labels_at(f, "Main action") == ["Cast a spell, then add Quickened Spell"]


@pytest.mark.parametrize("cls", sorted(ARRANGEMENTS))
def test_every_ability_is_in_exactly_one_branch(cls):
    hit, spell = {"kind": "attack", "target": "Goblin Warrior 1", "weapon": None}, {"kind": "cast", "spell": "Fire Bolt"}
    f = grown(cls, hit)
    if cls == "Sorcerer":
        f.plans["Tester"] = [*f.plans["Tester"], spell | {"target": "goblin-warrior-1"}]
    root = labels_at(f)
    found = [*(labels_at(grown(cls), "Main", "Use an ability") if "Use an ability" in labels_at(grown(cls), "Main") else []),
             *(labels_at(f, "Bonus") if "Bonus action" in root else []), *(labels_at(f, "Extras") if "Extras" in root else [])]
    for a in abilities_for(SRD, f.enc.combatants["Tester"].character):
        assert sum(x == a.name or x.startswith(f"{a.name} (") for x in found) == 1, (a.name, found)


@pytest.mark.parametrize("cls", sorted(ARRANGEMENTS))
def test_the_engine_refuses_a_second_bonus_action(cls):
    """Once Bonus action is gone from the tree, one more really is refused."""
    f = grown(cls)
    mine = [a for a in abilities_for(SRD, f.enc.combatants["Tester"].character)
            if a.cost == "bonus action" and a.target is None and a.timing == "now" and not a.options and not a.amount]
    for a in mine:
        step = {"kind": "ability", "name": a.key}
        first = plays(f, "u1", step)
        if any(x.startswith("⛔") for x in first):
            continue                                       # it can't be used now at all
        f.plans["Tester"] = check_steps(f, "u1", [step])
        assert "Bonus action" not in labels_at(f)
        for b in mine:
            assert any(x.startswith("⛔") for x in plays(f, "u1", step, {"kind": "ability", "name": b.key})), (a.key, b.key)
        f.plans["Tester"] = []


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
