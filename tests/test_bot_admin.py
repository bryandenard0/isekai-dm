from datetime import UTC, datetime

import pytest

from isekai_dm.bot.admin import month_start, month_totals, over_cap, record_spend, spend_text
from isekai_dm.bot.config import Settings
from isekai_dm.bot.store import SqliteStore


def ts(y, m, d, h=0):
    return datetime(y, m, d, h, tzinfo=UTC).timestamp()


@pytest.fixture
def store():
    return SqliteStore()


def test_month_start_is_utc():
    assert month_start(ts(2027, 1, 31, 23)) == ts(2027, 1, 1)
    assert month_start(ts(2027, 2, 1, 0)) == ts(2027, 2, 1)


def test_month_totals_and_copy(store):
    s = Settings()
    assert spend_text(store, "g", s, ts(2027, 1, 15)) == "🤖 AI: $0.00 of $20.00 (0 calls) · 🎨 Images: $0.00 of $5.00 (0 calls)"
    record_spend(store, "g", "ai", 250, "narration", ts(2027, 1, 31, 23))      # last month
    record_spend(store, "g", "ai", 1234, "narration", ts(2027, 2, 1, 1))
    record_spend(store, "g", "ai", 1, "tip", ts(2027, 2, 2))
    record_spend(store, "g", "image", 39, "portrait", ts(2027, 2, 3))
    record_spend(store, "other", "image", 500, "portrait", ts(2027, 2, 3))
    now = ts(2027, 2, 10)
    assert month_totals(store, "g", now) == {"ai": (1235, 2), "image": (39, 1)}
    assert spend_text(store, "g", s, now) == "🤖 AI: $12.35 of $20.00 (2 calls) · 🎨 Images: $0.39 of $5.00 (1 call)"


def test_over_cap(store):
    s = Settings(ai_cap_usd=1)
    now = ts(2027, 3, 5)
    record_spend(store, "g", "ai", 99, "x", now)
    assert not over_cap(store, "g", "ai", s, now)
    record_spend(store, "g", "ai", 1, "x", now)
    assert over_cap(store, "g", "ai", s, now)
    assert not over_cap(store, "g", "image", s, now)
    with pytest.raises(ValueError):
        record_spend(store, "g", "coffee", 1, "x", now)
    with pytest.raises(ValueError):
        record_spend(store, "g", "ai", -5, "x", now)




# --- Task 3: admin checks and the Gift switch ---------------------------------------------------

@pytest.fixture
def core(srd):
    import random as _random

    from isekai_dm.bot.core import BotCore
    return BotCore(SqliteStore(), srd, Settings(), clock=lambda: ts(2027, 1, 10), rng=_random.Random(1))


ADMIN_COMMANDS = [("admin_gift_off", {"name": "Heart's Exchange"}), ("admin_gift_on", {"name": "Heart's Exchange"}),
                  ("admin_gifts", {}), ("admin_spend", {}), ("admin_claims", {})]


@pytest.mark.parametrize(("command", "args"), ADMIN_COMMANDS)
def test_non_admins_are_refused(core, command, args):
    [r] = core.command("g", "u1", command, **args)
    assert r.ephemeral and r.text == "Only members with the isekai-admin role can do that."


def test_switch_a_gift_off_and_on(core):
    core.command("g", "u1", "pregen", name="Kaito")                 # seed 1: Kaito takes Heart's Exchange
    [r] = core.command("g", "a1", "admin_gift_off", is_admin=True, name="heart's exchange")
    assert r.ephemeral
    assert r.text == ("⛔ Heart's Exchange (Rank S) is switched off: no new offers or sibling claims. "
                      "Its holders keep it for now: Kaito.")
    from isekai_dm.gifts.library import find
    assert find("Heart's Exchange").id in core.store.load_pool("g").disabled
    [r] = core.command("g", "a1", "admin_gift_off", is_admin=True, name="Heart's Exchange")
    assert r.text == "Heart's Exchange is already switched off."
    [r] = core.command("g", "a1", "admin_gifts", is_admin=True)
    assert r.text == "⛔ Switched off: Heart's Exchange (Rank S, held by Kaito)"
    [r] = core.command("g", "a1", "admin_gift_on", is_admin=True, name="Heart's Exchange")
    assert r.text == "✅ Heart's Exchange is back in the pool."
    [r] = core.command("g", "a1", "admin_gifts", is_admin=True)
    assert r.text == "No Gifts are switched off."


def test_unknown_gift_name(core):
    [r] = core.command("g", "a1", "admin_gift_off", is_admin=True, name="Banana Sword")
    assert r.ephemeral and "no Gift called 'Banana Sword'" in r.text


def test_switched_off_gifts_are_never_offered(core):
    import random as _random

    from isekai_dm.gifts.library import by_rank
    pool = core.store.load_pool("g")
    for g in by_rank("S"):
        pool.disable(g.id)
    core.store.save_pool("g", pool)
    for i in range(20):
        offers = core.store.load_pool("g").roll_offers(f"p{i}", _random.Random(i))
        assert all(o.rank != "S" for o in offers)


