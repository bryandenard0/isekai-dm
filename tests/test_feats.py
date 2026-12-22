"""Ability scores and feats at level 4 (Plan 11, Task 3)."""
from dataclasses import replace

import pytest
from helpers import fight

from isekai_dm.combat.combatant import from_character
from isekai_dm.present.status import render_status
from isekai_dm.rules.character import Character
from isekai_dm.rules.derived import initiative_bonus
from isekai_dm.rules.errors import CreationError
from isekai_dm.rules.feats import has_feat
from isekai_dm.rules.levelup import level_up


def up(srd, ch, **kw):
    return level_up(srd, ch, **kw)


def test_ability_increases(srd, rogue3):
    two = up(srd, rogue3, increase={"dex": 2})
    assert two.ability_scores["dex"] == rogue3.ability_scores["dex"] + 2
    split = up(srd, rogue3, increase={"dex": 1, "Wisdom": 1})
    assert split.ability_scores["wis"] == rogue3.ability_scores["wis"] + 1
    for bad in ({"dex": 3}, {"dex": 1}, {"dex": 1, "con": 1, "wis": 1}, {"dex": 2, "con": 1}, {"dex": 0, "con": 2}, {}):
        with pytest.raises(CreationError, match="\\+2 to one ability"):
            up(srd, rogue3, increase=bad)
    with pytest.raises(CreationError, match="above 20"):
        up(srd, replace(rogue3, ability_scores={**rogue3.ability_scores, "dex": 19}), increase={"dex": 2})
    with pytest.raises(CreationError, match="luck"):
        up(srd, rogue3, increase={"luck": 2})


def test_level_4_needs_exactly_one_choice(srd, rogue3, rogue1):
    with pytest.raises(CreationError, match="raises ability scores or takes a feat"):
        up(srd, rogue3)
    with pytest.raises(CreationError, match="not both"):
        up(srd, rogue3, increase={"dex": 2}, feat="Skilled", feat_skills=["Arcana", "History", "Nature"])
    with pytest.raises(CreationError, match="comes at level 4"):
        up(srd, rogue1, increase={"dex": 2})
    with pytest.raises(CreationError, match="comes at level 4"):
        up(srd, rogue1, feat="Alert")


def test_constitution_counts_for_every_level(srd, rogue3):
    odd = replace(rogue3, ability_scores={**rogue3.ability_scores, "con": 13}, current_hp=rogue3.max_hp - 5)
    plain, tough = up(srd, odd, increase={"wis": 2}), up(srd, odd, increase={"con": 1, "wis": 1})
    assert tough.max_hp == plain.max_hp + 4 and tough.current_hp == plain.current_hp + 4


def test_alert(srd, rogue3, fighter3):
    dex = (rogue3.ability_scores["dex"] - 10) // 2
    assert has_feat(srd, rogue3, "alert") and initiative_bonus(srd, rogue3) == dex + 2       # the Criminal background
    assert from_character(srd, rogue3).initiative_bonus == dex + 2
    with pytest.raises(CreationError, match="already has Alert"):
        up(srd, rogue3, feat="Alert")
    new = up(srd, fighter3, feat="Alert", weapon_mastery="Halberd")
    assert new.feats == ("alert",) and initiative_bonus(srd, new) == initiative_bonus(srd, fighter3) + 2


def test_savage_attacker(srd, fighter3, rogue3):
    assert has_feat(srd, fighter3, "savage-attacker") and not has_feat(srd, rogue3, "savage-attacker")
    enc, _hero, [goblin] = fight(srd, fighter3, [15, 2, 6, 15, 3], goblins=1)       # to hit, damage twice; then once
    goblin.hp = goblin.max_hp = 60
    first = enc.attack(srd, goblin.id, "Katana", within_5ft=True, ranged=False)
    mod = first.ability_mod
    assert first.damage.taken == 6 + mod and "Savage Attacker: rolled 2 and 6, kept 6." in first.notes
    enc.turns[enc.current].action = True
    second = enc.attack(srd, goblin.id, "Katana", within_5ft=True, ranged=False)
    assert second.damage.taken == 3 + mod and not any("Savage" in n for n in second.notes)       # once a turn


def test_a_miss_keeps_savage_attacker(srd, fighter3):
    enc, _hero, [goblin] = fight(srd, fighter3, [2, 15, 5, 1], goblins=1)
    goblin.hp = goblin.max_hp = 60
    assert not enc.attack(srd, goblin.id, "Katana", within_5ft=True, ranged=False).hit
    enc.turns[enc.current].action = True
    assert any("rolled 5 and 1, kept 5" in n for n in
               enc.attack(srd, goblin.id, "Katana", within_5ft=True, ranged=False).notes)


def test_skilled(srd, rogue3):
    new = up(srd, rogue3, feat="skilled", feat_skills=["Arcana", "History", "Nature"])
    assert new.skill_proficiencies == rogue3.skill_proficiencies | {"arcana", "history", "nature"}
    for bad in ([], ["Arcana"], ["Arcana", "Arcana", "History"], ["Arcana", "History", "Stealth"]):
        with pytest.raises(CreationError, match="3 new skills"):
            up(srd, rogue3, feat="skilled", feat_skills=bad)
    with pytest.raises(CreationError, match="Only Skilled"):
        up(srd, rogue3, increase={"dex": 2}, feat_skills=["Arcana"])


def test_feats_that_wait(srd, rogue3):
    for name in ("Grappler", "Magic Initiate"):
        with pytest.raises(CreationError, match="comes with a later update"):
            up(srd, rogue3, feat=name)
    with pytest.raises(CreationError, match="needs level 19"):
        up(srd, rogue3, feat="Boon of Fate")
    with pytest.raises(CreationError, match="Alert, Savage Attacker, Skilled"):
        up(srd, rogue3, feat="Archery")
    with pytest.raises(CreationError, match="No feat"):
        up(srd, rogue3, feat="Sharpshooter Deluxe")


def test_feats_are_saved_and_shown(srd, rogue3, fighter3):
    new = up(srd, fighter3, feat="Alert", weapon_mastery="Halberd")
    assert Character.from_dict(new.to_dict()) == new
    old = fighter3.to_dict()
    del old["feats"]
    assert Character.from_dict(old).feats == ()
    text = " ".join(render_status(srd, new).split())
    assert "Feats: Savage Attacker, Alert" in text
    assert "Feats: Alert" in render_status(srd, rogue3)
