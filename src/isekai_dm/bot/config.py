"""Bot settings, read from the environment (a local .env file; SSM Parameter Store comes in Plan 9)."""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass


class MissingToken(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    discord_token: str = ""
    database_url: str = "sqlite:///isekai.db"
    adventures_channel: str = "adventures"
    batch_seconds: float = 4
    batch_max_seconds: float = 12
    pause_minutes: float = 30

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        d = cls()
        return cls(
            discord_token=env.get("DISCORD_TOKEN", "").strip(),
            database_url=env.get("DATABASE_URL", "").strip() or d.database_url,
            adventures_channel=env.get("ADVENTURES_CHANNEL", "").strip() or d.adventures_channel,
            batch_seconds=float(env.get("BATCH_SECONDS") or d.batch_seconds),
            batch_max_seconds=float(env.get("BATCH_MAX_SECONDS") or d.batch_max_seconds),
            pause_minutes=float(env.get("PAUSE_MINUTES") or d.pause_minutes),
        )

    def require_token(self) -> str:
        if not self.discord_token:
            raise MissingToken("Set DISCORD_TOKEN (see .env.example).")
        return self.discord_token


def load_dotenv(path: str = ".env") -> dict[str, str]:
    """KEY=value lines from a local .env file (no quotes or expansion), or {} if there is none."""
    out: dict[str, str] = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    out[key.strip()] = value.strip()
    except FileNotFoundError:
        pass
    return out