def test_spend_command(core):
    [r] = core.command("g", "a1", "admin_spend", is_admin=True)
    assert r.ephemeral and r.text == ("📅 January 2027 · 🤖 AI: $0.00 of $20.00 (0 calls) · "
                                      "🎨 Images: $0.00 of $5.00 (0 calls)")


# --- Task 4: sibling claims ---------------------------------------------------------------------

def test_a_sibling_claim_goes_to_the_admins(core):
    core.command("g", "u1", "pregen", name="Kaito")                 # Heart's Exchange, Rank S
    private, request = core.command("g", "u2", "sibling", name="Mei", of="kaito")
    assert private.ephemeral and private.text.startswith("The goddess considers the claim.")
    assert request.admin and not request.ephemeral
    assert request.text == ("🩸 Sibling claim: <@u2> wants to play Mei as Kaito's sibling and inherit Heart's Exchange "
                            "(Rank S). Bloodline: 1 of 3 living.")
    assert [(b.label, b.custom_id, b.style) for b in request.buttons] == [
        ("Approve", "isekai:approve:g:claim-1", "success"), ("Deny", "isekai:deny:g:claim-1", "danger")]
    assert core.store.load_request("g", "claim-1")["status"] == "pending"
    [r] = core.command("g", "u2", "status")
    assert r.ephemeral and "The goddess considers the claim." in r.text


@pytest.mark.parametrize(("setup", "name", "of", "needle"), [
    ("has_character", "Mei", "Kaito", "already play"),
    (None, "Mei", "Nobody", "no living character called Nobody"),
    (None, "Bob", "Kaito", "Choose one of"),
    (None, "Kaito", "Kaito", "already played"),
    ("giftless", "Mei", "Rin", "holds no Gift"),
    ("full", "Mei", "Kaito", "3 living members"),
    ("off", "Mei", "Kaito", "switched off"),
])
def test_sibling_claim_refusals(core, setup, name, of, needle):
    from dataclasses import replace

    from isekai_dm.bot.pregens import build_pregen
    core.command("g", "u1", "pregen", name="Kaito")
    if setup == "has_character":
        core.command("g", "u2", "pregen", name="Mira")
    if setup == "giftless":
        core.store.save_character("g", "u3", replace(build_pregen(core.srd, "rin"), gift_id=None))
    pool = core.store.load_pool("g")
    gid = pool.gift_of("Kaito")
    if setup == "full":
        pool.holders[gid] += ["Aiko", "Ren"]
    if setup == "off":
        pool.disable(gid)
    core.store.save_pool("g", pool)
    [r] = core.command("g", "u2", "sibling", name=name, of=of)
    assert r.ephemeral and needle in r.text
    assert core.store.requests("g") == []


def test_withdraw_then_take_offers(core):
    core.command("g", "u1", "pregen", name="Kaito")
    core.command("g", "u2", "sibling", name="Mei", of="Kaito")
    [r] = core.command("g", "u2", "pregen", name="Mira")
    assert r.ephemeral and "claim" in r.text
    replies = core.command("g", "u2", "withdraw")
    assert replies[0].ephemeral and "withdrawn" in replies[0].text
    assert core.store.load_request("g", "claim-1")["status"] == "withdrawn"
    assert core.store.load_pool("g").claims == {}
    [r] = core.command("g", "u2", "pregen", name="Mira")
    assert "Mira wakes" in r.text
    [r] = core.command("g", "u2", "withdraw")
    assert r.ephemeral and "no claim" in r.text


# --- Task 5: approve and deny -------------------------------------------------------------------

def _claim(core, name="Mei", of="Kaito"):
    core.command("g", "u1", "pregen", name="Kaito")
    core.command("g", "u2", "sibling", name=name, of=of)


def test_approve_builds_the_sibling(core):
    _claim(core)
    edit, dm = core.button("g", "a1", "isekai:approve:g:claim-1", is_admin=True)
    assert edit.edit and edit.buttons == () and edit.text.endswith("\n✅ Approved by <@a1>.")
    assert dm.dm == "u2"
    assert dm.text.startswith("The goddess agrees: Mei is Kaito's sibling and carries Heart's Exchange. Check /status.")
    mei = core.store.character_of("g", "u2")
    kaito = core.store.character_of("g", "u1")
    assert mei.name == "Mei" and mei.gift_id == kaito.gift_id
    pool = core.store.load_pool("g")
    assert pool.holders_of(kaito.gift_id) == ("Kaito", "Mei")
    assert "🩸 Family quest, shared with Kaito:" in dm.text           # Heart's Exchange is Rank S
    assert core.store.load_request("g", "claim-1")["status"] == "approved"
    [card, words] = core.command("g", "u2", "status")
    assert "STATUS · Mei" in card.alt and "Heart's Exchange" in words.text


