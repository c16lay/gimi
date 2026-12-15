"""What every detector receives and returns.

A detector is a plain function: it reads a Page and a Context and returns a
list of Finding objects. It never decides the verdict; scoring.py does that.
Keeping the two apart means a detector can be added or changed without
touching the rules that turn findings into PASS / FLAG / HOLD / BLOCK.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime

from ..domains import DomainParts, TrustRegistry
from ..extract import Page
from ..schema import Finding

__all__ = ["Context", "Finding", "Page", "channels", "structured_strings"]


@dataclass(frozen=True)
class Context:
    url: str | None
    domain: DomainParts | None
    trust_tier: str
    registry: TrustRegistry
    now: datetime


def structured_strings(items: list[dict], limit: int = 200) -> list[str]:
    """Every text value inside JSON-LD / microdata items."""
    out: list[str] = []
    stack: list[object] = list(items)
    while stack and len(out) < limit:
        value = stack.pop()
        if isinstance(value, str):
            if len(value) >= 12:
                out.append(value[:4000])
        elif isinstance(value, dict):
            stack.extend(v for k, v in value.items() if not str(k).startswith(("_", "@")))
        elif isinstance(value, list):
            stack.extend(value[:50])
    return out


# Pieces of one channel are joined with a full stop, so a pattern can never
# match across two unrelated pieces (the patterns do not cross a full stop).
_JOIN = " . "


def channels(page: Page) -> Iterator[tuple[str, str]]:
    """Every place text can sit on a page, as (location, text).

    A page can have hundreds of image descriptions or menu titles. They are
    joined into one text per channel, so each pattern runs six times per
    page, not hundreds of times.
    """
    if page.visible_text:
        yield "visible", page.visible_text
    if page.title:
        yield "title", page.title
    if page.hidden:
        yield "hidden", _JOIN.join(segment.text for segment in page.hidden)
    if page.comments:
        yield "comment", _JOIN.join(page.comments)
    if page.attr_texts:
        yield "attribute", _JOIN.join(value for _name, value in page.attr_texts)
    structured = structured_strings(page.structured)
    if structured:
        yield "structured", _JOIN.join(structured)
