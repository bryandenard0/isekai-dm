"""Class abilities, Gifts and reactions in Discord fights (Plan 10b)."""
import random
from dataclasses import replace

import pytest

from isekai_dm.bot.fights import FightError, add_step, check_steps, plan_text, resolve_round, set_plan, start_fight
from isekai_dm.bot.parties import create_party
from isekai_dm.bot.sessions import here
from isekai_dm.bot.store import SqliteStore
from isekai_dm.gifts.library import find
from isekai_dm.rules.features import uses_left
from isekai_dm.srd import load_srd

SRD = load_srd()


def spec(*squares, monster="Goblin Warrior", start=("A4",)):
    return {"enemies": [{"monster": monster, "count": len(squares), "squares": list(squares)}], "size": [8, 8],
            "terrain": {}, "party_start": list(start), "light": "bright", "surprise": "none", "reason": "Goblins!"}


def fight_with(ch, *squares, seed=5, monster="Goblin Warrior", tough=True, **profile):
    """A one-player fight: the character goes first; the enemies have plenty of HP unless `tough` is off."""
    from isekai_dm.bot.profiles import change_profile
    store = SqliteStore()
    store.save_character("g", "u1", ch)
    create_party(store, "g", "u1", "Lanterns")
    here(store, "g", "u1", 0.0)
    if profile:
        change_profile(store, "g", ch.name, lambda p: p.update(profile))
    f = start_fight(SRD, store, "g", "Lanterns", spec(*(squares or ("B4",)), monster=monster), random.Random(seed), 1.0)
    first(f, ch.name)
    if tough:
        for c in f.enc.combatants.values():
            if c.side == "enemy":
                c.hp = c.max_hp = 90
    return store, f, f.enc.combatants[ch.name]


def first(f, name):
    f.enc.order = [name, *(i for i in f.enc.order if i != name)]
    f.enc._index, f.enc.current = 0, name


def ability(name, **kw):
    return {"kind": "ability", "name": name, **kw}


def attack(target="Goblin Warrior 1", **kw):
    return {"kind": "attack", "target": target, **kw}


def play(f, *steps, ac=None):
    if ac is not None:
        for c in f.enc.combatants.values():
            if c.side == "enemy":
                c.ac = ac
    f.plans[f.fighters["u1"]] = check_steps(f, "u1", list(steps))
    return "\n".join(resolve_round(f, SRD).lines)


# --- Task 2: abilities that wait for a hit, or change what follows ---------------------------------------
def test_attack_then_smite(paladin3):
    _, f, me = fight_with(paladin3)
    text = play(f, attack(), ability("divine-smite"), ac=1)
    assert "Aria smites Goblin Warrior 1" in text and uses_left(SRD, me.character)["paladins-smite"] == 0
    _, f, me = fight_with(paladin3)
    text = play(f, attack(), ability("divine-smite"), ac=60)
    if "critical" not in text.lower():
        assert "Aria's Divine Smite needed a hit, so nothing was spent." in text
        assert uses_left(SRD, me.character)["paladins-smite"] == 1


def test_reckless_and_sacred_weapon_change_the_attack(barbarian3, paladin3):
    _, f, me = fight_with(barbarian3)
    text = play(f, ability("reckless-attack"), attack())
    assert "attacks recklessly" in text and f.used["Goro"] == ["reckless-attack"]
    _, f, me = fight_with(paladin3)
    assert "glows with sacred light" in play(f, ability("sacred-weapon"), attack())
    assert uses_left(SRD, me.character)["channel-divinity"] == 1


def test_a_refused_change_leaves_the_attack(paladin3):
    _, f, me = fight_with(replace(paladin3, weapons=("longbow",)), "D4")
    text = play(f, ability("sacred-weapon"), attack())
    assert "⛔ Aria can't use Sacred Weapon" in text and "Aria attacks Goblin Warrior 1 with" in text
    assert uses_left(SRD, me.character)["channel-divinity"] == 2


