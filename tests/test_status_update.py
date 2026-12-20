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
        assert lines[-1] == "See it on your sheet: /status" and len(text) < 2000


def test_the_rogue_at_2_and_3():
    two, three = updates("kaito")
    assert "✨ Cunning Action:" in two and "hit die 8 ÷ 2 + 1" in two
    assert "🌟 Your subclass: Thief." in three and "• Fast Hands:" in three


def test_the_wizard_explains_its_picks():
    two, three = updates("rin")
    assert "🎯 Expertise in" in two and "🎯 Spellbook," in two
    assert three.index("🎯 Evocation Savant") < three.index("🌟 Your subclass: Evoker.")
