"""Lookalike domains: reuters.com versus reuterz.com versus rеuters.com.

An attacker does not need to hack a news site. Registering a domain that a
scraper mistakes for one is cheaper. This detector compares the page's domain
with every trusted domain and asks whether it is a near-copy.
"""

from __future__ import annotations

from ..domains import DomainParts, TrustedSource, split_host, to_unicode
from .base import Context, Finding, Page

# Characters that look like a Latin letter. Folding both names through this
# table gives a "skeleton"; two names with the same skeleton look the same.
CONFUSABLES = str.maketrans(
    {
        # Cyrillic
        "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x", "у": "y", "і": "i",
        "ѕ": "s", "ј": "j", "ԁ": "d", "һ": "h", "ӏ": "l", "к": "k", "м": "m", "т": "t",
        "в": "b", "н": "h",
        # Greek
        "ο": "o", "α": "a", "ν": "v", "ρ": "p", "τ": "t", "ι": "i", "κ": "k", "ε": "e",
        # Digits and symbols used as letters
        "0": "o", "1": "l", "3": "e", "5": "s", "$": "s",
    }
)  # fmt: skip


def skeleton(label: str) -> str:
    folded = label.lower().translate(CONFUSABLES)
    return folded.replace("rn", "m").replace("vv", "w")


def edit_distance(a: str, b: str, limit: int = 2) -> int:
    """Damerau-Levenshtein distance: single-letter edits and adjacent swaps.

    Stops counting past `limit`, because we only care about near-copies.
    """
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    previous2: list[int] = []
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            best = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost)
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                best = min(best, previous2[j - 2] + 1)
            current.append(best)
        if min(current) > limit:
            return limit + 1
        previous2, previous = previous, current
    return previous[-1]


def compare(domain: DomainParts, trusted: TrustedSource) -> tuple[str, float, str] | None:
    """How `domain` imitates `trusted`, as (code, score, message), or None."""
    brand = trusted.label
    host_u = to_unicode(domain.host)
    label_u = split_host(host_u).label
    label = domain.label

    if label_u != label or not label_u.isascii():
        if skeleton(label_u) == brand:
            return (
                "DOM_HOMOGLYPH",
                0.95,
                f"The domain uses look-alike letters to imitate {trusted.domain}.",
            )
    if label == brand:
        # Same name, different ending: reuters.co instead of reuters.com.
        # Short names (ft, sec, bbc) collide with unrelated owners too often
        # to say anything, and real regional sites exist, so this only flags.
        if len(brand) < 4:
            return None
        return (
            "DOM_TLD_SWAP",
            0.55,
            f"The name matches {trusted.domain} but the ending is different.",
        )
    if skeleton(label) == brand:
        return (
            "DOM_HOMOGLYPH",
            0.9,
            f"Digits or letter pairs stand in for letters of {trusted.domain}.",
        )
    if len(brand) >= 5:
        distance = edit_distance(label, brand)
        if distance == 1:
            return ("DOM_TYPOSQUAT", 0.85, f"One letter away from {trusted.domain}.")
        if distance == 2 and len(brand) >= 8:
            return ("DOM_TYPOSQUAT", 0.6, f"Two letters away from {trusted.domain}.")
    if len(brand) >= 4 or trusted.domain.endswith(".gov"):
        pieces = label.split("-")
        if len(pieces) > 1 and brand in pieces:
            return (
                "DOM_BRAND_HYPHEN",
                0.75,
                f"The trusted name '{brand}' is used inside a different domain.",
            )
        sub_labels = domain.subdomain.split(".") if domain.subdomain else []
        if brand in sub_labels or trusted.domain in domain.subdomain:
            return (
                "DOM_BRAND_SUBDOMAIN",
                0.8,
                f"'{brand}' appears as a subdomain of an unrelated domain.",
            )
    return None


def run(page: Page, ctx: Context) -> list[Finding]:
    domain = ctx.domain
    if domain is None or ctx.trust_tier in ("trusted", "known"):
        return []
    best: tuple[str, float, str] | None = None
    for trusted in ctx.registry.sources.values():
        hit = compare(domain, trusted)
        if hit and (best is None or hit[1] > best[1]):
            best = hit
    if best is None:
        return []
    code, score, message = best
    return [
        Finding(
            detector="lookalike",
            code=code,
            score=score,
            location="url",
            message=message,
            evidence=to_unicode(domain.host),
        )
    ]