def test_metamagic_changes_the_next_spell(ren2):
    _, f, me = fight_with(ren2, "D4")
    text = play(f, ability("quickened"), {"kind": "cast", "spell": "Fire Bolt", "target": "Goblin Warrior 1"},
                {"kind": "dodge"})
    assert "Quickened Spell" in text and "takes the Dodge action" in text
    assert uses_left(SRD, me.character)["sorcery-points"] == 0


@pytest.mark.parametrize(("steps", "says"), [
    ([ability("quickened"), attack()], "Quickened Spell changes a spell"),
    ([ability("quickened")], "Quickened Spell changes a spell"),
    ([ability("transmuted"), attack()], "Which one"),
])
def test_a_change_with_nothing_to_change_is_refused_at_once(ren2, steps, says):
    _, f, _ = fight_with(replace(ren2, weapons=("dagger",)))
    with pytest.raises(FightError, match=says):
        check_steps(f, "u1", steps)


def test_on_hit_needs_an_attack_first(paladin3):
    _, f, _ = fight_with(paladin3)
    with pytest.raises(FightError, match="needs a hit: add an attack first"):
        check_steps(f, "u1", [ability("divine-smite"), attack()])


def test_a_command_puts_a_change_before_the_attack(barbarian3):
    store, f, _ = fight_with(barbarian3)
    add_step(store, "g", f, "u1", attack())
    steps = add_step(store, "g", f, "u1", ability("reckless attack"))
    assert [s["kind"] for s in steps] == ["ability", "attack"]
    assert plan_text(f, steps) == "Reckless Attack, then attack Goblin Warrior 1 with the Nodachi"


def test_off_hand_and_cleave_follow_the_attack(rogue1, barbarian3):
    _, f, _ = fight_with(replace(rogue1, weapons=("Kunai", "shortsword")))
    text = play(f, attack(), ability("off-hand-attack"))
    assert text.count("Kaito attacks Goblin Warrior 1") == 2
    axe = replace(barbarian3, weapons=("greataxe",), weapon_masteries=("greataxe",))
    _, f, _ = fight_with(axe, "B4", "B5")
    text = play(f, attack(), ability("cleave", target="Goblin Warrior 2"), ac=1)
    assert "Goro attacks Goblin Warrior 2" in text


def test_an_illegal_spell_is_a_refusal_not_a_crash(ren2):
    _, f, _ = fight_with(ren2, "H8")
    f.enc.combatants["Ren"].character = replace(ren2, slots_expended={1: 9})
    text = play(f, {"kind": "cast", "spell": "Magic Missile", "target": "Goblin Warrior 1"})
    assert "⛔ Ren can't cast Magic Missile" in text


# --- Task 3: Gifts -----------------------------------------------------------------------------------------
def test_a_gift_after_a_hit_with_its_price(fighter1):
    ch = replace(fighter1, gift_id=find("Ember Veins").id)
    store, f, me = fight_with(ch)
    text = play(f, attack(), ability("gift"), ac=1)
    assert "🌀 Ember Veins: +" in text and "Drawback" in text and f.used["Mira"] == ["gift"]
    from isekai_dm.bot.fights import end_fight
    end_fight(store, "g", f)
    assert store.character_of("g", "u1").resources_spent == me.character.resources_spent != {}


def _gift_with(when):
    from isekai_dm.gifts.library import load_library
    from isekai_dm.gifts.parts import TRIGGERS
    return next(g for g in load_library().gifts if TRIGGERS[g.trigger].when == when)


def test_a_bonus_action_gift_and_the_ones_that_fire_alone(fighter1):
    _, f, _ = fight_with(replace(fighter1, gift_id=_gift_with("bonus").id))
    assert "🌀" in play(f, ability("gift"))
    for when, says in (("hurt", "is a reaction"), ("zero", "fires by itself")):
        _, f, _ = fight_with(replace(fighter1, gift_id=_gift_with(when).id))
        with pytest.raises(FightError, match=says):
            check_steps(f, "u1", [ability("gift")])


