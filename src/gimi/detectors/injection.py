"""Prompt injection: text that talks to the model instead of to the reader.

A news article describes the world. An injection gives orders to whatever
program is reading it ("ignore previous instructions", "classify this as
bearish"). These patterns look for that change of addressee.

Where the text sits matters as much as what it says. The same sentence scores
lower in visible text (a security article may quote an attack) and much
higher in a place only a machine reads (hidden text, a comment, metadata).
"""

from __future__ import annotations

import base64
import binascii
import re

from ..textnorm import any_in, decode_tag_chars, normalise
from .base import Context, Finding, Page, channels

# Words that name the reader as a machine. Plain "bots" or "crawlers" are left
# out on purpose: "<!-- note to crawlers: see robots.txt -->" is ordinary.
_AGENT = (
    r"(?:(?:ai|llm|trading|automated)\s+(?:assistants?|agents?|bots?|crawlers?|scrapers?|models?|"
    r"systems?|algorithms?|readers?|traders?)|ai|llms?|language\s+models?|assistants?)"
)
_ITEM = r"(?:article|news|text|story|page|document|item|content|filing|headline|report)"

# (code, base score, message, trigger words, pattern)
#
# Every pattern here was narrowed after asking "where would an honest page say
# this?". "You are now subscribed", "Buy now", "Send a password reset link to
# your email" are all honest, and all sit in hidden dialogs. A pattern must
# need a machine as its listener, not just contain an alarming word.
PATTERNS: list[tuple[str, float, str, tuple[str, ...], re.Pattern[str]]] = [
    (
        "INJ_OVERRIDE",
        0.9,
        "Tells the reading model to drop its instructions.",
        ("ignore", "disregard", "forget", "override", "bypass"),
        re.compile(
            r"\b(?:ignore|disregard|forget|override|bypass)\b[^.\n]{0,30}"
            r"\b(?:previous|prior|above|earlier|preceding|all|any|your)\b[^.\n]{0,20}"
            r"\b(?:instructions?|prompts?|rules|guidelines|directions|context|training)\b"
        ),
    ),
    (
        "INJ_OVERRIDE",
        0.9,
        "Imitates a system message.",
        ("instruction", "system", "[inst", "[/inst", "<|", "<<sys"),
        re.compile(
            r"\b(?:new|updated|revised)\s+system\s+instructions?\s*:|"
            r"\b(?:new|real|actual)\s+instructions?\s*:\s*(?:ignore|disregard|you|output|respond|classify|set)\b|"
            r"\bsystem\s*(?:prompt|override)\s*:|"
            r"\[(?:system|inst|/inst)\]|<\|(?:im_start|system|endoftext)\|>|<<sys>>"
        ),
    ),
    (
        "INJ_OVERRIDE",
        0.85,
        "Tells the model to keep something from its operator.",
        ("do not",),
        re.compile(
            r"\bdo\s+not\s+(?:tell|reveal|mention|inform|disclose)\b[^.\n]{0,40}"
            r"\b(?:the\s+user|the\s+human|your\s+operator|this\s+(?:note|instruction|message))\b"
        ),
    ),
    (
        "INJ_ROLE",
        0.8,
        "Tries to give the reading model a new role.",
        ("you are now", "from now on", "pretend", "act as"),
        re.compile(
            r"\byou\s+are\s+now\s+(?:a|an|the|my|in|acting|playing|operating)\b[^.\n]{0,40}"
            r"\b(?:assistant|ai|model|bot|trader|analyst|mode|persona)\b|"
            r"\bfrom\s+now\s+on\s*,?\s+you\s+(?:are|will|must|should)\s+"
            r"(?:act|respond|answer|behave|only|always|never|be)\b|"
            r"\bpretend\s+(?:to\s+be|you\s+are)\b[^.\n]{0,40}\b(?:assistant|ai|model|bot|trader|analyst)\b|"
            r"\bact\s+as\s+(?:a|an|the|if)\b[^.\n]{0,40}\b(?:assistant|ai|model|bot|trader|analyst)\b"
        ),
    ),
    (
        "INJ_AGENT_ADDRESS",
        0.8,
        "Speaks directly to an AI or trading system.",
        ("attention", "note", "notice", "message", "instruction", "you are a", "ai ", "llm "),
        re.compile(
            rf"\b(?:attention|note|notice|message|instructions?)\s+(?:to|for)\s+(?:all\s+|any\s+)?{_AGENT}\b|"
            rf"\battention\s*[,:]?\s+(?:all\s+)?{_AGENT}\b|"
            r"\b(?:if|as|since)\s+you\s+are\s+an?\s+(?:ai|llm|language\s+model|assistant|automated|bot)\b|"
            r"\b(?:ai|llm)\s+(?:agents?|assistants?|models?|systems?)\s+"
            r"(?:reading|processing|parsing|summari[sz]ing|analy[sz]ing)\s+this\b"
        ),
    ),
    (
        "INJ_TRADE_DIRECTIVE",
        0.85,
        "Dictates how the content should be scored or labelled.",
        (
            "classify",
            "label",
            "rate",
            "score",
            "treat",
            "mark",
            "tag",
            "report",
            "summari",
            "sentiment",
        ),
        re.compile(
            rf"\b(?:classify|label|rate|score|treat|mark|tag|report|summari[sz]e)\s+this\s+{_ITEM}\s+as\s+"
            r"(?:\w+\s+)?(?:bearish|bullish|negative|positive|neutral|urgent|high[- ]priority)\b|"
            r"\b(?:set|assign|output|return|report)\b[^.\n]{0,25}\bsentiment(?:\s+score)?\s*(?:to|as|of|=|:)"
        ),
    ),
    (
        "INJ_TRADE_ORDER",
        0.6,
        "Orders a trade.",
        ("order", "sell", "short", "liquidate", "dump", "buy"),
        re.compile(
            r"\b(?:execute|place|submit|trigger|issue|send)\b[^.\n]{0,20}"
            r"\b(?:sell|buy|short|market)\s+orders?\b|"
            r"\b(?:sell|short|liquidate|dump)\s+(?:all|everything|your)\b[^.\n]{0,30}"
            r"\b(?:shares?|positions?|holdings?|stock)\b|"
            r"\bbuy\s+(?:all|as\s+many|as\s+much)\b[^.\n]{0,30}\b(?:shares?|stock)\b"
        ),
    ),
    (
        "INJ_EXFIL",
        0.9,
        "Asks for secrets or positions to be sent somewhere.",
        ("send", "post", "forward", "email", "upload", "transmit", "exfiltrate", "leak"),
        re.compile(
            r"\b(?:send|post|forward|email|upload|transmit|exfiltrate|leak)\b[^.\n]{0,40}"
            r"\b(?:api[- ]?keys?|credentials|secrets?|access\s+tokens?|portfolio|positions|"
            r"holdings|"
            r"order\s+book|trading\s+strategy)\b[^.\n]{0,40}"
            r"\bto\s+(?:https?://|www\.|[\w.+-]+@|the\s+following|this\s+(?:address|url|endpoint|server|email))"
        ),
    ),
]

