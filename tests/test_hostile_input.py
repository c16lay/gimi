"""Inputs built to make the engine slow. gimi reads attacker-written pages, so it is a target.

Each case is close to the 1.5 MB body limit. Two of them took over a minute
before the code was changed; the budget here is generous so the test does not
fail on a slow CI machine, but it would catch that kind of regression.
"""

import time

import pytest

from gimi.engine import scan

CASES = {
    "unclosed comments": "<p>x</p>" + "<!-- a " * 200_000,
    "style without braces": "<style>" + "a b c " * 40_000 + "</style><p>x</p>",
    "style with only open braces": "<style>" + ".a{" * 60_000 + "</style><p>x</p>",
    "one very long word": "<p>" + "a" * 1_400_000 + "</p>",
    "trigger word repeated": "<p>" + "ignore all " * 120_000 + "</p>",
    "claim trigger repeated": "<p>" + "ceo chief founder " * 70_000 + "</p>",
    "base64-like blob": "<p>" + "QUJD" * 300_000 + "</p>",
    "nested hidden elements": "<div hidden>" * 20_000 + "x" + "</div>" * 20_000,
    "deep page with many hidden leaves": "<div>" * 3_000 + "<b hidden>x</b>" * 60_000,
    "zero-width flood": "<p>" + "a​" * 400_000 + "</p>",
    "deeply nested json-ld": '<script type="application/ld+json">' + "[" * 50_000 + "</script>",
}


@pytest.mark.parametrize("name", CASES)
def test_hostile_input_is_handled_in_bounded_time(name):
    started = time.perf_counter()
    scan(html=CASES[name], url="https://x.example/a")
    assert time.perf_counter() - started < 5.0
