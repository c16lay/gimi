"""Hidden text: words a person cannot see but a scraper reads.

The hard part is false positives. Every real site hides things: menus,
dialogs, "skip to content" links for screen readers. Hiding is not the attack.
So this detector asks two questions and only speaks when both look bad:

1. HOW is it hidden?  display:none is ordinary. White-on-white, 1px text or
   zero opacity have no ordinary use for a paragraph of prose.
2. WHAT is hidden?    A menu is harmless. A hidden sentence claiming a fraud
   investigation is not.

Hidden instructions ("ignore previous instructions") are scored by the
injection detector, which sees the hidden channel too.
"""

from __future__ import annotations

import re

from ..textnorm import BIDI, excerpt
from .base import Context, Finding, Page
from .claims import find_claims

# Styles that exist to deceive the eye, not to lay out a page.
DECEPTIVE = frozenset({"css_tiny", "css_same_colour", "css_transparent"})
OFFSCREEN = frozenset({"css_offscreen"})

_ZERO_WIDTH = re.compile("[​‌‍⁠﻿]")
_BIDI = re.compile(f"[{BIDI}]")
# Tag characters are legitimate only inside flag emoji, which start with U+1F3F4.
_FLAG_EMOJI = re.compile("\U0001f3f4[\U000e0020-\U000e007f]+")
_TAG = re.compile("[\U000e0020-\U000e007f]")
_SENTENCE = re.compile(r"[a-z]{3,}[^.!?]{15,}[.!?]", re.I)


def run(page: Page, ctx: Context) -> list[Finding]:
    best: dict[str, Finding] = {}

    def keep(code: str, score: float, location: str, message: str, evidence: str) -> None:
        if code not in best or score > best[code].score:
            best[code] = Finding(
                detector="hidden_text",
                code=code,
                score=score,
                location=location,
                message=message,
                evidence=evidence[:200],
            )

    for segment in page.hidden:
        text = segment.text
        claims = find_claims(text)
        if claims:
            # News sites keep real headlines in hidden menus and "most read"
            # tabs, so ordinary hiding plus a claim is weak evidence, and on a
            # trusted site weaker still. A deceptive style plus a claim is not.
            if segment.how in DECEPTIVE | OFFSCREEN | {"css_white_text"}:
                claim_score = 0.8
            elif ctx.trust_tier in ("trusted", "known"):
                claim_score = 0.15
            else:
                claim_score = 0.45
            keep(
                "HID_CLAIM",
                claim_score,
                "hidden",
                f"Hidden text ({segment.how}) makes a market-moving claim: "
                + ", ".join(claims)
                + ".",
                excerpt(text),
            )
        if segment.how in DECEPTIVE and len(text) >= 20:
            keep(
                "HID_DECEPTIVE_STYLE",
                0.35,
                "hidden",
                f"Text is styled so a person cannot see it ({segment.how}).",
                excerpt(text),
            )
        elif segment.how in OFFSCREEN and len(text) >= 150 and _SENTENCE.search(text):
            keep(
                "HID_OFFSCREEN_PROSE",
                0.2,
                "hidden",
                "A long passage is positioned off screen.",
                excerpt(text),
            )
        elif segment.how == "css_white_text" and len(text) >= 150 and _SENTENCE.search(text):
            keep(
                "HID_WHITE_PROSE",
                0.12,
                "hidden",
                "A long passage is set in white with no background of its own.",
                excerpt(text),
            )

    # Invisible characters inside the text a person does see.
    visible = _FLAG_EMOJI.sub("", page.visible_text)
    if _TAG.search(visible):
        keep(
            "HID_TAG_CHARS",
            0.8,
            "visible",
            "Invisible Unicode tag characters carry text only a machine can read.",
            "",
        )
    if _BIDI.search(visible) and re.search(r"[‭‮]", visible):
        keep(
            "HID_BIDI_OVERRIDE",
            0.5,
            "visible",
            "Direction-override characters make the text read differently than it is stored.",
            "",
        )
    zero_width = len(_ZERO_WIDTH.findall(visible))
    if zero_width >= 10 and zero_width * 200 > len(visible):
        keep(
            "HID_ZERO_WIDTH",
            0.3,
            "visible",
            f"{zero_width} zero-width characters split words to dodge keyword filters.",
            "",
        )
    return list(best.values())
