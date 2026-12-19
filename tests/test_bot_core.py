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
