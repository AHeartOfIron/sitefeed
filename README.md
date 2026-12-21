# sitefeed

Many news sites have no RSS feed. sitefeed finds the cheapest polite way to follow them and gives you a normal Atom feed. Any feed reader can then read it.

## What it does

For a site URL, `sitefeed discover` tries these methods in order and saves the first that works:

1. **feed**: the site already has RSS or Atom (found by autodiscovery or common paths). Nothing to build.
2. **sitemap**: a news sitemap or a normal sitemap with fresh dates.
3. **html**: the listing page already contains headline links in plain HTML.
4. **json_api**: the page loads its articles from a JSON endpoint. sitefeed loads the page once in headless Chromium, records the JSON calls, finds a list of articles, and remembers the endpoint. After that it polls the endpoint with plain HTTP. No browser needed.
5. **render**: last resort. Render the page in Chromium and read the headline links.

The result is a small YAML recipe per site. Recipes are easy to read, review and share.

`sitefeed poll` reads the recipes, collects items, fills missing titles, dates and summaries with [trafilatura](https://github.com/adbar/trafilatura), and writes one Atom file per site plus a `feeds.opml` file. `sitefeed serve` serves those files over HTTP (on 127.0.0.1 by default).

## Ethics, built in and on by default

- It reads `robots.txt` and obeys it. This includes Crawl-delay. If robots.txt cannot be read because of a server error, it stays away.
- One request at a time. At least 2 seconds between requests to one host. A site is never polled more often than every 10 minutes.
- It sends an honest User-Agent that names the tool. You can add your own contact in the User-Agent with `--user-agent`.
- It refuses captcha pages, bot challenges (Cloudflare and similar), rate limits and login walls. It does not try to get around them. It stops and skips the site.
- The browser is used only to look at one public page. It never logs in, never fills forms and never clicks through a challenge.

Please also read the terms of every site you follow. Some sites forbid automated access even when robots.txt allows it.

## Install

```
pip install .
pip install ".[browser]"      # optional, for json_api and render
playwright install chromium   # optional, once
```

## Use

```
sitefeed --recipes recipes --state state --out out discover https://example.org/news/
sitefeed --recipes recipes --state state --out out poll
sitefeed --out out serve --port 8765
```

Then add `http://127.0.0.1:8765/feeds.opml` (or one `.atom` file) to your feed reader. Run `poll` from cron or a timer. It only does work for sites that are due.

Exit codes of `discover`: 0 saved, 2 refused by the site, 3 nothing found, 4 network error.

Paths can also be set with the environment variables `SITEFEED_RECIPES`, `SITEFEED_STATE`, `SITEFEED_OUT`, `SITEFEED_UA` and `SITEFEED_BASE_URL`.

## Example recipe

```yaml
slug: example-org-news
name: Example News
url: https://example.org/news/
interval_minutes: 15
method: json_api
api_url: https://example.org/api/v2/articles?limit=30
mapping: {path: [data, items], title: headline, url: link, date: publishedAt, summary: excerpt}
```

## Limits

- Listing extraction is heuristic. Check the first output of a new site.
- Sites that need login, or block automated access, are skipped on purpose.
- JSON APIs that need cookies or special headers are not used. Those sites fall back to html or render.

## Tests

```
pip install ".[dev]"
pytest
```

Tests use local fixtures only. They never touch the network.

## Licence

Apache-2.0. See LICENSE and THIRD_PARTY.md.
