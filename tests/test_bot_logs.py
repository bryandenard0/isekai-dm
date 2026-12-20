import logging
import random

from isekai_dm.bot.config import Settings
from isekai_dm.bot.logs import HEARTBEAT_EVERY, Heartbeat, setup_logging
from isekai_dm.cli import main

T = 1_799_611_200.0          # 2027-01-10 20:00 UTC


def test_log_lines_go_to_stdout(capsys):
    setup_logging("INFO", clock=lambda: T)
    logging.getLogger("isekai_dm.bot.core").info("Session started")
    logging.getLogger("isekai_dm.bot.core").debug("hidden")
    out = capsys.readouterr().out
    assert out == "2027-01-10T20:00:00Z INFO isekai_dm.bot.core Session started\n"


def test_heartbeat(tmp_path):
    hb = Heartbeat(str(tmp_path / "hb"))
    assert not hb.fresh(T, 300)
    hb.beat(T)
    assert hb.fresh(T + 299, 300) and not hb.fresh(T + 301, 300)


def test_the_scheduler_beats_and_logs_every_5_minutes(tmp_path, caplog):
    from isekai_dm.bot.core import BotCore
    from isekai_dm.bot.store import SqliteStore
    from isekai_dm.srd import load_srd
    now = [T]
    core = BotCore(SqliteStore(), load_srd(), Settings(heartbeat_file=str(tmp_path / "hb")), clock=lambda: now[0],
                   rng=random.Random(1))
    with caplog.at_level(logging.INFO, logger="isekai_dm.bot.core"):
        core.due(["g"])
        now[0] += 60
        core.due(["g"])
        now[0] += HEARTBEAT_EVERY
        core.due(["g"])
    assert [r.message for r in caplog.records].count("heartbeat") == 2
    assert Heartbeat(str(tmp_path / "hb")).fresh(now[0], 1)


def test_health_command(tmp_path, monkeypatch, capsys):
    path = tmp_path / "hb"
    monkeypatch.setenv("HEARTBEAT_FILE", str(path))
    assert main(["health"]) == 1
    assert "No heartbeat" in capsys.readouterr().out
    import time
    Heartbeat(str(path)).beat(time.time() - 1000)
    assert main(["health"]) == 1
    assert "stale" in capsys.readouterr().out
    Heartbeat(str(path)).beat(time.time())
    assert main(["health"]) == 0


def test_settings_still_hide_secrets():
    s = Settings(discord_token="tok-123", anthropic_api_key="key-456")
    assert "tok-123" not in repr(s) and "key-456" not in repr(s)