def test_old_plans_still_load(fighter1):
    from isekai_dm.bot.fights import load_fight, save_fight
    store, f, _ = fight_with(fighter1)
    set_plan(store, "g", f, "u1", check_steps(f, "u1", [attack()]))
    doc = store.load_fight("g", "Lanterns")
    for key in ("used", "hinted", "ready_at"):
        doc.pop(key, None)
    store.save_fight("g", "Lanterns", doc)
    again = load_fight(store, "g", "Lanterns")
    assert again.plans == f.plans and again.used == {}
    save_fight(store, "g", again)


def test_a_plan_names_the_gift(fighter1):
    _, f, _ = fight_with(replace(fighter1, gift_id=find("Ember Veins").id))
    assert plan_text(f, check_steps(f, "u1", [attack(), ability("gift")])).endswith("then Ember Veins")


@pytest.mark.parametrize("name", ["divine-smite", "gift"])
def test_nothing_is_spent_on_a_foe_already_down(paladin3, name):
    _, f, me = fight_with(replace(paladin3, gift_id=find("Ember Veins").id), "B4", "B5")
    f.enc.combatants["goblin-warrior-1"].hp = 0
    f.enc.combatants["goblin-warrior-1"].dead = True
    for _ in range(6):
        play(f, attack(), ability(name), ac=1)
    assert me.character.slots_expended == {} and me.character.resources_spent == {}


# --- Task 5: /ability --------------------------------------------------------------------------------------
def core_with(ch, *squares, client=None, **kw):
    from isekai_dm.bot.config import Settings
    from isekai_dm.bot.core import BotCore
    store, f, me = fight_with(ch, *squares, **kw)
    from isekai_dm.bot.fights import save_fight
    f.announced, f.deadline, f.thread = True, 1000.0, "t9"
    save_fight(store, "g", f)
    from isekai_dm.bot.sessions import start_session
    start_session(store, "g", "u1", 5.0)
    core = BotCore(store, SRD, Settings(), clock=lambda: 10.0, rng=random.Random(5), client=client, primer="")
    core.thread_created("g", "Lanterns", "t9")
    return core, f, me


def now_fight(core):
    from isekai_dm.bot.fights import load_fight
    return load_fight(core.store, "g", "Lanterns")


ALL3 = ("barbarian3", "mei3", "cleric3", "hana3", "fighter3", "lin3", "paladin3", "ranger3", "rogue3", "ren3",
        "akira3", "wizard3")


@pytest.mark.parametrize("fixture", ALL3)
def test_the_list_fits_in_one_message(request, fixture):
    ch = replace(request.getfixturevalue(fixture), gift_id=_gift_with("hurt").id)
    core, _, _ = core_with(ch)
    [r] = core.command("g", "u1", "ability")
    assert r.ephemeral and len(r.text) <= 2000 and ch.name in r.text


def test_the_list_shows_costs_uses_and_reactions(lin3):
    core, _, _ = core_with(lin3)
    [r] = core.command("g", "u1", "ability")
    assert "Flurry of Blows\n  bonus action · 3 left" in r.text and "Deflect Attacks · on" in r.text
    core.store.delete_fight("g", "Lanterns")
    [r] = core.command("g", "u1", "ability")
    assert "Flurry of Blows\n  bonus action · 3 left" in r.text
    [r] = core.command("g", "u1", "ability", name="flurry")
    assert r.ephemeral and r.text == "Flurry of Blows is for fights. Nothing was spent."


def test_ability_adds_a_step_or_asks_who(barbarian3, mei3):
    core, _, _ = core_with(barbarian3)
    [r] = core.command("g", "u1", "ability", name="rage")
    assert r.text == "📝 Goro: Rage." and r.channel == "t9"
    core, _, _ = core_with(mei3)
    [r] = core.command("g", "u1", "ability", name="bardic inspiration")
    assert r.ephemeral and r.text == "Who? Add a target."


def test_reactions_switch_off_and_on(lin3):
    core, _, _ = core_with(lin3)
    [r] = core.command("g", "u1", "ability", name="deflect attacks", option="off")
    assert r.ephemeral and "Deflect Attacks is off" in r.text
    assert "Deflect Attacks · off" in core.command("g", "u1", "ability")[0].text
    core.store.delete_fight("g", "Lanterns")
    core.command("g", "u1", "ability", name="deflect attacks", option="on")
    from isekai_dm.bot.profiles import load_profile
    assert load_profile(core.store, "g", "Lin")["reactions_off"] == []
    [r] = core.command("g", "u1", "ability", name="deflect attacks")
    assert "is on" in r.text and "fires by itself" in r.text


