"""Settings, read once from environment variables.

Why environment variables: the same code runs on a laptop and on a server,
and only the environment differs. Secrets never live in the code or in git.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


def load_dotenv(path: str = ".env") -> None:
    """Read KEY=VALUE lines from a .env file into the environment.

    A variable that is already set wins, so a server's real environment is
    never overridden by a stray file. The .env file is git-ignored.
    """
    file = Path(path)
    if not file.is_file():
        return
    for line in file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return int(raw) if raw else default


@dataclass(frozen=True)
class Settings:
    # Where verdicts, keys and access requests are stored.
    # SQLite needs no setup; set a postgresql+psycopg:// URL in production.
    database_url: str
    # May the API fetch a URL itself when the caller sends no content?
    allow_fetch: bool
    fetch_timeout_s: float
    fetch_max_bytes: int
    # Largest request body the API accepts.
    max_body_bytes: int
    # Requests per minute for a key that has no limit of its own.
    default_rate_per_min: int
    # Requests per minute per IP address on the public demo endpoint.
    demo_rate_per_min: int
    demo_max_chars: int
    # Characters of page text kept with each logged verdict. 0 keeps none.
    log_preview_chars: int
    # Trust X-Forwarded-For only when a reverse proxy we control sets it.
    trust_proxy: bool
    # Optional JSON file that replaces the built-in trusted source list.
    trust_file: str | None
    # Postgres schema the tables live in. Empty means the default schema.
    # On Supabase a schema of our own keeps the tables out of the public Data API.
    db_schema: str | None
    # True when a transaction pooler (Supabase's port 6543) sits in front of Postgres.
    db_transaction_pooler: bool


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    load_dotenv()
    return Settings(
        database_url=os.environ.get("GIMI_DATABASE_URL", "sqlite:///gimi.db"),
        allow_fetch=_bool("GIMI_ALLOW_FETCH", True),
        fetch_timeout_s=float(os.environ.get("GIMI_FETCH_TIMEOUT_S", "4")),
        fetch_max_bytes=_int("GIMI_FETCH_MAX_BYTES", 2_000_000),
        max_body_bytes=_int("GIMI_MAX_BODY_BYTES", 1_500_000),
        default_rate_per_min=_int("GIMI_DEFAULT_RATE_PER_MIN", 120),
        demo_rate_per_min=_int("GIMI_DEMO_RATE_PER_MIN", 10),
        demo_max_chars=_int("GIMI_DEMO_MAX_CHARS", 20_000),
        log_preview_chars=_int("GIMI_LOG_PREVIEW_CHARS", 280),
        trust_proxy=_bool("GIMI_TRUST_PROXY", False),
        trust_file=os.environ.get("GIMI_TRUST_FILE") or None,
        db_schema=os.environ.get("GIMI_DB_SCHEMA") or None,
        db_transaction_pooler=_bool("GIMI_DB_TRANSACTION_POOLER", False),
    )
