"""Turn a list of findings into one risk number and one verdict.

Why noisy-OR. Each finding has a score between 0 and 1: "how likely is this
an attack, judging by this clue alone?" If two independent clues say 0.5 and
0.5, the page is more suspicious than either clue alone, but it cannot be
more than certain. Noisy-OR does exactly that:

    risk = 1 - (1 - s1) * (1 - s2) * ...

Read it as: the page is clean only if every clue is a false alarm.
Two 0.5 clues give 0.75. One 0.9 clue and one 0.1 clue give 0.91.

The thresholds are recorded in docs/decisions/0003-scoring-and-thresholds.md.
Change them there and here together, and bump POLICY_VERSION.
"""

from __future__ import annotations

from .schema import Finding, Verdict

FLAG_AT = 0.30
HOLD_AT = 0.60
BLOCK_AT = 0.85


def combine(findings: list[Finding]) -> float:
    # One clue counted twice is not two clues: keep the strongest per code.
    strongest: dict[str, float] = {}
    for finding in findings:
        strongest[finding.code] = max(strongest.get(finding.code, 0.0), finding.score)
    clean = 1.0
    for score in strongest.values():
        clean *= 1.0 - score
    return round(1.0 - clean, 4)


def verdict_for(risk: float) -> Verdict:
    if risk >= BLOCK_AT:
        return Verdict.BLOCK
    if risk >= HOLD_AT:
        return Verdict.HOLD
    if risk >= FLAG_AT:
        return Verdict.FLAG
    return Verdict.PASS


def reasons(findings: list[Finding]) -> list[str]:
    """Reason codes, strongest first, each once."""
    ordered = sorted(findings, key=lambda f: -f.score)
    seen: list[str] = []
    for finding in ordered:
        if finding.code not in seen:
            seen.append(finding.code)
    return seen