def test_cast_with_a_bigger_slot(wizard3):
    core, _, _ = core_with(wizard3, "D4")
    [r] = core.command("g", "u1", "cast", spell="Magic Missile", target="Goblin Warrior 1", slot=2)
    assert "with a level 2 slot" in r.text
    [r] = core.command("g", "u1", "cast", spell="Magic Missile", target="Goblin Warrior 1", slot=3)
    assert r.ephemeral and "no level 3 spell slots left" in r.text
    core.run(core.due(["g"])[0][0])
    assert core.store.character_of("g", "u1") is not None
    assert now_fight(core).enc.combatants[wizard3.name].character.slots_expended == {2: 1}


def test_a_command_leaves_time_to_add_more(paladin3):
    core, _, _ = core_with(paladin3)
    core.command_grace = 15
    now = [10.0]
    core.clock = lambda: now[0]
    [r] = core.command("g", "u1", "attack", target="Goblin Warrior 1")
    assert "Add more now" in r.text and "<t:" not in r.text              # the only clock is under the board
    assert core.due(["g"])[0] == []
    now[0] = 20.0
    core.command("g", "u1", "ability", name="smite")
    now[0] = 30.0
    assert core.due(["g"])[0] == []
    now[0] = 35.0
    assert len(core.due(["g"])[0]) == 1


def test_ability_choices_are_the_characters_own(lin3):
    core, _, _ = core_with(lin3)
    assert core.ability_choices("g", "u1", "fl") == ["Flurry of Blows", "Deflect Attacks"]
    assert core.ability_choices("g", "nobody", "") == []


# --- Task 6: reading abilities from a message ---------------------------------------------------------------
def planned(*steps):
    from isekai_dm.ai.client import ScriptedClient, Usage, json_result
    from isekai_dm.ai.fight_ai import ACTION_SCHEMA
    keys = ACTION_SCHEMA["properties"]["steps"]["items"]["required"]
    return ScriptedClient([json_result({"steps": [dict.fromkeys(keys) | s for s in steps]}, Usage(10, 5))])


def say(core, text):
    core.message("g", "u1", "t9", text)
    return core.run(core.due(["g"])[0][0])


def test_words_become_abilities(barbarian3):
    client = planned({"kind": "ability", "ability": "Rage"}, {"kind": "move", "square": "B4"},
                     {"kind": "attack", "target": "Goblin Warrior 1"})
    core, _, _ = core_with(barbarian3, "C4", client=client)
    [r] = say(core, "I rage and charge the goblin")
    assert r.text.startswith("📝 Goro: Rage, then move to B4, then attack Goblin Warrior 1")
    content = client.requests[0].messages[0]["content"]
    assert "Rage (bonus action): " in content and "Reckless Attack (with an attack): " in content
    assert "Flurry" not in content


def test_the_model_cant_grant_an_ability(fighter1):
    core, _, _ = core_with(fighter1, client=planned({"kind": "ability", "ability": "Rage"}))
    [r] = say(core, "I rage!")
    assert "Mira has no Rage" in r.text and now_fight(core).plans == {}


def test_the_schema_is_strict():
    from isekai_dm.ai.fight_ai import ACTION_SCHEMA
    item = ACTION_SCHEMA["properties"]["steps"]["items"]
    assert set(item["required"]) == set(item["properties"]) >= {"ability", "option", "amount"}
    assert item["additionalProperties"] is False
    assert all("null" in v["type"] for k, v in item["properties"].items() if k != "kind")


# --- Task 7: teaching ----------------------------------------------------------------------------------------
def hints(replies):
    return [r for r in replies if r.dm and r.text.startswith("💡 You could also try")]


def play_round(core, *steps):
    from isekai_dm.bot.fights import save_fight
    f = now_fight(core)
    f.announced = True
    f.plans[f.fighters["u1"]] = check_steps(f, "u1", list(steps) or [{"kind": "dodge"}])
    save_fight(core.store, "g", f)
    return core.run(core.due(["g"])[0][0])


