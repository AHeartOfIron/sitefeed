# SPDX-License-Identifier: Apache-2.0
"""Recipes: one small YAML file per site. Easy to share and to review.

method is one of: feed, sitemap, json_api, html, render.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

import yaml

METHODS = ("feed", "sitemap", "json_api", "html", "render")


def slugify(url: str) -> str:
    p = urlsplit(url)
    host = p.netloc.lower().removeprefix("www.")
    path = p.path.strip("/")
    s = re.sub(r"[^a-z0-9]+", "-", f"{host}-{path}".lower()).strip("-")
    return s[:80] or "site"


def save_recipe(recipe: dict, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{recipe['slug']}.yaml"
    path.write_text(yaml.safe_dump(recipe, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path


def load_recipes(directory: Path) -> list[dict]:
    out = []
    for p in sorted(directory.glob("*.yaml")):
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("method") in METHODS and data.get("url"):
            data.setdefault("slug", p.stem)
            out.append(data)
    return out
