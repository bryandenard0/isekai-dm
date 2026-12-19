from pathlib import Path

import pytest

from isekai_dm.bot.config import MissingToken, Settings

ROOT = Path(__file__).resolve().parents[1]


def test_settings_from_env():
    s = Settings.from_env({"DISCORD_TOKEN": "abc"})
    assert s.discord_token == "abc"
    assert (s.batch_seconds, s.batch_max_seconds, s.pause_minutes) == (4, 12, 30)
    assert s.database_url == "sqlite:///isekai.db" and s.adventures_channel == "adventures"
    s = Settings.from_env({"BATCH_SECONDS": "2", "DATABASE_URL": "postgresql://x/y", "ADVENTURES_CHANNEL": "quests"})
    assert s.batch_seconds == 2 and s.database_url == "postgresql://x/y" and s.adventures_channel == "quests"


def test_missing_token_message():
    with pytest.raises(MissingToken, match=r"Set DISCORD_TOKEN \(see .env.example\)."):
        Settings.from_env({}).require_token()


def test_env_example_has_no_values():
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assert any(line.startswith("DISCORD_TOKEN=") for line in lines)
    for line in lines:
        assert not line.strip() or line.startswith("#") or line.endswith("="), line
    assert ".env" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()


# --- Task 3: ready-made characters --------------------------------------------------------------

def test_pregen_builds_each(srd):
    from isekai_dm.bot.pregens import PREGENS, build_pregen
    from isekai_dm.present.status import render_status
    assert sorted(PREGENS) == ["goro", "kaito", "mei", "mira", "rin", "sora"]
    for key in PREGENS:
        ch = build_pregen(srd, key)
        assert ch.name.lower() == key and ch.level == 1
        assert "STATUS" in render_status(srd, ch)
    assert build_pregen(srd, "rin").prepared_spells


def test_pregen_takes_a_gift_from_the_pool(srd):
    import random

    from isekai_dm.bot.pregens import take_pregen
    from isekai_dm.bot.store import SqliteStore
    from isekai_dm.gifts.parts import RANKS
    store = SqliteStore()
    ch, offers = take_pregen(srd, store, "s1", "u1", "Kaito", random.Random(1))
    assert len(offers) == 3
    best = max(offers, key=lambda g: RANKS.index(g.rank))
    assert ch.gift_id == best.id
    assert store.character_of("s1", "u1") == ch
    pool = store.load_pool("s1")
    assert pool.gift_of("Kaito") == best.id and pool.offers == {}


def test_one_character_per_player(srd):
    import random

    from isekai_dm.bot import BotError
    from isekai_dm.bot.pregens import take_pregen
    from isekai_dm.bot.store import SqliteStore
    store = SqliteStore()
    take_pregen(srd, store, "s1", "u1", "kaito", random.Random(1))
    with pytest.raises(BotError, match="already play Kaito"):
        take_pregen(srd, store, "s1", "u1", "mira", random.Random(2))
    with pytest.raises(BotError, match="Kaito is already played"):
        take_pregen(srd, store, "s1", "u2", "Kaito", random.Random(3))
    with pytest.raises(BotError, match="Choose one of: Goro, Kaito, Mei, Mira, Rin, Sora"):
        take_pregen(srd, store, "s1", "u2", "Bob", random.Random(3))
    take_pregen(srd, store, "s2", "u2", "Kaito", random.Random(4))  # another server is another world
