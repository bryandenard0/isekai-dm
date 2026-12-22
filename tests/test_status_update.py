import pytest

from isekai_dm.bot.levelups import apply_level_up
from isekai_dm.bot.pregens import build_pregen
from isekai_dm.present.status_update import status_update
from isekai_dm.srd import load_srd

SRD = load_srd()


def updates(key):
    ch, out = build_pregen(SRD, key), []
    for _ in range(2):
        before = ch
        ch, picks = apply_level_up(SRD, ch)
        out.append(status_update(SRD, before, ch, picks.reasons))
    return out


@pytest.mark.parametrize("key", ["kaito", "rin"])
def test_sections_in_order_and_short(key):
    for text in updates(key):
        lines = text.split("\n")
        assert lines[0].startswith("⬆️ Level ") and lines[1].startswith("❤️ +")
        assert lines[-2] == "See it on your sheet: /status" and len(text) < 2000


def test_the_rogue_at_2_and_3():
    two, three = updates("kaito")
    assert "✨ Cunning Action:" in two and "hit die 8 ÷ 2 + 1" in two
    assert "🌟 Your subclass: Thief." in three and "• Fast Hands:" in three


def test_the_wizard_explains_its_picks():
    two, three = updates("rin")
    assert "🎯 Expertise in" in two and "🎯 Spellbook," in two
    assert three.index("🎯 Evocation Savant") < three.index("🌟 Your subclass: Evoker.")


def test_levels_4_and_5_explain_the_numbers():
    ch, texts = build_pregen(SRD, "mira"), {}
    while ch.level < 5:
        before = ch
        ch, picks = apply_level_up(SRD, ch)
        texts[ch.level] = status_update(SRD, before, ch, picks.reasons)
    four, five = texts[4], texts[5]
    assert "Strength 17 → 18: +1 to hit and damage with your Katana" in four
    assert "Ability Score Improvement:" not in four and "from your subclass" not in four
    assert "✨ Extra Attack: You can attack twice" in five and "📈 Proficiency bonus +3" in five
    assert all(len(t) < 2000 for t in texts.values())


def test_a_better_constitution_counts_every_level():
    from dataclasses import replace

    from isekai_dm.rules.levelup import level_up
    ch = build_pregen(SRD, "kaito")
    while ch.level < 3:
        ch, _ = apply_level_up(SRD, ch)
    ch = replace(ch, ability_scores={**ch.ability_scores, "con": 14})
    text = status_update(SRD, ch, level_up(SRD, ch, increase={"con": 2}))
    assert "Constitution 14 → 16: +4 hit points, one for each level" in text and "subclass" not in text


def test_the_awakening_section():
    ch = build_pregen(SRD, "mira")
    after, picks = apply_level_up(SRD, ch)
    text = status_update(SRD, ch, after, picks.reasons, awakening="🌀 Your Gift awakens: Ember Fang")
    assert "🌀 Your Gift awakens: Ember Fang" in text.split("\n")


def test_armor_class_is_credited_to_the_ability_that_gave_it():
    from dataclasses import replace

    from isekai_dm.rules.levelup import level_up
    ch = build_pregen(SRD, "kaito")
    while ch.level < 3:
        ch, _ = apply_level_up(SRD, ch)
    ch = replace(ch, ability_scores={**ch.ability_scores, "dex": 17, "con": 15})
    dex, con = [x for x in status_update(SRD, ch, level_up(SRD, ch, increase={"dex": 1, "con": 1})).split("\n")
                if x.startswith("💪")]
    assert "+1 Armor Class" in dex and "Armor Class" not in con


def test_memorize_spell_says_it_isnt_in_discord_yet():
    ch = build_pregen(SRD, "rin")
    while ch.level < 5:
        before = ch
        ch, _ = apply_level_up(SRD, ch)
    line = next(x for x in status_update(SRD, before, ch).split("\n") if "Memorize Spell" in x)
    assert line.endswith("(Not in Discord yet.)")
