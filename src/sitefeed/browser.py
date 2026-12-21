# SPDX-License-Identifier: Apache-2.0
"""Headless Chromium (Playwright). Used only for discovery and as a last-resort fallback.

It loads one page, never fills forms, never clicks through challenges, and aborts if a
challenge or login page shows up. Images, fonts and media are not downloaded.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from .http import Blocked, PoliteClient, detect_block


@dataclass
class Rendered:
    html: str
    json_responses: list[tuple[str, object]] = field(default_factory=list)


def render(url: str, client: PoliteClient, wait_ms: int = 4000, record_json: bool = True) -> Rendered:
    if not client.allowed(url):
        raise Blocked(url, "disallowed by robots.txt")
    from playwright.sync_api import sync_playwright

    recorded: list[tuple[str, object]] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=["--disable-gpu", "--no-sandbox"])
        try:
            ctx = browser.new_context(user_agent=client.user_agent, java_script_enabled=True)
            page = ctx.new_page()
            page.route("**/*", lambda route: route.abort()
                       if route.request.resource_type in ("image", "media", "font") else route.continue_())

            def on_response(resp):
                try:
                    req = resp.request
                    if not record_json or req.method != "GET" or req.resource_type not in ("xhr", "fetch"):
                        return
                    if "json" not in (resp.headers.get("content-type") or ""):
                        return
                    body = resp.body()
                    if len(body) > 2_000_000:
                        return
                    recorded.append((resp.url, json.loads(body)))
                except Exception:
                    return

            page.on("response", on_response)
            client._wait(url)
            resp = page.goto(url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(wait_ms)
            html = page.content()
            reason = detect_block(resp.status if resp else 200, html)
            if reason:
                raise Blocked(url, reason)
            return Rendered(html=html, json_responses=recorded)
        finally:
            browser.close()
