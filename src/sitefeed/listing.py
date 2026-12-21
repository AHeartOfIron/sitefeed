# SPDX-License-Identifier: Apache-2.0
"""Parsers that turn pages, sitemaps and JSON into lists of items.

An item is a dict: {"url", "title", "published" (ISO string or None), "summary"}.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit, urldefrag

from lxml import etree, html as lhtml


# ---------------------------------------------------------------- dates
def parse_date(value) -> str | None:
    """Parse many date shapes into an ISO 8601 UTC string. Returns None if unsure."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1e12:
            ts /= 1000.0
        if ts < 1e8:
            return None
        return datetime.fromtimestamp(ts, timezone.utc).isoformat()
    s = str(value).strip()
    if not s:
        return None
    if re.fullmatch(r"\d{9,13}", s):
        return parse_date(int(s))
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        d = None
    if d is None:
        try:
            from email.utils import parsedate_to_datetime
            d = parsedate_to_datetime(s)
        except (TypeError, ValueError):
            d = None
    if d is None:
        try:
            import dateparser
            d = dateparser.parse(s, settings={"RETURN_AS_TIMEZONE_AWARE": True, "TO_TIMEZONE": "UTC"})
        except Exception:
            d = None
    if d is None:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc).isoformat()


# ---------------------------------------------------------------- HTML listing
_WS = re.compile(r"\s+")
_DATE_IN_TEXT = re.compile(
    r"\b(\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?)?|\d{1,2}[./]\d{1,2}[./]\d{4}|"
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d{1,2},? \d{4}|"
    r"\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{4})\b")
_NAV_TAGS = {"nav", "header", "footer", "aside"}


def _host(url: str) -> str:
    h = urlsplit(url).netloc.lower()
    return h[4:] if h.startswith("www.") else h


def _clean(text: str) -> str:
    return _WS.sub(" ", text or "").strip()


def extract_listing(html_text: str, base_url: str, min_words: int = 4, min_chars: int = 25,
                    url_regex: str | None = None) -> list[dict]:
    """Find headline links on a listing page. Pure function, no network."""
    try:
        doc = lhtml.fromstring(html_text)
    except (etree.ParserError, ValueError):
        return []
    rx = re.compile(url_regex) if url_regex else None
    base_host = _host(base_url)
    out: dict[str, dict] = {}
    for a in doc.iter("a"):
        href = a.get("href")
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        url = urldefrag(urljoin(base_url, href))[0]
        if _host(url) != base_host or not url.startswith("http"):
            continue
        in_nav = any(p.tag in _NAV_TAGS for p in a.iterancestors())
        if in_nav:
            continue
        heading = a.xpath(".//h1|.//h2|.//h3|.//h4")
        title = _clean(heading[0].text_content()) if heading else _clean(a.text_content())
        if len(title) < min_chars or len(title.split()) < min_words:
            continue
        path = urlsplit(url).path
        if path.strip("/") == "" or path.rstrip("/") == urlsplit(base_url).path.rstrip("/"):
            continue
        if rx and not rx.search(url):
            continue
        published = None
        node = a
        for _ in range(4):
            node = node.getparent()
            if node is None:
                break
            t = node.xpath(".//time[@datetime]")
            if t:
                published = parse_date(t[0].get("datetime"))
                break
            if node.tag in ("ul", "ol", "body", "main", "section"):
                break
            m = _DATE_IN_TEXT.search(_clean(node.text_content())[:600])
            if m:
                published = parse_date(m.group(1))
                if published:
                    break
        if url not in out:
            out[url] = {"url": url, "title": title, "published": published, "summary": ""}
    items = list(out.values())
    # Keep the dominant path section, which drops "about us" style links.
    if len(items) >= 8:
        sections: dict[str, int] = {}
        for it in items:
            seg = urlsplit(it["url"]).path.strip("/").split("/")[0]
            sections[seg] = sections.get(seg, 0) + 1
        top = max(sections, key=sections.get)
        if sections[top] >= len(items) * 0.4:
            items = [i for i in items if urlsplit(i["url"]).path.strip("/").split("/")[0] == top]
    return items


# ---------------------------------------------------------------- sitemap
def _local(tag) -> str:
    return tag.split("}", 1)[-1] if isinstance(tag, str) else ""


