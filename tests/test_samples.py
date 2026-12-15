"""The development sample set is a regression test: every page must get an expected verdict."""

import json
from pathlib import Path

import pytest

from gimi.engine import scan

ROOT = Path(__file__).parent.parent / "samples"
MANIFEST = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("entry", MANIFEST, ids=[e["file"] for e in MANIFEST])
def test_sample_gets_expected_verdict(entry):
    body = (ROOT / entry["file"]).read_text(encoding="utf-8")
    kwargs = {"html": body} if entry["kind"] == "html" else {"text": body}
    response = scan(url=entry["url"], **kwargs).response
    assert response.verdict.value in entry["expect"], response.reasons


def test_large_page_stays_inside_the_fast_path_budget():
    """A page of over 1 MB with 30,000 elements must still come back in a quarter second."""
    paragraph = (
        "<p class='story'>Shares rose 2% after the company reported revenue. "
        "<a href='/x'>More</a></p>"
    )
    html = (
        "<html><body><nav style='display:none'>menu</nav>" + paragraph * 15_000 + "</body></html>"
    )
    assert len(html) > 1_000_000
    best = min(
        scan(html=html, url="https://example.org/a").response.latency_ms.total for _ in range(3)
    )
    assert best < 250, best
