# SPDX-License-Identifier: Apache-2.0
"""Poll recipes and write Atom files."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from .article import extract_article, short_summary
from .http import Blocked, PoliteClient
from .listing import extract_listing, items_from_json, parse_sitemap

MAX_KEPT = 200
MAX_ARTICLE_FETCH = 5  # new article pages fetched per poll, for titles and summaries


def _state_path(state_dir: Path, slug: str) -> Path:
    return state_dir / f"{slug}.json"


def load_state(state_dir: Path, slug: str) -> dict:
    p = _state_path(state_dir, slug)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"last_poll": 0, "items": {}, "last_error": None}


def save_state(state_dir: Path, slug: str, state: dict) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    _state_path(state_dir, slug).write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


def due(recipe: dict, state: dict, now: float | None = None) -> bool:
    now = now or time.time()
    minutes = max(10, int(recipe.get("interval_minutes", 15)))  # never faster than 10 minutes
    return now - state.get("last_poll", 0) >= minutes * 60


def fetch_items(recipe: dict, client: PoliteClient) -> list[dict]:
    m, url = recipe["method"], recipe["url"]
    if m == "sitemap":
        r = client.get(recipe["sitemap_url"])
        _, rows = parse_sitemap(r.content)
        pre = recipe.get("path_prefix")
        if pre:
            rows = [x for x in rows if urlsplit(x["url"]).path.startswith(pre)]
        rows.sort(key=lambda x: x.get("published") or "", reverse=True)
        return rows[:40]
    if m == "json_api":
        r = client.get(recipe["api_url"])
        return items_from_json(r.json(), recipe["mapping"], url)
    if m == "html":
        return extract_listing(client.get(url).text, url, url_regex=recipe.get("url_regex"))
    if m == "render":
        from . import browser
        return extract_listing(browser.render(url, client, record_json=False).html, url,
                               url_regex=recipe.get("url_regex"))
    return []  # "feed" recipes are read directly by the reader, nothing to build


def _slug_title(url: str) -> str:
    last = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    last = last.rsplit(".", 1)[0]
    return last.replace("-", " ").replace("_", " ").strip().capitalize()


def enrich(items: list[dict], client: PoliteClient, budget: int = MAX_ARTICLE_FETCH) -> None:
    """Fill missing title, date and summary from the article page, a few per poll."""
    for it in items:
        if budget <= 0:
            break
        if it.get("title") and it.get("summary") and it.get("published"):
            continue
        if it.get("fetched"):
            continue
        it["fetched"] = True
        try:
            r = client.get(it["url"])
        except (Blocked, httpx.HTTPError):
            continue
        budget -= 1
        a = extract_article(r.text, it["url"])
        it["title"] = it.get("title") or a["title"]
        it["published"] = it.get("published") or a["published"]
        it["summary"] = it.get("summary") or short_summary(a["text"])


def poll_recipe(recipe: dict, client: PoliteClient, state_dir: Path, now: float | None = None) -> dict:
    """Poll one recipe and update its state. Returns the state."""
    state = load_state(state_dir, recipe["slug"])
    now = now or time.time()
    try:
        fresh = fetch_items(recipe, client)
        state["last_error"] = None
    except (Blocked, httpx.HTTPError, ValueError) as e:
        state["last_error"] = str(e)
        state["last_poll"] = now
        save_state(state_dir, recipe["slug"], state)
        return state
    for it in fresh:
        old = state["items"].get(it["url"])
        if old:
            for k in ("title", "published", "summary"):
                if not old.get(k) and it.get(k):
                    old[k] = it[k]
        else:
            it["first_seen"] = datetime.fromtimestamp(now, timezone.utc).isoformat()
            state["items"][it["url"]] = it
    enrich(sorted(state["items"].values(), key=lambda i: i["first_seen"], reverse=True), client)
    for it in state["items"].values():
        if not it.get("title"):
            it["title"] = _slug_title(it["url"])
    if len(state["items"]) > MAX_KEPT:
        keep = sorted(state["items"].values(), key=lambda i: i["first_seen"], reverse=True)[:MAX_KEPT]
        state["items"] = {i["url"]: i for i in keep}
    state["last_poll"] = now
    save_state(state_dir, recipe["slug"], state)
    return state


def write_atom(recipe: dict, state: dict, out_dir: Path, base_url: str = "") -> Path:
    from feedgen.feed import FeedGenerator

    out_dir.mkdir(parents=True, exist_ok=True)
    fg = FeedGenerator()
    fg.id(recipe["url"])
    fg.title(recipe.get("name") or recipe["url"])
    fg.link(href=recipe["url"], rel="alternate")
    fg.link(href=f"{base_url}/{recipe['slug']}.atom", rel="self")
    fg.updated(datetime.now(timezone.utc))
    fg.generator("sitefeed")
    items = sorted(state["items"].values(), key=lambda i: i.get("published") or i["first_seen"], reverse=True)
    for it in items[:100]:
        fe = fg.add_entry(order="append")
        fe.id(it["url"])
        fe.title(it["title"])
        fe.link(href=it["url"])
        when = it.get("published") or it["first_seen"]
        fe.published(datetime.fromisoformat(when))
        fe.updated(datetime.fromisoformat(when))
        if it.get("summary"):
            fe.summary(it["summary"])
    path = out_dir / f"{recipe['slug']}.atom"
    fg.atom_file(str(path), pretty=True)
    return path


def poll_all(recipes: list[dict], client: PoliteClient, state_dir: Path, out_dir: Path,
             force: bool = False, only: str | None = None, base_url: str = "") -> list[tuple[str, str]]:
    """Poll everything that is due, one site at a time. Returns [(slug, status)]."""
    report = []
    for r in recipes:
        if only and r["slug"] != only:
            continue
        if r["method"] == "feed":
            report.append((r["slug"], "feed: read it directly at " + r["feed_url"]))
            continue
        st = load_state(state_dir, r["slug"])
        if not force and not due(r, st):
            report.append((r["slug"], "not due"))
            continue
        st = poll_recipe(r, client, state_dir)
        if st["last_error"]:
            report.append((r["slug"], "error: " + st["last_error"]))
            continue
        write_atom(r, st, out_dir, base_url)
        report.append((r["slug"], f"ok, {len(st['items'])} items"))
    write_opml(recipes, out_dir, base_url)
    return report


def write_opml(recipes: list[dict], out_dir: Path, base_url: str) -> None:
    from xml.sax.saxutils import quoteattr
    rows = []
    for r in recipes:
        url = r["feed_url"] if r["method"] == "feed" else f"{base_url}/{r['slug']}.atom"
        rows.append(f"    <outline type=\"rss\" text={quoteattr(r.get('name') or r['slug'])} xmlUrl={quoteattr(url)}/>")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "feeds.opml").write_text(
        '<?xml version="1.0"?>\n<opml version="2.0"><head><title>sitefeed</title></head><body>\n'
        + "\n".join(rows) + "\n</body></opml>\n", encoding="utf-8")