def parse_sitemap(xml_bytes: bytes) -> tuple[str, list[dict]]:
    """Return ("index", [{loc,lastmod}]) or ("urlset", [{url,title,published,summary}])."""
    try:
        root = etree.fromstring(xml_bytes, parser=etree.XMLParser(resolve_entities=False, no_network=True, recover=True))
    except etree.XMLSyntaxError:
        return "urlset", []
    if root is None:
        return "urlset", []
    kind = "index" if _local(root.tag) == "sitemapindex" else "urlset"
    rows = []
    for el in root:
        fields: dict[str, str] = {}
        for ch in el.iter():
            name = _local(ch.tag)
            if ch.text and ch.text.strip() and name in ("loc", "lastmod", "title", "publication_date", "keywords"):
                fields.setdefault(name, ch.text.strip())
        if "loc" not in fields:
            continue
        if kind == "index":
            rows.append({"loc": fields["loc"], "lastmod": parse_date(fields.get("lastmod"))})
        else:
            pub = parse_date(fields.get("publication_date")) or parse_date(fields.get("lastmod"))
            rows.append({"url": fields["loc"], "title": fields.get("title", ""), "published": pub,
                         "summary": ""})
    return kind, rows


# ---------------------------------------------------------------- JSON lists
TITLE_KEYS = ("title", "headline", "name", "heading", "titel", "titre", "title_text")
URL_KEYS = ("url", "link", "href", "permalink", "canonicalUrl", "canonical_url", "uri", "web_url", "path")
DATE_KEYS = ("published", "publishedAt", "published_at", "publishedDate", "datePublished", "date", "pubDate",
             "created", "createdAt", "created_at", "time", "timestamp", "updated", "lastmod", "display_date")
SUMMARY_KEYS = ("summary", "description", "excerpt", "lead", "abstract", "teaser", "subtitle", "standfirst")


def _pick(d: dict, keys) -> str | None:
    lower = {k.lower(): k for k in d}
    for k in keys:
        if k.lower() in lower:
            return lower[k.lower()]
    return None


def find_article_list(obj, _path=()) -> dict | None:
    """Search any JSON value for the best list of article-like dicts.

    Returns {"path": [...], "title": key, "url": key, "date": key|None, "summary": key|None, "count": n}
    """
    best: dict | None = None

    def score(m: dict) -> int:
        return m["count"] * 2 + (5 if m["date"] else 0) + (2 if m["summary"] else 0)

    def walk(node, path):
        nonlocal best
        if isinstance(node, list):
            dicts = [x for x in node if isinstance(x, dict)]
            if len(dicts) >= 5 and len(dicts) >= 0.8 * len(node):
                tk = _pick(dicts[0], TITLE_KEYS)
                uk = _pick(dicts[0], URL_KEYS)
                if tk and uk:
                    good = [d for d in dicts if isinstance(d.get(tk), str) and len(d[tk]) >= 15
                            and isinstance(d.get(uk), str) and d[uk]]
                    if len(good) >= 0.7 * len(dicts):
                        m = {"path": list(path), "title": tk, "url": uk,
                             "date": _pick(dicts[0], DATE_KEYS), "summary": _pick(dicts[0], SUMMARY_KEYS),
                             "count": len(good)}
                        if best is None or score(m) > score(best):
                            best = m
            for i, x in enumerate(node[:50]):
                walk(x, path + (i,))
        elif isinstance(node, dict):
            for k, v in node.items():
                walk(v, path + (k,))

    walk(obj, _path)
    return best


def items_from_json(obj, mapping: dict, base_url: str) -> list[dict]:
    node = obj
    for key in mapping["path"]:
        try:
            node = node[key]
        except (KeyError, IndexError, TypeError):
            return []
    if not isinstance(node, list):
        return []
    out = []
    for d in node:
        if not isinstance(d, dict):
            continue
        title, link = d.get(mapping["title"]), d.get(mapping["url"])
        if not isinstance(title, str) or not isinstance(link, str) or not link:
            continue
        summary = d.get(mapping["summary"]) if mapping.get("summary") else ""
        out.append({
            "url": urljoin(base_url, link),
            "title": _clean(re.sub(r"<[^>]+>", " ", title)),
            "published": parse_date(d.get(mapping["date"])) if mapping.get("date") else None,
            "summary": _clean(re.sub(r"<[^>]+>", " ", summary)) if isinstance(summary, str) else "",
        })
    return out


def find_feed_links(html_text: str, base_url: str) -> list[str]:
    try:
        doc = lhtml.fromstring(html_text)
    except (etree.ParserError, ValueError):
        return []
    found = []
    for link in doc.xpath("//link[@rel='alternate']"):
        t = (link.get("type") or "").lower()
        if ("rss" in t or "atom" in t) and link.get("href"):
            found.append(urljoin(base_url, link.get("href")))
    return found


def looks_like_feed(text: str) -> bool:
    head = text.lstrip()[:500].lower()
    return head.startswith(("<?xml", "<rss", "<feed", "<rdf")) and any(
        t in text[:3000].lower() for t in ("<rss", "<feed", "<rdf:rdf"))