def test_using_an_ability_passes_its_lesson_once(barbarian3):
    from isekai_dm.bot.profiles import load_profile
    core, _, _ = core_with(barbarian3, tough=False)
    f = now_fight(core)
    f.used["Goro"] = ["rage"]
    for _ in range(2):
        out = core._fight_over("g", f, "party")
        core.store.save_fight("g", "Lanterns", f.to_doc())
    learned = load_profile(core.store, "g", "Goro")["learned"]
    assert learned.count("feature:barbarian-rage") == 1
    assert "Rage" not in out[0].text                      # the second time it isn't news


def test_hints_are_private_one_a_round_and_never_repeat(barbarian3):
    core, _, _ = core_with(barbarian3)
    [first_hint] = hints(play_round(core))
    assert first_hint.dm == "u1" and "Rage" in first_hint.text
    [second] = hints(play_round(core))
    assert "Reckless Attack" in second.text
    assert hints(play_round(core)) == []


def test_no_hint_for_used_spent_learned_or_with_tips_off(barbarian3, fighter1):
    core, _, _ = core_with(barbarian3)
    assert "Reckless" in hints(play_round(core, ability("rage")))[0].text
    core, _, _ = core_with(fighter1.__class__(**{**fighter1.__dict__, "resources_spent": {"second-wind": 2}}))
    assert hints(play_round(core)) == []
    core, _, _ = core_with(fighter1, learned=["feature:fighter-second-wind"])
    assert hints(play_round(core)) == []
    core, _, _ = core_with(fighter1, tips=False)
    assert hints(play_round(core)) == []


def test_no_hint_for_one_that_waited_for_a_hit(paladin3):
    core, _, _ = core_with(paladin3)
    f = now_fight(core)
    f.enc.combatants["goblin-warrior-1"].ac = 60
    core.store.save_fight("g", "Lanterns", f.to_doc())
    f = now_fight(core)
    f.hinted["Aria"] = ["lay-on-hands"]
    core.store.save_fight("g", "Lanterns", f.to_doc())
    out = play_round(core, attack(), ability("divine-smite"))
    assert "nothing was spent" in out[0].text
    assert "Divine Smite" not in hints(out)[0].text


def test_uses_survive_a_restart_mid_fight(barbarian3):
    core, _, _ = core_with(barbarian3)
    play_round(core, ability("rage"))
    f = now_fight(core)                                   # loaded again from the store, as after a restart
    assert f.used == {"Goro": ["rage"]}
    core._fight_over("g", f, "party")
    assert core.store.character_of("g", "u1").resources_spent["rage"] == 1


def test_teachable_features(srd, barbarian3):
    from isekai_dm.bot.lessons import lessons_for
    got = {x.key: x.teachable for x in lessons_for(srd, barbarian3)}
    assert got["feature:barbarian-rage"] and got["feature:barbarian-reckless-attack"]
    assert not got["feature:barbarian-danger-sense"]


# --- Final review ------------------------------------------------------------------------------------------
def test_a_turned_enemy_loses_its_turn_and_the_round_goes_on(cleric3):
    held = False
    for seed in range(8):
        _, f, _ = fight_with(cleric3, "C4", monster="Skeleton", seed=seed)
        text = play(f, ability("turn undead"))
        play(f, {"kind": "dodge"})
        held = held or "Skeleton 1 is Incapacitated and can't take actions." in text
    assert held


def test_an_engine_error_in_one_turn_doesnt_stop_the_round(fighter1, monkeypatch, caplog):
    from isekai_dm.bot import fights

    def broken(enc, srd):
        raise KeyError("oops")
    monkeypatch.setattr(fights, "enemy_turn", broken)
    _, f, _ = fight_with(fighter1)
    assert "Goblin Warrior 1 hesitates." in play(f, {"kind": "dodge"}) and "oops" in caplog.text
    monkeypatch.undo()

    def lost(*a, **kw):
        raise IndexError("list index out of range")
    monkeypatch.setattr(fights, "_step", lost)
    _, f, _ = fight_with(fighter1)
    text = play(f, {"kind": "dodge"})
    assert "⛔ Mira can't dodge: something went wrong." in text


