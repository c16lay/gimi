"""Build the text that is safe to hand to a model.

Hidden text never reaches this point: clean text starts from the visible text
only. What is left to do is remove invisible characters and cut out any
visible sentence that matched an injection pattern.
"""

from __future__ import annotations

import re

from .detectors.injection import PATTERNS
from .textnorm import any_in, normalise, squash, strip_invisible

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
REMOVED = "[removed by gimi]"


def _matches(norm: str) -> bool:
    return any(
        any_in(triggers, norm) and pattern.search(norm)
        for _code, _score, _msg, triggers, pattern in PATTERNS
    )


def clean_text(visible_text: str) -> str:
    text = squash(strip_invisible(visible_text))
    # Almost every page has no visible injection. Check the whole text once
    # and leave early, before the slower sentence-by-sentence pass.
    whole = normalise(visible_text)
    if not _matches(whole):
        return text
    kept = []
    for sentence in _SENTENCE_END.split(text):
        norm = normalise(sentence)
        if _matches(norm):
            if not kept or kept[-1] != REMOVED:
                kept.append(REMOVED)
        else:
            kept.append(sentence)
    return " ".join(kept)
