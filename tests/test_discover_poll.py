# SPDX-License-Identifier: Apache-2.0
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sitefeed.discover import discover
from sitefeed.http import Blocked
from sitefeed.poll import due, poll_all
from sitefeed.recipe import load_recipes, save_recipe

NOW = datetime.now(timezone.utc).strftime("%Y-%m-%d")
PAGE = "<html><head></head><body><p>nothing here</p></body></html>"
SITEMAP = ('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           + "".join(f"<url><loc>https://n.test/news/story-number-{i}</loc><lastmod>{NOW}</lastmod></url>" for i in range(6))
           + "</urlset>")
ARTICLE = ("<html><head><title>Story title</title></head><body><article><h1>Story title</h1>"
           + "<p>The plant fire was reported on Sunday and crews are at the scene. </p>" * 6 + "</article></body></html>")


def test_discover_prefers_feed(mk):
    c = mk({"https://n.test/": (200, "text/html", '<link rel="alternate" type="application/rss+xml" href="/f.xml">'),
            "https://n.test/f.xml": (200, "application/rss+xml", '<?xml version="1.0"?><rss version="2.0"><channel><title>x</title></channel></rss>')})
    r = discover("https://n.test/", c, use_browser=False)
    assert r["method"] == "feed" and r["feed_url"] == "https://n.test/f.xml"


def test_discover_sitemap_then_poll_writes_atom(mk, tmp_path: Path):
    routes = {"https://n.test/": (200, "text/html", PAGE),
              "https://n.test/sitemap.xml": (200, "application/xml", SITEMAP)}
    routes.update({f"https://n.test/news/story-number-{i}": (200, "text/html", ARTICLE) for i in range(6)})
    c = mk(routes)
    r = discover("https://n.test/", c, use_browser=False)
    assert r["method"] == "sitemap"
    save_recipe(r, tmp_path / "recipes")
    recipes = load_recipes(tmp_path / "recipes")
    rep = poll_all(recipes, c, tmp_path / "state", tmp_path / "out", force=True, base_url="http://127.0.0.1:8765")
    assert rep[0][1].startswith("ok")
    atom = (tmp_path / "out" / f"{r['slug']}.atom").read_text(encoding="utf-8")
    assert "Story title" in atom and "story-number-0" in atom
    assert "xmlUrl" in (tmp_path / "out" / "feeds.opml").read_text()


def test_discover_nothing_found(mk):
    c = mk({"https://n.test/": (200, "text/html", PAGE)})
    with pytest.raises(LookupError):
        discover("https://n.test/", c, use_browser=False)


def test_discover_refuses_challenge(mk):
    c = mk({"https://n.test/": (403, "text/html", "<title>Just a moment...</title>")})
    with pytest.raises(Blocked):
        discover("https://n.test/", c, use_browser=False)


def test_discover_respects_robots(mk):
    c = mk({"https://n.test/robots.txt": (200, "text/plain", "User-agent: *\nDisallow: /\n"),
            "https://n.test/": (200, "text/html", PAGE)})
    with pytest.raises(Blocked):
        discover("https://n.test/", c, use_browser=False)


def test_interval_never_below_ten_minutes():
    assert not due({"interval_minutes": 1}, {"last_poll": 1000}, now=1000 + 9 * 60)
    assert due({"interval_minutes": 1}, {"last_poll": 1000}, now=1000 + 10 * 60)