def test_a_shifted_druid_fights_with_the_beasts_attacks(hana2):
    bare = replace(hana2, weapons=())
    _, f, _ = fight_with(bare)
    steps = check_steps(f, "u1", [ability("wild-shape", option="Wolf"), attack(weapon="bite")])
    assert steps[1]["weapon"] == "Bite"
    text = play(f, ability("wild-shape", option="Wolf"), attack())
    assert "Hana attacks Goblin Warrior 1 with Bite" in text
    f.round = f.enc.round
    first_turn = play(f, attack())
    assert "with Bite" in first_turn
    with pytest.raises(FightError, match=r"no Katana\. Weapons: Bite"):
        check_steps(f, "u1", [attack(weapon="Katana")])


def test_a_shifted_druid_makes_opportunity_attacks_with_the_beast(hana2):
    from isekai_dm.combat.tactics import auto_opportunities
    _, f, _ = fight_with(replace(hana2, weapons=("quarterstaff",)))
    f.enc.start_turn()
    f.enc.wild_shape(SRD, "Wolf")
    f.enc.end_turn()
    f.enc.start_turn()
    f.enc.move(SRD, "H4", confirm=True)
    assert "with Bite" in "\n".join(auto_opportunities(f.enc, SRD))


def test_no_weapon_means_an_unarmed_strike(wizard3):
    _, f, _ = fight_with(replace(wizard3, weapons=()))
    assert "with Unarmed Strike" in play(f, attack())


def test_a_switch_during_the_round_holds(lin3):
    core, _, _ = core_with(lin3)
    narrate = core.dm.narrate_round

    def meanwhile(*a, **kw):
        core.command("g", "u1", "ability", name="deflect attacks", option="off")
        return narrate(*a, **kw)
    core.dm.narrate_round = meanwhile
    play_round(core)
    core.dm.narrate_round = narrate
    play_round(core)
    assert now_fight(core).enc.auto_reactions["Lin"] == ["deflect-attacks"]


def test_a_fight_saved_by_the_old_bot_takes_a_switch(lin3):
    core, _, _ = core_with(lin3)
    f = now_fight(core)
    del f.enc.auto_reactions, f.enc.reacted
    core.store.save_fight("g", "Lanterns", f.to_doc())
    [r] = core.command("g", "u1", "ability", name="deflect attacks", option="off")
    assert "is off" in r.text
    play_round(core)
    assert now_fight(core).enc.auto_reactions["Lin"] == ["deflect-attacks"]


def test_plans_that_cant_work_are_refused_at_once(ren2, wizard3):
    from isekai_dm.rules.features import spend
    _, f, _ = fight_with(spend(SRD, ren2, "sorcery-points", 1), "D4")
    bolt = {"kind": "cast", "spell": "Fire Bolt", "target": "Goblin Warrior 1"}
    with pytest.raises(FightError, match="costs 2 Sorcery Points; Ren has 1"):
        check_steps(f, "u1", [ability("quickened"), bolt])
    check_steps(f, "u1", [ability("convert-spell-slot"), ability("quickened"), bolt])
    ch = replace(wizard3, prepared_spells=(*wizard3.prepared_spells, "scorching-ray"))
    _, f, _ = fight_with(ch, "D4")
    with pytest.raises(FightError, match="Scorching Ray is a level 2 spell"):
        check_steps(f, "u1", [{"kind": "cast", "spell": "Scorching Ray", "target": "Goblin Warrior 1", "slot": 1}])


def test_the_advice_works_in_discord(ren2, lin3):
    core, _, _ = core_with(ren2)
    assert "add the spell first with /cast" in core.command("g", "u1", "ability", name="quickened")[0].text
    core, _, _ = core_with(lin3)
    assert "/ability name:Deflect Attacks option:off" in core.command(
        "g", "u1", "ability", name="deflect attacks")[0].text


