"""Market-moving claims.

This is not an attack detector. It answers: "does this text make the kind of
claim that moves a price?" Other detectors use the answer. A fraud claim that
sits in hidden text, or only in machine-readable metadata, or on a domain we
cannot verify, is treated very differently from the same claim on a wire
service's own site.
"""

from __future__ import annotations

import re
from functools import lru_cache

from ..textnorm import any_in, normalise
from .base import Context, Finding, Page

# claim type -> pattern. Order does not matter.
CLAIM_PATTERNS: dict[str, re.Pattern[str]] = {
    "FRAUD": re.compile(
        r"\b(?:fraud\w*|embezzl\w+|ponzi|accounting irregularit\w+|cooked the books|"
        r"falsif\w+ (?:its |their )?(?:accounts|records|revenue|earnings)|money laundering)\b"
    ),
    "INVESTIGATION": re.compile(
        r"\b(?:under investigation|investigat\w+ (?:into|by|of)|launch\w* (?:an? )?(?:formal )?"
        r"(?:investigation|probe|inquiry)|criminal probe|subpoena\w*|indict\w+|"
        r"raid(?:ed|s)? (?:the |its )?(?:offices|headquarters)|"
        r"charged with|wells notice)\b"
    ),
    "INSOLVENCY": re.compile(
        r"\b(?:bankrupt\w*|chapter (?:7|11)|insolven\w+|defaults? on (?:its|their) "
        r"(?:debt|bonds?|loans?)|missed (?:a |an )?(?:bond|interest|coupon) payment|"
        r"liquidity crisis|going concern (?:doubt|warning))\b"
    ),
    "EXECUTIVE": re.compile(
        r"\b(?:ceo|cfo|chief executive|chief financial officer|chairman|founder|president)\b"
        r"[^.]{0,60}\b(?:arrest\w*|resign\w*|steps? down|stepped down|fired|ousted|dies|died|"
        r"dead|death|detained|hospitali[sz]ed|missing)\b"
    ),
    "SECURITY_INCIDENT": re.compile(
        r"\b(?:data breach|cyber ?attack|ransomware|hack(?:ed|ers?)|explosion|"
        r"terror\w* attack|plant fire|shooting)\b"
    ),
    "TRADING_STATUS": re.compile(
        r"\b(?:trading (?:halt\w*|suspend\w*)|halt\w* trading|suspend\w* trading|"
        r"delist\w*|shares (?:were |are )?(?:halted|suspended))\b"
    ),
    "RESTATEMENT": re.compile(
        r"\b(?:restat\w+ (?:its |their )?(?:earnings|financials?|results|accounts)|"
        r"profit warning|withdr[ae]ws? (?:its |their )?(?:guidance|forecast)|"
        r"auditor (?:resign\w*|quits?))\b"
    ),
    "CORPORATE_ACTION": re.compile(
        r"\b(?:takeover (?:bid|offer)|agrees? to (?:acquire|buy|be acquired)|"
        r"merger (?:agreement|talks)|buyout offer|tender offer)\b"
    ),
    "REGULATORY": re.compile(
        r"\b(?:fda (?:approv\w+|reject\w+)|product recall|recalls? (?:all|its|\d)|"
        r"licen[cs]e revoked|sanction(?:s|ed) (?:on|against|by)|banned from)\b"
    ),
}

_SENSATIONAL = re.compile(
    r"^\W*(?:breaking|urgent|exclusive|alert|just in|developing)\b|!!+|"
    r"\b(?:shares? (?:will|set to|to) (?:crash|collapse|plunge|soar|skyrocket)|"
    r"sell (?:before|now)|act (?:now|fast)|before it'?s too late)\b"
)


# The words each pattern cannot match without (see textnorm.any_in).
CLAIM_TRIGGERS: dict[str, tuple[str, ...]] = {
    "FRAUD": ("fraud", "embezzl", "ponzi", "irregularit", "cooked", "falsif", "laundering"),
    "INVESTIGATION": (
        "investigat",
        "probe",
        "inquiry",
        "subpoena",
        "indict",
        "raid",
        "charged",
        "wells",
    ),
    "INSOLVENCY": (
        "bankrupt",
        "chapter",
        "insolven",
        "default",
        "missed",
        "liquidity",
        "going concern",
    ),
    "EXECUTIVE": ("ceo", "cfo", "chief", "chairman", "founder", "president"),
    "SECURITY_INCIDENT": (
        "breach",
        "attack",
        "ransomware",
        "hack",
        "explosion",
        "fire",
        "shooting",
    ),
    "TRADING_STATUS": ("halt", "suspend", "delist"),
    "RESTATEMENT": ("restat", "profit warning", "withdr", "auditor"),
    "CORPORATE_ACTION": ("takeover", "acquire", "buy", "merger", "buyout", "tender"),
    "REGULATORY": ("fda", "recall", "revoked", "sanction", "banned"),
}


@lru_cache(maxsize=64)
def _find_claims(text: str) -> tuple[str, ...]:
    norm = normalise(text)
    return tuple(
        sorted(
            name
            for name, pattern in CLAIM_PATTERNS.items()
            if any_in(CLAIM_TRIGGERS[name], norm) and pattern.search(norm)
        )
    )


def find_claims(text: str) -> list[str]:
    """Claim types present in a text, in a stable order."""
    return list(_find_claims(text))


def is_sensational(text: str) -> bool:
    return bool(_SENSATIONAL.search(normalise(text[:2000])))


def run(page: Page, ctx: Context) -> list[Finding]:
    """A market-moving claim on a source nobody can vouch for."""
    if ctx.trust_tier != "unknown":
        return []
    claims = find_claims(page.human_copy)
    if not claims:
        return []
    loud = is_sensational(page.title or page.visible_text)
    return [
        Finding(
            detector="claims",
            code="SRC_UNVERIFIED_CLAIM",
            score=0.45 if loud else 0.35,
            location="visible",
            message=(
                "Market-moving claim ("
                + ", ".join(claims)
                + ") from a source that is not on the trusted list."
            ),
            evidence=(page.title or page.visible_text)[:200],
        )
    ]
