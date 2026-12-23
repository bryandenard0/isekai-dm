"""Bless and Invisibility, cast by a player or by a monster (Plan 12, Task 3)."""
from dataclasses import replace

import pytest
from helpers import board_fight
from test_monster_casting import SRD, foe_fight

from isekai_dm.combat.combatant import combatant_save
from isekai_dm.combat.hp import apply_hit, death_save
from isekai_dm.present.board_text import render_board_text
from isekai_dm.present.combat_explain import explain_attack_line
from isekai_dm.present.spell_explain import explain_spell
from isekai_dm.rules.dice import FixedRng
from isekai_dm.rules.spellcasting import SpellError

LAYOUT = {"size": [12, 8], "party_start": ["D4", "D5", "D6", "D7"], "terrain": {},
          "positions": {"goblin-1": "E4", "goblin-2": "K8"}}
SPELLS = ("bless", "invisibility", "guiding-bolt", "sacred-flame", "misty-step", "magic-missile")


def party(ch, allies=(), dice=(3,) * 200, layout=LAYOUT):
    enc, me, foes = board_fight(SRD, replace(ch, prepared_spells=SPELLS), list(dice), layout, allies=allies)
    for f in foes:
        f.hp = f.max_hp = 90
    return enc, me, foes


def act_as(enc, who):
    enc.current, enc._index = who, enc.order.index(who)
    enc.turns[who].action = enc.turns[who].bonus_action = True


def test_bless_adds_a_d4_for_the_party(cleric3, mira):
    enc, sora, (gob, _) = party(cleric3, [mira])
    text = explain_spell(enc.cast(SRD, "bless", targets=["Sora", "Mira"]), {})
    assert "🙏 Sora and Mira are blessed: +1d4 to attack rolls and saving throws." in text
    act_as(enc, "Mira")
    enc.rng = FixedRng([4, 9, *[3] * 50])                                        # the d4, then the d20
    r = enc.attack(SRD, "goblin-1", "Longsword")
    plain = r.attack_bonus - 4
    assert "Bless: +4 to the roll." in explain_attack_line(r, {}, gob.ac)
    enc.combatants["Mira"].effects.discard("blessed")
    act_as(enc, "Mira")
    enc.rng = FixedRng([9, *[3] * 50])
    assert enc.attack(SRD, "goblin-1", "Longsword").attack_bonus == plain
    act_as(enc, "Sora")
    enc._slot_spent.clear()
    enc.rng = FixedRng([2, 9, *[3] * 50])
    bolt = enc.cast(SRD, "guiding-bolt", targets=["goblin-1"])
    assert bolt.outcomes[0].attack_bonus == 2 + 2 + (sora.ability_scores["wis"] - 10) // 2
    assert "Bless: +2 to the roll." in explain_spell(bolt, {})


def test_bless_adds_a_d4_for_monsters(kaito):
    enc, _, (hero,) = foe_fight("Priest", [kaito], at="C4", friends=[("goblin-warrior", "B3")])
    enc.monster_cast(SRD, "bless", targets=["caster", "ally-1"])
    act_as(enc, "ally-1")
    enc.rng = FixedRng([4, 9, *[3] * 50])
    r = enc.attack(SRD, "Kaito", "Scimitar")
    assert r.attack_bonus == 4 + 4 and "Bless: +4 to the roll." in explain_attack_line(r, {}, hero.ac)


def test_bless_helps_every_save(cleric3):
    enc, sora, _ = party(cleric3)
    enc.cast(SRD, "bless", targets=["Sora"])
    enc.rng = FixedRng([10, 3])
    save = combatant_save(sora, "dex", 30, enc.rng)
    assert save.total == 10 + sora.save_bonuses["dex"] + 3 and save.shown == f"{save.total} (Bless +3)"
    enc.rng = FixedRng([10, 2, *[3] * 9])
    notes = enc.after_damage("Sora", apply_hit(sora, [(2, "slashing")]))
    assert any("(Bless +2) vs DC 10" in n for n in notes)
    sora.hp = 0
    assert death_save(sora, FixedRng([8, 2])).success


def test_two_blesses_do_not_add_up(cleric3, kaito):
    other = replace(cleric3, name="Rei", prepared_spells=SPELLS)
    enc, sora, _ = party(cleric3, [other])
    enc.cast(SRD, "bless", targets=["Sora"])
    act_as(enc, "Rei")
    enc.cast(SRD, "bless", targets=["Sora"])
    assert combatant_save(sora, "dex", 30, FixedRng([10, 4])).total == 14 + sora.save_bonuses["dex"]
    enc.end_concentration("Sora")
    assert "blessed" in sora.effects                    # Rei's Bless still holds
    enc.end_concentration("Rei")
    assert "blessed" not in sora.effects


