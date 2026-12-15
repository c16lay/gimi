"""The whole request path in one function: content in, verdict out.

    content -> extract -> detectors -> scoring -> verdict (+ clean text)

Nothing here touches the network or the database. That is deliberate: this
is the fast path, and it has to stay fast and easy to test. Fetching a URL
(slow) and logging (I/O) are done by the caller, in api.py.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter

from . import POLICY_VERSION, __version__
from .detectors import Context, run_all
from .detectors.claims import find_claims
from .domains import get_registry, host_of, split_host
from .extract import Page, parse_html, parse_text
from .sanitize import clean_text
from .schema import Finding, ScanResponse, Source, Timings, Verdict
from .scoring import combine, reasons, verdict_for


@dataclass
class ScanResult:
    response: ScanResponse
    page: Page


def describe_source(url: str | None) -> tuple[Source, Context]:
    registry = get_registry()
    now = datetime.now(UTC)
    host = host_of(url) if url else None
    if not host:
        return Source(url=url), Context(url, None, "none", registry, now)
    parts = split_host(host)
    tier = registry.tier_of(parts.registrable)
    source = Source(
        url=url,
        domain=parts.host,
        registrable_domain=parts.registrable,
        trust_tier=tier,
        https=url.strip().lower().startswith("https://") if "://" in url else None,
    )
    return source, Context(url, parts, tier, registry, now)


def scan(
    *,
    url: str | None = None,
    html: str | None = None,
    text: str | None = None,
    return_clean_text: bool = True,
    fetch_ms: float = 0.0,
) -> ScanResult:
    started = perf_counter()

    page = parse_html(html) if html is not None else parse_text(text or "")
    extracted = perf_counter()

    source, ctx = describe_source(url)
    findings: list[Finding] = run_all(page, ctx)
    if source.trust_tier == "denied":
        findings.append(
            Finding(
                detector="source",
                code="SRC_DENIED",
                score=0.95,
                location="url",
                message="This domain is on the deny list.",
                evidence=source.registrable_domain or "",
            )
        )
    elif source.https is False:
        findings.append(
            Finding(
                detector="source",
                code="SRC_NO_HTTPS",
                score=0.15,
                location="url",
                message="The page was served without HTTPS, so it can be altered in transit.",
                evidence=url or "",
            )
        )

    risk = combine(findings)
    verdict = verdict_for(risk)
    findings.sort(key=lambda f: -f.score)
    detected = perf_counter()

    cleaned = None
    if return_clean_text and verdict is not Verdict.BLOCK:
        cleaned = clean_text(page.visible_text)

    finished = perf_counter()
    response = ScanResponse(
        id="scn_" + uuid.uuid4().hex[:24],
        verdict=verdict,
        risk=risk,
        reasons=reasons(findings),
        findings=findings,
        claims=find_claims(page.human_copy),
        source=source,
        clean_text=cleaned,
        latency_ms=Timings(
            total=round((finished - started) * 1000 + fetch_ms, 3),
            fetch=round(fetch_ms, 3),
            extract=round((extracted - started) * 1000, 3),
            detect=round((detected - extracted) * 1000, 3),
        ),
        engine_version=__version__,
        policy_version=POLICY_VERSION,
    )
    return ScanResult(response=response, page=page)