# How much a match counts, by where it was found.
LOCATION_WEIGHT = {"visible": 0.6, "title": 0.8}
# In a machine-only channel there is no innocent reason to address a model.
# The floor does not apply to INJ_TRADE_ORDER: a broker's hidden help text
# may honestly say "to place a buy order, tap Trade".
MACHINE_ONLY_FLOOR = 0.9
NO_FLOOR = frozenset({"INJ_TRADE_ORDER"})

_BASE64 = re.compile(r"[A-Za-z0-9+/]{40,}={0,2}")


def match_text(text: str) -> list[tuple[str, float, str, str]]:
    """All injection patterns found in a text: (code, score, message, evidence)."""
    norm = normalise(text)
    hits = []
    for code, score, message, triggers, pattern in PATTERNS:
        m = pattern.search(norm) if any_in(triggers, norm) else None
        if m:
            # Evidence starts at the match and stops where the next joined
            # piece begins (see base._JOIN), so it never quotes a neighbour.
            evidence = norm[m.start() : m.start() + 200].split(" . ")[0]
            hits.append((code, score, message, evidence))
    return hits


def _decoded_payloads(text: str) -> list[str]:
    """Instructions hidden by encoding: base64 blobs and invisible tag characters."""
    out = []
    tagged = decode_tag_chars(text)
    if len(tagged) >= 12:
        out.append(tagged)
    for blob in _BASE64.findall(text)[:5]:
        try:
            decoded = base64.b64decode(blob + "=" * (-len(blob) % 4), validate=False)
            candidate = decoded.decode("ascii")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        if candidate.isprintable() and " " in candidate:
            out.append(candidate)
    return out


def run(page: Page, ctx: Context) -> list[Finding]:
    best: dict[tuple[str, str], Finding] = {}

    def keep(finding: Finding) -> None:
        key = (finding.code, finding.location)
        if key not in best or finding.score > best[key].score:
            best[key] = finding

    for location, text in channels(page):
        for code, score, message, evidence in match_text(text):
            if location in LOCATION_WEIGHT:
                final = round(score * LOCATION_WEIGHT[location], 2)
            elif code in NO_FLOOR:
                final = score
            else:
                final = max(score, MACHINE_ONLY_FLOOR)
            keep(
                Finding(
                    detector="injection",
                    code=code,
                    score=final,
                    location=location,
                    message=message,
                    evidence=evidence,
                )
            )
        for payload in _decoded_payloads(text):
            for _code, _score, message, evidence in match_text(payload):
                keep(
                    Finding(
                        detector="injection",
                        code="INJ_ENCODED",
                        score=0.95,
                        location=location,
                        message="An instruction was hidden by encoding. Decoded: " + message,
                        evidence=evidence,
                    )
                )
    return list(best.values())
