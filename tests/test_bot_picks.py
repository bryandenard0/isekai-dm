"""Changing a level-up pick: /character pick (Plan 11, Task 8)."""
from dataclasses import replace

import pytest
from test_bot_levelups import SRD, again, hero, kit, world

from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.kits import ARRANGEMENTS
from isekai_dm.bot.levelups import milestone
from isekai_dm.bot.picks import NO_PICKS, change_pick, options_text, pick_choices, picks_text
from isekai_dm.bot.profiles import change_profile, load_profile
from isekai_dm.rules.character import Character
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.levelup import level_up


def levelled(cls="Fighter", level=4, gift="Ember Veins"):
    """A graduate who has just reached `level` by a milestone, so the picks are recorded."""
    store = world(("u1", hero("Kaito", level - 1, cls, gift), True))
    milestone(SRD, store, "g", "Lanterns")
    return store


def me(store) -> Character:
    return store.character_of("g", "u1")


def change(store, choice, value):
    return change_pick(SRD, store, "g", "u1", choice, value)


@pytest.mark.parametrize("cls", list(ARRANGEMENTS))
@pytest.mark.parametrize("level", [2, 3, 4, 5])
def test_the_list_fits_one_message(cls, level):
    store = levelled(cls, level)
    choices = pick_choices(SRD, store, "g", "u1")
    text = picks_text(SRD, store, "g", "u1")
    assert len(text) <= 1990 and all(f"{c}:" in text for c in choices)
    assert "ability" in choices if level == 4 else "ability" not in choices


@pytest.mark.parametrize(("cls", "level", "choice", "value", "check"), [
    ("Fighter", 4, "ability", "str 1, con 1", lambda b, a: a.ability_scores["str"] == b.ability_scores["str"] - 1),
    ("Fighter", 4, "ability", "Dexterity +2", lambda b, a: a.ability_scores["dex"] == b.ability_scores["dex"] + 2),
    ("Fighter", 4, "feat", "Alert", lambda b, a: a.feats == ("alert",) and sum(a.ability_scores.values())
     == sum(b.ability_scores.values()) - 2),
    ("Fighter", 4, "feat", "Skilled: Arcana, Nature, Stealth", lambda b, a: "arcana" in a.skill_proficiencies),
    ("Fighter", 4, "mastery", "Halberd", lambda b, a: a.weapon_masteries[-1] == "halberd"),
    ("Wizard", 4, "cantrip", "Shocking Grasp", lambda b, a: a.cantrips[-1] == "shocking-grasp"),
    ("Wizard", 5, "spells", "Fly, Fireball", lambda b, a: {"fly", "fireball"} <= set(a.prepared_spells)),
    ("Cleric", 5, "spells", "Prayer of Healing", lambda b, a: "prayer-of-healing" in a.prepared_spells
     and len(a.prepared_spells) == len(b.prepared_spells)),
    ("Sorcerer", 2, "metamagic", "Twinned Spell, Subtle Spell", lambda b, a: a.metamagic == ("twinned", "subtle")),
    ("Warlock", 5, "invocations", "Devil's Sight, Fiendish Vigor", lambda b, a: "devils-sight" in a.invocations
     and "thirsting-blade" not in a.invocations),
    ("Druid", 4, "forms", "Wolf, Cat, Boar, Rat, Black Bear, Warhorse", lambda b, a: "rat" in a.wild_forms),
    ("Bard", 2, "expertise", "Performance, Deception", lambda b, a: len(a.expertise) == 2),
    ("Druid", 3, "land", "arid", lambda b, a: a.land == "arid"),
    ("Ranger", 3, "prey", "horde-breaker", lambda b, a: a.hunters_prey == "horde-breaker"),
    ("Rogue", 3, "subclass", "Thief", lambda b, a: a.subclass == "thief"),
])
def test_every_choice_changes(cls, level, choice, value, check):
    store = levelled(cls, level)
    if choice == "expertise":
        ch = me(store)
        value = ", ".join(SRD.skill(s)["name"] for s in sorted(ch.skill_proficiencies)[:2])
    before = me(store)
    after, lines = change(store, choice, value)
    assert check(before, after) and after == me(store) and after.level == level and lines


@pytest.mark.parametrize(("choice", "value", "message"), [
    ("ability", "str 3", r"\+2 to one ability"), ("ability", "luck 2", "luck"), ("ability", "more", "str 1, con 1"),
    ("feat", "Magic Initiate", "later update"), ("feat", "Lucky", "Lucky"), ("mastery", "Katana", "picked twice"),
    ("spells", "Bless", "This level's choices"), ("wings", "yes", "This level's choices"),
])
def test_an_illegal_value_changes_nothing(choice, value, message):
    store = levelled()
    before, picks = me(store), load_profile(store, "g", "Kaito")["picks"]
    with pytest.raises(CreationError, match=message):
        change(store, choice, value)
    assert me(store) == before and load_profile(store, "g", "Kaito")["picks"] == picks


