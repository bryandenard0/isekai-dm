"""Plan 13, Task 7: shops at SRD prices."""
import random
from dataclasses import replace

import pytest

from isekai_dm.ai.client import ScriptedClient, Usage, text_result, tool_result
from isekai_dm.ai.primer import dm_rules
from isekai_dm.bot.config import Settings
from isekai_dm.bot.core import BotCore
from isekai_dm.bot.inventory import parse_coins  # noqa: F401 - the same money everywhere
from isekai_dm.bot.shops import open_shop, stock
from isekai_dm.rules import gear
from isekai_dm.rules.items import DIAMOND, GP, SCROLL, Item, ItemError, item_name, rarity, sale_price, value
from isekai_dm.srd import load_srd
from tests.test_bot_fights import SPEC, party
from tests.test_bot_fights import fight as bot_fight

SRD = load_srd()
NAIL = {"name": "The Bent Nail", "place": "Lowmarket", "size": "town"}


@pytest.fixture
def core():
    store = party()
    p = store.load_party("g", "Lanterns")
    store.save_party("g", {**p, "thread": "t1"})
    c = BotCore(store, SRD, Settings(), clock=lambda: 10.0, rng=random.Random(5), client=None, primer="")
    c.command("g", "u1", "session_start")
    purse(c, "u1", 100 * GP)
    return c


def purse(core, player, copper):
    core.store.update_character("g", player, lambda ch: replace(ch, copper=copper))


def shop(core, **kw):
    return open_shop(SRD, core.store, "g", "Lanterns", {**NAIL, **kw}, random.Random(3))


def say(core, player, command, **kw):
    return core.command("g", player, command, **kw)


def carried(core, player="u1"):
    return [item_name(SRD, i) for i in gear.items_of(SRD, core.store.character_of("g", player))]


def gold(core, player="u1"):
    return core.store.character_of("g", player).copper


def test_stock():
    village, town, city = (stock(SRD, size, random.Random(1)) for size in ("village", "town", "city"))
    names = {size: {item_name(SRD, i) for i in items} for size, items in
             (("village", village), ("town", town), ("city", city))}
    assert "Longsword" in names["village"] and "Plate Armor" not in names["village"]
    assert max(value(SRD, i) for i in village) == 50 * GP
    assert "Plate Armor" in names["town"] and "Diamond" not in names["town"] and "Diamond" in names["city"]
    assert all("Potion of Healing" in n for n in names.values())

    def scrolls(items):
        return [SRD.spell(i.spell)["level"] for i in items if i.key == SCROLL]
    assert scrolls(village) == [] and len(scrolls(town)) == 4 and set(scrolls(town)) <= {0, 1}
    assert len(scrolls(city)) == 8 and sum(n in (2, 3) for n in scrolls(city)) == 4
    assert sum(1 for i in city if i.magic and rarity(i) == "Uncommon" and i.key != SCROLL) == 3
    for items in (village, town, city):
        assert all(value(SRD, i) > 0 and rarity(i) != "Rare" for i in items)
        assert not {"Unarmed Strike", "Iai Blade", "Improvised Weapon", "Spell Scroll, Level 1"} & {
            item_name(SRD, i) for i in items}


def test_buying(core):
    shop(core)
    replies = say(core, "u1", "buy", item="longsword")
    assert any(r.channel == "t1" and "Kaito buys a Longsword for 15 gp" in r.text for r in replies)
    assert gold(core) == 85 * GP and carried(core).count("Longsword") == 1
    say(core, "u1", "buy", item="handaxe", amount=2)
    assert gold(core) == 75 * GP and carried(core).count("Handaxe") == 2
    [r] = say(core, "u1", "buy", item="plate armor")
    assert r.ephemeral and "1,500 gp" in r.text and "75 gp" in r.text and "1,425 gp" in r.text
    assert gold(core) == 75 * GP


def test_not_in_stock(core):
    shop(core)
    [r] = say(core, "u1", "buy", item="diamond")
    assert "The Bent Nail" in r.text and "/shop" in r.text
    [r] = say(core, "u1", "buy", item="crossbow")
    assert "Which" in r.text and "Light Crossbow" in r.text


def test_no_shop_open(core):
    for command, kw in (("shop", {}), ("buy", {"item": "rope"}), ("sell", {"item": "katana"})):
        [r] = say(core, "u1", command, **kw)
        assert "No shop is open" in r.text and r.ephemeral
    core.store.save_character("g", "u9", replace(core.store.character_of("g", "u1"), name="Lone"))
    assert "No shop is open" in say(core, "u9", "buy", item="rope")[0].text


def test_amounts(core):
    shop(core)
    for n in (0, -1, 21):
        [r] = say(core, "u1", "buy", item="torch", amount=n)
        assert "1 to 20" in r.text
        [r] = say(core, "u1", "sell", item="katana", amount=n)
        assert "1 to 20" in r.text
    say(core, "u1", "buy", item="torch", amount=20)
    assert carried(core).count("Torch") == 20
    [r] = say(core, "u1", "sell", item="katana", amount=2)
    assert "only has 1" in r.text and "Katana" in carried(core)


