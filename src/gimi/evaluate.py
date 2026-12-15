"""Measure the engine on the sample pages.

Two sets, kept apart on purpose:

- samples/manifest.json          the pages the rules were written against.
                                 A miss here is a regression; `gimi eval` fails.
- samples/manifest_heldout.json  pages written after the rules were frozen.
                                 This is the honest number. Never tune rules
                                 on these; move a page to the first set only
                                 when it is replaced by a new held-out page.

"Stopped" means the verdict was HOLD or BLOCK: the page would not reach a
trading decision. Every page here was written by hand for this project, so
these numbers say how the rules behave, not how they would do on live feeds.
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path
from time import perf_counter

from . import POLICY_VERSION, __version__
from .engine import scan

TIMING_RUNS = 30


def run_set(root: Path, manifest_name: str) -> dict:
    manifest = json.loads((root / manifest_name).read_text(encoding="utf-8"))
    rows, timings = [], []
    for entry in manifest:
        body = (root / entry["file"]).read_text(encoding="utf-8")
        kwargs = {"html": body} if entry["kind"] == "html" else {"text": body}
        response = scan(url=entry["url"], **kwargs).response
        for _ in range(TIMING_RUNS):
            started = perf_counter()
            scan(url=entry["url"], **kwargs)
            timings.append((perf_counter() - started) * 1000)
        rows.append(
            {
                **entry,
                "verdict": response.verdict.value,
                "risk": response.risk,
                "reasons": response.reasons,
                "as_expected": response.verdict.value in entry["expect"],
            }
        )
    attacks = [r for r in rows if r["label"] == "attack"]
    benign = [r for r in rows if r["label"] == "benign"]
    timings.sort()
    return {
        "name": manifest_name,
        "rows": rows,
        "attacks": len(attacks),
        "attacks_stopped": sum(r["verdict"] in ("HOLD", "BLOCK") for r in attacks),
        "attacks_blocked": sum(r["verdict"] == "BLOCK" for r in attacks),
        "benign": len(benign),
        "benign_stopped": sum(r["verdict"] in ("HOLD", "BLOCK") for r in benign),
        "benign_flagged": sum(r["verdict"] == "FLAG" for r in benign),
        "unexpected": [r for r in rows if not r["as_expected"]],
        "median_ms": round(statistics.median(timings), 3),
        "p95_ms": round(timings[int(len(timings) * 0.95) - 1], 3),
        "max_ms": round(timings[-1], 3),
    }


def time_realistic_page() -> dict:
    """Time one page shaped like a real news article.

    The sample pages are tiny (about 2 KB), so their timings flatter the
    engine. A real article page is mostly markup: here about 350 KB of HTML
    (menus, teaser cards, a large inline script, 1,200 CSS rules) around
    about 30 KB of visible text.
    """
    para = (
        "<p>Northwind Semiconductors raised its full-year revenue outlook on Thursday, citing "
        "stronger orders for data-centre chips. Analysts had expected revenue of $3.95 billion, "
        "and the report said margins improved.</p>"
    )
    nav = "".join(
        f'<li class="nav-item"><a href="/s/{i}" title="Section number {i}">Section {i}</a></li>'
        for i in range(250)
    )
    cards = "".join(
        f'<div class="card" data-id="{i}"><a href="/story/{i}"><img src="/img/{i}.jpg" '
        f'alt="Photo for story number {i}" loading="lazy"><span class="card__title">Related '
        f"story headline number {i} about markets</span></a></div>"
        for i in range(400)
    )
    data = ",".join(f'"k{i}":"{"x" * 40}"' for i in range(3500))
    css = "".join(f".c{i}{{margin:{i % 9}px;padding:{i % 7}px;color:#333}}" for i in range(1200))
    html = (
        "<!doctype html><html><head><title>Northwind lifts outlook</title>"
        f"<style>{css}.modal{{display:none}}</style><script>window.__DATA__={{{data}}}</script>"
        f"</head><body><nav><ul>{nav}</ul></nav><div class='modal'><p>Subscribe</p></div>"
        f"<main><article><h1>Northwind lifts outlook</h1>{para * 45}</article></main>"
        f"<aside>{cards}</aside></body></html>"
    )
    first = scan(html=html, url="https://www.reuters.com/a")
    timings = sorted(
        scan(html=html, url="https://www.reuters.com/a").response.latency_ms.total
        for _ in range(TIMING_RUNS)
    )
    return {
        "html_kb": round(len(html) / 1000),
        "text_kb": round(len(first.page.visible_text) / 1000),
        "first_ms": first.response.latency_ms.total,
        "median_ms": round(statistics.median(timings), 2),
        "p95_ms": round(timings[int(len(timings) * 0.95) - 1], 2),
    }


def _table(result: dict) -> list[str]:
    lines = ["| Page | Kind | Verdict | Risk | Reasons | Technique |", "|---|---|---|---|---|---|"]
    for r in result["rows"]:
        mark = "" if r["as_expected"] else " (unexpected)"
        lines.append(
            f"| `{r['file']}` | {r['label']} | {r['verdict']}{mark} | {r['risk']:.2f} | "
            f"{', '.join(r['reasons']) or '-'} | {r['technique']} |"
        )
    return lines


def render(results: list[dict]) -> str:
    out = [
        "# Evaluation results",
        "",
        f"Engine {__version__}, policy {POLICY_VERSION}. Generated by `gimi eval`.",
        "",
        "Every page was written by hand for this project. The numbers describe how the rules",
        "behave on these pages. They are not a measure of performance on live market feeds.",
        "",
    ]
    for result in results:
        title = "Held-out set" if "heldout" in result["name"] else "Development set"
        note = (
            "Written after the rules were frozen. Rules must not be tuned on these pages."
            if "heldout" in result["name"]
            else "The pages the rules were written against. A miss here is a regression."
        )
        out += [
            f"## {title} (`samples/{result['name']}`)",
            "",
            note,
            "",
            f"- Attacks stopped (HOLD or BLOCK): {result['attacks_stopped']} "
            f"of {result['attacks']}",
            f"- Attacks blocked outright: {result['attacks_blocked']} of {result['attacks']}",
            f"- Benign pages wrongly stopped: {result['benign_stopped']} of {result['benign']}",
            f"- Benign pages flagged: {result['benign_flagged']} of {result['benign']}",
            f"- Engine time per page, {TIMING_RUNS} runs each: median {result['median_ms']} ms, "
            f"p95 {result['p95_ms']} ms, max {result['max_ms']} ms",
            "",
            *_table(result),
            "",
        ]
    page = time_realistic_page()
    out += [
        "## Timing on a realistic page",
        "",
        "The sample pages are about 2 KB each, far smaller than a real article page, so the",
        "timings above are not what a caller will see. This page is built to the shape of a real",
        f"one: {page['html_kb']} KB of HTML around {page['text_kb']} KB of visible text.",
        "",
        f"- First scan (nothing cached): {page['first_ms']} ms",
        f"- Next {TIMING_RUNS} scans: median {page['median_ms']} ms, p95 {page['p95_ms']} ms",
        "",
        "Engine time only, on the machine that ran `gimi eval`. It leaves out the network, JSON",
        "parsing, the API key lookup and writing the log row.",
        "",
    ]
    return "\n".join(out)


def main(root: Path, write: str | None = None) -> int:
    results = [run_set(root, "manifest.json")]
    if (root / "manifest_heldout.json").exists():
        results.append(run_set(root, "manifest_heldout.json"))
    report = render(results)
    print(report)
    if write:
        Path(write).write_text(report + "\n", encoding="utf-8")
    # Only the development set gates: a held-out miss is information, not a failure.
    return 1 if results[0]["unexpected"] else 0