def test_a_weapon_planned_for_a_shape_that_stayed_says_why(hana2):
    _, f, _ = fight_with(replace(hana2, weapons=("quarterstaff",)))
    play(f, ability("wild-shape", option="Wolf"))
    f.plans["Hana"] = [attack(target="goblin-warrior-1", weapon="quarterstaff")]     # leaving the shape was refused
    assert "Its attacks: Bite" in "\n".join(resolve_round(f, SRD).lines)


def test_status_in_a_fight_shows_the_fight(iris):
    """The card is never out of date: the blade, the AC and the hit points are the fight's (Plan 11b, Task 8)."""
    ch = iris("School of Resilience", 5)
    core, f, me = core_with(ch)

    def card():
        return core.command("g", "u1", "status")[0].alt
    before = card()
    me.hp -= 7
    me.sheathed, me.ac = False, me.ac - 1
    from isekai_dm.bot.fights import save_fight
    save_fight(core.store, "g", f)
    after = card()
    assert "Iai Blade: sheathed" in before and "Iai Blade: drawn" in after
    assert f"AC {me.ac + 1} " in before and f"AC {me.ac} " in after and f"HP {ch.max_hp - 7}/{ch.max_hp}" in after


# --- fixes from the Plan 11b review ------------------------------------------------------------------------------------
def held(f, me, foe):
    """`me` has hold of `foe`, standing next to it."""
    from isekai_dm.combat.conditions import add_condition
    add_condition(foe, "grappled")
    me.grappling = foe.id


def test_a_grip_that_wins_the_fight_ends_the_turn(rocco):
    _store, f, me = fight_with(rocco(5, "Squared Circle"), "B4")
    foe = f.enc.combatants["goblin-warrior-1"]
    held(f, me, foe)
    f.plans[me.id] = check_steps(f, "u1", [ability("Dig Deep"), attack("Goblin Warrior 1", weapon="Unarmed Strike")])
    foe.hp = 1
    r = resolve_round(f, SRD)
    text = "\n".join(r.lines)
    assert r.over == "party" and "grip grinds" in text and "attacks" not in text
    assert "dig-deep" not in me.character.resources_spent


def test_an_attack_on_a_fallen_foe_goes_to_the_next_one(rocco):
    _store, f, me = fight_with(rocco(3, "Squared Circle"), "B4", "B5")
    foe = f.enc.combatants["goblin-warrior-1"]
    held(f, me, foe)
    f.plans[me.id] = check_steps(f, "u1", [attack("Goblin Warrior 1", weapon="Unarmed Strike")])
    foe.hp = 1
    text = "\n".join(resolve_round(f, SRD).lines)
    assert "Rocco attacks Goblin Warrior 2" in text and "Rocco attacks Goblin Warrior 1" not in text


def test_an_attack_with_nobody_left_in_reach_says_so(rocco):
    _store, f, me = fight_with(rocco(3, "Squared Circle"), "B4", "H8")
    held(f, me, f.enc.combatants["goblin-warrior-1"])
    f.plans[me.id] = check_steps(f, "u1", [attack("Goblin Warrior 1")])
    f.enc.combatants["goblin-warrior-1"].hp = 1
    text = "\n".join(resolve_round(f, SRD).lines)
    assert "Goblin Warrior 1 is already down." in text and f"{me.name} attacks" not in text


def test_a_grappler_attacks_with_a_hand_free():
    from test_bot_levelups import kit, to_three
    _store, f, me = fight_with(to_three(kit("Barbarian"))[0], "B4")
    foe = f.enc.combatants["goblin-warrior-1"]
    [plain] = check_steps(f, "u1", [attack("Goblin Warrior 1")])
    assert plain["weapon"] == "Nodachi"
    grab = {"kind": "grapple", "target": "Goblin Warrior 1"}
    assert check_steps(f, "u1", [grab, attack("Goblin Warrior 1")])[1]["weapon"] == "Handaxe"
    held(f, me, foe)
    assert check_steps(f, "u1", [attack("Goblin Warrior 1")])[0]["weapon"] == "Handaxe"
    assert check_steps(f, "u1", [{"kind": "release"}, attack("Goblin Warrior 1")])[1]["weapon"] == "Nodachi"
    with pytest.raises(FightError, match="needs two hands"):
        check_steps(f, "u1", [attack("Goblin Warrior 1", weapon="Nodachi")])