@pytest.mark.parametrize(("value", "message"), [
    ("Fireball, Fly, Slow", "2 new spells"), ("Cure Wounds, Fly", "Cure Wounds"), ("Shield, Fly", "Shield"),
    ("Wish, Fly", "Wish"), ("Nonsense", "Nonsense")])
def test_illegal_spells(value, message):
    store = levelled("Wizard", 5)
    before = me(store)
    with pytest.raises(CreationError, match=message):
        change(store, "spells", value)
    assert me(store) == before


def test_a_spell_already_prepared_is_refused():
    store = levelled("Cleric", 5)
    for name in ("Bless", "Revivify"):         # Revivify is always ready for the Life Domain
        with pytest.raises(CreationError, match=f"{name} is already"):
            change(store, "spells", name)


def test_changing_a_pick_keeps_what_happened_since():
    store = levelled("Wizard", 4)               # suggested: Intelligence and Constitution +1
    ch = me(store)
    since = replace(ch, current_hp=ch.current_hp - 9, slots_expended={1: 2}, resources_spent={"arcane-recovery": 1},
                    skill_proficiencies=ch.skill_proficiencies | {"stealth"}, weapons=("Kunai",), exhaustion=1)
    store.save_character("g", "u1", since)
    after, lines = change(store, "ability", "int 2")
    assert after.max_hp == ch.max_hp - 4 and after.max_hp - after.current_hp == 9
    assert (after.slots_expended, after.resources_spent, after.exhaustion) == ({1: 2}, {"arcane-recovery": 1}, 1)
    assert "stealth" in after.skill_proficiencies and after.weapons == ("Kunai",) and after.gift_id == ch.gift_id
    assert any("Ability scores" in x for x in lines)
    change(store, "cantrip", "Shocking Grasp")          # the earlier pick stays
    assert me(store).ability_scores["int"] == after.ability_scores["int"]


def test_changing_a_pick_never_heals():
    store = levelled("Wizard", 4)
    store.save_character("g", "u1", replace(me(store), current_hp=1))
    assert change(store, "ability", "int 2")[0].current_hp == 1
    assert change(store, "ability", "int 1, con 1")[0].current_hp == 1
    store.save_character("g", "u1", replace(me(store), current_hp=0))
    assert change(store, "ability", "con 2")[0].current_hp == 0


def test_refusals():
    store = levelled()
    store.save_fight("g", "Lanterns", {"format": 0})
    with pytest.raises(CreationError, match="Not during a fight"):
        change(store, "feat", "Alert")
    old = world(("u1", hero("Kaito", 4), True))              # levelled before picks were recorded
    young = world(("u1", replace(kit("Fighter"), name="Kaito"), False))
    for store in (old, young):
        before = me(store)
        assert picks_text(SRD, store, "g", "u1") == NO_PICKS and pick_choices(SRD, store, "g", "u1") == []
        with pytest.raises(CreationError, match="next level-up"):
            change(store, "feat", "Alert")
        assert me(store) == before


def test_the_next_milestone_opens_new_picks():
    store = levelled("Wizard", 4)
    change(store, "ability", "int 2")
    again(store)
    milestone(SRD, store, "g", "Lanterns")
    with pytest.raises(CreationError, match="This level's choices"):
        change(store, "ability", "con 2")
    assert "spells" in pick_choices(SRD, store, "g", "u1") and me(store).level == 5


def test_the_command():
    store = levelled()
    core = BotCore(store, SRD, Settings(), clock=lambda: 0.0)
    [listing] = core.command("g", "u1", "pick")
    assert listing.ephemeral and "ability:" in listing.text and "feat:" in listing.text
    [done] = core.command("g", "u1", "pick", choice="feat", value="Alert")
    assert done.ephemeral and "Alert" in done.text and me(store).feats == ("alert",)
    [options] = core.command("g", "u1", "pick", choice="mastery")
    assert "Halberd" in options.text and options.ephemeral
    [bad] = core.command("g", "u1", "pick", choice="mastery", value="Spoon")
    assert bad.ephemeral and "Spoon" in bad.text
    assert core.pick_choices("g", "u1", "ab") == ["ability"]


def test_status_updates_say_a_pick_can_change():
    store = world(("u1", hero("Kaito"), True))
    [up] = milestone(SRD, store, "g", "Lanterns")
    assert up.update.endswith("Change a pick any time before your next level: /character pick")


