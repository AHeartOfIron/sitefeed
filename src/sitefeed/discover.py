# SPDX-License-Identifier: Apache-2.0
"""Find the cheapest working way to follow a site.

Order: feed link, sitemap, static listing, then (only if the page needs JavaScript)
hidden JSON API, then rendered listing.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlsplit

import httpx

from .http import Blocked, PoliteClient
from .listing import (extract_listing, find_article_list, find_feed_links, items_from_json,
                      looks_like_feed, parse_sitemap)
from .recipe import slugify

COMMON_FEED_PATHS = ("/feed", "/rss", "/rss.xml", "/feed.xml", "/atom.xml")
COMMON_SITEMAPS = ("/news-sitemap.xml", "/sitemap_news.xml", "/sitemap.xml")


def _recent(rows, days=45) -> int:
    cut = datetime.now(timezone.utc) - timedelta(days=days)
    n = 0
    for r in rows:
        if r.get("published"):
            try:
                if datetime.fromisoformat(r["published"]) >= cut:
                    n += 1
            except ValueError:
                pass
    return n


def _base(url: str, name: str | None) -> dict:
    return {"slug": slugify(url), "name": name or urlsplit(url).netloc, "url": url,
            "interval_minutes": 15}


def try_feed(client: PoliteClient, url: str, page_html: str | None) -> dict | None:
    cands = find_feed_links(page_html, url) if page_html else []
    root = f"{urlsplit(url).scheme}://{urlsplit(url).netloc}"
    cands += [root + p for p in COMMON_FEED_PATHS]
    for c in dict.fromkeys(cands):
        try:
            r = client.get(c)
        except (Blocked, httpx.HTTPError):
            continue
        if looks_like_feed(r.text):
            return {"method": "feed", "feed_url": c}
    return None


def try_sitemap(client: PoliteClient, url: str) -> dict | None:
    root = f"{urlsplit(url).scheme}://{urlsplit(url).netloc}"
    cands = client.robots_sitemaps(url) + [root + p for p in COMMON_SITEMAPS]
    prefix = urlsplit(url).path.rstrip("/")
    for sm in dict.fromkeys(cands):
        try:
            r = client.get(sm)
        except (Blocked, httpx.HTTPError):
            continue
        kind, rows = parse_sitemap(r.content)
        chosen = sm
        if kind == "index":
            kids = sorted(rows, key=lambda x: ("news" in x["loc"].lower(), x.get("lastmod") or ""), reverse=True)[:2]
            rows = []
            for k in kids:
                try:
                    r2 = client.get(k["loc"])
                except (Blocked, httpx.HTTPError):
                    continue
                k2, rows2 = parse_sitemap(r2.content)
                if k2 == "urlset" and rows2:
                    if not rows:
                        chosen = k["loc"]
                    rows += rows2
        if prefix:
            sub = [x for x in rows if urlsplit(x["url"]).path.startswith(prefix)]
            if len(sub) >= 5:
                rows = sub
        if len(rows) >= 5 and _recent(rows) >= 3:
            rec = {"method": "sitemap", "sitemap_url": chosen}
            if prefix and all(urlsplit(x["url"]).path.startswith(prefix) for x in rows):
                rec["path_prefix"] = prefix
            return rec
    return None


def try_html(page_html: str, url: str) -> dict | None:
    items = extract_listing(page_html, url)
    if len(items) >= 8:
        return {"method": "html", "sample": len(items)}
    return None


def try_browser(client: PoliteClient, url: str) -> dict | None:
    from . import browser

    rendered = browser.render(url, client)
    best = None
    for api_url, obj in rendered.json_responses:
        m = find_article_list(obj)
        if m and (best is None or m["count"] > best[1]["count"]):
            best = (api_url, m)
    if best:
        api_url, m = best
        # Verify we can poll it with plain HTTP, no cookies, and get the same shape.
        try:
            r = client.get(api_url)
            items = items_from_json(r.json(), m, url)
        except (Blocked, httpx.HTTPError, ValueError):
            items = []
        if len(items) >= 5:
            return {"method": "json_api", "api_url": api_url,
                    "mapping": {k: m[k] for k in ("path", "title", "url", "date", "summary")}}
    items = extract_listing(rendered.html, url)
    if len(items) >= 5:
        return {"method": "render", "sample": len(items), "interval_minutes": 30}
    return None


def discover(url: str, client: PoliteClient, name: str | None = None, use_browser: bool = True) -> dict:
    """Return a recipe dict. Raises Blocked if the site refuses us, LookupError if nothing works."""
    recipe = _base(url, name)
    page_html = client.get(url).text
    steps = [lambda: try_feed(client, url, page_html), lambda: try_sitemap(client, url),
             lambda: try_html(page_html, url)]
    for step in steps:
        found = step()
        if found:
            recipe.update(found)
            return recipe
    if use_browser:
        found = try_browser(client, url)
        if found:
            recipe.update(found)
            return recipe
    raise LookupError("no method found (no feed, sitemap, listing or JSON API)")
