"""Domain names: what a URL's real owner is, and how much we trust it.

Domain trust is gimi's main provenance signal. A C2PA signature would be a
bonus, but text pages almost never carry one (see docs/decisions/0005).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from pathlib import Path
from urllib.parse import urlsplit

from .config import get_settings

# Endings where the owner's name sits one label further left:
# in "bbc.co.uk" the owner is "bbc", not "co".
# This is a short built-in list, not the full Public Suffix List.
TWO_LEVEL_SUFFIXES = frozenset(
    "co.uk org.uk gov.uk ac.uk co.kr or.kr go.kr ne.kr ac.kr co.jp ne.jp or.jp go.jp "
    "com.au net.au org.au gov.au com.cn com.hk com.sg com.br co.in co.nz com.tw com.mx "
    "co.za com.tr com.ar co.id com.my com.ph com.vn".split()
)


@dataclass(frozen=True)
class DomainParts:
    host: str  # www.reuters.com
    registrable: str  # reuters.com  (what someone had to register and pay for)
    label: str  # reuters      (the name part an attacker imitates)
    suffix: str  # com
    subdomain: str  # www


def split_host(host: str) -> DomainParts:
    host = host.strip().strip(".").lower()
    labels = host.split(".")
    if len(labels) < 2:
        return DomainParts(host, host, host, "", "")
    last_two = ".".join(labels[-2:])
    n_suffix = 2 if last_two in TWO_LEVEL_SUFFIXES and len(labels) >= 3 else 1
    suffix = ".".join(labels[-n_suffix:])
    label = labels[-n_suffix - 1]
    registrable = f"{label}.{suffix}"
    subdomain = ".".join(labels[: -n_suffix - 1])
    return DomainParts(host, registrable, label, suffix, subdomain)


def host_of(url: str) -> str | None:
    """The host name inside a URL, or None when there is none."""
    candidate = url.strip()
    if "://" not in candidate:
        candidate = "http://" + candidate
    try:
        host = urlsplit(candidate).hostname
    except ValueError:
        return None
    return host.lower() if host else None


def to_unicode(host: str) -> str:
    """Decode punycode (xn--...) labels so look-alike letters become visible."""
    out = []
    for label in host.split("."):
        if label.startswith("xn--"):
            try:
                label = label[4:].encode("ascii").decode("punycode")
            except (UnicodeError, ValueError):
                pass
        out.append(label)
    return ".".join(out)


@dataclass(frozen=True)
class TrustedSource:
    domain: str
    tier: str
    names: tuple[str, ...]
    label: str


@dataclass(frozen=True)
class TrustRegistry:
    sources: dict[str, TrustedSource]
    denied: frozenset[str]

    def tier_of(self, registrable: str | None) -> str:
        if not registrable:
            return "none"
        if registrable in self.denied:
            return "denied"
        source = self.sources.get(registrable)
        return source.tier if source else "unknown"


def _load(raw: dict) -> TrustRegistry:
    sources = {}
    for item in raw.get("sources", []):
        domain = item["domain"].lower()
        sources[domain] = TrustedSource(
            domain=domain,
            tier=item.get("tier", "known"),
            names=tuple(item.get("names", [])),
            label=split_host(domain).label,
        )
    return TrustRegistry(sources, frozenset(d.lower() for d in raw.get("denied", [])))


@lru_cache(maxsize=1)
def get_registry() -> TrustRegistry:
    custom = get_settings().trust_file
    if custom:
        return _load(json.loads(Path(custom).read_text(encoding="utf-8")))
    text = resources.files("gimi.data").joinpath("trusted_sources.json").read_text("utf-8")
    return _load(json.loads(text))
