"""Logging to stdout (Docker sends it on to CloudWatch) and the heartbeat that says the bot is alive."""
from __future__ import annotations

import logging
import sys
import time
from collections.abc import Callable
from pathlib import Path

HEARTBEAT_EVERY = 300          # seconds between `heartbeat` log lines; CloudWatch alarms after 15 minutes without
HEARTBEAT_MAX_AGE = 180        # seconds: older than this, `isekai-dm health` reports the bot as stuck


class _Format(logging.Formatter):
    def __init__(self, clock: Callable[[], float]) -> None:
        super().__init__()
        self.clock = clock

    def format(self, record: logging.LogRecord) -> str:
        at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.clock()))
        line = f"{at} {record.levelname} {record.name} {record.getMessage()}"
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


def setup_logging(level: str = "INFO", clock: Callable[[], float] | None = None) -> None:
    """One line per record on stdout: time (UTC), level, logger, message."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_Format(clock or (lambda: time.time())))
    root = logging.getLogger()
    for old in list(root.handlers):
        root.removeHandler(old)
    root.addHandler(handler)
    root.setLevel(level.upper())
    logging.getLogger("discord").setLevel(max(root.level, logging.INFO))


class Heartbeat:
    """A file holding the time of the scheduler's last tick."""

    def __init__(self, path: str) -> None:
        self.path = Path(path)

    def beat(self, now: float) -> None:
        self.path.write_text(f"{now:.0f}", encoding="utf-8")

    def age(self, now: float) -> float | None:
        try:
            return now - float(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def fresh(self, now: float, max_age: float) -> bool:
        age = self.age(now)
        return age is not None and age <= max_age
