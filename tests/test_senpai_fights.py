"""A Senpai in a fight (Plan 15): on the party's side, holding back until someone falls."""
import random

import pytest
from test_bot_senpai import CAST, graduate, lanterns, make_core, party, start

from isekai_dm.bot.fights import (
    LAST_STAND,
    Fight,
    FightError,
    end_fight,
    load_fight,
    next_round,
    resolve_round,
    save_fight,
    start_fight,
)
from isekai_dm.bot.parties import set_thread
from isekai_dm.bot.senpai import look_after
from isekai_dm.combat.hp import apply_damage, heal
from isekai_dm.combat.senpai import ROUSED, SENPAI, holding_back
from isekai_dm.srd import load_srd

SRD = load_srd()
BLOCKS = sorted({s.monster for s in CAST})
SPEC = {"size": [10, 8], "terrain": [], "light": "bright", "surprise": "none", "reason": "Goblins!",
        "enemies": [{"monster": "Goblin Minion", "count": 2, "squares": ["H4", "H5"]}], "party_start": ["B4", "B5"]}


def brawl(block="Scout", seed=1, players=None, spec=SPEC, store=None):
    """(store, fight): Lanterns, with a Senpai who fights as `block`, against two goblins."""
    store = store or lanterns(*(players or ()))
    p = party(store)
    p["senpai"] = {"name": "Hayate", "monster": block}
    store.save_party("g", p)
    fight = start_fight(SRD, store, "g", "Lanterns", spec, random.Random(seed), 0.0, players=set(p["members"]))
    return store, fight


def me(fight):
    return fight.enc.combatants[SENPAI]


def tough(fight):
    """No one falls: everyone but the Senpai has more HP than a few rounds can take."""
    for c in fight.enc.combatants.values():
        if c.id != SENPAI:
            c.max_hp = c.hp = 500


def fell(fight, *names):
    for n in names or fight.fighters.values():
        apply_damage(fight.enc.combatants[n], 999, "slashing")


def rounds(store, fight, n):
    lines = []
    for _ in range(n):
        result = resolve_round(fight, SRD)
        lines += result.lines
        if result.over is not None:
            return lines, result.over
        next_round(store, "g", fight, 0.0)
    return lines, None


# --- joining -------------------------------------------------------------------------------------------
def test_they_join():
    _, fight = brawl()
    s = me(fight)
    assert (s.name, s.side, s.protected, s.hp) == ("Hayate-senpai", "party", True, s.max_hp)
    assert SENPAI in fight.enc.order and SENPAI in fight.enc.board.positions
    assert fight.enc.board.distance_between(SENPAI, "Kaito") <= 10
    assert "Hayate-senpai" not in fight.fighters.values()


def test_their_token_is_the_partys():
    from isekai_dm.present.board_text import token_labels
    _, fight = brawl()
    assert token_labels(fight.enc)[SENPAI] == "Ha"


def test_surprised_with_the_party():
    _, fight = brawl(spec={**SPEC, "surprise": "party"})
    assert SENPAI in fight.enc.surprised


def test_not_when_everyone_has_graduated():
    store = lanterns()
    graduate(store, "Kaito")
    _, fight = brawl(store=store)
    assert SENPAI in fight.enc.combatants                 # Mira is still a newcomer
    store = lanterns()
    graduate(store, "Kaito")
    graduate(store, "Mira")
    _, fight = brawl(store=store)
    assert SENPAI not in fight.enc.combatants


def test_not_in_a_tournament():
    store = lanterns()
    p = party(store)
    p["senpai"] = {"name": "Hayate", "monster": "Scout"}
    store.save_party("g", p)
    fight = start_fight(SRD, store, "g", "Lanterns", SPEC, random.Random(1), 0.0, players={"u1", "u2"},
                        kind="tournament")
    assert SENPAI not in fight.enc.combatants


def test_a_full_board_leaves_them_out():
    walls = [f"{c}{r}" for c in "ABCDEFGH" for r in range(1, 9) if f"{c}{r}" not in ("A1", "A2", "B1", "B2")]
    spec = {**SPEC, "size": [8, 8], "terrain": [{"kind": "wall", "squares": walls}],
            "enemies": [{"monster": "Goblin Minion", "count": 2, "squares": ["B1", "B2"]}], "party_start": ["A1", "A2"]}
    _, fight = brawl(spec=spec)
    assert SENPAI not in fight.enc.combatants


def test_the_budget_is_the_newcomers():
    big = {**SPEC, "enemies": [{"monster": "Goblin Warrior", "count": 4, "squares": ["H1", "H2", "H3", "H4"]}]}
    with pytest.raises(FightError, match="150 at most"):          # two at level 1: 75 XP each
        brawl("Druid", spec=big)


