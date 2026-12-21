# SPDX-License-Identifier: Apache-2.0
"""Polite HTTP client.

Built-in rules, always on:
  * robots.txt is read and obeyed (including Crawl-delay).
  * One request at a time, with a minimum delay between requests to the same host.
  * An honest User-Agent that says what the tool is.
  * Captcha, bot-challenge and login pages are detected and raise Blocked.
    The tool never tries to get around them.
"""
from __future__ import annotations

import re
import time
import urllib.robotparser
from urllib.parse import urlsplit

import httpx

from . import __version__

DEFAULT_UA = f"sitefeed/{__version__} (+https://github.com/sitefeed; polite feed builder)"

CHALLENGE_MARKERS = (
    "g-recaptcha", "h-captcha", "hcaptcha", "cf-turnstile", "challenges.cloudflare.com",
    "cf-chl", "just a moment...", "px-captcha", "datadome", "verify you are human",
    "unusual traffic", "attention required", "enable javascript and cookies to continue",
)


class Blocked(Exception):
    """The site does not want us here (robots, challenge, login wall, 401/403/429)."""

    def __init__(self, url: str, reason: str):
        super().__init__(f"{reason}: {url}")
        self.url = url
        self.reason = reason


def visible_len(html: str) -> int:
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return len(re.sub(r"\s+", " ", text).strip())


def detect_block(status: int, text: str) -> str | None:
    """Return a reason string if the response is a block, challenge or login wall."""
    if status == 401:
        return "login required (401)"
    if status == 429:
        return "rate limited (429)"
    head = text[:60000].lower()
    short = visible_len(text) < 2500
    has_marker = any(m in head for m in CHALLENGE_MARKERS)
    if status in (403, 503) and has_marker:
        return "bot challenge page"
    if status == 403:
        return "forbidden (403)"
    if has_marker and short:
        return "captcha or bot challenge page"
    if 'type="password"' in head or "type='password'" in head:
        if short:
            return "login wall"
    return None


class PoliteClient:
    def __init__(self, user_agent: str = DEFAULT_UA, request_delay: float = 2.0,
                 timeout: float = 20.0, transport: httpx.BaseTransport | None = None,
                 respect_robots: bool = True, max_bytes: int = 6_000_000):
        self.user_agent = user_agent
        self.request_delay = request_delay
        self.respect_robots = respect_robots
        self.max_bytes = max_bytes
        self._last: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None | bool] = {}
        self._crawl_delay: dict[str, float] = {}
        self._client = httpx.Client(
            headers={"User-Agent": user_agent, "Accept-Language": "en"},
            timeout=timeout, follow_redirects=True, transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    # ---- robots -------------------------------------------------------------
    @staticmethod
    def _origin(url: str) -> str:
        p = urlsplit(url)
        return f"{p.scheme}://{p.netloc}"

    def _load_robots(self, origin: str):
        if origin in self._robots:
            return self._robots[origin]
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = self._raw_get(origin + "/robots.txt")
            if r.status_code >= 500:
                result: object = False  # server trouble: be careful, treat as disallow
            elif r.status_code >= 400:
                result = None  # no robots.txt: everything allowed (RFC 9309)
            else:
                rp.parse(r.text.splitlines())
                result = rp
                cd = rp.crawl_delay(self.user_agent)
                if cd:
                    self._crawl_delay[origin] = float(cd)
        except httpx.HTTPError:
            result = False
        self._robots[origin] = result
        return result

    def robots_sitemaps(self, url: str) -> list[str]:
        rp = self._load_robots(self._origin(url))
        if isinstance(rp, urllib.robotparser.RobotFileParser):
            return list(rp.site_maps() or [])
        return []

    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        rp = self._load_robots(self._origin(url))
        if rp is False:
            return False
        if rp is None:
            return True
        return rp.can_fetch(self.user_agent, url)

    # ---- fetching -----------------------------------------------------------
    def _wait(self, url: str) -> None:
        host = urlsplit(url).netloc
        delay = max(self.request_delay, self._crawl_delay.get(self._origin(url), 0.0))
        last = self._last.get(host)
        if last is not None:
            gap = time.monotonic() - last
            if gap < delay:
                time.sleep(delay - gap)
        self._last[host] = time.monotonic()

    def _raw_get(self, url: str) -> httpx.Response:
        self._wait(url)
        return self._client.get(url)

    def get(self, url: str) -> httpx.Response:
        if not self.allowed(url):
            raise Blocked(url, "disallowed by robots.txt")
        r = self._raw_get(url)
        if len(r.content) > self.max_bytes:
            raise Blocked(url, "response too large")
        reason = detect_block(r.status_code, r.text)
        if reason:
            raise Blocked(url, reason)
        if r.status_code >= 400:
            raise Blocked(url, f"HTTP {r.status_code}")
        return r
