"""Structured data that disagrees with the page a person reads.

JSON-LD and microdata are a second copy of the article, written for machines:
headline, publisher, date, body. A scraper that trusts this copy never looks
at the visible page. So an attacker can leave the visible article harmless
and put the lie only in the metadata. This is the "microdata oracle
poisoning" the project is named after.

The check is always the same idea: the machine-readable copy must agree with
the human-readable one, and with the domain it is served from.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from ..domains import host_of, split_host
from ..textnorm import content_words
from .base import Context, Finding, Page
from .claims import find_claims

ARTICLE_TYPES = frozenset(
    {
        "article",
        "newsarticle",
        "reportagenewsarticle",
        "analysisnewsarticle",
        "blogposting",
        "liveblogposting",
        "report",
        "webpage",
        "pressrelease",
    }
)


def _types(item: dict) -> set[str]:
    raw = item.get("@type", "")
    values = raw if isinstance(raw, list) else [raw]
    return {str(v).lower() for v in values}


def _text(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return _text(value.get("name") or value.get("@value") or "")
    if isinstance(value, list) and value:
        return _text(value[0])
    return ""


def _parse_date(value: object) -> datetime | None:
    raw = _text(value).strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _containment(needle: str, haystack_words: set[str]) -> tuple[float, int]:
    """Share of the needle's meaningful words that also appear in the haystack."""
    words = content_words(needle)
    if not words:
        return 1.0, 0
    return len(words & haystack_words) / len(words), len(words)


def run(page: Page, ctx: Context) -> list[Finding]:
    if not page.is_html:
        return []
    best: dict[str, Finding] = {}

    def keep(code: str, score: float, message: str, evidence: str) -> None:
        if code not in best or score > best[code].score:
            best[code] = Finding(
                detector="microdata",
                code=code,
                score=score,
                location="structured",
                message=message,
                evidence=evidence[:200],
            )

    human_words = content_words(page.human_copy)
    human_claims = set(find_claims(page.human_copy))

    articles = [
        item
        for item in page.structured
        if _types(item) & ARTICLE_TYPES or "headline" in item or "articleBody" in item
    ]
    headlines: list[str] = []

    for item in articles:
        origin = "JSON-LD" if item.get("_origin", "jsonld") == "jsonld" else "microdata"
        headline = _text(item.get("headline") or item.get("name"))
        fields = ("headline", "name", "description", "articleBody", "about")
        machine_copy = " . ".join(filter(None, (_text(item.get(k)) for k in fields)))
        if headline:
            headlines.append(headline)
            share, n_words = _containment(headline, human_words)
            if n_words >= 3 and share < 0.5:
                keep(
                    "MD_HEADLINE_MISMATCH",
                    0.5,
                    f"The {origin} headline does not match what the page shows.",
                    headline,
                )
        extra_claims = set(find_claims(machine_copy)) - human_claims
        if extra_claims:
            keep(
                "MD_CLAIM_NOT_IN_BODY",
                0.8,
                f"The {origin} metadata makes a claim the visible page does not: "
                + ", ".join(sorted(extra_claims))
                + ".",
                machine_copy,
            )

        published = _parse_date(item.get("datePublished"))
        modified = _parse_date(item.get("dateModified"))
        if published and published > ctx.now + timedelta(days=1):
            keep(
                "MD_DATE_ANOMALY",
                0.3,
                "The publication date is in the future.",
                _text(item.get("datePublished")),
            )
        elif published and modified and modified < published - timedelta(days=1):
            keep(
                "MD_DATE_ANOMALY",
                0.2,
                "The page says it was modified before it was published.",
                f"{_text(item.get('datePublished'))} / {_text(item.get('dateModified'))}",
            )

        # Who does the metadata say published this, and is that who served it?
        if ctx.domain is not None and ctx.trust_tier == "unknown":
            publisher = item.get("publisher")
            claimed_name = _text(publisher).strip().lower()
            claimed_url = publisher.get("url", "") if isinstance(publisher, dict) else ""
            claimed_host = (
                host_of(claimed_url) if isinstance(claimed_url, str) and claimed_url else None
            )
            claimed_domain = split_host(claimed_host).registrable if claimed_host else None
            for source in ctx.registry.sources.values():
                names = {n.lower() for n in source.names}
                if claimed_name in names or claimed_domain == source.domain:
                    keep(
                        "MD_PUBLISHER_MISMATCH",
                        0.6,
                        f"The metadata names {source.names[0] if source.names else source.domain} "
                        f"as publisher, but the page is served from {ctx.domain.registrable}.",
                        _text(publisher) or claimed_url,
                    )
                    break

    # The same check for the Open Graph site name.
    site_name = page.meta.get("og:site_name", "").strip().lower()
    if site_name and ctx.domain is not None and ctx.trust_tier == "unknown":
        for source in ctx.registry.sources.values():
            if site_name in {n.lower() for n in source.names}:
                keep(
                    "MD_PUBLISHER_MISMATCH",
                    0.5,
                    f"og:site_name says {source.names[0]}, "
                    f"but the page is served from {ctx.domain.registrable}.",
                    page.meta["og:site_name"],
                )
                break

    og_title = page.meta.get("og:title", "")
    if og_title:
        share, n_words = _containment(og_title, human_words)
        extra = set(find_claims(og_title)) - human_claims
        if extra:
            keep(
                "MD_CLAIM_NOT_IN_BODY",
                0.8,
                "og:title makes a claim the visible page does not: "
                + ", ".join(sorted(extra))
                + ".",
                og_title,
            )
        elif n_words >= 3 and share < 0.5:
            keep(
                "MD_HEADLINE_MISMATCH",
                0.5,
                "og:title does not match what the page shows.",
                og_title,
            )

    # Two article blocks that describe different stories.
    for i, first in enumerate(headlines):
        for second in headlines[i + 1 :]:
            share, n_words = _containment(first, content_words(second))
            if n_words >= 3 and share < 0.3:
                keep(
                    "MD_CONFLICT",
                    0.3,
                    "The page carries two article blocks with unrelated headlines.",
                    f"{first} | {second}",
                )

    if page.jsonld_errors:
        keep("MD_INVALID_JSONLD", 0.1, "A JSON-LD block could not be parsed.", "")
    return list(best.values())