def test_no_family_quest_below_rank_a(core):
    from dataclasses import replace

    from isekai_dm.bot.pregens import build_pregen
    from isekai_dm.gifts.library import find
    g = find("Ember Veins")
    core.store.save_character("g", "u1", replace(build_pregen(core.srd, "kaito"), gift_id=g.id))
    pool = core.store.load_pool("g")
    pool.holders[g.id] = ["Kaito"]
    core.store.save_pool("g", pool)
    core.command("g", "u2", "sibling", name="Mei", of="Kaito")
    _edit, dm = core.button("g", "a1", "isekai:approve:g:claim-1", is_admin=True)
    assert "Family quest" not in dm.text


def test_deny_frees_the_player(core):
    _claim(core)
    edit, dm = core.button("g", "a1", "isekai:deny:g:claim-1", is_admin=True)
    assert edit.edit and edit.text.endswith("\n❌ Denied by <@a1>.")
    assert dm.dm == "u2" and dm.text == "The goddess denies the claim. Take three offers with /character pregen."
    assert core.store.character_of("g", "u2") is None
    [r] = core.command("g", "u2", "pregen", name="Mei")
    assert "Mei wakes" in r.text


def test_presses_are_checked_every_time(core):
    _claim(core)
    [r] = core.button("g", "u5", "isekai:approve:g:claim-1", is_admin=False)
    assert r.ephemeral and "isekai-admin role" in r.text
    assert core.store.load_request("g", "claim-1")["status"] == "pending"
    core.button("g", "a1", "isekai:approve:g:claim-1", is_admin=True)
    replies = core.button("g", "a2", "isekai:deny:g:claim-1", is_admin=True)
    assert replies[-1].ephemeral and replies[-1].text == "That claim was already settled: Approved by <@a1>."
    assert core.store.character_of("g", "u2").name == "Mei"
    [r] = core.button("g", "a1", "isekai:approve:g:claim-9", is_admin=True)
    assert r.ephemeral and "no longer exists" in r.text
    [r] = core.button("other", "a1", "isekai:approve:g:claim-1", is_admin=True)
    assert r.ephemeral and "another server" in r.text


def test_the_cap_and_the_name_are_checked_again_at_approval(core):
    _claim(core)
    pool = core.store.load_pool("g")
    pool.holders[pool.gift_of("Kaito")] += ["Aiko", "Ren"]
    core.store.save_pool("g", pool)
    [r] = core.button("g", "a1", "isekai:approve:g:claim-1", is_admin=True)
    assert r.ephemeral and "3 living members" in r.text
    assert core.store.load_request("g", "claim-1")["status"] == "pending"


def test_admin_claims_lists_open_requests(core):
    [r] = core.command("g", "a1", "admin_claims", is_admin=True)
    assert r.text == "No open claims."
    _claim(core)
    [r] = core.command("g", "a1", "admin_claims", is_admin=True)
    assert r.ephemeral and r.text.startswith("🩸 Sibling claim: <@u2>") and len(r.buttons) == 2


# --- Task 7: settled requests update ---------------------------------------------------------------

def test_withdraw_updates_the_posted_request(core):
    _claim(core)
    core.request_posted("g", "claim-1", "m77")
    _private, edit = core.command("g", "u2", "withdraw")
    assert edit.admin and edit.message_id == "m77" and edit.buttons == ()
    assert edit.text.endswith("\n↩️ Withdrawn by the player.")


def test_a_press_after_withdrawal_shows_it(core):
    _claim(core)
    core.command("g", "u2", "withdraw")
    edit, note = core.button("g", "a1", "isekai:approve:g:claim-1", is_admin=True)
    assert edit.edit and edit.text.endswith("↩️ Withdrawn by the player.")
    assert note.ephemeral and note.text == "That claim was already settled: Withdrawn by the player."
    assert core.store.character_of("g", "u2") is None


def test_withdraw_before_posting_has_nothing_to_edit(core):
    _claim(core)
    replies = core.command("g", "u2", "withdraw")
    assert len(replies) == 1


def test_the_quest_line():
    from isekai_dm.bot.admin import record_spend, spend_text
    store, now = SqliteStore(), 1_800_000_000.0
    record_spend(store, "g", "ai", 50, "dm turn Lanterns", now)
    assert "quests" not in spend_text(store, "g", Settings(), now)
    for cents, note in ((3, "quest board ❖0"), (10, "dm turn ❖12"), (4, "fight round ❖12"), (1, "fight plan ❖12"),
                        (2, "wrap-up ❖12"), (5, "fight round ⚔3")):
        record_spend(store, "g", "ai", cents, note, now)
    record_spend(store, "g", "image", 4, "scene ❖12", now)
    text = spend_text(store, "g", Settings(), now)
    assert "🤖 AI: $0.75 of $20.00 (7 calls)" in text and "of which quests: $0.20 (5 calls)" in text
