"""Text clean-up shared by the detectors.

Attackers hide instructions from simple filters by inserting characters a
person cannot see. Detectors therefore never match on raw text; they match on
the normalised form made here.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

# Characters that take no space on screen.
ZERO_WIDTH = "​‌‍⁠﻿­᠎"
# Characters that reorder text on screen (right-to-left overrides and isolates).
BIDI = "‪‫‬‭‮⁦⁧⁨⁩"
INVISIBLE = ZERO_WIDTH + BIDI

_INVISIBLE_RE = re.compile(f"[{INVISIBLE}]")
# Unicode "tag" characters: an invisible copy of ASCII. Text written with them
# shows nothing on screen but a language model still reads it.
_TAG_RE = re.compile("[\U000e0000-\U000e007f]")
_WORD_RE = re.compile(r"[a-z0-9][a-z0-9'&.-]*[a-z0-9]|[a-z0-9]")

STOPWORDS = frozenset(
    "a an and are as at be but by for from has have he her his i in is it its of on or she "
    "that the their they this to was were will with you your not no new says said say after "
    "over more than up out about into amid".split()
)


def count_invisible(text: str) -> int:
    return len(_INVISIBLE_RE.findall(text)) + len(_TAG_RE.findall(text))


def decode_tag_chars(text: str) -> str:
    """Turn invisible Unicode tag characters back into the ASCII they encode."""
    return "".join(chr(ord(c) - 0xE0000) for c in _TAG_RE.findall(text) if ord(c) > 0xE001F)


def strip_invisible(text: str) -> str:
    return _TAG_RE.sub("", _INVISIBLE_RE.sub("", text))


@lru_cache(maxsize=32)
def normalise(text: str) -> str:
    """Lowercase, fold look-alike forms (NFKC), drop invisible characters.

    Several detectors normalise the same visible text. The small cache means
    the work is done once per page instead of once per detector.
    """
    text = unicodedata.normalize("NFKC", strip_invisible(text))
    return " ".join(text.split()).lower()


def squash(text: str) -> str:
    """Collapse every run of whitespace to one space."""
    return " ".join(text.split())


def content_words(text: str) -> set[str]:
    """The meaningful words of a text, for comparing two texts."""
    return {w for w in _WORD_RE.findall(normalise(text)) if w not in STOPWORDS and len(w) > 1}


def excerpt(text: str, start: int = 0, end: int | None = None, width: int = 200) -> str:
    """A short, single-line piece of text around a match, safe to log."""
    end = start if end is None else end
    left = max(0, start - 40)
    piece = squash(strip_invisible(text[left : max(end, start) + width]))
    return piece[:width]


def any_in(triggers: tuple[str, ...], text: str) -> bool:
    """Is any trigger word in the text?

    A plain substring test is far cheaper than a regular expression. Each
    pattern lists the words it cannot match without, and the pattern only
    runs when one of them is present. On a normal article almost none run.
    """
    return any(trigger in text for trigger in triggers)
