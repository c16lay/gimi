"""Storage: API keys, the verdict log, access requests.

SQLAlchemy Core is used so the same code runs on SQLite (a single file, no
setup, good for a laptop) and on Postgres (production, e.g. Supabase). Only
the GIMI_DATABASE_URL changes.

What is stored about a page: its verdict, its findings, a SHA-256 of the
content and a short preview. The page itself is not stored. Customers' data
feeds are theirs, and many are licensed; keeping copies would be a liability.
"""

from __future__ import annotations

import hashlib
import secrets
from collections import Counter
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

import sqlalchemy as sa
from sqlalchemy.pool import StaticPool

from .config import get_settings
from .schema import ScanResponse

metadata = sa.MetaData(schema=get_settings().db_schema)

api_keys = sa.Table(
    "api_keys",
    metadata,
    sa.Column("id", sa.String(40), primary_key=True),
    sa.Column("name", sa.String(80), nullable=False),
    # The first characters of the key, kept so a person can tell keys apart.
    sa.Column("prefix", sa.String(16), nullable=False),
    # Only a hash of the key is stored. A leaked database does not leak keys.
    sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
    sa.Column("role", sa.String(10), nullable=False, server_default="user"),
    sa.Column("rate_per_min", sa.Integer, nullable=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
)

scans = sa.Table(
    "scans",
    metadata,
    sa.Column("id", sa.String(40), primary_key=True),
    sa.Column("key_id", sa.String(40), nullable=True, index=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
    sa.Column("is_demo", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("source_url", sa.String(2048), nullable=True),
    sa.Column("source_domain", sa.String(255), nullable=True, index=True),
    sa.Column("trust_tier", sa.String(10), nullable=False),
    sa.Column("verdict", sa.String(8), nullable=False, index=True),
    sa.Column("risk", sa.Float, nullable=False),
    sa.Column("latency_ms", sa.Float, nullable=False),
    sa.Column("reasons", sa.JSON, nullable=False),
    sa.Column("findings", sa.JSON, nullable=False),
    sa.Column("claims", sa.JSON, nullable=False),
    sa.Column("content_sha256", sa.String(64), nullable=False),
    sa.Column("preview", sa.String(600), nullable=False, server_default=""),
    sa.Column("policy_version", sa.String(20), nullable=False),
)

access_requests = sa.Table(
    "access_requests",
    metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("email", sa.String(254), nullable=False),
    sa.Column("firm", sa.String(120), nullable=False, server_default=""),
    sa.Column("note", sa.String(1000), nullable=False, server_default=""),
)


@lru_cache(maxsize=1)
def get_engine() -> sa.Engine:
    url = get_settings().database_url
    if url.startswith("sqlite"):
        kwargs: dict[str, Any] = {"connect_args": {"check_same_thread": False}}
        if url in ("sqlite://", "sqlite:///:memory:"):
            # One shared connection, so an in-memory database survives between calls.
            kwargs["poolclass"] = StaticPool
        return sa.create_engine(url, **kwargs)
    kwargs = {"pool_pre_ping": True, "pool_size": 5, "max_overflow": 5}
    if get_settings().db_transaction_pooler:
        # Behind a transaction pooler each statement may land on a different
        # Postgres connection, so the driver must not use prepared statements
        # (they live on one connection). The pool here stays small: the pooler
        # does the real pooling, and a serverless platform runs many instances.
        kwargs.update(
            pool_size=2,
            max_overflow=3,
            pool_recycle=300,
            connect_args={"prepare_threshold": None},
        )
    return sa.create_engine(url, **kwargs)


def init_db() -> None:
    metadata.create_all(get_engine())


def now_utc() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime | None) -> datetime | None:
    """SQLite hands back times without a zone; they were stored as UTC."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def _iso(value: datetime | None) -> str | None:
    value = _aware(value)
    return value.isoformat().replace("+00:00", "Z") if value else None


# --------------------------------------------------------------------- keys


def hash_key(plaintext: str) -> str:
    # Keys are 43 random characters, so a plain fast hash is enough: there is
    # nothing to guess. (Passwords are short and guessable and need a slow hash.)
    return hashlib.sha256(plaintext.encode("utf-8")).hexdigest()


def create_key(name: str, role: str = "user", rate_per_min: int | None = None) -> tuple[dict, str]:
    """Make a key. Returns its record and the key itself, shown this once."""
    plaintext = "gimi_" + secrets.token_urlsafe(32)
    record = {
        "id": "key_" + secrets.token_hex(8),
        "name": name,
        "prefix": plaintext[:10],
        "key_hash": hash_key(plaintext),
        "role": role,
        "rate_per_min": rate_per_min,
        "created_at": now_utc(),
        "revoked_at": None,
    }
    with get_engine().begin() as conn:
        conn.execute(sa.insert(api_keys).values(**record))
    return _public_key(record), plaintext


def _public_key(row: Any) -> dict:
    data = dict(row._mapping) if hasattr(row, "_mapping") else dict(row)
    return {
        "id": data["id"],
        "name": data["name"],
        "prefix": data["prefix"],
        "role": data["role"],
        "rate_per_min": data["rate_per_min"],
        "created_at": _iso(data["created_at"]),
        "revoked_at": _iso(data["revoked_at"]),
    }


def find_key(plaintext: str) -> dict | None:
    with get_engine().connect() as conn:
        row = conn.execute(
            sa.select(api_keys).where(api_keys.c.key_hash == hash_key(plaintext))
        ).first()
    if row is None or row.revoked_at is not None:
        return None
    return _public_key(row)


def list_keys() -> list[dict]:
    with get_engine().connect() as conn:
        rows = conn.execute(sa.select(api_keys).order_by(api_keys.c.created_at.desc())).all()
    return [_public_key(r) for r in rows]


def revoke_key(key_id: str) -> bool:
    with get_engine().begin() as conn:
        result = conn.execute(
            sa.update(api_keys)
            .where(api_keys.c.id == key_id, api_keys.c.revoked_at.is_(None))
            .values(revoked_at=now_utc())
        )
    return result.rowcount > 0


def count_admin_keys() -> int:
    with get_engine().connect() as conn:
        return conn.execute(
            sa.select(sa.func.count())
            .select_from(api_keys)
            .where(api_keys.c.role == "admin", api_keys.c.revoked_at.is_(None))
        ).scalar_one()


# -------------------------------------------------------------------- scans


def log_scan(
    response: ScanResponse, *, key_id: str | None, content: str, preview: str, is_demo: bool = False
) -> None:
    limit = get_settings().log_preview_chars
    with get_engine().begin() as conn:
        conn.execute(
            sa.insert(scans).values(
                id=response.id,
                key_id=key_id,
                created_at=now_utc(),
                is_demo=is_demo,
                source_url=(response.source.url or "")[:2048] or None,
                source_domain=response.source.registrable_domain,
                trust_tier=response.source.trust_tier,
                verdict=response.verdict.value,
                risk=response.risk,
                latency_ms=response.latency_ms.total,
                reasons=response.reasons,
                findings=[f.model_dump() for f in response.findings],
                claims=response.claims,
                content_sha256=hashlib.sha256(content.encode("utf-8", "replace")).hexdigest(),
                preview=preview[: min(limit, 600)] if limit > 0 else "",
                policy_version=response.policy_version,
            )
        )


def _scan_row(row: Any, full: bool = False) -> dict:
    item = {
        "id": row.id,
        "created_at": _iso(row.created_at),
        "key_id": row.key_id,
        "is_demo": bool(row.is_demo),
        "source_url": row.source_url,
        "source_domain": row.source_domain,
        "trust_tier": row.trust_tier,
        "verdict": row.verdict,
        "risk": row.risk,
        "latency_ms": row.latency_ms,
        "reasons": row.reasons,
    }
    if full:
        item.update(
            findings=row.findings,
            claims=row.claims,
            content_sha256=row.content_sha256,
            preview=row.preview,
            policy_version=row.policy_version,
        )
    return item


def _scope(query: sa.Select, key_id: str | None) -> sa.Select:
    """A user key sees its own scans. key_id None (an admin) sees everything."""
    return query if key_id is None else query.where(scans.c.key_id == key_id)


def list_scans(
    *,
    key_id: str | None,
    verdict: str | None = None,
    domain: str | None = None,
    before: datetime | None = None,
    limit: int = 50,
) -> list[dict]:
    query = _scope(sa.select(scans), key_id)
    if verdict:
        query = query.where(scans.c.verdict == verdict)
    if domain:
        # autoescape: a "%" typed by the user is matched literally.
        query = query.where(scans.c.source_domain.contains(domain.lower(), autoescape=True))
    if before:
        query = query.where(scans.c.created_at < before)
    query = query.order_by(scans.c.created_at.desc(), scans.c.id.desc()).limit(limit)
    with get_engine().connect() as conn:
        return [_scan_row(r) for r in conn.execute(query).all()]


def get_scan(scan_id: str, *, key_id: str | None) -> dict | None:
    query = _scope(sa.select(scans).where(scans.c.id == scan_id), key_id)
    with get_engine().connect() as conn:
        row = conn.execute(query).first()
    return _scan_row(row, full=True) if row else None


def count_scans_since(key_id: str, since: datetime) -> int:
    with get_engine().connect() as conn:
        return conn.execute(
            sa.select(sa.func.count())
            .select_from(scans)
            .where(scans.c.key_id == key_id, scans.c.created_at >= since)
        ).scalar_one()


def _percentile(values: list[float], share: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(share * (len(ordered) - 1))))
    return round(ordered[index], 3)


MAX_STATS_ROWS = 50_000


def stats(*, key_id: str | None, days: int) -> dict:
    """Numbers for the dashboard. Computed in Python so SQLite and Postgres agree.

    Reads at most MAX_STATS_ROWS rows. Past that size this should become a
    summary table filled as scans arrive.
    """
    until = now_utc()
    since = until - timedelta(days=days)
    previous_since = since - timedelta(days=days)
    columns = sa.select(
        scans.c.created_at,
        scans.c.verdict,
        scans.c.latency_ms,
        scans.c.reasons,
        scans.c.source_domain,
    )
    query = (
        _scope(columns, key_id)
        .where(scans.c.created_at >= previous_since)
        .order_by(scans.c.created_at.desc())
        .limit(MAX_STATS_ROWS)
    )
    with get_engine().connect() as conn:
        rows = conn.execute(query).all()

    current = [r for r in rows if _aware(r.created_at) >= since]
    previous = [r for r in rows if _aware(r.created_at) < since]

    def stopped(items: list) -> int:
        return sum(1 for r in items if r.verdict in ("HOLD", "BLOCK"))

    by_verdict = Counter(r.verdict for r in current)
    reason_counts: Counter[str] = Counter()
    domain_counts: Counter[str] = Counter()
    for r in current:
        if r.verdict in ("HOLD", "BLOCK"):
            reason_counts.update(r.reasons or [])
            if r.source_domain:
                domain_counts[r.source_domain] += 1

    # Buckets for the chart: hours for one day, days otherwise.
    hourly = days <= 1
    step = timedelta(hours=1) if hourly else timedelta(days=1)
    n_buckets = 24 if hourly else days
    first = until - step * n_buckets
    buckets = [
        {"start": _iso(first + step * i), "PASS": 0, "FLAG": 0, "HOLD": 0, "BLOCK": 0}
        for i in range(n_buckets)
    ]
    for r in current:
        index = int((_aware(r.created_at) - first) / step)
        if 0 <= index < n_buckets and r.verdict in buckets[index]:
            buckets[index][r.verdict] += 1

    latencies = [r.latency_ms for r in current]
    return {
        "days": days,
        "since": _iso(since),
        "until": _iso(until),
        "total": len(current),
        "previous_total": len(previous),
        "stopped": stopped(current),
        "previous_stopped": stopped(previous),
        "by_verdict": {v: by_verdict.get(v, 0) for v in ("PASS", "FLAG", "HOLD", "BLOCK")},
        "latency_p50_ms": _percentile(latencies, 0.5),
        "latency_p95_ms": _percentile(latencies, 0.95),
        "top_reasons": [{"code": c, "count": n} for c, n in reason_counts.most_common(8)],
        "top_domains": [{"domain": d, "count": n} for d, n in domain_counts.most_common(8)],
        "bucket": "hour" if hourly else "day",
        "buckets": buckets,
        "truncated": len(rows) >= MAX_STATS_ROWS,
    }


# ---------------------------------------------------------- access requests


def add_access_request(email: str, firm: str, note: str) -> None:
    with get_engine().begin() as conn:
        conn.execute(
            sa.insert(access_requests).values(
                created_at=now_utc(),
                email=email.strip().lower(),
                firm=firm.strip(),
                note=note.strip(),
            )
        )


def list_access_requests(limit: int = 200) -> list[dict]:
    query = sa.select(access_requests).order_by(access_requests.c.created_at.desc()).limit(limit)
    with get_engine().connect() as conn:
        rows = conn.execute(query).all()
    return [
        {
            "id": r.id,
            "created_at": _iso(r.created_at),
            "email": r.email,
            "firm": r.firm,
            "note": r.note,
        }
        for r in rows
    ]
