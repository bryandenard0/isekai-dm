"""Where players' portraits are kept: a folder, or S3 beside the backups. A picture that can't be read is simply not
there: the board falls back to initials, and no fight waits for S3."""
from __future__ import annotations

import logging
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

MEMORY = 64                    # pictures held in memory
RETRY_SECONDS = 600            # after a failed read, how long S3 is left alone
SAFE = re.compile(r"[\w-]+")
log = logging.getLogger(__name__)


class GalleryError(RuntimeError):
    """A picture couldn't be saved or deleted."""


class _Files(Protocol):
    def put(self, key: str, png: bytes) -> None: ...
    def get(self, key: str) -> bytes | None: ...
    def drop(self, key: str) -> None: ...


class _Folder:
    def __init__(self, path: str) -> None:
        self._path = Path(path)

    def put(self, key: str, png: bytes) -> None:
        path = self._path / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(png)

    def get(self, key: str) -> bytes | None:
        path = self._path / key
        return path.read_bytes() if path.exists() else None

    def drop(self, key: str) -> None:
        (self._path / key).unlink(missing_ok=True)


class _S3:
    def __init__(self, bucket: str, prefix: str, client) -> None:
        self._bucket, self._prefix, self._s3 = bucket, prefix, client

    def _at(self, key: str) -> dict:
        return {"Bucket": self._bucket, "Key": self._prefix + key}

    def put(self, key: str, png: bytes) -> None:
        self._s3.put_object(**self._at(key), Body=png, ContentType="image/png", ServerSideEncryption="AES256")

    def get(self, key: str) -> bytes | None:
        try:
            return self._s3.get_object(**self._at(key))["Body"].read()
        except Exception as e:
            if (getattr(e, "response", None) or {}).get("Error", {}).get("Code") == "NoSuchKey":
                return None
            raise

    def drop(self, key: str) -> None:
        self._s3.delete_object(**self._at(key))


class Gallery:
    def __init__(self, files: _Files, clock: Callable[[], float] = time.monotonic) -> None:
        self._files, self._clock = files, clock
        self._held: OrderedDict[str, bytes] = OrderedDict()
        self._down_until: float | None = None
        self._lock = threading.Lock()          # the painter's thread, the DM's and the event loop all come here

    @staticmethod
    def _key(server: str, picture_id: str) -> str:
        for part in (server, picture_id):
            if not SAFE.fullmatch(part):
                raise ValueError(f"Not a picture's name: {part!r}")
        return f"{server}/{picture_id}.png"

    def _hold(self, key: str, png: bytes) -> None:
        with self._lock:
            self._held[key] = png
            self._held.move_to_end(key)
            while len(self._held) > MEMORY:
                self._held.popitem(last=False)

    def save(self, server: str, picture_id: str, png: bytes) -> None:
        key = self._key(server, picture_id)
        try:
            self._files.put(key, png)
        except Exception as e:
            raise GalleryError(f"The picture couldn't be saved: {type(e).__name__}.") from e
        self._hold(key, png)

    def load(self, server: str, picture_id: str) -> bytes | None:
        """The picture, or None when it's missing or can't be read just now."""
        key = self._key(server, picture_id)
        with self._lock:
            if key in self._held:
                self._held.move_to_end(key)
                return self._held[key]
            if self._down_until is not None and self._clock() < self._down_until:
                return None
        try:
            png = self._files.get(key)
        except Exception as e:  # noqa: BLE001 -- as above
            log.warning("Portraits can't be read (%s); trying again in %d minutes.", type(e).__name__,
                        RETRY_SECONDS // 60)
            self._down_until = self._clock() + RETRY_SECONDS
            return None
        self._down_until = None
        if png is not None:
            self._hold(key, png)
        return png

    def delete(self, server: str, picture_id: str) -> None:
        """Gone, or already gone."""
        key = self._key(server, picture_id)
        try:
            self._files.drop(key)
        except Exception as e:
            raise GalleryError(f"The picture couldn't be deleted: {type(e).__name__}.") from e
        with self._lock:
            self._held.pop(key, None)


def _boto3_s3():
    import boto3  # the `aws` extra; only needed for an s3:// ART_URL
    from botocore.config import Config

    from isekai_dm.bot.config import aws_region
    return boto3.client("s3", region_name=aws_region(), config=Config(
        connect_timeout=2, read_timeout=3, retries={"total_max_attempts": 2, "mode": "standard"}))


def open_gallery(url: str, s3=None, clock: Callable[[], float] = time.monotonic) -> Gallery:
    """A folder, or s3://bucket/prefix/."""
    if not url.startswith("s3://"):
        return Gallery(_Folder(url), clock)
    bucket, _, prefix = url.removeprefix("s3://").partition("/")
    if not bucket:
        raise ValueError(f"Not an S3 location: {url}")
    prefix = f"{prefix.strip('/')}/" if prefix.strip("/") else ""
    return Gallery(_S3(bucket, prefix, s3 or _boto3_s3()), clock)
