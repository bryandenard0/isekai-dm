import gzip
import io
import json
import random

import pytest

from isekai_dm.bot.backup import VERSION, BackupError, backup_to, export_all, import_all, restore_from
from isekai_dm.bot.store import TABLES, SqliteStore
from isekai_dm.cli import main

T = 1_799_611_200.0


@pytest.fixture(scope="module")
def evening():
    """A store after the tournament dry run's scenes: every kind of record."""
    from isekai_dm.bot.admin import record_spend
    from isekai_dm.bot.config import Settings
    from isekai_dm.bot.core import BotCore
    from isekai_dm.cli_bot import SERVER, THREAD, DemoClock, TournamentClient
    from isekai_dm.srd import load_srd
    clock = DemoClock()
    clock.now = T
    core = BotCore(SqliteStore(), load_srd(), Settings(), clock=clock, rng=random.Random(1), client=TournamentClient())
    for p, n in (("u1", "Kaito"), ("u2", "Mira")):
        core.command(SERVER, p, "pregen", name=n)
    core.command(SERVER, "u1", "party_create", name="Lanterns")
    core.thread_created(SERVER, "Lanterns", THREAD)
    core.command(SERVER, "u1", "party_invite", invitee="u2")
    core.command(SERVER, "u2", "party_join", name="Lanterns")
    core.command(SERVER, "u2", "here")
    core.command(SERVER, "u1", "session_start")
    clock.now += 5
    core.tick([SERVER])
    record_spend(core.store, SERVER, "ai", 3, "a turn", clock.now)
    return core.store


def test_export_holds_every_table(evening):
    data = export_all(evening, T)
    assert data["version"] == VERSION and data["at"] == "2027-01-10T20-00-00Z"
    assert set(data["tables"]) == set(TABLES)
    assert data["tables"]["characters"]["rows"] and data["tables"]["party_log"]["rows"]
    json.dumps(data)                                   # plain JSON


def test_a_round_trip_reproduces_every_row(evening):
    copy = SqliteStore()
    rows = import_all(copy, export_all(evening, T))
    assert rows == sum(len(t["rows"]) for t in export_all(evening, T)["tables"].values())
    assert export_all(copy, T) == export_all(evening, T)
    copy.append_log("demo-server", "Lanterns", T, "note", "bot", "after the restore")   # ids carry on
    assert len(copy.read_log("demo-server", "Lanterns")) == len(evening.read_log("demo-server", "Lanterns")) + 1


def test_a_full_store_needs_replace(evening):
    copy = SqliteStore()
    import_all(copy, export_all(evening, T))
    with pytest.raises(BackupError, match="isn't empty"):
        import_all(copy, export_all(evening, T))
    import_all(copy, export_all(evening, T), replace=True)
    assert export_all(copy, T) == export_all(evening, T)


def test_unknown_versions_and_tables_are_refused(evening):
    data = export_all(evening, T)
    with pytest.raises(BackupError, match="version 2"):
        import_all(SqliteStore(), {**data, "version": 2})
    with pytest.raises(BackupError, match="dragons"):
        import_all(SqliteStore(), {**data, "tables": {**data["tables"], "dragons": {"columns": [], "rows": []}}})


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, **kw):
        assert kw["ServerSideEncryption"] == "AES256"
        self.objects[(Bucket, Key)] = Body

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[(Bucket, Key)])}


def test_s3_round_trip(evening):
    s3 = FakeS3()
    where = backup_to(evening, "s3://isekai-backups/nightly/", T, s3=s3)
    assert where == "s3://isekai-backups/nightly/isekai-2027-01-10T20-00-00Z.json.gz"
    assert json.loads(gzip.decompress(s3.objects[("isekai-backups", "nightly/isekai-2027-01-10T20-00-00Z.json.gz")]))
    copy = SqliteStore()
    restore_from(copy, where, s3=s3)
    assert export_all(copy, T) == export_all(evening, T)


def test_not_a_backup(tmp_path):
    bad = tmp_path / "x.json.gz"
    bad.write_bytes(b"hello")
    with pytest.raises(BackupError, match="isn't a backup"):
        restore_from(SqliteStore(), str(bad))


def test_the_commands_round_trip_a_sqlite_file(evening, tmp_path, monkeypatch, capsys):
    db = tmp_path / "live.db"
    live = SqliteStore(str(db))
    import_all(live, export_all(evening, T))
    live.close()
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db}")
    assert main(["backup", "--to", str(tmp_path / "backups")]) == 0
    [file] = list((tmp_path / "backups").iterdir())
    fresh = tmp_path / "fresh.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{fresh}")
    assert main(["restore", str(file)]) == 0
    assert "Restored " in capsys.readouterr().out
    assert export_all(SqliteStore(str(fresh)), T) == export_all(evening, T)
    assert main(["restore", str(file)]) == 1            # not empty any more
    assert "isn't empty" in capsys.readouterr().err


def test_a_failed_backup_logs_for_the_alarm(monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", "mysql://nope")
    assert main(["backup", "--to", "unused"]) == 1
    assert " ERROR isekai_dm.backup backup failed: " in capsys.readouterr().out
