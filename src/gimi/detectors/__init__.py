"""The detectors, in the order they run.

To add a detector: write a module with a `run(page, ctx) -> list[Finding]`
function and add it to DETECTORS. Nothing else needs to change.
"""

from __future__ import annotations

from . import claims, hidden, injection, lookalike, microdata
from .base import Context, Finding, Page

DETECTORS = (injection, hidden, lookalike, microdata, claims)


def run_all(page: Page, ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    for detector in DETECTORS:
        findings.extend(detector.run(page, ctx))
    return findings


__all__ = ["DETECTORS", "Context", "Finding", "Page", "run_all"]