# --- holding back --------------------------------------------------------------------------------------
@pytest.mark.parametrize("block", BLOCKS)
def test_holding_back(block):
    helped = 0
    for seed in range(50):
        store, fight = brawl(block, seed)
        tough(fight)
        me(fight).max_hp = me(fight).hp = 500
        lines, _ = rounds(store, fight, 3)
        assert holding_back(me(fight))
        assert not [x for x in lines if x.startswith(("⚔️ Hayate-senpai", "✨ Hayate-senpai", "↩️ Hayate-senpai"))]
        helped += any("Hayate-senpai" in x and "opening" in x for x in lines)
    assert helped > 25


def test_no_opportunity_attack_while_holding_back():
    _store, fight = brawl("Guard")
    enc, foe = fight.enc, next(c for c in fight.enc.combatants.values() if c.side == "enemy")
    enc.board.positions[SENPAI] = enc.board.square("G4")
    enc.current = foe.id
    enc._index = enc.order.index(foe.id)
    assert enc.move(SRD, "J4", confirm=True).attacks == ()
    enc.board.positions[foe.id] = enc.board.square("H4")
    enc.turns[foe.id].movement = 30
    me(fight).effects.add(ROUSED)
    assert len(enc.move(SRD, "J4", confirm=True).attacks) == 1


# --- when someone falls ---------------------------------------------------------------------------------
@pytest.mark.parametrize("block", BLOCKS)
def test_roused(block):
    swung = 0
    for seed in range(20):
        store, fight = brawl(block, seed)
        tough(fight)
        me(fight).max_hp = me(fight).hp = 500
        fell(fight, "Mira")
        lines, _ = rounds(store, fight, 1)
        heal(fight.enc.combatants["Mira"], 50)                # back up: the Senpai doesn't stop
        more, _ = rounds(store, fight, 3)
        assert sum("stops holding back" in x for x in lines + more) == 1
        swung += any(x.startswith(("⚔️ Hayate-senpai", "✨ Hayate-senpai")) for x in more)
    assert swung == 20


def test_never_dead():
    store, fight = brawl()
    tough(fight)
    apply_damage(me(fight), 999, "slashing", critical=True)
    apply_damage(me(fight), 999, "slashing", critical=True)
    assert me(fight).hp == 0 and me(fight).stable and not me(fight).dead
    lines, over = rounds(store, fight, 2)
    assert over is None and not any(x.startswith("⚔️ Hayate-senpai") for x in lines)
    heal(me(fight), 5)
    assert me(fight).conscious


def test_how_a_knockout_reads():
    from isekai_dm.combat.tactics import attack_text
    _, fight = brawl()
    fight.enc.rng = random.Random(3)
    foe = next(c for c in fight.enc.combatants.values() if c.side == "enemy")
    fight.enc.current, fight.enc._index = foe.id, fight.enc.order.index(foe.id)
    fight.enc.board.positions[SENPAI] = fight.enc.board.square("G4")
    me(fight).hp, me(fight).ac = 1, 1
    text = "\n".join(attack_text(fight.enc, fight.enc.attack(SRD, SENPAI, "Dagger")))
    assert me(fight).down and "dies" not in text and "defeated" not in text and "dead" not in text


# --- the last stand -------------------------------------------------------------------------------------
def test_last_stand_is_short():
    store, fight = brawl()
    tough(fight)
    fell(fight)
    for c in fight.enc.combatants.values():
        c.ac = 40 if c.side == "enemy" else c.ac
    me(fight).max_hp = me(fight).hp = 5000
    for n in range(1, LAST_STAND):
        result = resolve_round(fight, SRD)
        assert result.over is None, n
        next_round(store, "g", fight, 0.0)
        fight = load_fight(store, "g", "Lanterns")            # it's counted across a restart
    result = resolve_round(fight, SRD)
    assert result.over == "enemy"
    assert any("gets everyone out" in x for x in result.lines)


def test_last_stand_can_win():
    store, fight = brawl()
    fell(fight)
    for c in fight.enc.combatants.values():
        if c.side == "enemy":
            c.hp, c.ac = 1, 1
    me(fight).max_hp = me(fight).hp = 5000
    _, over = rounds(store, fight, LAST_STAND)
    assert over == "party"
    assert sorted(end_fight(store, "g", fight)) == ["Kaito", "Mira"]
    assert store.character_of("g", "u1").current_hp == 1


def test_down_with_the_party():
    store, fight = brawl()
    fell(fight)
    apply_damage(me(fight), 999, "slashing")
    assert rounds(store, fight, 1)[1] == "enemy"


def test_a_dying_graduate_is_settled_after_the_last_stand():
    store = lanterns()
    graduate(store, "Kaito")
    store, fight = brawl(store=store)
    tough(fight)
    me(fight).max_hp = me(fight).hp = 5000
    kaito = fight.enc.combatants["Kaito"]
    fell(fight, "Mira")
    kaito.hp = 1
    apply_damage(kaito, 1, "slashing")
    fight.last_stand = LAST_STAND - 1
    result = resolve_round(fight, SRD)
    assert result.over == "enemy" and not fight.enc.dying(kaito)