def test_a_scroll_is_one_of_a_kind(core):
    """Magic goods sell out; ordinary goods don't."""
    purse(core, "u1", 1000 * GP)
    shop(core)
    items = core.store.load_session("g", "Lanterns")["shop"]["items"]
    name = item_name(SRD, next(Item.from_dict(d) for d in items if d["key"] == SCROLL))
    n = sum(item_name(SRD, Item.from_dict(d)) == name for d in items)
    [r] = say(core, "u1", "buy", item=name, amount=n + 1)
    assert f"only {n} " in r.text
    say(core, "u1", "buy", item=name, amount=n)
    assert carried(core).count(name) == n
    [r] = say(core, "u1", "buy", item=name)
    assert "/shop" in r.text and carried(core).count(name) == n


def test_selling(core):
    shop(core)
    replies = say(core, "u1", "sell", item="katana")               # the last blade in hand, at a Longsword's price
    assert any("Kaito sells a Katana for 7 gp 5 sp" in r.text for r in replies)
    ch = core.store.character_of("g", "u1")
    assert ch.copper == 107 * GP + 50 and "Katana" not in ch.weapons
    core.store.update_character("g", "u1", lambda ch: gear.add(SRD, gear.add(SRD, ch, Item("", DIAMOND)),
                                                               Item("", "ring-of-protection", prize=True)))
    say(core, "u1", "sell", item="diamond")
    assert gold(core) == 407 * GP + 50
    [r] = say(core, "u1", "sell", item="ring of protection")
    assert "prize" in r.text and "Ring of Protection" in carried(core)
    say(core, "u1", "sell", item="leather armor")
    assert core.store.character_of("g", "u1").armor is None


def test_no_profit():
    for size in ("village", "town", "city"):
        for seed in range(5):
            for item in stock(SRD, size, random.Random(seed)):
                try:
                    assert sale_price(SRD, item) <= value(SRD, item)
                except ItemError:
                    pass                                             # worth too little to sell


def test_the_shop_window(core):
    purse(core, "u1", 20 * GP)
    for size in ("village", "town", "city"):
        shop(core, name=f"The {size}", size=size)
        [r] = say(core, "u1", "shop")
        assert r.ephemeral and len(r.text) <= 2000 and f"The {size}" in r.text and "20 gp" in r.text
        for head in ("Magic", "Weapons", "Armor", "Gear"):
            assert f"**{head}**" in r.text
    weapons = next(line for line in r.text.split("\n") if line.startswith("**Weapons**"))
    assert weapons.index("Longsword 15 gp") < weapons.index("Longbow 50 gp")          # what Kaito can afford first


def test_autocomplete(core):
    assert core.shop_choices("g", "u1", "long") == []
    shop(core)
    assert core.shop_choices("g", "u1", "longs") == ["Longsword"]
    assert len(core.shop_choices("g", "u1", "")) == 25


CALL = ("s1", NAIL, "open_shop")


def test_the_dm_opens_a_shop(core):
    core.dm.client = ScriptedClient([tool_result("", CALL, usage=Usage(10, 5)),
                                     text_result("A bell rings over the door.", Usage(10, 5))])
    posts = core.dm.turn("g", "Lanterns", ["Kaito: I look for a smith."])
    assert any("🛒" in p and "The Bent Nail" in p and "/shop" in p for p in posts)
    first, second = core.dm.client.requests
    assert "open_shop" in [t["name"] for t in first.tools]
    answer = str(second.messages[-1])
    assert "fixed" in answer and "Spell Scroll of" in answer
    rules = dm_rules()
    assert "open_shop" in rules and "discount" in rules


def test_the_same_shop_keeps_its_stock(core):
    purse(core, "u1", 1000 * GP)
    shop(core)
    had = core.store.load_session("g", "Lanterns")["shop"]["items"]
    scroll = item_name(SRD, next(Item.from_dict(d) for d in had if d["key"] == SCROLL))
    say(core, "u1", "buy", item=scroll)
    shop(core, name="Elsewhere", size="village")
    assert core.store.load_session("g", "Lanterns")["shop"]["name"] == "Elsewhere"
    open_shop(SRD, core.store, "g", "Lanterns", {**NAIL, "name": "the bent  nail", "size": "city"}, random.Random(9))
    now = core.store.load_session("g", "Lanterns")["shop"]
    assert len(now["items"]) == len(had) - 1 and now["size"] == "town"


def test_refusals(core):
    for bad in ({"size": "castle"}, {"name": "  "}, {"place": ""}):
        assert shop(core, **bad).is_error
    assert open_shop(SRD, core.store, "g", "Lanterns", {"name": "X"}, random.Random(1)).is_error
    assert open_shop(SRD, core.store, "g", "Strangers", NAIL, random.Random(1)).is_error


def test_a_fight_closes_the_shop(core):
    shop(core)
    bot_fight(core.store, SPEC)
    assert "shop" not in core.store.load_session("g", "Lanterns")
    assert shop(core).is_error
    [r] = say(core, "u1", "buy", item="rope")
    assert "fight" in r.text.lower() or "No shop" in r.text


def test_an_old_session_loads(core):
    session = core.store.load_session("g", "Lanterns")
    assert "shop" not in session and "No shop is open" in say(core, "u1", "shop")[0].text
