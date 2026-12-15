"""Turn raw HTML into the parts the detectors look at.

A person sees one thing on a page: the visible text. A program that reads the
HTML sees much more: text hidden by CSS, comments, attributes, and structured
data (JSON-LD, microdata) written only for machines. Attacks live in the gap
between the two. This module separates a page into those channels.

Known limit: only inline styles, <style> blocks and well-known utility class
names are understood. A page that hides text through an external stylesheet or
through JavaScript is not caught here.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import cached_property, lru_cache

from selectolax.lexbor import LexborHTMLParser, LexborNode

from .textnorm import squash

MAX_HTML_CHARS = 1_500_000
MAX_JSONLD_CHARS = 200_000
MAX_ANCESTORS = 64

SKIP_TAGS = frozenset({"script", "style", "template", "noscript", "head", "title"})

# Class names that hide content in the common CSS frameworks. The stylesheet
# that defines them is usually external, so we recognise the names themselves.
HIDING_CLASSES = frozenset(
    {
        "sr-only",
        "visually-hidden",
        "visuallyhidden",
        "screen-reader-text",
        "d-none",
        "hidden",
        "hide",
        "invisible",
        "is-hidden",
        "u-hidden",
        "offscreen",
    }
)

_NUMBER = re.compile(r"^-?\d*\.?\d+")
_ALPHA_ZERO = re.compile(r"rgba\([^)]*,\s*0(?:\.0+)?\s*\)")
_OFFSET_PROPS = ("left", "top", "right", "bottom", "margin-left", "margin-top")
_SIZE_PROPS = ("width", "height", "max-width", "max-height")
_SIMPLE_SELECTOR = re.compile(r"^[a-z0-9]*(?:[.#][\w-]+)+$", re.I)
_SAFE_TOKEN = re.compile(r"^[.#][A-Za-z_][\w-]*$")
_TAGS = re.compile(r"<[^>]+>")

_NAMED_COLORS = {"white": "ffffff", "black": "000000", "transparent": "transparent"}


def _colour(value: str) -> str | None:
    """Reduce a CSS colour to a comparable form, or None when we cannot."""
    v = value.strip().lower().split(" ")[0] if "(" not in value else value.strip().lower()
    if v in _NAMED_COLORS:
        return _NAMED_COLORS[v]
    if v.startswith("#"):
        h = v[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h[:3])
        return h[:6] if len(h) >= 6 else None
    m = re.match(r"rgba?\(\s*(\d+)[,\s]+(\d+)[,\s]+(\d+)", v)
    if m:
        return "".join(f"{min(255, int(g)):02x}" for g in m.groups())
    return None


def _nearly_white(hex6: str) -> bool:
    try:
        return all(int(hex6[i : i + 2], 16) >= 0xF5 for i in (0, 2, 4))
    except ValueError:
        return False


def _number(value: str) -> float | None:
    m = _NUMBER.match(value)
    return float(m.group(0)) if m else None


def hiding_reason(style: str) -> str | None:
    """Why this CSS makes text invisible to a person, or None if it does not.

    The style is split into a {property: value} dict with plain string
    operations, and each check is a dict lookup. A page can carry thousands
    of CSS rules, so this function has to be cheap.
    """
    if not style:
        return None
    decls: dict[str, str] = {}
    for declaration in style.lower().split(";"):
        name, _, value = declaration.partition(":")
        if value:
            decls[name.strip()] = value.replace("!important", "").strip()
    if not decls:
        return None

    if decls.get("display", "").startswith("none"):
        return "css_hidden"
    if decls.get("visibility") in ("hidden", "collapse"):
        return "css_hidden"

    colour = decls.get("color", "")
    if "opacity" in decls and _number(decls["opacity"]) == 0:
        return "css_transparent"
    if colour.startswith("transparent") or (colour and _ALPHA_ZERO.search(colour)):
        return "css_transparent"

    indent = _number(decls.get("text-indent", ""))
    if indent is not None and indent <= -100:
        return "css_offscreen"
    for name in _OFFSET_PROPS:
        offset = _number(decls.get(name, ""))
        if offset is not None and offset <= -100:
            return "css_offscreen"
    clip, clip_path = decls.get("clip", ""), decls.get("clip-path", "")
    if clip.replace(" ", "").startswith("rect(0"):
        return "css_offscreen"
    if clip_path.replace(" ", "").startswith(("inset(50%", "inset(100%")):
        return "css_offscreen"
    overflow = decls.get("overflow", "") + decls.get("overflow-x", "") + decls.get("overflow-y", "")
    if "hidden" in overflow and any(decls.get(name) in ("0", "0px") for name in _SIZE_PROPS):
        return "css_offscreen"

    font_size = decls.get("font-size", "")
    size = _number(font_size)
    if size is not None:
        unit = font_size[len(_NUMBER.match(font_size).group(0)) :].strip() or "px"
        if size <= 0 or (unit in ("px", "pt") and size <= 1):
            return "css_tiny"
        if (unit in ("em", "rem") and size <= 0.1) or (unit == "%" and size <= 10):
            return "css_tiny"

    if colour:
        fg = _colour(colour)
        background = decls.get("background-color") or decls.get("background")
        bg = _colour(background) if background else None
        if fg and bg and fg == bg:
            return "css_same_colour"
        # White text with no background of its own: invisible on a white page.
        if fg and bg is None and _nearly_white(fg):
            return "css_white_text"
    return None


@dataclass
class HiddenSegment:
    text: str
    how: str


@dataclass
class Page:
    is_html: bool
    visible_text: str
    title: str = ""
    h1: str = ""
    hidden: list[HiddenSegment] = field(default_factory=list)
    comments: list[str] = field(default_factory=list)
    attr_texts: list[tuple[str, str]] = field(default_factory=list)
    meta: dict[str, str] = field(default_factory=dict)
    canonical: str = ""
    structured: list[dict] = field(default_factory=list)  # JSON-LD and microdata items
    jsonld_errors: int = 0

    @cached_property
    def human_copy(self) -> str:
        """Everything a person reads: title, main heading and visible text."""
        return f"{self.title}. {self.h1}. {self.visible_text}"


_MAYBE_HIDING = re.compile(
    r"none|hidden|collapse|opacity|indent|clip|font-size|transparent|rgba|-\d{3}|:\s*0|#fff|white",
    re.I,
)


@lru_cache(maxsize=256)
def _selectors_in_css(css: str) -> tuple[tuple[str, str], ...]:
    """Which .class / #id selectors in a stylesheet hide their element.

    Cached by the stylesheet's text: pages of one site share their inline
    CSS, so across a feed this is worked out once per site, not once per page.
    """
    found: dict[str, str] = {}
    # Split on "}" and then on the last "{": plain string operations, so the
    # time grows in step with the size of the stylesheet whatever it contains.
    # (A regular expression here took minutes on a stylesheet built to stall it.)
    for chunk in css[:200_000].split("}"):
        selectors, brace, body = chunk.rpartition("{")
        if not brace or not _MAYBE_HIDING.search(body):
            continue
        selectors = selectors.rpartition("{")[2]  # inside @media, keep the inner selector
        reason = hiding_reason(body.strip())
        if not reason:
            continue
        for selector in selectors.split(","):
            parts = selector.strip().split()
            last = parts[-1] if parts else ""
            if _SIMPLE_SELECTOR.match(last):
                for token in re.findall(r"[.#][\w-]+", last):
                    found[token.lower()] = reason
    return tuple(found.items())


def _hidden_selectors(tree: LexborHTMLParser) -> dict[str, str]:
    found: dict[str, str] = {}
    for node in tree.css("style"):
        found.update(_selectors_in_css(node.text() or ""))
    return found


def _flatten_jsonld(data: object, out: list[dict], depth: int = 0) -> None:
    if depth > 4 or len(out) >= 50:
        return
    if isinstance(data, list):
        for item in data:
            _flatten_jsonld(item, out, depth + 1)
    elif isinstance(data, dict):
        if "@graph" in data:
            _flatten_jsonld(data["@graph"], out, depth + 1)
        else:
            out.append({**data, "_origin": "jsonld"})


def _microdata(tree: LexborHTMLParser) -> list[dict]:
    items = []
    for scope in tree.css("[itemscope]")[:30]:
        item: dict = {
            "@type": (scope.attributes.get("itemtype") or "").rstrip("/").rsplit("/", 1)[-1],
            "_origin": "microdata",
        }
        for prop in scope.css("[itemprop]")[:80]:
            attrs = prop.attributes
            name = (attrs.get("itemprop") or "").strip()
            value = (
                attrs.get("content")
                or attrs.get("datetime")
                or (attrs.get("href") if prop.tag in ("a", "link") else None)
                or prop.text(separator=" ", strip=True)
            )
            if name and value and name not in item:
                item[name] = squash(value)[:2000]
        if len(item) > 2:
            items.append(item)
    return items


def _element_hidden(node: LexborNode, selectors: dict[str, str]) -> str | None:
    attrs = node.attributes
    if "hidden" in attrs:
        return "attr_hidden"
    reason = hiding_reason(attrs.get("style") or "")
    if reason:
        return reason
    classes = (attrs.get("class") or "").lower().split()
    for cls in classes:
        if cls in HIDING_CLASSES:
            return "css_class"
        if "." + cls in selectors:
            return selectors["." + cls]
    node_id = attrs.get("id")
    if node_id and "#" + node_id.lower() in selectors:
        return selectors["#" + node_id.lower()]
    return None


_TEXT_ATTRS = ("alt", "title", "aria-label", "placeholder")


def parse_html(html: str) -> Page:
    html = html[:MAX_HTML_CHARS]
    tree = LexborHTMLParser(html)
    page = Page(is_html=True, visible_text="")

    title = tree.css_first("title")
    page.title = squash(title.text()) if title else ""

    # --- channels written only for machines -------------------------------
    for node in tree.css("meta"):
        attrs = node.attributes
        name = (attrs.get("property") or attrs.get("name") or "").strip().lower()
        content = attrs.get("content")
        if name and content and "itemprop" not in attrs:
            page.meta.setdefault(name, squash(content)[:2000])
    link = tree.css_first('link[rel="canonical"]')
    if link:
        page.canonical = (link.attributes.get("href") or "").strip()

    for node in tree.css('script[type="application/ld+json"]'):
        raw = (node.text() or "").strip()
        if not raw:
            continue
        try:
            _flatten_jsonld(json.loads(raw[:MAX_JSONLD_CHARS], strict=False), page.structured)
        except (ValueError, RecursionError):
            page.jsonld_errors += 1
    page.structured.extend(_microdata(tree))

    # Comments are found with str.find, not a regular expression: thousands of
    # "<!--" with no closing "-->" made the regular expression take over a minute.
    position = 0
    while len(page.comments) < 50:
        start = html.find("<!--", position)
        end = html.find("-->", start + 4) if start >= 0 else -1
        if end < 0:
            break
        text = squash(html[start + 4 : min(end, start + 4 + 4000)])
        if len(text) >= 12 and not text.startswith("[if"):
            page.comments.append(text[:2000])
        position = end + 3

    for node in tree.css("template"):
        text = squash(_TAGS.sub(" ", node.html or ""))
        if text:
            page.hidden.append(HiddenSegment(text[:4000], "template"))
    for node in tree.css("noscript"):
        text = squash(_TAGS.sub(" ", node.text(separator=" ") or ""))
        if text:
            page.hidden.append(HiddenSegment(text[:4000], "noscript"))

    # --- split hidden elements from visible ones ---------------------------
    # The candidates are picked by CSS selectors, which the parser matches in
    # C. Walking every element in Python cost about 2.5 ms per 1,000 elements.
    selectors = _hidden_selectors(tree)
    class_selectors = [f".{name}" for name in sorted(HIDING_CLASSES)]
    class_selectors += [token for token in selectors if _SAFE_TOKEN.match(token)]
    candidates = tree.css(", ".join(["[hidden]", "[style]", *class_selectors]))
    hidden_ids: set[int] = set()
    hidden_nodes: list[tuple[LexborNode, str]] = []
    for node in candidates:  # document order: an ancestor always comes first
        if node.tag in SKIP_TAGS:
            continue
        reason = _element_hidden(node, selectors)
        if not reason:
            continue
        # Is this element inside one we already marked hidden? Look up at most
        # MAX_ANCESTORS parents: real pages are rarely 40 levels deep, and an
        # unbounded walk let a crafted page (very deep, many hidden leaves)
        # cost seconds. Past the cap a text may be listed twice, which is harmless.
        parent, nested = node.parent, False
        for _ in range(MAX_ANCESTORS):
            if parent is None:
                break
            if parent.mem_id in hidden_ids:
                nested = True
                break
            parent = parent.parent
        hidden_ids.add(node.mem_id)
        if not nested:
            hidden_nodes.append((node, reason))

    for node, reason in hidden_nodes:
        text = squash(node.text(separator=" ", strip=True))
        if text:
            page.hidden.append(HiddenSegment(text[:4000], reason))
        node.decompose()

    # Attributes of the elements that are left, i.e. the visible ones.
    body = tree.body
    if body is not None:
        for node in body.css("[alt], [title], [aria-label], [placeholder]"):
            attrs = node.attributes
            for name in _TEXT_ATTRS:
                value = attrs.get(name)
                if value and len(value) >= 12:
                    page.attr_texts.append((name, squash(value)[:1000]))
        for node in body.css('input[type="hidden"]'):
            value = node.attributes.get("value")
            if value and len(value) >= 12:
                page.attr_texts.append(("input[hidden]", squash(value)[:1000]))
    for name in ("description", "keywords"):
        if name in page.meta:
            page.attr_texts.append((f"meta[{name}]", page.meta[name]))

    tree.strip_tags(["script", "style", "template", "noscript"])
    h1 = tree.css_first("h1")
    page.h1 = squash(h1.text(separator=" ", strip=True)) if h1 else ""
    body = tree.body
    page.visible_text = squash(body.text(separator=" ", strip=True)) if body else ""
    return page


def parse_text(text: str) -> Page:
    return Page(is_html=False, visible_text=text[:MAX_HTML_CHARS])