# --- what stays ----------------------------------------------------------------------------------------
def test_through_discord():
    """A whole fight through the bot: nothing is kept for the Senpai, and the treasure is the party's."""
    store = lanterns()
    set_thread(store, "g", "Lanterns", "t1")
    core = make_core(store)
    start(core)
    name = party(store)["senpai"]["name"] + "-senpai"
    near = {**SPEC, "enemies": [{"monster": "Goblin Minion", "count": 2, "squares": ["C4", "C5"]}]}
    fight = start_fight(SRD, store, "g", "Lanterns", near, random.Random(1), 10.0, players={"u1", "u2"})
    now = [10.0]
    core.clock = core.dm.clock = lambda: now[0]
    for c in fight.enc.combatants.values():
        if c.side == "enemy":
            c.hp = c.ac = 1
    save_fight(store, "g", fight)
    out = core.tick(["g"])
    for _ in range(12):
        if store.load_fight("g", "Lanterns") is None:
            break
        up = [c.name for c in load_fight(store, "g", "Lanterns").enc.combatants.values() if c.side == "enemy" and c.hp]
        for p in ("u1", "u2"):
            core.command("g", p, "attack", target=up[0])
        now[0] += 130
        out += core.tick(["g"])
    text = "\n".join(r.text for r in out)
    assert store.load_fight("g", "Lanterns") is None
    assert "💰" in text and f"{name} takes it" not in text and f"📚 {name}" not in text
    assert store.load_profile("g", name) is None and store.character_named("g", name) is None


def test_no_senpai_in_a_party_without_one():
    store = lanterns()
    fight = start_fight(SRD, store, "g", "Lanterns", SPEC, random.Random(1), 0.0, players={"u1", "u2"})
    assert SENPAI not in fight.enc.combatants
    look_after(store, "g", "Lanterns", CAST)                    # one who comes later isn't in it
    assert SENPAI not in load_fight(store, "g", "Lanterns").enc.combatants


def test_an_old_fight_loads():
    _, fight = brawl()
    doc = fight.to_doc()
    doc.pop("last_stand")
    assert Fight.from_doc(doc).last_stand == 0


# --- found in review -----------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["senpai", "Senpai"])
def test_a_character_may_be_called_senpai(name):
    from dataclasses import replace

    from isekai_dm.bot.parties import create_party
    from isekai_dm.bot.store import SqliteStore
    store = SqliteStore()
    store.save_character("g", "u1", replace(lanterns().character_of("g", "u1"), name=name))
    create_party(store, "g", "u1", "Lanterns")
    one = {**SPEC, "enemies": [{"monster": "Goblin Minion", "count": 1, "squares": ["H4"]}]}
    store, fight = brawl(store=store, spec=one)
    assert fight.enc.combatants[name].character is not None
    assert me(fight).name == "Hayate-senpai" and len(fight.enc.combatants) == 3
    fell(fight)
    assert end_fight(store, "g", fight) == [name]


def test_nobody_can_be_mistaken_for_one():
    """No name a player can give is the Senpai's id, and none can end like theirs."""
    from isekai_dm.bot.void import NAME_RE
    assert not NAME_RE.match(SENPAI)


def dying_graduate(seed):
    store = lanterns()
    graduate(store, "Kaito")
    store, fight = brawl(store=store, seed=seed)
    fell(fight, "Mira")
    kaito = fight.enc.combatants["Kaito"]
    kaito.hp = 1
    apply_damage(kaito, 1, "slashing")
    assert fight.enc.dying(kaito)
    return fight, kaito


@pytest.mark.parametrize("won", [True, False])
def test_they_tend_the_dying_when_it_is_over(won):
    from isekai_dm.bot.fights import settle_dying
    for seed in range(40):
        fight, kaito = dying_graduate(seed)
        if won:
            for c in fight.enc.combatants.values():
                if c.side == "enemy":
                    c.hp, c.dead = 0, True
        lines = settle_dying(fight)
        assert kaito.stable and not kaito.dead and lines == ["🩹 Hayate-senpai tends Kaito, who is stable."]


def test_a_fallen_senpai_tends_no_one():
    from isekai_dm.bot.fights import settle_dying
    fight, _kaito = dying_graduate(1)
    apply_damage(me(fight), 999, "slashing")
    assert not any("tends" in x for x in settle_dying(fight))


def test_the_prompt_when_they_fight_on_alone():
    from isekai_dm.bot.fights import round_prompt
    _, fight = brawl()
    assert "Post what you do" in round_prompt(fight)
    fell(fight)
    text = round_prompt(fight)
    assert "Post what you do" not in text and "Hayate-senpai fights on alone" in text