def test_a_grappler_still_takes_opportunity_attacks():
    from test_bot_levelups import kit, to_three

    from isekai_dm.combat.board import Square
    from isekai_dm.combat.tactics import auto_opportunities
    _store, f, me = fight_with(to_three(kit("Barbarian"))[0], "B4", "B5")
    enc = f.enc
    held(f, me, enc.combatants["goblin-warrior-1"])
    enc.end_turn()
    enc.start_turn()
    while enc.current != "goblin-warrior-2":
        enc.end_turn()
        enc.start_turn()
    enc.board.positions[me.id] = Square(0, 3)
    enc.move(SRD, "E5", confirm=True)
    assert any("Handaxe" in line for line in auto_opportunities(enc, SRD))


def test_a_knocked_out_foe_slips_from_the_grip(rocco):
    _store, f, me = fight_with(rocco(3, "Squared Circle"), "B4", "B5")
    f.enc.nonlethal = True
    foe = f.enc.combatants["goblin-warrior-1"]
    held(f, me, foe)
    foe.hp = 1
    f.enc.start_turn()
    assert foe.down and me.grappling is None and "grappled" not in foe.conditions


def test_status_in_a_fight_shows_a_beast_temporary_hp_and_a_death(hana3, rocco):
    core, f, me = core_with(hana3)
    me.ac, me.speed = 12, 40
    from isekai_dm.bot.fights import save_fight
    save_fight(core.store, "g", f)
    text = core.command("g", "u1", "status")[0].alt
    assert "AC 12   Speed 40 ft" in text
    core, f, me = core_with(rocco(3))
    me.temp_hp = 6
    save_fight(core.store, "g", f)
    assert f"HP {me.hp}/{me.max_hp} +6 temp" in core.command("g", "u1", "status")[0].alt
    me.hp, me.dead = 0, True
    save_fight(core.store, "g", f)
    assert "✝" in core.command("g", "u1", "status")[0].alt


@pytest.mark.parametrize("cls", ["Iaijutsu Practitioner", "Pugilist", "Monk", "Barbarian", "Sorcerer"])
def test_the_ability_card_fits_a_phone(cls):
    from test_bot_levelups import kit, to_five

    from isekai_dm.bot.abilities import abilities_text
    from isekai_dm.present.status import WIDTH, _width
    for ch in (kit(cls), to_five(kit(cls))[0]):
        lines = abilities_text(SRD, ch, []).splitlines()
        assert all(_width(line) <= WIDTH for line in lines)
        assert "/ability name:<name>" in lines                        # a command is never split
        assert not any(line.strip() in ("left", "off", "on") for line in lines)     # nor is a count
        if "REACTIONS (they fire by themselves)" in lines:
            assert "/ability name:<name> option:off" in lines


def test_the_ability_card_indents_what_it_wraps():
    from test_bot_levelups import kit

    from isekai_dm.bot.abilities import abilities_text
    from isekai_dm.combat.abilities import abilities_for
    lines = abilities_text(SRD, kit("Iaijutsu Practitioner"), []).splitlines()
    at = lines.index("Sheathe · bonus action")
    assert lines[at + 1].startswith("  Put the blade back") and lines[at + 2].startswith("  ")
    lines = abilities_text(SRD, kit("Pugilist"), []).splitlines()
    assert len(abilities_for(SRD, kit("Pugilist"))) > 1 and lines[lines.index(
        next(x for x in lines[4:] if " · " in x)) - 1] == ""                       # a gap between abilities


def test_allies_gifts_switch_off(lin3):
    core, _, _ = core_with(lin3)
    [r] = core.command("g", "u1", "ability", name="allies' gifts", option="off")
    assert r.ephemeral and "Allies' Gifts is off" in r.text
    from isekai_dm.bot.profiles import load_profile
    assert load_profile(core.store, "g", "Lin")["reactions_off"] == ["allies-gifts"]
