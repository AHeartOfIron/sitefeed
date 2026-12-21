# SPDX-License-Identifier: Apache-2.0
from sitefeed.listing import (extract_listing, find_article_list, find_feed_links, items_from_json,
                              looks_like_feed, parse_date, parse_sitemap)

LISTING = """<html><body><nav><a href="/about-us-and-our-long-mission">About us and our long mission page</a></nav>
<main>
<article><time datetime="2026-12-20T10:00:00Z"></time><a href="/news/2026/fire-at-chemical-plant-near-city">Fire breaks out at chemical plant near the city</a></article>
<article><a href="/news/2026/flood-warning-for-river-valley"><h3>Flood warning issued for the whole river valley</h3></a><span>20 December 2026</span></article>
<article><a href="/news/2026/short">Short</a></article>
<article><a href="https://other.test/news/x-y-z-long-headline-here">Different site long headline text here</a></article>
</main></body></html>"""


def test_listing_extracts_headlines_dates_and_skips_nav():
    items = extract_listing(LISTING, "https://news.test/")
    urls = [i["url"] for i in items]
    assert urls == ["https://news.test/news/2026/fire-at-chemical-plant-near-city",
                    "https://news.test/news/2026/flood-warning-for-river-valley"]
    assert items[0]["published"].startswith("2026-12-20T10:00")
    assert items[1]["published"].startswith("2026-12-20")


def test_parse_date_shapes():
    assert parse_date("2026-12-20T10:00:00+01:00").startswith("2026-12-20T09:00")
    assert parse_date(1766224800).startswith("2025-12-20")
    assert parse_date(1766224800000).startswith("2025-12-20")
    assert parse_date("Sat, 20 Dec 2026 10:00:00 GMT").startswith("2026-12-20T10:00")
    assert parse_date("nonsense") is None


def test_sitemap_news_and_index():
    xml = b"""<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
    <url><loc>https://n.test/a1</loc><news:news><news:publication_date>2026-12-20T08:00:00Z</news:publication_date><news:title>Bridge collapses in port city</news:title></news:news></url>
    <url><loc>https://n.test/a2</loc><lastmod>2026-12-19</lastmod></url></urlset>"""
    kind, rows = parse_sitemap(xml)
    assert kind == "urlset" and rows[0]["title"] == "Bridge collapses in port city"
    assert rows[1]["published"].startswith("2026-12-19")
    kind, rows = parse_sitemap(b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://n.test/s1.xml</loc></sitemap></sitemapindex>')
    assert kind == "index" and rows[0]["loc"].endswith("s1.xml")


def _articles(n=6):
    return [{"headline": f"Headline number {i} about something big", "link": f"/story/{i}", "publishedAt": "2026-12-20T10:00:00Z",
             "excerpt": "text"} for i in range(n)]


def test_find_article_list_nested():
    obj = {"meta": {"x": 1}, "data": {"items": _articles()}, "other": [1, 2, 3]}
    m = find_article_list(obj)
    assert m["path"] == ["data", "items"] and m["title"] == "headline" and m["url"] == "link"
    assert m["date"] == "publishedAt" and m["summary"] == "excerpt"
    items = items_from_json(obj, m, "https://n.test/page")
    assert items[0]["url"] == "https://n.test/story/0" and items[0]["published"].startswith("2026-12-20")


def test_find_article_list_rejects_non_articles():
    assert find_article_list({"rows": [{"id": i, "name": "x"} for i in range(10)]}) is None


def test_feed_detection():
    assert looks_like_feed('<?xml version="1.0"?><rss version="2.0"><channel></channel></rss>')
    assert not looks_like_feed("<html><body></body></html>")
    html = '<head><link rel="alternate" type="application/atom+xml" href="/atom"></head>'
    assert find_feed_links(html, "https://n.test/") == ["https://n.test/atom"]