def test_bless_picks_up_to_three(cleric3, kaito, mira, rin):
    enc, _, _ = party(cleric3, [kaito, mira, rin])
    four = ["Sora", "Kaito", "Mira", "Rin"]
    with pytest.raises(SpellError, match="at most 3"):
        enc.cast(SRD, "bless", targets=four)
    with pytest.raises(SpellError, match="Goblin Warrior is a foe"):
        enc.cast(SRD, "bless", targets=["goblin-1"])
    assert enc.turns["Sora"].action
    enc.cast(SRD, "bless", targets=four, slot_level=2)
    assert all("blessed" in enc.combatants[n].effects for n in four)
    enc, _, _ = party(cleric3, [kaito, mira, rin])
    enc.cast(SRD, "bless")                              # nobody named: the caster and the nearest allies
    assert [n for n in four if "blessed" in enc.combatants[n].effects] == ["Sora", "Kaito", "Mira"]


@pytest.mark.parametrize("side", ["party", "foe"])
def test_bless_ends_with_concentration(cleric3, kaito, side):
    if side == "party":
        enc, caster, _ = party(cleric3)
        enc.cast(SRD, "bless", targets=["Sora"])
    else:
        enc, caster, _ = foe_fight("Priest", [kaito])
        enc.monster_cast(SRD, "bless", targets=["caster"])
    assert "blessed" in caster.effects
    enc.after_damage(caster.id, apply_hit(caster, [(500, "slashing")]))
    assert "blessed" not in caster.effects and caster.id not in enc.concentration


def test_invisible_until_it_attacks(wizard3, kaito):
    enc, _, _ = party(wizard3, [kaito])
    enc.cast(SRD, "invisibility", targets=["Kaito"])
    hero = enc.combatants["Kaito"]
    assert "invisible" in hero.conditions
    act_as(enc, "Kaito")
    r = enc.attack(SRD, "goblin-1", "Shortsword") if enc.board.distance_between("Kaito", "goblin-1") <= 5 else None
    assert r is not None and "Advantage: Kaito is Invisible." in r.context.reasons
    assert "👁️ Kaito can be seen again: Invisibility ends." in r.notes
    assert "invisible" not in hero.conditions and "Rin" not in enc.concentration


@pytest.mark.parametrize("spell", ["misty-step", "magic-missile"])
def test_invisible_until_it_casts(wizard3, spell):
    enc, rin, _ = party(wizard3)
    enc.cast(SRD, "invisibility")                       # nobody named: the caster
    act_as(enc, "Rin")
    enc._slot_spent.clear()
    enc.cast(SRD, spell, targets=["goblin-1"] if spell == "magic-missile" else None)
    assert "invisible" not in rin.conditions and "Rin" not in enc.concentration


def test_a_monster_turns_invisible(kaito):
    enc, imp, _ = foe_fight("Imp", [kaito], at="C4")
    enc.monster_cast(SRD, "invisibility")
    assert "invisible" in imp.conditions
    act_as(enc, "caster")
    r = enc.attack(SRD, "Kaito", "Sting")
    assert "Advantage: Imp is Invisible." in r.context.reasons and "invisible" not in imp.conditions
    act_as(enc, "caster")
    enc.monster_cast(SRD, "invisibility")               # at will: again and again
    assert "invisible" in imp.conditions


def test_invisible_is_not_hidden(kaito):
    enc, _, _ = foe_fight("Imp", [kaito], at="C4")
    before = render_board_text(enc, {})
    enc.monster_cast(SRD, "invisibility")
    assert render_board_text(enc, {}) == before and "caster" not in enc.hide_totals
    act_as(enc, "Kaito")
    r = enc.attack(SRD, "caster", "Shortsword")
    assert "Disadvantage: Imp is Invisible." in r.context.reasons


def test_hiding_and_the_spell_do_not_undo_each_other(wizard3):
    enc, rin, _ = party(wizard3)
    enc.cast(SRD, "invisibility")
    enc.hide_totals["Rin"] = 18
    enc._end_hiding("Rin")
    assert "invisible" in rin.conditions                # found, but still under the spell
    enc.hide_totals["Rin"] = 18
    enc.end_concentration("Rin")
    assert "invisible" in rin.conditions                # the spell is over, but still hidden
