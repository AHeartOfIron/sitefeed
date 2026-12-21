# SPDX-License-Identifier: Apache-2.0
"""Article text with trafilatura (Apache-2.0)."""
from __future__ import annotations

import json

from .listing import parse_date


def extract_article(html_text: str, url: str = "") -> dict:
    """Return {"title","published","author","text"}; empty strings when unknown."""
    import trafilatura

    raw = trafilatura.extract(html_text, url=url or None, output_format="json", with_metadata=True,
                              favor_precision=True, include_comments=False)
    if not raw:
        return {"title": "", "published": None, "author": "", "text": ""}
    d = json.loads(raw)
    return {"title": d.get("title") or "", "published": parse_date(d.get("date")),
            "author": d.get("author") or "", "text": d.get("text") or d.get("raw_text") or ""}


def short_summary(text: str, limit: int = 400) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut + "..."