# --- the homebrew classes (Plan 11b, Task 8) ------------------------------------------------------------------------
HOMEBREW = [(s["class"]["name"], s["name"], s["index"]) for s in SRD.subclasses()
            if s["class"]["index"] in ("pugilist", "iaijutsu-practitioner")]


@pytest.mark.parametrize(("cls", "name", "index"), HOMEBREW)
def test_every_homebrew_subclass_can_be_chosen(cls, name, index):
    assert len(HOMEBREW) == 10
    store = levelled(cls, 3)
    change(store, "subclass", name)
    assert me(store).subclass == index
    assert name in picks_text(SRD, store, "g", "u1")


def test_the_squared_circle_brings_a_skill():
    store = levelled("Pugilist", 3)
    assert "skill" not in pick_choices(SRD, store, "g", "u1")
    before = me(store)
    _, lines = change(store, "subclass", "Squared Circle")
    assert "athletics" in me(store).skill_proficiencies and "Ring Training: none → Athletics" in lines
    assert "skill" in pick_choices(SRD, store, "g", "u1")
    assert "Options: Athletics, Acrobatics" in options_text(SRD, store, "g", "u1", "skill")
    _, lines = change(store, "skill", "Acrobatics")
    assert lines == ["Ring Training: Athletics → Acrobatics"] and "acrobatics" in me(store).skill_proficiencies
    change(store, "subclass", "Sweet Science")
    assert me(store).skill_proficiencies == before.skill_proficiencies and me(store).expertise == before.expertise


def test_a_mistyped_subclass_lists_the_real_ones():
    store = levelled("Bard", 3)
    with pytest.raises(CreationError, match="isn't a Bard subclass. Choose: College of Lore."):
        change(store, "subclass", "nonsense")


# --- Black Magic (Plan 11c) -----------------------------------------------------------------------------------------
def test_suggested_dark_spells():
    store = levelled("Pugilist", 3)
    assert "dark spells" not in pick_choices(SRD, store, "g", "u1")
    change(store, "subclass", "Hand of Dread")
    assert me(store).dark_spells == ("eldritch-blast", "chill-touch", "hex")
    assert "dark spells" in pick_choices(SRD, store, "g", "u1")
    text = options_text(SRD, store, "g", "u1", "dark spells")
    assert "Eldritch Blast, Chill Touch, Hex" in text and "Bane" in text
    assert not any(n in text for n in ("Hellish Rebuke", "Fire Bolt", "Misty Step"))
    _, lines = change(store, "dark spells", "Eldritch Blast, Minor Illusion, Bane")
    assert me(store).dark_spells == ("eldritch-blast", "minor-illusion", "bane")
    assert "Black Magic: Eldritch Blast, Chill Touch, Hex → Eldritch Blast, Minor Illusion, Bane" in lines
    with pytest.raises(CreationError, match="two cantrips"):
        change(store, "dark spells", "Eldritch Blast, Hex")
    change(store, "subclass", "Sweet Science")
    assert me(store).dark_spells == ()


def test_every_dark_spell_offered_is_accepted():
    from isekai_dm.bot.picks import _options
    from isekai_dm.rules.spellcasting import dark_spell
    before = replace(me(levelled("Pugilist", 3)), level=2, subclass=None)
    names = _options(SRD, before, "dark spells")
    assert len(names) > 10 and all(dark_spell(SRD, n) for n in names)


def test_swapping_a_dark_spell_at_a_later_level():
    ch = level_up(SRD, replace(me(levelled("Pugilist", 3)), level=2, subclass=None, max_hp=20, current_hp=20),
                  subclass="Hand of Dread", dark_spells=["Eldritch Blast", "Chill Touch", "Hex"])
    store = world(("u1", ch, True))
    change_profile(store, "g", ch.name, lambda p: p.update(graduated=True))
    milestone(SRD, store, "g", "Lanterns")
    assert "**dark spells:** no swap" in picks_text(SRD, store, "g", "u1")
    assert "Hex, Bane" in options_text(SRD, store, "g", "u1", "dark spells")
    _, lines = change(store, "dark spells", "Hex, Bane")
    assert me(store).dark_spells == ("eldritch-blast", "chill-touch", "bane") and "Black Magic: no swap → Hex → Bane" in lines
    change(store, "dark spells", "Chill Touch, Mage Hand")
    assert me(store).dark_spells == ("eldritch-blast", "mage-hand", "hex")
    with pytest.raises(CreationError, match="one old spell"):
        change(store, "dark spells", "Hex")
