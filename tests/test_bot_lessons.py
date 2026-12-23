from isekai_dm.bot.lessons import TEACHABLE, lesson_nudge, lessons_for, missing
from isekai_dm.bot.profiles import default_profile

CORE = ["ability-check", "saving-throw", "attack", "initiative", "damage", "resting"]


def test_rogue_lessons(srd, kaito):
    lessons = lessons_for(srd, kaito)
    assert [x.key for x in lessons[:6]] == CORE
    assert [x.label for x in lessons[:6]] == ["Ability checks", "Saving throws", "Attack rolls and AC", "Initiative",
                                              "Damage and hit points", "Short and long rests"]
    assert [x.label for x in lessons[6:]] == ["Expertise", "Sneak Attack", "Thieves' Cant", "Weapon Mastery"]
    assert lessons[7].key == "feature:rogue-sneak-attack"
    assert [x.teachable for x in lessons] == [True] * 5 + [False] * 5


def test_casters_end_with_spellcasting(srd, rin):
    lessons = lessons_for(srd, rin)
    assert lessons[-1].key == "spellcasting" and lessons[-1].label == "Spellcasting"
    assert "feature:wizard-spellcasting" not in [x.key for x in lessons]
    assert TEACHABLE == frozenset({"ability-check", "saving-throw", "attack", "initiative", "damage"})


def test_missing(srd, kaito):
    p = {**default_profile("Kaito"), "learned": ["saving-throw", "attack"]}
    assert [x.key for x in missing(p, lessons_for(srd, kaito))][:3] == ["ability-check", "initiative", "damage"]


def _p(*learned):
    return {**default_profile("x"), "learned": list(learned)}


def test_lesson_nudge():
    assert lesson_nudge([("Mira", _p("ability-check")), ("Kaito", _p())]) == (
        "Kaito hasn't made an ability check yet. When the story allows, work in a moment that calls for one, such as "
        "a lock, a climb or a lie to see through, and ask for it with request_check.")
    assert lesson_nudge([("Mira", _p("ability-check")), ("Kaito", _p("ability-check"))]) == (
        "Kaito hasn't made a saving throw yet. When the story allows, work in a moment that calls for one, such as a "
        "trap, a fall or a poison, and ask for it with request_check.")
    assert lesson_nudge([("Mira", _p("ability-check", "saving-throw"))]).startswith(
        "Mira hasn't been in a fight yet. When the story allows, let trouble find the party")
    assert lesson_nudge([("Mira", _p("ability-check", "saving-throw", "attack", "initiative", "damage"))]) is None
    assert lesson_nudge([]) is None


def test_fight_lessons():
    from isekai_dm.bot.lessons import fight_lessons
    assert fight_lessons(True, False, False, False) == ["initiative"]
    assert fight_lessons(True, True, True, False) == ["initiative", "attack", "damage"]


def test_a_fight_teaches_saves():
    from isekai_dm.bot.lessons import fight_lessons
    assert fight_lessons(True, False, False, True) == ["initiative", "saving-throw"]
