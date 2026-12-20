"""Backups: every table as JSON, gzipped, to a folder or to S3, and back. Engine-independent: a SQLite backup
restores into Postgres and the other way round."""
from __future__ import annotations

import gzip
import json
import logging
import time
from pathlib import Path

from isekai_dm.bot.store import TABLES

VERSION = 1
log = logging.getLogger(__name__)


class BackupError(RuntimeError):
    pass


def _stamp(now: float) -> str:
    return time.strftime("%Y-%m-%dT%H-%M-%SZ", time.gmtime(now))


def export_all(store, now: float) -> dict:
    tables = {}
    for table in TABLES:
        columns, rows = store.all_rows(table)
        tables[table] = {"columns": columns, "rows": rows}
    return {"version": VERSION, "at": _stamp(now), "tables": tables}


def import_all(store, data: dict, replace: bool = False) -> int:
    """Load a backup into the store; returns the number of rows. Refuses a non-empty store unless `replace`."""
    if data.get("version") != VERSION:
        raise BackupError(f"This backup is version {data.get('version')}; this bot reads version {VERSION}.")
    unknown = set(data.get("tables", {})) - set(TABLES)
    if unknown:
        raise BackupError(f"This backup has tables this bot doesn't know: {', '.join(sorted(unknown))}.")
    if not store.is_empty():
        if not replace:
            raise BackupError("The database isn't empty. Restore with --replace to overwrite it.")
        store.wipe()
    count = 0
    for table in TABLES:
        part = data["tables"].get(table)
        if part:
            store.put_rows(table, part["columns"], part["rows"])
            count += len(part["rows"])
    return count


def _split_s3(url: str) -> tuple[str, str]:
    bucket, _, key = url.removeprefix("s3://").partition("/")
    if not bucket:
        raise BackupError(f"Not an S3 location: {url}")
    return bucket, key


def backup_to(store, url: str, now: float, s3=None) -> str:
    """Write a backup into a folder or an s3://bucket/prefix/; returns where it went."""
    body = gzip.compress(json.dumps(export_all(store, now), separators=(",", ":")).encode("utf-8"))
    name = f"isekai-{_stamp(now)}.json.gz"
    if url.startswith("s3://"):
        bucket, prefix = _split_s3(url)
        key = f"{prefix.rstrip('/')}/{name}" if prefix.strip("/") else name
        s3.put_object(Bucket=bucket, Key=key, Body=body, ContentType="application/gzip",
                      ServerSideEncryption="AES256")
        return f"s3://{bucket}/{key}"
    folder = Path(url)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(body)
    return str(folder / name)


def restore_from(store, url: str, s3=None, replace: bool = False) -> int:
    """Read one backup file (a path or an s3:// key) into the store; returns the number of rows."""
    if url.startswith("s3://"):
        bucket, key = _split_s3(url)
        body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    else:
        body = Path(url).read_bytes()
    try:
        data = json.loads(gzip.decompress(body))
    except (OSError, ValueError) as e:
        raise BackupError(f"That isn't a backup file: {e}") from None
    return import_all(store, data, replace=replace)
