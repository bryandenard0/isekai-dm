"""Bot settings, read from the environment, a local .env file, or SSM Parameter Store."""
from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field


class MissingToken(RuntimeError):
    pass


class SettingsError(RuntimeError):
    """Settings couldn't be read (never carries a setting's value)."""


@dataclass(frozen=True)
class Settings:
    discord_token: str = field(default="", repr=False)
    database_url: str = field(default="sqlite:///isekai.db", repr=False)
    adventures_channel: str = "adventures"
    void_channel: str = ""           # where White Void threads open; empty means the adventures channel
    party_finder_channel: str = "party-finder"
    quest_channel: str = "adventurers-guild"
    welcome_channel: str = "welcome-to-aetheris"
    faq_channel: str = "faq"
    commands_channel: str = "commands"
    tickets_channel: str = "tickets"
    tavern_channel: str = "the-tavern"       # only talk: no commands there
    patch_notes_channel: str = "patch-notes"
    adventurer_role: str = "Adventurer"      # what the welcome's button gives; behind a closed door it opens the rest
    batch_seconds: float = 4
    batch_max_seconds: float = 12
    pause_minutes: float = 30
    admin_role: str = "isekai-admin"
    admin_channel: str = "isekai-admin"
    ai_cap_usd: float = 20
    image_cap_usd: float = 5
    anthropic_api_key: str = field(default="", repr=False)
    openai_api_key: str = field(default="", repr=False)      # the artist; without it there are no new portraits
    image_model: str = "gpt-image-2.5-flare"
    image_quality: str = "medium"
    art_url: str = "art"             # where portraits are kept: a folder, or s3://bucket/prefix/
    world_primer: str = "lore/aetheris.md"
    senpai_file: str = "lore/senpai.md"
    welcome_file: str = "lore/welcome.md"
    faq_file: str = "lore/faq.md"
    patch_notes_file: str = "lore/patch-notes.md"
    dm_model: str = "claude-sonnet-5-5"
    helper_model: str = "claude-haiku-5-5"
    dm_effort: str = "low"
    dm_max_tokens: int = 1500
    session_token_budget: int = 1_000_000
    quest_token_budget: int = 700_000      # a quest's, in place of the session's
    raid_token_budget: int = 1_000_000     # a raid's
    dm_log_lines: int = 40
    bible_max_chars: int = 12_000
    log_level: str = "INFO"
    heartbeat_file: str = ""
    backup_url: str = ""

    @property
    def void_home(self) -> str:
        """The channel the White Void's private threads open in."""
        return self.void_channel or self.adventures_channel

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        d = cls()
        return cls(
            discord_token=env.get("DISCORD_TOKEN", "").strip(),
            database_url=env.get("DATABASE_URL", "").strip() or d.database_url,
            adventures_channel=env.get("ADVENTURES_CHANNEL", "").strip() or d.adventures_channel,
            void_channel=env.get("VOID_CHANNEL", "").strip(),
            party_finder_channel=env.get("PARTY_FINDER_CHANNEL", "").strip() or d.party_finder_channel,
            quest_channel=env.get("QUEST_CHANNEL", "").strip() or d.quest_channel,
            welcome_channel=env.get("WELCOME_CHANNEL", "").strip() or d.welcome_channel,
            faq_channel=env.get("FAQ_CHANNEL", "").strip() or d.faq_channel,
            commands_channel=env.get("COMMANDS_CHANNEL", "").strip() or d.commands_channel,
            tickets_channel=env.get("TICKETS_CHANNEL", "").strip() or d.tickets_channel,
            tavern_channel=env.get("TAVERN_CHANNEL", "").strip() or d.tavern_channel,
            patch_notes_channel=env.get("PATCH_NOTES_CHANNEL", "").strip() or d.patch_notes_channel,
            adventurer_role=env.get("ADVENTURER_ROLE", "").strip() or d.adventurer_role,
            batch_seconds=float(env.get("BATCH_SECONDS") or d.batch_seconds),
            batch_max_seconds=float(env.get("BATCH_MAX_SECONDS") or d.batch_max_seconds),
            pause_minutes=float(env.get("PAUSE_MINUTES") or d.pause_minutes),
            admin_role=env.get("ADMIN_ROLE", "").strip() or d.admin_role,
            admin_channel=env.get("ADMIN_CHANNEL", "").strip() or d.admin_channel,
            ai_cap_usd=float(env.get("MONTHLY_AI_CAP_USD") or d.ai_cap_usd),
            image_cap_usd=float(env.get("MONTHLY_IMAGE_CAP_USD") or d.image_cap_usd),
            anthropic_api_key=env.get("ANTHROPIC_API_KEY", "").strip(),
            openai_api_key=env.get("OPENAI_API_KEY", "").strip(),
            image_model=env.get("IMAGE_MODEL", "").strip() or d.image_model,
            image_quality=env.get("IMAGE_QUALITY", "").strip().lower() or d.image_quality,
            art_url=env.get("ART_URL", "").strip() or d.art_url,
            world_primer=env.get("WORLD_PRIMER", "").strip() or d.world_primer,
            senpai_file=env.get("SENPAI_FILE", "").strip() or d.senpai_file,
            welcome_file=env.get("WELCOME_FILE", "").strip() or d.welcome_file,
            faq_file=env.get("FAQ_FILE", "").strip() or d.faq_file,
            patch_notes_file=env.get("PATCH_NOTES_FILE", "").strip() or d.patch_notes_file,
            dm_model=env.get("DM_MODEL", "").strip() or d.dm_model,
            helper_model=env.get("HELPER_MODEL", "").strip() or d.helper_model,
            dm_effort=env.get("DM_EFFORT", "").strip() or d.dm_effort,
            dm_max_tokens=int(env.get("DM_MAX_TOKENS") or d.dm_max_tokens),
            session_token_budget=int(env.get("SESSION_TOKEN_BUDGET") or d.session_token_budget),
            quest_token_budget=int(env.get("QUEST_TOKEN_BUDGET") or d.quest_token_budget),
            raid_token_budget=int(env.get("RAID_TOKEN_BUDGET") or d.raid_token_budget),
            dm_log_lines=int(env.get("DM_LOG_LINES") or d.dm_log_lines),
            bible_max_chars=int(env.get("BIBLE_MAX_CHARS") or d.bible_max_chars),
            log_level=env.get("LOG_LEVEL", "").strip().upper() or d.log_level,
            heartbeat_file=env.get("HEARTBEAT_FILE", "").strip(),
            backup_url=env.get("BACKUP_URL", "").strip(),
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


PLACEHOLDER = "set-me"         # what Terraform creates each secret with; never a real value


def ssm_values(prefix: str, client) -> dict[str, str]:
    """Every parameter directly under `prefix`, decrypted, keyed by the last part of its name."""
    out: dict[str, str] = {}
    args = {"Path": prefix.rstrip("/"), "Recursive": False, "WithDecryption": True}
    while True:
        page = client.get_parameters_by_path(**args)
        for p in page.get("Parameters", []):
            out[p["Name"].rsplit("/", 1)[-1]] = p["Value"]
        if not page.get("NextToken"):
            return out
        args["NextToken"] = page["NextToken"]


def aws_region(env: Mapping[str, str] | None = None) -> str | None:
    """The AWS region from AWS_REGION (what the server sets) or AWS_DEFAULT_REGION. boto3 reads only the second, so
    every client is given this explicitly."""
    env = os.environ if env is None else env
    return env.get("AWS_REGION") or env.get("AWS_DEFAULT_REGION") or None


def _boto3_ssm():
    import boto3  # the `aws` extra; only needed when SSM_PREFIX is set
    return boto3.client("ssm", region_name=aws_region())


def load_settings(env: Mapping[str, str] | None = None, dotenv: Mapping[str, str] | None = None,
                  ssm_client: Callable[[], object] = _boto3_ssm) -> Settings:
    """The environment, over SSM Parameter Store (when SSM_PREFIX is set), over the local .env file. An empty value
    doesn't count. Without DATABASE_URL, a DB_PASSWORD builds the URL for the Postgres container."""
    from urllib.parse import quote
    env = os.environ if env is None else env
    dotenv = load_dotenv() if dotenv is None else dotenv
    merged = {k: v for k, v in dotenv.items() if v.strip()}
    prefix = (env.get("SSM_PREFIX") or merged.get("SSM_PREFIX") or "").strip()
    if prefix:
        try:
            merged.update({k: v for k, v in ssm_values(prefix, ssm_client()).items()
                           if v.strip() and v.strip() != PLACEHOLDER})
        except Exception as e:  # noqa: BLE001 -- boto3's errors, a missing extra, no credentials: all fatal here
            code = (getattr(e, "response", None) or {}).get("Error", {}).get("Code") or type(e).__name__
            raise SettingsError(f"Couldn't read settings from SSM under {prefix}: {code}") from None
    merged.update({k: v for k, v in env.items() if v.strip()})
    if not merged.get("DATABASE_URL") and merged.get("DB_PASSWORD"):
        merged["DATABASE_URL"] = f"postgresql://isekai:{quote(merged['DB_PASSWORD'], safe='')}@db:5432/isekai"
    if prefix and not merged.get("DATABASE_URL"):
        raise SettingsError(f"On AWS the database is Postgres: put DB_PASSWORD under {prefix} (see the runbook).")
    return Settings.from_env(merged)
